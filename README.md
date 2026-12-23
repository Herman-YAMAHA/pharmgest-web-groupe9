# PharmGest Web

Application web de gestion pharmaceutique développée par le Groupe 9 (ISE 2, ENSAE de Dakar) dans le cadre du cours Bases de données 1 (BDD1) ;

Sous la supervision de M. Demba DIACK, ingénieur informatique à l'ANSD.

Année académique 2026 – 2027



## Liens

- **Application en ligne (Render)** : https://pharmgest-web-groupe9.onrender.com
- **Dépôt GitHub** : https://github.com/Herman-YAMAHA/pharmgest-web-groupe9

## Équipe (Groupe 9)

- Hamadou DICKO
- Lancine KEITA
- Herman Parfait NGAKE YAMAHA

Élève en ISE2 à l'ENSAE de Dakar

## Fonctionnalités principales

- **Authentification et gestion des rôles** : accès différencié administrateur / vendeurs, profil utilisateur et hachage sécurisé des mots de passe.
- **Gestion des stocks par lots (FEFO)** : suivi des lots selon la règle *First Expired, First Out* (premier périmé, premier sorti) et traçabilité complète des entrées et sorties.
- **Alertes de péremption** : suivi des lots proches de l'expiration.
- **Ventes transactionnelles et facturation** : enregistrement des ventes avec génération de factures.
- **Tableaux de bord et statistiques** : indicateurs et graphiques interactifs avec **Chart.js**.
- **Exports** : export des données (ventes, produits) aux formats **CSV** et **PDF**.
- **Journal d'audit** : historisation des actions effectuées sur l'application.
- **Interface responsive** : utilisable sur ordinateur comme sur téléphone.
- **Contrôle de santé** : route `/health` dédiée à la supervision du service déployé.

L'application expose **21 routes Flask** et repose sur **12 pages HTML**.

## Architecture technique

- **Backend** : Python, Flask (`Flask>=3.0.0`), Gunicorn (`gunicorn>=21.2.0`), `python-dotenv>=1.0.0`
- **Base de données** : MySQL 8.0 (hébergée sur `sql.freedb.tech` en production), connecteur `PyMySQL>=1.1.0`
- **Génération PDF** : `fpdf2>=2.7.0`
- **Frontend** : HTML/CSS responsive (`style.css`), Chart.js
- **Sécurité (`security.py` et `db.py`)** :
  - Hachage des mots de passe via `Werkzeug` (avec prise en charge de la migration des anciens hachages SHA-256)
  - Validation de la complexité des mots de passe et du format des adresses e-mail
  - Gestion sécurisée des sessions Flask via `SECRET_KEY`
  - Exécution transactionnelle des opérations critiques en base de données

## Base de données (modèle 3FN)

La base de données MySQL suit une modélisation normalisée en **troisième forme normale (3FN)** et comprend **11 tables physiques indexées** :

1. `utilisateur`
2. `categorie`
3. `produit`
4. `fournisseur`
5. `lot`
6. `client`
7. `structure_hospitaliere`
8. `vente`
9. `ligne_vente`
10. `mouvement_stock`
11. `historique_action`

### Scripts SQL (`sql/`)

À exécuter dans l'ordre suivant (par exemple depuis phpMyAdmin ou un client MySQL) :

1. `sql/01_schema_et_donnees.sql` : création du schéma normalisé 3FN et chargement des données initiales.
2. `sql/02_requetes_utiles.sql` : requêtes métier utiles.
3. `sql/03_accents_et_corrections.sql` : correctifs d'encodage et d'accents.

## Structure du dépôt

```text
pharmgest-web-groupe9/
├── app.py                  # Point d'entrée Flask et définition des 21 routes
├── db.py                   # Connexion MySQL et opérations transactionnelles
├── security.py             # Hachage Werkzeug, migrations SHA-256 et validations
├── requirements.txt        # Dépendances Python
├── .env.example            # Exemple de variables d'environnement (sans secrets)
├── .gitignore              # Exclusion de venv/, .env, __pycache__/, *.pyc, .DS_Store
├── README.md
├── sql/
│   ├── 01_schema_et_donnees.sql
│   ├── 02_requetes_utiles.sql
│   └── 03_accents_et_corrections.sql
├── static/
│   └── style.css
└── templates/
    ├── admin.html
    ├── base.html
    ├── dashboard.html
    ├── facture.html
    ├── login.html
    ├── lots.html
    ├── produit_detail.html
    ├── produits.html
    ├── profil.html
    ├── stats.html
    ├── vente_nouvelle.html
    └── ventes.html
```

Les fichiers et dossiers sensibles ou locaux (`venv/`, `.env`, `__pycache__/`, `*.pyc`, `.DS_Store`) sont exclus du dépôt via `.gitignore`.

## Installation locale

### 1. Cloner le dépôt

```bash
git clone [https://github.com/Herman-YAMAHA/pharmgest-web-groupe9.git](https://github.com/Herman-YAMAHA/pharmgest-web-groupe9.git)
cd pharmgest-web-groupe9
```

### 2. Créer et activer l'environnement virtuel

Sous Windows (PowerShell) :

```powershell
py -m venv venv
.\venv\Scripts\Activate.ps1
```

*Remarque : si PowerShell bloque l'activation du script (`PSSecurityException`), il est possible d'exécuter directement les commandes via `.\venv\Scripts\python.exe` et `.\venv\Scripts\pip.exe`.*

### 3. Installer les dépendances

```bash
pip install -r requirements.txt
```

Dépendances installées :

- `Flask>=3.0.0`
- `PyMySQL>=1.1.0`
- `python-dotenv>=1.0.0`
- `gunicorn>=21.2.0`
- `fpdf2>=2.7.0`

### 4. Préparer la base de données MySQL

Importer les scripts SQL dans l'ordre indiqué ci-dessus : `01_schema_et_donnees.sql`, puis `02_requetes_utiles.sql` et `03_accents_et_corrections.sql`.

### 5. Configurer les variables d'environnement

Copier `.env.example` vers `.env`, puis renseigner les valeurs propres à l'environnement local ou distant (ne jamais commiter `.env`, et ne pas modifier `.env.example` avec des identifiants privés) :

- `DB_HOST` (en production : `sql.freedb.tech`)
- `DB_PORT`
- `DB_USER`
- `DB_PASSWORD`
- `DB_NAME`
- `SECRET_KEY` (générée avec `py -c "import secrets; print(secrets.token_hex(32))"`)

### 6. Vérifier et lancer l'application

Vérification de la syntaxe des modules Python :

```bash
py -m py_compile db.py security.py app.py
```

Démarrage du serveur local :

```bash
py app.py
```

## Déploiement sur Render

Le déploiement est configuré directement depuis l'interface **Render** (service Web connecté au dépôt GitHub sur la branche `main`), sans fichier `Procfile` ni `render.yaml` explicite.

- **Build Command** : `pip install -r requirements.txt`
- **Start Command** : `gunicorn app:app --workers 1 --threads 4`
- **Health Check Path** : `/health`
- **Variables d'environnement** à renseigner dans l'interface Render :
  - `DB_HOST`
  - `DB_PORT`
  - `DB_USER`
  - `DB_PASSWORD`
  - `DB_NAME`
  - `SECRET_KEY`

### Contrôles après déploiement

- Vérifier que le service est à l'état **Live** et que Gunicorn démarre sans erreur.
- Tester `/health` puis `/login`.
- Parcourir les onglets principaux, vérifier l'affichage des accents et tester les exports **CSV** et **PDF**.
- Contrôler l'affichage mobile.

> **Mise en veille (offre gratuite Render)** : le service gratuit se met en veille après une période d'inactivité. Penser à ouvrir l'application quelques minutes avant une démonstration ou une soutenance afin de réveiller le serveur.

## Comptes de démonstration

| Rôle | Identifiant | Mot de passe |
| --- | --- | --- |
| Administrateur | `admin` | `Admin@2026!` |
| Vendeur | `hamadou` | `Vendeur@2026!` |
| Vendeur | `lancine` | `Vendeur@2026!` |
