import csv
import io
import os
import secrets
import time
from datetime import date, datetime, timedelta
from functools import wraps

import pymysql
from dotenv import load_dotenv
from flask import (
    Flask,
    Response,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from fpdf import FPDF

from db import (
    cached_query,
    execute,
    init_app,
    invalidate_cache,
    log_action,
    query,
    transaction,
)
from security import (
    generate_temp_password,
    hash_password,
    is_legacy_sha256,
    validate_email,
    validate_password,
    verify_password,
)

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY") or secrets.token_hex(32)
init_app(app)


# ---------------------------------------------------------------------------
# Mesure des temps de réponse et rafraîchissement forcé
# ---------------------------------------------------------------------------

@app.before_request
def _before_request():
    g._t0 = time.perf_counter()
    if request.args.get("refresh") == "1":
        invalidate_cache()


@app.after_request
def _after_request(response):
    t0 = getattr(g, "_t0", None)
    if t0 is not None and request.endpoint != "static":
        ms = (time.perf_counter() - t0) * 1000
        response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
        print(f"[TIMING] {request.method} {request.path} -> {response.status_code} ({ms:.0f} ms)")
    return response


# ---------------------------------------------------------------------------
# Filtres Jinja et utilitaires
# ---------------------------------------------------------------------------

@app.template_filter("fcfa")
def fmt_fcfa(val):
    try:
        return f"{float(val):,.0f}".replace(",", " ") + " FCFA"
    except (TypeError, ValueError):
        return "0 FCFA"


@app.template_filter("dt_fr")
def fmt_dt_fr(val):
    if not val:
        return "-"
    if isinstance(val, datetime):
        return val.strftime("%d/%m/%Y %H:%M")
    if isinstance(val, date):
        return val.strftime("%d/%m/%Y")
    return str(val)[:16].replace("T", " ")


def pdf_safe(texte) -> str:
    """Adapte le texte à l'encodage Latin-1 des polices PDF intégrées."""
    s = str(texte or "")
    for a, b in [("’", "'"), ("‘", "'"), ("–", "-"), ("—", "-"), ("«", '"'), ("»", '"')]:
        s = s.replace(a, b)
    return s.encode("latin-1", "replace").decode("latin-1")


def login_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "id_utilisateur" not in session:
            flash("Veuillez vous connecter pour accéder à PharmGest.", "warning")
            return redirect(url_for("login"))
        if session.get("doit_changer_mdp") and request.endpoint not in ("profil", "logout"):
            flash("Veuillez modifier votre mot de passe temporaire avant de continuer.", "warning")
            return redirect(url_for("profil"))
        return f(*args, **kwargs)
    return wrapped


def admin_required(f):
    @wraps(f)
    def wrapped(*args, **kwargs):
        if "id_utilisateur" not in session:
            return redirect(url_for("login"))
        if session.get("role") != "ADMIN":
            flash("Accès réservé à l'administrateur.", "error")
            return redirect(url_for("dashboard"))
        return f(*args, **kwargs)
    return wrapped


def invalider_cache_alertes():
    session.pop("nb_alertes_cache", None)
    session.pop("nb_alertes_ts", None)
    invalidate_cache()


def charger_alertes_badge(force=False):
    ttl = 0 if force else 60
    row = cached_query(
        "SELECT COUNT(*) AS n FROM lot "
        "WHERE quantite_restante > 0 "
        "AND date_peremption <= DATE_ADD(CURDATE(), INTERVAL 30 DAY)",
        ttl=ttl,
    )
    return int(row[0]["n"]) if row else 0


@app.context_processor
def inject_globals():
    if "id_utilisateur" in session:
        nb_alertes = getattr(g, "nb_alertes_menu", None)
        if nb_alertes is None:
            try:
                nb_alertes = charger_alertes_badge()
            except Exception:
                nb_alertes = 0
        panier = session.get("panier", [])
        return {"nb_alertes_menu": nb_alertes, "nb_panier_menu": len(panier)}
    return {"nb_alertes_menu": 0, "nb_panier_menu": 0}


@app.route("/health")
def health():
    return "OK", 200


@app.route("/")
def index():
    if "id_utilisateur" in session:
        return redirect(url_for("dashboard"))
    return redirect(url_for("login"))


# ---------------------------------------------------------------------------
# Authentification, inscription, récupération et profil
# ---------------------------------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():
    if "id_utilisateur" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        username = request.form.get("nom_utilisateur", "").strip()
        password = request.form.get("mot_de_passe", "")
        rows = query(
            "SELECT * FROM utilisateur WHERE nom_utilisateur = %s LIMIT 1",
            (username,),
        )
        user = rows[0] if rows else None

        if not user or not verify_password(password, user["mot_de_passe_hash"]):
            flash("Identifiant ou mot de passe incorrect.", "error")
        elif not user["actif"]:
            flash("Ce compte est désactivé. Contactez l'administrateur.", "error")
        else:
            if is_legacy_sha256(user["mot_de_passe_hash"]):
                execute(
                    "UPDATE utilisateur SET mot_de_passe_hash = %s WHERE id_utilisateur = %s",
                    (hash_password(password), user["id_utilisateur"]),
                )
            session.clear()
            session["id_utilisateur"] = user["id_utilisateur"]
            session["nom_utilisateur"] = user["nom_utilisateur"]
            session["role"] = user["role"]
            session["doit_changer_mdp"] = bool(user["doit_changer_mdp"])
            log_action(user["id_utilisateur"], "CONNEXION", user["nom_utilisateur"], "Connexion réussie")
            if user["doit_changer_mdp"]:
                return redirect(url_for("profil"))
            return redirect(url_for("dashboard"))

    return render_template("login.html", mode="login")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("nom_utilisateur", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("mot_de_passe", "")
        confirm = request.form.get("confirmer_mdp", "")
        question = request.form.get("question_securite", "").strip()
        reponse = request.form.get("reponse_securite", "").strip().lower()

        ok_mail, msg_mail = validate_email(email)
        ok_pwd, msg_pwd = validate_password(password)

        if not (username and question and reponse):
            flash("Tous les champs sont obligatoires.", "error")
        elif not ok_mail:
            flash(msg_mail, "error")
        elif not ok_pwd:
            flash(msg_pwd, "error")
        elif password != confirm:
            flash("Les deux mots de passe ne correspondent pas.", "error")
        else:
            nb = query("SELECT COUNT(*) AS n FROM utilisateur")[0]["n"]
            role = "ADMIN" if nb == 0 else "VENDEUR"
            try:
                uid = execute(
                    "INSERT INTO utilisateur "
                    "(nom_utilisateur, email, mot_de_passe_hash, role, question_securite, reponse_securite_hash) "
                    "VALUES (%s, %s, %s, %s, %s, %s)",
                    (username, email, hash_password(password), role, question, hash_password(reponse)),
                )
                log_action(uid, "INSCRIPTION", username, f"Création du compte ({role})")
                flash("Compte créé avec succès. Vous pouvez vous connecter.", "success")
                return redirect(url_for("login"))
            except pymysql.err.IntegrityError:
                flash("Ce nom d'utilisateur ou cet e-mail est déjà utilisé.", "error")

    return render_template("login.html", mode="register")


@app.route("/mot-de-passe-oublie", methods=["GET", "POST"])
def mot_de_passe_oublie():
    etape = 1
    user_cible = None

    if request.method == "POST":
        action = request.form.get("action")
        identifiant = request.form.get("identifiant", "").strip()
        rows = query(
            "SELECT * FROM utilisateur "
            "WHERE (nom_utilisateur = %s OR email = %s) AND actif = 1 LIMIT 1",
            (identifiant, identifiant.lower()),
        )
        user_cible = rows[0] if rows else None

        if not user_cible or not user_cible.get("question_securite"):
            flash("Compte introuvable ou aucune question de sécurité configurée.", "error")
        elif action == "chercher":
            etape = 2
        elif action == "reinitialiser":
            reponse = request.form.get("reponse_securite", "").strip().lower()
            nouveau = request.form.get("nouveau_mdp", "")
            confirmer = request.form.get("confirmer_mdp", "")
            ok_pwd, msg_pwd = validate_password(nouveau)
            if not verify_password(reponse, user_cible["reponse_securite_hash"]):
                flash("Réponse à la question de sécurité incorrecte.", "error")
                etape = 2
            elif not ok_pwd:
                flash(msg_pwd, "error")
                etape = 2
            elif nouveau != confirmer:
                flash("Les nouveaux mots de passe ne correspondent pas.", "error")
                etape = 2
            else:
                execute(
                    "UPDATE utilisateur SET mot_de_passe_hash = %s, doit_changer_mdp = 0 "
                    "WHERE id_utilisateur = %s",
                    (hash_password(nouveau), user_cible["id_utilisateur"]),
                )
                log_action(
                    user_cible["id_utilisateur"],
                    "RESET_MDP",
                    user_cible["nom_utilisateur"],
                    "Réinitialisation par question de sécurité",
                )
                flash("Mot de passe modifié. Connectez-vous avec votre nouveau mot de passe.", "success")
                return redirect(url_for("login"))

    return render_template("login.html", mode="forgot", etape=etape, user_cible=user_cible)


@app.route("/logout")
def logout():
    uid = session.get("id_utilisateur")
    uname = session.get("nom_utilisateur")
    if uid:
        try:
            log_action(uid, "DECONNEXION", uname, "Déconnexion de la session")
        except Exception:
            pass
    session.clear()
    flash("Vous êtes déconnecté.", "info")
    return redirect(url_for("login"))


@app.route("/profil", methods=["GET", "POST"])
@login_required
def profil():
    uid = session["id_utilisateur"]
    user = query(
        "SELECT id_utilisateur, nom_utilisateur, email, role, question_securite, mot_de_passe_hash, date_creation "
        "FROM utilisateur WHERE id_utilisateur = %s",
        (uid,),
    )[0]

    if request.method == "POST":
        ancien = request.form.get("ancien_mdp", "")
        nouveau = request.form.get("nouveau_mdp", "")
        confirmer = request.form.get("confirmer_mdp", "")
        ok_pwd, msg_pwd = validate_password(nouveau)

        if not verify_password(ancien, user["mot_de_passe_hash"]):
            flash("Ancien mot de passe incorrect.", "error")
        elif not ok_pwd:
            flash(msg_pwd, "error")
        elif nouveau != confirmer:
            flash("Les nouveaux mots de passe ne correspondent pas.", "error")
        else:
            execute(
                "UPDATE utilisateur SET mot_de_passe_hash = %s, doit_changer_mdp = 0 "
                "WHERE id_utilisateur = %s",
                (hash_password(nouveau), uid),
            )
            session["doit_changer_mdp"] = False
            log_action(uid, "CHANGEMENT_MDP", user["nom_utilisateur"], "Modification volontaire du mot de passe")
            flash("Mot de passe mis à jour avec succès.", "success")
            return redirect(url_for("dashboard"))

    return render_template("profil.html", user=user)


# ---------------------------------------------------------------------------
# Tableau de bord
# ---------------------------------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():
    kpi = cached_query(
        """
        SELECT *
        FROM (
            SELECT COUNT(*) AS nb_ventes, COALESCE(SUM(montant_total), 0) AS ca_jour
            FROM v_ventes
            WHERE statut = 'VALIDEE'
              AND DATE(DATE_SUB(date_vente, INTERVAL 5 HOUR)) = DATE(DATE_SUB(NOW(), INTERVAL 5 HOUR))
        ) j
        CROSS JOIN (
            SELECT
                COUNT(*) AS nb_produits,
                COALESCE(SUM(CASE WHEN stock_vendable = 0 THEN 1 ELSE 0 END), 0) AS nb_rupture,
                COALESCE(SUM(CASE WHEN stock_vendable > 0 AND stock_vendable <= seuil_alerte THEN 1 ELSE 0 END), 0) AS nb_bas
            FROM v_stock_produits
            WHERE actif = 1
        ) s
        CROSS JOIN (
            SELECT
                COALESCE(SUM(CASE WHEN date_peremption < CURDATE() THEN 1 ELSE 0 END), 0) AS nb_perimes,
                COALESCE(SUM(CASE WHEN date_peremption >= CURDATE() AND DATEDIFF(date_peremption, CURDATE()) <= 30 THEN 1 ELSE 0 END), 0) AS nb_urgents
            FROM lot
            WHERE quantite_restante > 0
        ) e
        """
    )[0]

    g.nb_alertes_menu = int(kpi["nb_perimes"] or 0) + int(kpi["nb_urgents"] or 0)

    alertes = cached_query(
        """
        SELECT numero_lot, nom_produit, quantite_restante, date_peremption, jours_restants, niveau_alerte
        FROM v_alertes_peremption
        WHERE niveau_alerte IN ('PERIME', 'URGENT')
        ORDER BY date_peremption ASC
        LIMIT 8
        """
    )

    ventes_recentes = cached_query(
        """
        SELECT id_vente, numero_facture, date_vente, vendeur, client_nom, montant_total, statut
        FROM v_ventes
        ORDER BY date_vente DESC
        LIMIT 6
        """
    )

    ca_mois = cached_query(
        """
        SELECT DATE_FORMAT(DATE_SUB(date_vente, INTERVAL 5 HOUR), '%Y-%m') AS mois,
               SUM(montant_total) AS total
        FROM v_ventes
        WHERE statut = 'VALIDEE'
          AND date_vente >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH)
        GROUP BY DATE_FORMAT(DATE_SUB(date_vente, INTERVAL 5 HOUR), '%Y-%m')
        ORDER BY mois ASC
        """
    )

    return render_template(
        "dashboard.html",
        kpi_jour=kpi,
        kpi_stock=kpi,
        kpi_exp=kpi,
        alertes=alertes,
        ventes_recentes=ventes_recentes,
        chart_labels=[r["mois"] for r in ca_mois],
        chart_values=[float(r["total"]) for r in ca_mois],
    )


# ---------------------------------------------------------------------------
# Catalogue produits
# ---------------------------------------------------------------------------

@app.route("/produits", methods=["GET", "POST"])
@login_required
def produits():
    if request.method == "POST":
        nom = request.form.get("nom_produit", "").strip()
        code_cip = request.form.get("code_cip", "").strip() or None
        id_cat = request.form.get("id_categorie")
        prix_raw = request.form.get("prix_unitaire", "0").strip()
        seuil_raw = request.form.get("seuil_alerte", "10").strip()
        ordo = 1 if request.form.get("sur_ordonnance") else 0
        description = request.form.get("description", "").strip() or None

        qte_init_raw = request.form.get("qte_initiale", "0").strip() or "0"
        date_exp = request.form.get("date_peremption", "").strip()
        id_fourn = request.form.get("id_fournisseur") or None

        try:
            prix = float(prix_raw)
            seuil = int(seuil_raw)
            qte_init = int(qte_init_raw)
            if prix < 0 or seuil < 0 or qte_init < 0:
                raise ValueError("Les valeurs numériques doivent être positives.")
        except ValueError as e:
            flash(str(e), "error")
            return redirect(url_for("produits"))

        if not nom or not id_cat:
            flash("Le nom du produit et la catégorie sont obligatoires.", "error")
            return redirect(url_for("produits"))

        if qte_init > 0:
            try:
                dt_exp = datetime.strptime(date_exp, "%Y-%m-%d").date()
                if dt_exp <= date.today():
                    flash("La date de péremption du stock initial doit être future.", "error")
                    return redirect(url_for("produits"))
            except ValueError:
                flash("Date de péremption invalide (requise si stock initial > 0).", "error")
                return redirect(url_for("produits"))

        try:
            with transaction() as cur:
                cur.execute(
                    "INSERT INTO produit (nom_produit, code_cip, id_categorie, prix_unitaire, seuil_alerte, sur_ordonnance, description) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (nom, code_cip, id_cat, prix, seuil, ordo, description),
                )
                id_prod = cur.lastrowid
                if qte_init > 0:
                    num_lot = f"LOT-{id_prod}-{datetime.now().strftime('%y%m%d%H%M')}"
                    cur.execute(
                        "INSERT INTO lot (numero_lot, id_produit, id_fournisseur, quantite_initiale, quantite_restante, prix_achat_unitaire, date_peremption, description) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        (num_lot, id_prod, id_fourn, qte_init, qte_init, 0.0, date_exp, "Stock initial à la création"),
                    )
                    id_lot = cur.lastrowid
                    cur.execute(
                        "INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description) "
                        "VALUES (%s, %s, 'ENTREE', %s, %s)",
                        (id_lot, session["id_utilisateur"], qte_init, f"Stock initial {num_lot}"),
                    )
                log_action(session["id_utilisateur"], "AJOUT_PRODUIT", nom, f"Création produit ({prix:.0f} FCFA)", cur)
            invalider_cache_alertes()
            flash(f"Produit « {nom} » ajouté avec succès.", "success")
        except pymysql.err.IntegrityError:
            flash("Un produit avec ce nom ou ce code CIP existe déjà.", "error")
        return redirect(url_for("produits"))

    terme = request.args.get("q", "").strip()
    cat = request.args.get("categorie", "").strip()
    statut = request.args.get("statut", "").strip()
    ordo_f = request.args.get("ordonnance", "").strip()
    voir_inactifs = request.args.get("inactifs") == "1"

    sql = "SELECT * FROM v_stock_produits WHERE 1=1"
    params = []
    if not voir_inactifs:
        sql += " AND actif = 1"
    if terme:
        sql += " AND (nom_produit LIKE %s OR COALESCE(code_cip, '') LIKE %s OR nom_categorie LIKE %s)"
        like = f"%{terme}%"
        params.extend([like, like, like])
    if cat:
        sql += " AND id_categorie = %s"
        params.append(int(cat))
    if ordo_f == "1":
        sql += " AND sur_ordonnance = 1"
    elif ordo_f == "0":
        sql += " AND sur_ordonnance = 0"
    if statut == "rupture":
        sql += " AND stock_vendable = 0"
    elif statut == "bas":
        sql += " AND stock_vendable > 0 AND stock_vendable <= seuil_alerte"
    elif statut == "normal":
        sql += " AND stock_vendable > seuil_alerte"
    sql += " ORDER BY nom_produit ASC"

    liste = cached_query(sql, params)
    categories = cached_query("SELECT * FROM categorie ORDER BY nom_categorie")
    fournisseurs = cached_query("SELECT * FROM fournisseur ORDER BY nom_fournisseur")

    return render_template(
        "produits.html",
        produits=liste,
        categories=categories,
        fournisseurs=fournisseurs,
        filtres={"q": terme, "categorie": cat, "statut": statut, "ordonnance": ordo_f, "inactifs": voir_inactifs},
    )


@app.route("/produits/<int:id_produit>", methods=["GET", "POST"])
@login_required
def produit_detail(id_produit):
    if request.method == "POST":
        motif = request.form.get("motif_modif", "").strip()
        nom = request.form.get("nom_produit", "").strip()
        code_cip = request.form.get("code_cip", "").strip() or None
        id_cat = request.form.get("id_categorie")
        prix = request.form.get("prix_unitaire", "0").strip()
        seuil = request.form.get("seuil_alerte", "10").strip()
        ordo = 1 if request.form.get("sur_ordonnance") else 0
        description = request.form.get("description", "").strip() or None

        if not motif:
            flash("Une justification de modification est obligatoire pour la traçabilité.", "error")
            return redirect(url_for("produit_detail", id_produit=id_produit))
        try:
            prix_f = float(prix)
            seuil_i = int(seuil)
            if prix_f < 0 or seuil_i < 0:
                raise ValueError()
        except ValueError:
            flash("Le prix et le seuil d'alerte doivent être positifs.", "error")
            return redirect(url_for("produit_detail", id_produit=id_produit))

        try:
            execute(
                "UPDATE produit SET nom_produit=%s, code_cip=%s, id_categorie=%s, "
                "prix_unitaire=%s, seuil_alerte=%s, sur_ordonnance=%s, description=%s "
                "WHERE id_produit=%s",
                (nom, code_cip, id_cat, prix_f, seuil_i, ordo, description, id_produit),
            )
            log_action(session["id_utilisateur"], "MODIF_PRODUIT", nom, motif)
            flash("Fiche produit mise à jour.", "success")
        except pymysql.err.IntegrityError:
            flash("Nom de produit ou code CIP déjà utilisé par un autre article.", "error")
        return redirect(url_for("produit_detail", id_produit=id_produit))

    rows = cached_query("SELECT * FROM v_stock_produits WHERE id_produit = %s", (id_produit,))
    if not rows:
        flash("Produit introuvable.", "error")
        return redirect(url_for("produits"))
    prod = rows[0]
    lots_prod = cached_query(
        """
        SELECT l.*, f.nom_fournisseur, DATEDIFF(l.date_peremption, CURDATE()) AS jours_restants
        FROM lot l
        LEFT JOIN fournisseur f ON f.id_fournisseur = l.id_fournisseur
        WHERE l.id_produit = %s
        ORDER BY l.date_peremption ASC
        """,
        (id_produit,),
    )
    mouvements = cached_query(
        """
        SELECT m.*, l.numero_lot, u.nom_utilisateur
        FROM mouvement_stock m
        JOIN lot l ON l.id_lot = m.id_lot
        JOIN utilisateur u ON u.id_utilisateur = m.id_utilisateur
        WHERE l.id_produit = %s
        ORDER BY m.date_mouvement DESC
        LIMIT 50
        """,
        (id_produit,),
    )
    categories = cached_query("SELECT * FROM categorie ORDER BY nom_categorie")
    return render_template(
        "produit_detail.html",
        prod=prod,
        lots=lots_prod,
        mouvements=mouvements,
        categories=categories,
    )


@app.route("/produits/<int:id_produit>/statut", methods=["POST"])
@admin_required
def produit_toggle_statut(id_produit):
    rows = query("SELECT nom_produit, actif FROM produit WHERE id_produit = %s", (id_produit,))
    if not rows:
        flash("Produit introuvable.", "error")
        return redirect(url_for("produits"))
    nouvel_etat = 0 if rows[0]["actif"] else 1
    execute("UPDATE produit SET actif = %s WHERE id_produit = %s", (nouvel_etat, id_produit))
    lib = "Réactivation" if nouvel_etat else "Désactivation logique"
    log_action(session["id_utilisateur"], "STATUT_PRODUIT", rows[0]["nom_produit"], lib)
    flash(f"{lib} effectuée (historique des ventes conservé).", "success")
    return redirect(url_for("produit_detail", id_produit=id_produit))


# ---------------------------------------------------------------------------
# Arrivages, lots, alertes péremption et mouvements manuels
# ---------------------------------------------------------------------------

@app.route("/lots", methods=["GET", "POST"])
@login_required
def lots():
    if request.method == "POST":
        form_type = request.form.get("form_type")

        if form_type == "arrivage":
            id_prod = request.form.get("id_produit")
            id_fourn = request.form.get("id_fournisseur") or None
            num_lot = request.form.get("numero_lot", "").strip().upper()
            qte_raw = request.form.get("quantite", "0")
            prix_achat_raw = request.form.get("prix_achat_unitaire", "0") or "0"
            date_exp = request.form.get("date_peremption", "").strip()
            desc = request.form.get("description", "").strip() or "Réception fournisseur"

            try:
                qte = int(qte_raw)
                prix_achat = float(prix_achat_raw)
                dt_exp = datetime.strptime(date_exp, "%Y-%m-%d").date()
                if qte <= 0 or prix_achat < 0:
                    raise ValueError("La quantité doit être supérieure à 0 et le coût d'achat positif ou nul.")
                if dt_exp <= date.today():
                    raise ValueError("La date de péremption doit être future.")
            except ValueError as e:
                flash(f"Erreur de saisie : {e}", "error")
                return redirect(url_for("lots"))

            if not (id_prod and num_lot):
                flash("Produit et numéro de lot obligatoires.", "error")
                return redirect(url_for("lots"))

            try:
                with transaction() as cur:
                    cur.execute(
                        "INSERT INTO lot (numero_lot, id_produit, id_fournisseur, quantite_initiale, quantite_restante, prix_achat_unitaire, date_peremption, description) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                        (num_lot, id_prod, id_fourn, qte, qte, prix_achat, date_exp, desc),
                    )
                    id_lot = cur.lastrowid
                    cur.execute(
                        "INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description) "
                        "VALUES (%s, %s, 'ENTREE', %s, %s)",
                        (id_lot, session["id_utilisateur"], qte, desc),
                    )
                    log_action(session["id_utilisateur"], "AJOUT_LOT", num_lot, f"Arrivage +{qte} unités (exp. {date_exp})", cur)
                invalider_cache_alertes()
                flash(f"Arrivage {num_lot} (+{qte} unités) enregistré.", "success")
            except pymysql.err.IntegrityError:
                flash(f"Le numéro de lot « {num_lot} » existe déjà.", "error")
            return redirect(url_for("lots"))

        elif form_type == "mouvement":
            if session.get("role") != "ADMIN":
                flash("Seul un administrateur peut enregistrer un mouvement manuel.", "error")
                return redirect(url_for("lots"))
            id_lot = request.form.get("id_lot")
            type_mvt = request.form.get("type_mouvement")
            qte_raw = request.form.get("quantite", "0")
            desc = request.form.get("description", "").strip()

            if type_mvt not in ("CONSOMMATION_INTERNE", "PERTE") or not desc:
                flash("Type valide et description obligatoire requis.", "error")
                return redirect(url_for("lots"))
            try:
                qte = int(qte_raw)
                if qte <= 0:
                    raise ValueError()
            except ValueError:
                flash("La quantité doit être un entier strictement positif.", "error")
                return redirect(url_for("lots"))

            try:
                with transaction() as cur:
                    cur.execute(
                        "SELECT numero_lot, quantite_restante FROM lot WHERE id_lot = %s FOR UPDATE",
                        (id_lot,),
                    )
                    lot = cur.fetchone()
                    if not lot:
                        raise ValueError("Lot introuvable.")
                    if qte > lot["quantite_restante"]:
                        raise ValueError(f"Stock insuffisant sur ce lot ({lot['quantite_restante']} dispo).")
                    cur.execute(
                        "UPDATE lot SET quantite_restante = quantite_restante - %s WHERE id_lot = %s",
                        (qte, id_lot),
                    )
                    cur.execute(
                        "INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description) "
                        "VALUES (%s, %s, %s, %s, %s)",
                        (id_lot, session["id_utilisateur"], type_mvt, qte, desc),
                    )
                    log_action(session["id_utilisateur"], type_mvt, lot["numero_lot"], f"-{qte} unités : {desc}", cur)
                invalider_cache_alertes()
                flash(f"Mouvement {type_mvt} enregistré (-{qte} unités).", "success")
            except ValueError as e:
                flash(str(e), "error")
            return redirect(url_for("lots"))

    try:
        seuil_jours = max(1, int(request.args.get("jours", 30)))
    except ValueError:
        seuil_jours = 30

    alertes = cached_query(
        """
        SELECT *
        FROM v_alertes_peremption
        WHERE jours_restants <= %s
        ORDER BY date_peremption ASC
        """,
        (seuil_jours,),
    )
    tous_lots = cached_query(
        """
        SELECT l.*, p.nom_produit, f.nom_fournisseur,
               DATEDIFF(l.date_peremption, CURDATE()) AS jours_restants
        FROM lot l
        JOIN produit p ON p.id_produit = l.id_produit
        LEFT JOIN fournisseur f ON f.id_fournisseur = l.id_fournisseur
        ORDER BY (l.quantite_restante = 0), l.date_peremption ASC
        """
    )
    mouvements = cached_query(
        """
        SELECT m.*, l.numero_lot, p.nom_produit, u.nom_utilisateur
        FROM mouvement_stock m
        JOIN lot l ON l.id_lot = m.id_lot
        JOIN produit p ON p.id_produit = l.id_produit
        JOIN utilisateur u ON u.id_utilisateur = m.id_utilisateur
        ORDER BY m.date_mouvement DESC
        LIMIT 30
        """
    )
    produits_actifs = cached_query("SELECT id_produit, nom_produit FROM produit WHERE actif = 1 ORDER BY nom_produit")
    fournisseurs = cached_query("SELECT id_fournisseur, nom_fournisseur FROM fournisseur ORDER BY nom_fournisseur")

    return render_template(
        "lots.html",
        seuil_jours=seuil_jours,
        alertes=alertes,
        tous_lots=tous_lots,
        mouvements=mouvements,
        produits=produits_actifs,
        fournisseurs=fournisseurs,
    )


# ---------------------------------------------------------------------------
# Ventes, panier transactionnel, facturation et annulation < 3h
# ---------------------------------------------------------------------------

def construire_vue_panier():
    panier = session.get("panier", [])
    if not panier:
        return [], 0.0, False
    ids = [int(item["id_lot"]) for item in panier]
    qtes = {int(item["id_lot"]): int(item["quantite"]) for item in panier}
    placeholders = ", ".join(["%s"] * len(ids))
    rows = query(
        f"""
        SELECT l.id_lot, l.numero_lot, l.quantite_restante, l.date_peremption,
               p.id_produit, p.nom_produit, p.prix_unitaire, p.sur_ordonnance
        FROM lot l
        JOIN produit p ON p.id_produit = l.id_produit
        WHERE l.id_lot IN ({placeholders})
        """,
        tuple(ids),
    )
    lignes = []
    total = 0.0
    contient_ordo = False
    for r in rows:
        qte = qtes.get(r["id_lot"], 0)
        sous_total = float(r["prix_unitaire"]) * qte
        total += sous_total
        if r["sur_ordonnance"]:
            contient_ordo = True
        lignes.append({
            **r,
            "quantite": qte,
            "sous_total": sous_total,
        })
    return lignes, total, contient_ordo


@app.route("/ventes/nouvelle", methods=["GET", "POST"])
@login_required
def vente_nouvelle():
    if request.method == "POST":
        action = request.form.get("action")
        panier = list(session.get("panier", []))

        if action == "ajouter":
            try:
                id_lot = int(request.form.get("id_lot", 0))
                qte = int(request.form.get("quantite", 0))
                if qte <= 0:
                    raise ValueError("La quantité doit être supérieure à 0.")
            except ValueError as e:
                flash(str(e), "error")
                return redirect(url_for("vente_nouvelle"))

            rows = query(
                "SELECT id_lot, numero_lot, quantite_restante, date_peremption "
                "FROM lot WHERE id_lot = %s AND date_peremption >= CURDATE()",
                (id_lot,),
            )
            if not rows:
                flash("Ce lot est introuvable ou périmé.", "error")
                return redirect(url_for("vente_nouvelle"))
            dispo = rows[0]["quantite_restante"]
            trouve = next((x for x in panier if x["id_lot"] == id_lot), None)
            deja = trouve["quantite"] if trouve else 0
            if deja + qte > dispo:
                flash(f"Stock insuffisant sur {rows[0]['numero_lot']} ({dispo} dispo).", "error")
            else:
                if trouve:
                    trouve["quantite"] += qte
                else:
                    panier.append({"id_lot": id_lot, "quantite": qte})
                session["panier"] = panier
                flash("Article ajouté au panier.", "success")
            return redirect(url_for("vente_nouvelle"))

        elif action == "retirer":
            id_lot = int(request.form.get("id_lot", 0))
            session["panier"] = [x for x in panier if x["id_lot"] != id_lot]
            flash("Ligne retirée du panier.", "info")
            return redirect(url_for("vente_nouvelle"))

        elif action == "vider":
            session["panier"] = []
            flash("Panier vidé.", "info")
            return redirect(url_for("vente_nouvelle"))

        elif action == "valider":
            if not panier:
                flash("Le panier est vide.", "error")
                return redirect(url_for("vente_nouvelle"))

            id_client_sel = request.form.get("id_client", "").strip()
            client_nouveau = request.form.get("client_nouveau", "").strip()
            client_tel = request.form.get("client_telephone", "").strip() or None
            id_struct_sel = request.form.get("id_structure", "").strip()
            struct_nouvelle = request.form.get("structure_nouvelle", "").strip()

            try:
                with transaction() as cur:
                    verifiees = []
                    contient_ordo = False
                    total = 0.0

                    for item in panier:
                        cur.execute(
                            """
                            SELECT l.id_lot, l.numero_lot, l.quantite_restante, l.date_peremption,
                                   p.nom_produit, p.prix_unitaire, p.sur_ordonnance
                            FROM lot l
                            JOIN produit p ON p.id_produit = l.id_produit
                            WHERE l.id_lot = %s
                            FOR UPDATE
                            """,
                            (item["id_lot"],),
                        )
                        lot = cur.fetchone()
                        if not lot:
                            raise ValueError("Un lot du panier n'existe plus.")
                        if lot["date_peremption"] < date.today():
                            raise ValueError(f"Le lot {lot['numero_lot']} est périmé.")
                        qte = int(item["quantite"])
                        if qte <= 0 or qte > lot["quantite_restante"]:
                            raise ValueError(
                                f"Stock insuffisant pour {lot['nom_produit']} ({lot['numero_lot']})."
                            )
                        if lot["sur_ordonnance"]:
                            contient_ordo = True
                        total += float(lot["prix_unitaire"]) * qte
                        verifiees.append((lot, qte))

                    id_client = int(id_client_sel) if id_client_sel else None
                    if not id_client and client_nouveau:
                        cur.execute(
                            "INSERT INTO client (nom_complet, telephone) VALUES (%s, %s)",
                            (client_nouveau, client_tel),
                        )
                        id_client = cur.lastrowid

                    id_struct = int(id_struct_sel) if id_struct_sel else None
                    if not id_struct and struct_nouvelle:
                        cur.execute(
                            "SELECT id_structure FROM structure_hospitaliere WHERE LOWER(nom_structure)=LOWER(%s)",
                            (struct_nouvelle,),
                        )
                        ex = cur.fetchone()
                        if ex:
                            id_struct = ex["id_structure"]
                        else:
                            cur.execute(
                                "INSERT INTO structure_hospitaliere (nom_structure) VALUES (%s)",
                                (struct_nouvelle,),
                            )
                            id_struct = cur.lastrowid

                    if contient_ordo and (not id_client or not id_struct):
                        raise ValueError(
                            "Un produit sur ordonnance figure dans le panier : "
                            "le client et la structure hospitalière sont obligatoires."
                        )

                    tmp_num = f"TMP-{secrets.token_hex(6)}"
                    cur.execute(
                        "INSERT INTO vente (numero_facture, id_utilisateur, id_client, id_structure, statut) "
                        "VALUES (%s, %s, %s, %s, 'VALIDEE')",
                        (tmp_num, session["id_utilisateur"], id_client, id_struct),
                    )
                    id_vente = cur.lastrowid
                    num_facture = f"FAC-{datetime.now().year}-{id_vente:04d}"
                    cur.execute(
                        "UPDATE vente SET numero_facture = %s WHERE id_vente = %s",
                        (num_facture, id_vente),
                    )

                    for lot, qte in verifiees:
                        cur.execute(
                            "INSERT INTO ligne_vente (id_vente, id_lot, quantite, prix_unitaire_applique) "
                            "VALUES (%s, %s, %s, %s)",
                            (id_vente, lot["id_lot"], qte, lot["prix_unitaire"]),
                        )
                        cur.execute(
                            "UPDATE lot SET quantite_restante = quantite_restante - %s WHERE id_lot = %s",
                            (qte, lot["id_lot"]),
                        )
                        cur.execute(
                            "INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description) "
                            "VALUES (%s, %s, 'VENTE', %s, %s)",
                            (lot["id_lot"], session["id_utilisateur"], qte, f"Facture {num_facture}"),
                        )

                    log_action(
                        session["id_utilisateur"],
                        "VENTE",
                        num_facture,
                        f"Vente validée ({len(verifiees)} ligne(s), {total:,.0f} FCFA)",
                        cur,
                    )
                session["panier"] = []
                invalider_cache_alertes()
                flash(f"Vente {num_facture} validée avec succès.", "success")
                return redirect(url_for("facture_detail", id_vente=id_vente))
            except ValueError as e:
                flash(str(e), "error")
            except Exception as e:
                flash(f"Transaction annulée suite à une erreur : {e}", "error")
            return redirect(url_for("vente_nouvelle"))

    lignes_panier, total_panier, contient_ordo = construire_vue_panier()

    produits_dispo = cached_query(
        """
        SELECT id_produit, nom_produit, prix_unitaire, sur_ordonnance, stock_vendable
        FROM v_stock_produits
        WHERE actif = 1 AND stock_vendable > 0
        ORDER BY nom_produit ASC
        """
    )
    lots_vendables = cached_query(
        """
        SELECT id_lot, id_produit, numero_lot, quantite_restante, date_peremption
        FROM lot
        WHERE quantite_restante > 0 AND date_peremption >= CURDATE()
        ORDER BY id_produit ASC, date_peremption ASC
        """
    )
    lots_par_produit = {}
    for l in lots_vendables:
        key = str(l["id_produit"])
        lots_par_produit.setdefault(key, []).append({
            "id_lot": l["id_lot"],
            "numero_lot": l["numero_lot"],
            "quantite_restante": l["quantite_restante"],
            "date_peremption": l["date_peremption"].strftime("%d/%m/%Y"),
        })

    clients = cached_query("SELECT id_client, nom_complet, telephone FROM client ORDER BY nom_complet")
    structures = cached_query("SELECT id_structure, nom_structure FROM structure_hospitaliere ORDER BY nom_structure")

    return render_template(
        "vente_nouvelle.html",
        lignes_panier=lignes_panier,
        total_panier=total_panier,
        contient_ordo=contient_ordo,
        produits=produits_dispo,
        lots_par_produit=lots_par_produit,
        clients=clients,
        structures=structures,
    )


@app.route("/ventes")
@login_required
def ventes_liste():
    statut = request.args.get("statut", "").strip()
    terme = request.args.get("q", "").strip()

    sql = (
        "SELECT *, TIMESTAMPDIFF(SECOND, date_vente, NOW()) AS age_sec "
        "FROM v_ventes WHERE 1=1"
    )
    params = []
    if statut in ("VALIDEE", "ANNULEE"):
        sql += " AND statut = %s"
        params.append(statut)
    if terme:
        sql += " AND (numero_facture LIKE %s OR COALESCE(client_nom, '') LIKE %s OR vendeur LIKE %s)"
        like = f"%{terme}%"
        params.extend([like, like, like])
    sql += " ORDER BY date_vente DESC LIMIT 100"

    liste = cached_query(sql, params, ttl=20)
    return render_template("ventes.html", ventes=liste, statut=statut, q=terme)


@app.route("/ventes/<int:id_vente>")
@login_required
def facture_detail(id_vente):
    rows = query(
        "SELECT *, TIMESTAMPDIFF(SECOND, date_vente, NOW()) AS age_sec "
        "FROM v_ventes WHERE id_vente = %s",
        (id_vente,),
    )
    if not rows:
        flash("Facture introuvable.", "error")
        return redirect(url_for("ventes_liste"))
    vente = rows[0]
    lignes = query(
        """
        SELECT p.nom_produit, p.sur_ordonnance, l.numero_lot, l.date_peremption,
               lv.quantite, lv.prix_unitaire_applique,
               (lv.quantite * lv.prix_unitaire_applique) AS sous_total
        FROM ligne_vente lv
        JOIN lot l ON l.id_lot = lv.id_lot
        JOIN produit p ON p.id_produit = l.id_produit
        WHERE lv.id_vente = %s
        """,
        (id_vente,),
    )
    annulable = vente["statut"] == "VALIDEE" and int(vente["age_sec"]) <= 10800
    minutes_restantes = max(0, (10800 - int(vente["age_sec"])) // 60) if annulable else 0
    return render_template(
        "facture.html",
        vente=vente,
        lignes=lignes,
        annulable=annulable,
        minutes_restantes=minutes_restantes,
    )


@app.route("/ventes/<int:id_vente>/annuler", methods=["POST"])
@login_required
def vente_annuler(id_vente):
    motif = request.form.get("motif_annulation", "").strip()
    if not motif:
        flash("Veuillez préciser le motif d'annulation.", "error")
        return redirect(url_for("facture_detail", id_vente=id_vente))

    try:
        with transaction() as cur:
            cur.execute(
                "SELECT numero_facture, statut, TIMESTAMPDIFF(SECOND, date_vente, NOW()) AS age_sec "
                "FROM vente WHERE id_vente = %s FOR UPDATE",
                (id_vente,),
            )
            vente = cur.fetchone()
            if not vente:
                raise ValueError("Facture introuvable.")
            if vente["statut"] != "VALIDEE":
                raise ValueError("Cette facture est déjà annulée.")
            if int(vente["age_sec"]) > 10800:
                raise ValueError("Délai d'annulation dépassé (maximum 3 heures après la vente).")

            cur.execute(
                "SELECT id_lot, quantite FROM ligne_vente WHERE id_vente = %s",
                (id_vente,),
            )
            lignes = cur.fetchall()

            cur.execute(
                "UPDATE vente SET statut = 'ANNULEE', date_annulation = NOW(), motif_annulation = %s "
                "WHERE id_vente = %s",
                (motif[:255], id_vente),
            )
            for lv in lignes:
                cur.execute(
                    "UPDATE lot SET quantite_restante = quantite_restante + %s WHERE id_lot = %s",
                    (lv["quantite"], lv["id_lot"]),
                )
                cur.execute(
                    "INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description) "
                    "VALUES (%s, %s, 'ANNULATION', %s, %s)",
                    (lv["id_lot"], session["id_utilisateur"], lv["quantite"], f"Annulation {vente['numero_facture']} : {motif}"[:255]),
                )
            log_action(
                session["id_utilisateur"],
                "ANNULATION_VENTE",
                vente["numero_facture"],
                f"Annulation facture (<3h) : {motif}",
                cur,
            )
        invalider_cache_alertes()
        flash(f"Facture {vente['numero_facture']} annulée et stock restitué.", "success")
    except ValueError as e:
        flash(str(e), "error")
    return redirect(url_for("facture_detail", id_vente=id_vente))


@app.route("/ventes/<int:id_vente>/pdf")
@login_required
def facture_pdf(id_vente):
    rows = query("SELECT * FROM v_ventes WHERE id_vente = %s", (id_vente,))
    if not rows:
        flash("Facture introuvable.", "error")
        return redirect(url_for("ventes_liste"))
    vente = rows[0]
    lignes = query(
        """
        SELECT p.nom_produit, l.numero_lot, lv.quantite, lv.prix_unitaire_applique,
               (lv.quantite * lv.prix_unitaire_applique) AS sous_total
        FROM ligne_vente lv
        JOIN lot l ON l.id_lot = lv.id_lot
        JOIN produit p ON p.id_produit = l.id_produit
        WHERE lv.id_vente = %s
        """,
        (id_vente,),
    )

    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 18)
    pdf.cell(0, 10, text="PharmGest : Facture", new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", "", 11)
    pdf.cell(0, 6, text=pdf_safe(f"Facture n° : {vente['numero_facture']}   |   Statut : {vente['statut']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.cell(0, 6, text=pdf_safe(f"Date : {fmt_dt_fr(vente['date_vente'])}   |   Vendeur : {vente['vendeur']}"), new_x="LMARGIN", new_y="NEXT")
    if vente["client_nom"]:
        pdf.cell(0, 6, text=pdf_safe(f"Client : {vente['client_nom']}"), new_x="LMARGIN", new_y="NEXT")
    if vente["structure_nom"]:
        pdf.cell(0, 6, text=pdf_safe(f"Structure : {vente['structure_nom']}"), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(6)

    pdf.set_font("Helvetica", "B", 10)
    pdf.cell(80, 8, text="Produit", border=1)
    pdf.cell(30, 8, text="Lot", border=1)
    pdf.cell(18, 8, text=pdf_safe("Qté"), border=1, align="C")
    pdf.cell(30, 8, text="PU (FCFA)", border=1, align="R")
    pdf.cell(32, 8, text="Sous-total", border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Helvetica", "", 10)
    for l in lignes:
        pdf.cell(80, 8, text=pdf_safe(l["nom_produit"])[:38], border=1)
        pdf.cell(30, 8, text=pdf_safe(l["numero_lot"])[:15], border=1)
        pdf.cell(18, 8, text=str(l["quantite"]), border=1, align="C")
        pdf.cell(30, 8, text=f"{float(l['prix_unitaire_applique']):,.0f}".replace(",", " "), border=1, align="R")
        pdf.cell(32, 8, text=f"{float(l['sous_total']):,.0f}".replace(",", " "), border=1, align="R", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(4)
    pdf.set_font("Helvetica", "B", 12)
    pdf.cell(0, 10, text=pdf_safe(f"TOTAL : {fmt_fcfa(vente['montant_total'])}"), align="R", new_x="LMARGIN", new_y="NEXT")

    pdf_bytes = bytes(pdf.output())
    return Response(
        pdf_bytes,
        mimetype="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="facture_{vente["numero_facture"]}.pdf"'},
    )


# ---------------------------------------------------------------------------
# Statistiques (Admin), plage [début 05h00 ; fin 05h00[
# ---------------------------------------------------------------------------

@app.route("/stats")
@admin_required
def stats():
    defaut_fin = (date.today() + timedelta(days=1)).isoformat()
    defaut_debut = (date.today() - timedelta(days=59)).isoformat()

    d_debut = request.args.get("debut", defaut_debut)
    d_fin = request.args.get("fin", defaut_fin)
    granularite = request.args.get("granularite", "mois")
    if granularite not in ("jour", "semaine", "mois"):
        granularite = "mois"

    try:
        dt_d = datetime.strptime(d_debut, "%Y-%m-%d").date()
        dt_f = datetime.strptime(d_fin, "%Y-%m-%d").date()
        if dt_f <= dt_d:
            raise ValueError()
    except ValueError:
        flash("Plage de dates invalide (la date de fin doit être postérieure au début).", "error")
        d_debut, d_fin = defaut_debut, defaut_fin

    borne_debut = f"{d_debut} 05:00:00"
    borne_fin = f"{d_fin} 05:00:00"

    resume = cached_query(
        """
        SELECT COUNT(*) AS nb_ventes, COALESCE(SUM(montant_total), 0) AS ca_total
        FROM v_ventes
        WHERE statut = 'VALIDEE' AND date_vente >= %s AND date_vente < %s
        """,
        (borne_debut, borne_fin),
    )[0]

    if granularite == "jour":
        expr = "DATE_FORMAT(DATE_SUB(date_vente, INTERVAL 5 HOUR), '%%Y-%%m-%%d')"
    elif granularite == "semaine":
        expr = "CONCAT('S', YEARWEEK(DATE_SUB(date_vente, INTERVAL 5 HOUR), 3))"
    else:
        expr = "DATE_FORMAT(DATE_SUB(date_vente, INTERVAL 5 HOUR), '%%Y-%%m')"

    serie = cached_query(
        f"""
        SELECT {expr} AS periode, COUNT(*) AS nb_ventes, SUM(montant_total) AS ca
        FROM v_ventes
        WHERE statut = 'VALIDEE' AND date_vente >= %s AND date_vente < %s
        GROUP BY {expr}
        ORDER BY periode ASC
        """,
        (borne_debut, borne_fin),
    )

    par_produit = cached_query(
        """
        SELECT p.nom_produit, c.nom_categorie,
               SUM(lv.quantite) AS qte_totale,
               SUM(lv.quantite * lv.prix_unitaire_applique) AS ca
        FROM ligne_vente lv
        JOIN vente v ON v.id_vente = lv.id_vente
        JOIN lot l ON l.id_lot = lv.id_lot
        JOIN produit p ON p.id_produit = l.id_produit
        JOIN categorie c ON c.id_categorie = p.id_categorie
        WHERE v.statut = 'VALIDEE' AND v.date_vente >= %s AND v.date_vente < %s
        GROUP BY p.id_produit, p.nom_produit, c.nom_categorie
        ORDER BY ca DESC
        """,
        (borne_debut, borne_fin),
    )

    par_categorie = cached_query(
        """
        SELECT c.nom_categorie,
               SUM(lv.quantite) AS qte_totale,
               SUM(lv.quantite * lv.prix_unitaire_applique) AS ca
        FROM ligne_vente lv
        JOIN vente v ON v.id_vente = lv.id_vente
        JOIN lot l ON l.id_lot = lv.id_lot
        JOIN produit p ON p.id_produit = l.id_produit
        JOIN categorie c ON c.id_categorie = p.id_categorie
        WHERE v.statut = 'VALIDEE' AND v.date_vente >= %s AND v.date_vente < %s
        GROUP BY c.id_categorie, c.nom_categorie
        ORDER BY ca DESC
        """,
        (borne_debut, borne_fin),
    )

    return render_template(
        "stats.html",
        d_debut=d_debut,
        d_fin=d_fin,
        granularite=granularite,
        resume=resume,
        serie=serie,
        par_produit=par_produit,
        par_categorie=par_categorie,
        chart_labels=[r["periode"] for r in serie],
        chart_values=[float(r["ca"]) for r in serie],
        cat_labels=[r["nom_categorie"] for r in par_categorie],
        cat_values=[float(r["ca"]) for r in par_categorie],
    )


# ---------------------------------------------------------------------------
# Administration, référentiels, exports CSV et journal d'audit
# ---------------------------------------------------------------------------

@app.route("/admin", methods=["GET", "POST"])
@admin_required
def admin():
    if request.method == "POST":
        ft = request.form.get("form_type")

        if ft == "categorie_add":
            nom = request.form.get("nom_categorie", "").strip()
            desc = request.form.get("description", "").strip() or None
            if not nom:
                flash("Nom de catégorie obligatoire.", "error")
            else:
                try:
                    execute("INSERT INTO categorie (nom_categorie, description) VALUES (%s, %s)", (nom, desc))
                    log_action(session["id_utilisateur"], "AJOUT_CATEGORIE", nom, "Création catégorie")
                    flash("Catégorie ajoutée.", "success")
                except pymysql.err.IntegrityError:
                    flash("Cette catégorie existe déjà.", "error")

        elif ft == "categorie_del":
            id_cat = request.form.get("id_categorie")
            nb = query("SELECT COUNT(*) AS n FROM produit WHERE id_categorie = %s", (id_cat,))[0]["n"]
            if nb > 0:
                flash("Impossible de supprimer : des produits utilisent cette catégorie.", "error")
            else:
                execute("DELETE FROM categorie WHERE id_categorie = %s", (id_cat,))
                log_action(session["id_utilisateur"], "SUPPR_CATEGORIE", str(id_cat), "Suppression catégorie inutilisée")
                flash("Catégorie supprimée.", "success")

        elif ft == "fournisseur_add":
            nom = request.form.get("nom_fournisseur", "").strip()
            tel = request.form.get("telephone", "").strip() or None
            mail = request.form.get("email", "").strip() or None
            adr = request.form.get("adresse", "").strip() or None
            if not nom:
                flash("Nom du fournisseur obligatoire.", "error")
            else:
                try:
                    execute(
                        "INSERT INTO fournisseur (nom_fournisseur, telephone, email, adresse) VALUES (%s, %s, %s, %s)",
                        (nom, tel, mail, adr),
                    )
                    log_action(session["id_utilisateur"], "AJOUT_FOURNISSEUR", nom, "Création fournisseur")
                    flash("Fournisseur ajouté.", "success")
                except pymysql.err.IntegrityError:
                    flash("Ce fournisseur existe déjà.", "error")

        elif ft == "structure_add":
            nom = request.form.get("nom_structure", "").strip()
            t = request.form.get("type_structure", "HOPITAL")
            adr = request.form.get("adresse", "").strip() or None
            tel = request.form.get("telephone", "").strip() or None
            if not nom:
                flash("Nom de structure obligatoire.", "error")
            else:
                try:
                    execute(
                        "INSERT INTO structure_hospitaliere (nom_structure, type_structure, adresse, telephone) VALUES (%s, %s, %s, %s)",
                        (nom, t, adr, tel),
                    )
                    log_action(session["id_utilisateur"], "AJOUT_STRUCTURE", nom, "Création structure hospitalière")
                    flash("Structure ajoutée.", "success")
                except pymysql.err.IntegrityError:
                    flash("Cette structure existe déjà.", "error")

        elif ft == "user_reset":
            uid = int(request.form.get("id_utilisateur"))
            tmp_pwd = generate_temp_password()
            target = query("SELECT nom_utilisateur FROM utilisateur WHERE id_utilisateur = %s", (uid,))
            if target:
                execute(
                    "UPDATE utilisateur SET mot_de_passe_hash = %s, doit_changer_mdp = 1 WHERE id_utilisateur = %s",
                    (hash_password(tmp_pwd), uid),
                )
                log_action(session["id_utilisateur"], "RESET_MDP_ADMIN", target[0]["nom_utilisateur"], "Génération mot de passe temporaire")
                flash(
                    f"Mot de passe temporaire pour {target[0]['nom_utilisateur']} : {tmp_pwd} "
                    "(à communiquer en privé, changement obligatoire à la prochaine connexion).",
                    "warning",
                )

        elif ft == "user_toggle":
            uid = int(request.form.get("id_utilisateur"))
            if uid == session["id_utilisateur"]:
                flash("Vous ne pouvez pas désactiver votre propre compte.", "error")
            else:
                target = query("SELECT nom_utilisateur, actif, role FROM utilisateur WHERE id_utilisateur = %s", (uid,))
                if target:
                    new_state = 0 if target[0]["actif"] else 1
                    execute("UPDATE utilisateur SET actif = %s WHERE id_utilisateur = %s", (new_state, uid))
                    lib = "Réactivation" if new_state else "Désactivation"
                    log_action(session["id_utilisateur"], "STATUT_USER", target[0]["nom_utilisateur"], lib)
                    flash(f"Compte {target[0]['nom_utilisateur']} : {lib.lower()} effectuée.", "success")

        return redirect(url_for("admin"))

    q_audit = request.args.get("audit_q", "").strip()
    sql_audit = (
        "SELECT h.*, u.nom_utilisateur "
        "FROM historique_action h "
        "LEFT JOIN utilisateur u ON u.id_utilisateur = h.id_utilisateur "
        "WHERE 1=1"
    )
    params = []
    if q_audit:
        sql_audit += " AND (h.action LIKE %s OR h.description LIKE %s OR COALESCE(h.cible, '') LIKE %s OR COALESCE(u.nom_utilisateur, '') LIKE %s)"
        like = f"%{q_audit}%"
        params.extend([like, like, like, like])
    sql_audit += " ORDER BY h.date_action DESC LIMIT 80"

    utilisateurs = cached_query("SELECT id_utilisateur, nom_utilisateur, email, role, actif, doit_changer_mdp, date_creation FROM utilisateur ORDER BY nom_utilisateur")
    categories = cached_query("SELECT * FROM categorie ORDER BY nom_categorie")
    fournisseurs = cached_query("SELECT * FROM fournisseur ORDER BY nom_fournisseur")
    structures = cached_query("SELECT * FROM structure_hospitaliere ORDER BY nom_structure")
    audit = cached_query(sql_audit, params)

    return render_template(
        "admin.html",
        utilisateurs=utilisateurs,
        categories=categories,
        fournisseurs=fournisseurs,
        structures=structures,
        audit=audit,
        audit_q=q_audit,
    )


@app.route("/export/produits.csv")
@admin_required
def export_produits_csv():
    rows = query("SELECT * FROM v_stock_produits ORDER BY nom_produit")
    out = io.StringIO()
    out.write("\ufeff")
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["ID", "Produit", "Code CIP", "Catégorie", "Prix (FCFA)", "Stock vendable", "Stock périmé", "Seuil alerte", "Ordonnance", "Actif"])
    for r in rows:
        writer.writerow([
            r["id_produit"], r["nom_produit"], r["code_cip"] or "", r["nom_categorie"],
            f"{float(r['prix_unitaire']):.2f}", r["stock_vendable"], r["stock_perime"],
            r["seuil_alerte"], "Oui" if r["sur_ordonnance"] else "Non", "Oui" if r["actif"] else "Non",
        ])
    return Response(
        out.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pharmgest_produits.csv"'},
    )


@app.route("/export/ventes.csv")
@admin_required
def export_ventes_csv():
    rows = query("SELECT * FROM v_ventes ORDER BY date_vente DESC")
    out = io.StringIO()
    out.write("\ufeff")
    writer = csv.writer(out, delimiter=";")
    writer.writerow(["Facture", "Date", "Vendeur", "Client", "Structure", "Nb lignes", "Nb unités", "Total (FCFA)", "Statut"])
    for r in rows:
        writer.writerow([
            r["numero_facture"], fmt_dt_fr(r["date_vente"]), r["vendeur"],
            r["client_nom"] or "", r["structure_nom"] or "",
            r["nb_lignes"], r["nb_unites"], f"{float(r['montant_total']):.2f}", r["statut"],
        ])
    return Response(
        out.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="pharmgest_ventes.csv"'},
    )


if __name__ == "__main__":
    app.run(debug=True)