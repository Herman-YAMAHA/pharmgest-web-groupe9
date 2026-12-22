# PharmGest Web - Groupe 9 (ISE 2, ENSAE Dakar)

Application web de gestion pharmaceutique (stocks par lots, FEFO, ventes transactionnelles, alertes de péremption, statistiques et journal d'audit) adossée à une base MySQL 8.0 normalisée en 3FN.

## Architecture
- Frontend : HTML5, CSS3, Jinja2, Chart.js
- Backend : Python 3, Flask, PyMySQL, Gunicorn, fpdf2
- Base de données : MySQL 8.0 (InnoDB, utf8mb4, 11 tables, 3 vues SQL)

## Structure du dépôt
- `sql/01_schema_et_donnees.sql` : création du schéma 3FN, des vues et des données fictives
- `sql/02_requetes_utiles.sql` : 14 requêtes de référence et 2 modèles transactionnels
- `sql/03_accents_et_corrections.sql` : correction des accents dans les données d'amorçage
- `app.py`, `db.py`, `security.py` : logique métier, pool MySQL avec cache mémoire court et sécurité
- `templates/`, `static/` : gabarits HTML et feuille de style
- `requirements.txt` : dépendances Python
- `.env.example` : modèle des variables d'environnement (sans mot de passe)

## Installation locale
1. Créer un environnement virtuel : `py -m venv venv` puis l'activer.
2. Installer les dépendances : `pip install -r requirements.txt`.
3. Importer `sql/01_schema_et_donnees.sql` puis exécuter `sql/03_accents_et_corrections.sql` dans une base MySQL 8.0.
4. Copier `.env.example` en `.env` et renseigner les identifiants de la base.
5. Lancer l'application : `py app.py`, puis ouvrir `http://127.0.0.1:5000`.

## Lancement en production (Render)
- Build Command : `pip install -r requirements.txt`
- Start Command : `gunicorn app:app --workers 1 --threads 4`
- Health Check Path : `/health`

## Comptes de démonstration
- `admin` / `Admin@2026!` (rôle `ADMIN`)
- `hamadou` / `Vendeur@2026!` (rôle `VENDEUR`)
- `lancine` / `Vendeur@2026!` (rôle `VENDEUR`)