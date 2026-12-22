-- ============================================================================
-- PharmGest Web (Groupe 9 - ISE2 ENSAE Dakar)
-- 01_schema_et_donnees.sql : Schema 3FN (InnoDB, utf8mb4), vues et donnees
-- Compatible MySQL 8.0+ et MariaDB 10.5+ (FreeDB)
-- ============================================================================

SET NAMES utf8mb4;
SET FOREIGN_KEY_CHECKS = 0;

-- Nettoyage prealable (permet de reimporter proprement le script)
DROP VIEW IF EXISTS v_alertes_peremption;
DROP VIEW IF EXISTS v_ventes;
DROP VIEW IF EXISTS v_stock_produits;

DROP TABLE IF EXISTS historique_action;
DROP TABLE IF EXISTS mouvement_stock;
DROP TABLE IF EXISTS ligne_vente;
DROP TABLE IF EXISTS vente;
DROP TABLE IF EXISTS structure_hospitaliere;
DROP TABLE IF EXISTS client;
DROP TABLE IF EXISTS lot;
DROP TABLE IF EXISTS fournisseur;
DROP TABLE IF EXISTS produit;
DROP TABLE IF EXISTS categorie;
DROP TABLE IF EXISTS utilisateur;

SET FOREIGN_KEY_CHECKS = 1;

-- ============================================================================
-- 1. CREATION DES TABLES (11 tables normalisees en 3FN)
-- ============================================================================

CREATE TABLE utilisateur (
    id_utilisateur        INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nom_utilisateur       VARCHAR(60) NOT NULL,
    email                 VARCHAR(150) NOT NULL,
    mot_de_passe_hash     VARCHAR(255) NOT NULL,
    role                  ENUM('ADMIN', 'VENDEUR') NOT NULL DEFAULT 'VENDEUR',
    question_securite     VARCHAR(200) DEFAULT NULL,
    reponse_securite_hash VARCHAR(255) DEFAULT NULL,
    doit_changer_mdp      TINYINT(1) NOT NULL DEFAULT 0,
    actif                 TINYINT(1) NOT NULL DEFAULT 1,
    date_creation         DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_utilisateur_nom   UNIQUE (nom_utilisateur),
    CONSTRAINT uq_utilisateur_email UNIQUE (email),
    CONSTRAINT chk_utilisateur_mdp  CHECK (doit_changer_mdp IN (0, 1)),
    CONSTRAINT chk_utilisateur_act  CHECK (actif IN (0, 1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE categorie (
    id_categorie   INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nom_categorie  VARCHAR(100) NOT NULL,
    description    VARCHAR(255) DEFAULT NULL,
    date_creation  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_categorie_nom UNIQUE (nom_categorie)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE produit (
    id_produit     INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nom_produit    VARCHAR(150) NOT NULL,
    code_cip       VARCHAR(30) DEFAULT NULL,
    id_categorie   INT UNSIGNED NOT NULL,
    prix_unitaire  DECIMAL(10,2) NOT NULL,
    seuil_alerte   INT UNSIGNED NOT NULL DEFAULT 10,
    sur_ordonnance TINYINT(1) NOT NULL DEFAULT 0,
    description    TEXT DEFAULT NULL,
    actif          TINYINT(1) NOT NULL DEFAULT 1,
    date_creation  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_produit_nom       UNIQUE (nom_produit),
    CONSTRAINT uq_produit_cip       UNIQUE (code_cip),
    CONSTRAINT chk_produit_prix     CHECK (prix_unitaire >= 0),
    CONSTRAINT chk_produit_ordo     CHECK (sur_ordonnance IN (0, 1)),
    CONSTRAINT chk_produit_actif    CHECK (actif IN (0, 1)),
    CONSTRAINT fk_produit_categorie FOREIGN KEY (id_categorie)
        REFERENCES categorie (id_categorie)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE fournisseur (
    id_fournisseur  INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nom_fournisseur VARCHAR(120) NOT NULL,
    telephone       VARCHAR(30) DEFAULT NULL,
    email           VARCHAR(150) DEFAULT NULL,
    adresse         VARCHAR(200) DEFAULT NULL,
    date_creation   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT uq_fournisseur_nom UNIQUE (nom_fournisseur)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE lot (
    id_lot              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    numero_lot          VARCHAR(50) NOT NULL,
    id_produit          INT UNSIGNED NOT NULL,
    id_fournisseur      INT UNSIGNED DEFAULT NULL,
    quantite_initiale   INT UNSIGNED NOT NULL,
    quantite_restante   INT UNSIGNED NOT NULL,
    prix_achat_unitaire DECIMAL(10,2) NOT NULL DEFAULT 0.00,
    date_peremption     DATE NOT NULL,
    date_arrivage       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    description         VARCHAR(255) DEFAULT NULL,
    CONSTRAINT uq_lot_numero       UNIQUE (numero_lot),
    CONSTRAINT chk_lot_qte_init    CHECK (quantite_initiale > 0),
    CONSTRAINT chk_lot_qte_rest    CHECK (quantite_restante <= quantite_initiale),
    CONSTRAINT chk_lot_prix_achat  CHECK (prix_achat_unitaire >= 0),
    CONSTRAINT fk_lot_produit      FOREIGN KEY (id_produit)
        REFERENCES produit (id_produit)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_lot_fournisseur  FOREIGN KEY (id_fournisseur)
        REFERENCES fournisseur (id_fournisseur)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE client (
    id_client     INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nom_complet   VARCHAR(150) NOT NULL,
    telephone     VARCHAR(30) DEFAULT NULL,
    date_creation DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE structure_hospitaliere (
    id_structure   INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    nom_structure  VARCHAR(150) NOT NULL,
    type_structure ENUM('HOPITAL', 'CLINIQUE', 'CENTRE_SANTE', 'POSTE_SANTE', 'AUTRE') NOT NULL DEFAULT 'HOPITAL',
    adresse        VARCHAR(200) DEFAULT NULL,
    telephone      VARCHAR(30) DEFAULT NULL,
    CONSTRAINT uq_structure_nom UNIQUE (nom_structure)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE vente (
    id_vente         INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    numero_facture   VARCHAR(30) NOT NULL,
    id_utilisateur   INT UNSIGNED NOT NULL,
    id_client        INT UNSIGNED DEFAULT NULL,
    id_structure     INT UNSIGNED DEFAULT NULL,
    statut           ENUM('VALIDEE', 'ANNULEE') NOT NULL DEFAULT 'VALIDEE',
    date_vente       DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    date_annulation  DATETIME DEFAULT NULL,
    motif_annulation VARCHAR(255) DEFAULT NULL,
    CONSTRAINT uq_vente_facture     UNIQUE (numero_facture),
    CONSTRAINT fk_vente_utilisateur FOREIGN KEY (id_utilisateur)
        REFERENCES utilisateur (id_utilisateur)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_vente_client      FOREIGN KEY (id_client)
        REFERENCES client (id_client)
        ON UPDATE CASCADE ON DELETE SET NULL,
    CONSTRAINT fk_vente_structure   FOREIGN KEY (id_structure)
        REFERENCES structure_hospitaliere (id_structure)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE ligne_vente (
    id_ligne               INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    id_vente               INT UNSIGNED NOT NULL,
    id_lot                 INT UNSIGNED NOT NULL,
    quantite               INT UNSIGNED NOT NULL,
    prix_unitaire_applique DECIMAL(10,2) NOT NULL,
    CONSTRAINT uq_ligne_vente_lot UNIQUE (id_vente, id_lot),
    CONSTRAINT chk_ligne_qte      CHECK (quantite > 0),
    CONSTRAINT chk_ligne_prix     CHECK (prix_unitaire_applique >= 0),
    CONSTRAINT fk_ligne_vente     FOREIGN KEY (id_vente)
        REFERENCES vente (id_vente)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_ligne_lot       FOREIGN KEY (id_lot)
        REFERENCES lot (id_lot)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE mouvement_stock (
    id_mouvement   INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    id_lot         INT UNSIGNED NOT NULL,
    id_utilisateur INT UNSIGNED NOT NULL,
    type_mouvement ENUM('ENTREE', 'VENTE', 'CONSOMMATION_INTERNE', 'PERTE', 'ANNULATION') NOT NULL,
    quantite       INT UNSIGNED NOT NULL,
    description    VARCHAR(255) NOT NULL,
    date_mouvement DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT chk_mvt_qte         CHECK (quantite > 0),
    CONSTRAINT chk_mvt_desc        CHECK (description <> ''),
    CONSTRAINT fk_mvt_lot          FOREIGN KEY (id_lot)
        REFERENCES lot (id_lot)
        ON UPDATE CASCADE ON DELETE RESTRICT,
    CONSTRAINT fk_mvt_utilisateur  FOREIGN KEY (id_utilisateur)
        REFERENCES utilisateur (id_utilisateur)
        ON UPDATE CASCADE ON DELETE RESTRICT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE historique_action (
    id_action      INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    id_utilisateur INT UNSIGNED DEFAULT NULL,
    action         VARCHAR(60) NOT NULL,
    cible          VARCHAR(120) DEFAULT NULL,
    description    VARCHAR(255) NOT NULL,
    date_action    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_hist_utilisateur FOREIGN KEY (id_utilisateur)
        REFERENCES utilisateur (id_utilisateur)
        ON UPDATE CASCADE ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Index utiles pour accelerer les recherches et tableaux de bord
CREATE INDEX idx_lot_produit_exp ON lot (id_produit, date_peremption);
CREATE INDEX idx_vente_date      ON vente (date_vente, statut);
CREATE INDEX idx_mvt_date        ON mouvement_stock (date_mouvement);
CREATE INDEX idx_hist_date       ON historique_action (date_action);

-- ============================================================================
-- 2. VUES SQL (evitent les redondances et garantissent la coherence en 3FN)
-- ============================================================================

CREATE OR REPLACE VIEW v_stock_produits AS
SELECT
    p.id_produit,
    p.nom_produit,
    p.code_cip,
    c.id_categorie,
    c.nom_categorie,
    p.prix_unitaire,
    p.seuil_alerte,
    p.sur_ordonnance,
    p.description,
    p.actif,
    COALESCE(SUM(l.quantite_restante), 0) AS stock_total,
    COALESCE(SUM(CASE WHEN l.date_peremption >= CURDATE() THEN l.quantite_restante ELSE 0 END), 0) AS stock_vendable,
    COALESCE(SUM(CASE WHEN l.date_peremption < CURDATE() THEN l.quantite_restante ELSE 0 END), 0) AS stock_perime,
    MIN(CASE WHEN l.date_peremption >= CURDATE() AND l.quantite_restante > 0 THEN l.date_peremption ELSE NULL END) AS prochaine_peremption
FROM produit p
JOIN categorie c ON c.id_categorie = p.id_categorie
LEFT JOIN lot l ON l.id_produit = p.id_produit
GROUP BY
    p.id_produit, p.nom_produit, p.code_cip, c.id_categorie, c.nom_categorie,
    p.prix_unitaire, p.seuil_alerte, p.sur_ordonnance, p.description, p.actif;

CREATE OR REPLACE VIEW v_ventes AS
SELECT
    v.id_vente,
    v.numero_facture,
    v.date_vente,
    v.statut,
    v.date_annulation,
    v.motif_annulation,
    u.id_utilisateur,
    u.nom_utilisateur AS vendeur,
    cl.id_client,
    cl.nom_complet AS client_nom,
    sh.id_structure,
    sh.nom_structure AS structure_nom,
    COUNT(lv.id_ligne) AS nb_lignes,
    COALESCE(SUM(lv.quantite), 0) AS nb_unites,
    COALESCE(SUM(lv.quantite * lv.prix_unitaire_applique), 0.00) AS montant_total,
    COALESCE(MAX(p.sur_ordonnance), 0) AS contient_ordonnance
FROM vente v
JOIN utilisateur u ON u.id_utilisateur = v.id_utilisateur
LEFT JOIN client cl ON cl.id_client = v.id_client
LEFT JOIN structure_hospitaliere sh ON sh.id_structure = v.id_structure
LEFT JOIN ligne_vente lv ON lv.id_vente = v.id_vente
LEFT JOIN lot l ON l.id_lot = lv.id_lot
LEFT JOIN produit p ON p.id_produit = l.id_produit
GROUP BY
    v.id_vente, v.numero_facture, v.date_vente, v.statut, v.date_annulation,
    v.motif_annulation, u.id_utilisateur, u.nom_utilisateur,
    cl.id_client, cl.nom_complet, sh.id_structure, sh.nom_structure;

CREATE OR REPLACE VIEW v_alertes_peremption AS
SELECT
    l.id_lot,
    l.numero_lot,
    p.id_produit,
    p.nom_produit,
    c.nom_categorie,
    f.nom_fournisseur,
    l.quantite_restante,
    l.date_peremption,
    DATEDIFF(l.date_peremption, CURDATE()) AS jours_restants,
    CASE
        WHEN l.date_peremption < CURDATE() THEN 'PERIME'
        WHEN DATEDIFF(l.date_peremption, CURDATE()) <= 30 THEN 'URGENT'
        WHEN DATEDIFF(l.date_peremption, CURDATE()) <= 90 THEN 'BIENTOT'
        ELSE 'OK'
    END AS niveau_alerte
FROM lot l
JOIN produit p ON p.id_produit = l.id_produit
JOIN categorie c ON c.id_categorie = p.id_categorie
LEFT JOIN fournisseur f ON f.id_fournisseur = l.id_fournisseur
WHERE l.quantite_restante > 0;

-- ============================================================================
-- 3. JEU DE DONNEES FICTIVES REALISTES (Contexte Dakar, FCFA)
-- ============================================================================

INSERT INTO utilisateur (id_utilisateur, nom_utilisateur, email, mot_de_passe_hash, role, question_securite, reponse_securite_hash) VALUES
(1, 'admin',   'admin@pharmgest.sn',   CONCAT('sha256$pg2026adm$', SHA2(CONCAT('pg2026adm', 'Admin@2026!'), 256)),   'ADMIN',   'Dans quelle ville se trouve l''ENSAE ?', CONCAT('sha256$pg2026sec$', SHA2(CONCAT('pg2026sec', 'dakar'), 256))),
(2, 'hamadou', 'hamadou@pharmgest.sn', CONCAT('sha256$pg2026ham$', SHA2(CONCAT('pg2026ham', 'Vendeur@2026!'), 256)), 'VENDEUR', 'Quel est le sigle de votre ecole ?',    CONCAT('sha256$pg2026sec$', SHA2(CONCAT('pg2026sec', 'ensae'), 256))),
(3, 'lancine', 'lancine@pharmgest.sn', CONCAT('sha256$pg2026lan$', SHA2(CONCAT('pg2026lan', 'Vendeur@2026!'), 256)), 'VENDEUR', 'Quel est le sigle de votre ecole ?',    CONCAT('sha256$pg2026sec$', SHA2(CONCAT('pg2026sec', 'ensae'), 256)));

INSERT INTO categorie (id_categorie, nom_categorie, description) VALUES
(1, 'Antibiotiques',           'Medicaments anti-bacteriens soumis a prescription'),
(2, 'Antalgiques',             'Traitement de la douleur et de la fievre'),
(3, 'Anti-inflammatoires',     'AINS et corticoides'),
(4, 'Antipaludiques',          'Traitements antipaludeens de premiere ligne'),
(5, 'Vitamines & Complements', 'Supplements nutritionnels et tonifiants'),
(6, 'Dermatologie',            'Soins cutanes, pommades et cremes'),
(7, 'Pediatrie',               'Formes adaptees aux nourrissons et enfants'),
(8, 'Divers',                  'Autres produits pharmaceutiques et dispositifs');

INSERT INTO fournisseur (id_fournisseur, nom_fournisseur, telephone, email, adresse) VALUES
(1, 'Laborex Senegal',  '+221 33 849 12 00', 'commandes@laborex.sn',  'Zone Industrielle, Dakar'),
(2, 'Ubipharm Senegal', '+221 33 859 45 10', 'contact@ubipharm.sn',   'Route de Rufisque, Dakar'),
(3, 'Duopharm Dakar',   '+221 33 832 78 20', 'ventes@duopharm.sn',    'Hann Bel-Air, Dakar');

INSERT INTO produit (id_produit, nom_produit, code_cip, id_categorie, prix_unitaire, seuil_alerte, sur_ordonnance, description) VALUES
(1,  'Amoxicilline 500 mg (boite de 12)',      'CIP-34009001', 1, 1500.00, 10, 1, 'Antibiotique beta-lactamine a large spectre'),
(2,  'Azithromycine 250 mg (boite de 6)',      'CIP-34009002', 1, 2800.00, 10, 1, 'Macrolide pour infections respiratoires'),
(3,  'Paracetamol 1000 mg (boite de 8)',       'CIP-34009003', 2,  800.00, 15, 0, 'Antalgique et antipyretique'),
(4,  'Ibuprofene 400 mg (boite de 20)',        'CIP-34009004', 3, 1200.00, 10, 0, 'Anti-inflammatoire non steroidien'),
(5,  'Artemether-Lumefantrine 20/120 mg',      'CIP-34009005', 4, 1800.00, 12, 1, 'Association therapeutique antipaludique'),
(6,  'Vitamine C 1000 mg (effervescents)',     'CIP-34009006', 5, 1600.00, 10, 0, 'Acide ascorbique, tube de 10 comprimes'),
(7,  'Creme Hydrocortisone 1% (tube 30 g)',    'CIP-34009007', 6, 2200.00,  8, 0, 'Dermocorticoide d''usage local'),
(8,  'Serum physiologique (30 unidoses)',      'CIP-34009008', 7,  600.00, 10, 0, 'Solution sterile de chlorure de sodium 0,9%'),
(9,  'Cefixime 200 mg (boite de 8)',           'CIP-34009009', 1, 3500.00, 10, 1, 'Cephalosporine de 3e generation'),
(10, 'Doliprane Sirop Pediatrique 2,4%',       'CIP-34009010', 7, 1400.00, 10, 0, 'Suspension buvable nourrissons et enfants');

-- Lots : inclut 1 lot perime, 2 lots urgents (<30j), 2 produits en stock bas et 1 en rupture
INSERT INTO lot (id_lot, numero_lot, id_produit, id_fournisseur, quantite_initiale, quantite_restante, prix_achat_unitaire, date_peremption, date_arrivage, description) VALUES
(1,  'LOT-AMX-01', 1,  1, 50, 40, 1000.00, DATE_ADD(CURDATE(), INTERVAL 180 DAY), DATE_SUB(NOW(), INTERVAL 60 DAY), 'Reception standard trimestrielle'),
(2,  'LOT-AMX-02', 1,  2, 18, 18, 1050.00, DATE_ADD(CURDATE(), INTERVAL 18 DAY),  DATE_SUB(NOW(), INTERVAL 90 DAY), 'Lot prioritaire FEFO (< 30 jours)'),
(3,  'LOT-AZM-01', 2,  1, 10,  8, 1900.00, DATE_ADD(CURDATE(), INTERVAL 240 DAY), DATE_SUB(NOW(), INTERVAL 40 DAY), 'Stock faible a recommander'),
(4,  'LOT-PRC-01', 3,  2, 82, 72,  500.00, DATE_ADD(CURDATE(), INTERVAL 365 DAY), DATE_SUB(NOW(), INTERVAL 55 DAY), 'Stock principal antalgiques'),
(5,  'LOT-PRC-02', 3,  3, 12, 12,  480.00, DATE_SUB(CURDATE(), INTERVAL 12 DAY),  DATE_SUB(NOW(), INTERVAL 380 DAY),'Lot expire a isoler'),
(6,  'LOT-IBU-01', 4,  2, 36, 31,  750.00, DATE_ADD(CURDATE(), INTERVAL 300 DAY), DATE_SUB(NOW(), INTERVAL 50 DAY), 'Livraison Labo Ubipharm'),
(7,  'LOT-COA-01', 5,  1, 50, 44, 1150.00, DATE_ADD(CURDATE(), INTERVAL 25 DAY),  DATE_SUB(NOW(), INTERVAL 70 DAY), 'Lot urgent FEFO antipaludiques'),
(8,  'LOT-VIT-01', 6,  3, 42, 36, 1000.00, DATE_ADD(CURDATE(), INTERVAL 400 DAY), DATE_SUB(NOW(), INTERVAL 35 DAY), 'Approvisionnement vitamines'),
(9,  'LOT-HYD-01', 7,  3, 17, 15, 1400.00, DATE_ADD(CURDATE(), INTERVAL 210 DAY), DATE_SUB(NOW(), INTERVAL 48 DAY), 'Rayon dermatologie'),
(10, 'LOT-SER-01', 8,  2, 12,  6,  350.00, DATE_ADD(CURDATE(), INTERVAL 150 DAY), DATE_SUB(NOW(), INTERVAL 30 DAY), 'Stock faible pediatrie'),
(11, 'LOT-CEF-01', 9,  1,  5,  0, 2400.00, DATE_ADD(CURDATE(), INTERVAL 90 DAY),  DATE_SUB(NOW(), INTERVAL 65 DAY), 'Lot epuise (rupture)'),
(12, 'LOT-DOL-01', 10, 2, 32, 29,  900.00, DATE_ADD(CURDATE(), INTERVAL 270 DAY), DATE_SUB(NOW(), INTERVAL 25 DAY), 'Sirops pediatriques');

INSERT INTO client (id_client, nom_complet, telephone) VALUES
(1, 'Aminata Diop',  '+221 77 123 45 01'),
(2, 'Moussa Fall',   '+221 78 234 56 02'),
(3, 'Fatou Ndiaye',  '+221 76 345 67 03'),
(4, 'Cheikh Sow',    '+221 77 456 78 04');

INSERT INTO structure_hospitaliere (id_structure, nom_structure, type_structure, adresse, telephone) VALUES
(1, 'Hopital Principal de Dakar', 'HOPITAL',      'Avenue Nelson Mandela, Dakar', '+221 33 839 50 50'),
(2, 'CHNU de Fann',               'HOPITAL',      'Avenue Cheikh Anta Diop, Dakar', '+221 33 869 18 18'),
(3, 'Centre de Sante de Pikine',  'CENTRE_SANTE', 'Route Nationale 1, Pikine',      '+221 33 854 11 22');

INSERT INTO vente (id_vente, numero_facture, id_utilisateur, id_client, id_structure, statut, date_vente) VALUES
(1, 'FAC-2026-0001', 2, 1,    1,    'VALIDEE', DATE_SUB(NOW(), INTERVAL 45 DAY)),
(2, 'FAC-2026-0002', 3, NULL, NULL, 'VALIDEE', DATE_SUB(NOW(), INTERVAL 20 DAY)),
(3, 'FAC-2026-0003', 2, 2,    2,    'VALIDEE', DATE_SUB(NOW(), INTERVAL 10 DAY)),
(4, 'FAC-2026-0004', 3, 3,    3,    'VALIDEE', DATE_SUB(NOW(), INTERVAL 3 DAY)),
(5, 'FAC-2026-0005', 2, NULL, NULL, 'VALIDEE', DATE_SUB(NOW(), INTERVAL 1 DAY)),
(6, 'FAC-2026-0006', 1, 4,    1,    'VALIDEE', DATE_SUB(NOW(), INTERVAL 20 MINUTE));

INSERT INTO ligne_vente (id_vente, id_lot, quantite, prix_unitaire_applique) VALUES
(1, 1,  3, 1500.00),
(1, 4,  4,  800.00),
(2, 6,  5, 1200.00),
(2, 8,  4, 1600.00),
(3, 7,  6, 1800.00),
(3, 12, 3, 1400.00),
(3, 11, 5, 3500.00),
(4, 3,  2, 2800.00),
(4, 10, 4,  600.00),
(5, 4,  6,  800.00),
(5, 9,  2, 2200.00),
(6, 1,  2, 1500.00),
(6, 8,  2, 1600.00);

INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description, date_mouvement) VALUES
(1,  1, 'ENTREE',               50, 'Reception LOT-AMX-01 (Laborex Senegal)', DATE_SUB(NOW(), INTERVAL 60 DAY)),
(1,  2, 'VENTE',                 3, 'Facture FAC-2026-0001',                  DATE_SUB(NOW(), INTERVAL 45 DAY)),
(1,  1, 'PERTE',                 5, 'Boites abimees lors de la manutention',  DATE_SUB(NOW(), INTERVAL 15 DAY)),
(1,  1, 'VENTE',                 2, 'Facture FAC-2026-0006',                  DATE_SUB(NOW(), INTERVAL 20 MINUTE)),
(4,  1, 'ENTREE',               82, 'Reception LOT-PRC-01 (Ubipharm)',        DATE_SUB(NOW(), INTERVAL 55 DAY)),
(4,  2, 'VENTE',                 4, 'Facture FAC-2026-0001',                  DATE_SUB(NOW(), INTERVAL 45 DAY)),
(4,  2, 'VENTE',                 6, 'Facture FAC-2026-0005',                  DATE_SUB(NOW(), INTERVAL 1 DAY)),
(10, 1, 'ENTREE',               12, 'Reception LOT-SER-01 (Ubipharm)',        DATE_SUB(NOW(), INTERVAL 30 DAY)),
(10, 3, 'VENTE',                 4, 'Facture FAC-2026-0004',                  DATE_SUB(NOW(), INTERVAL 3 DAY)),
(10, 1, 'CONSOMMATION_INTERNE',  2, 'Usage interne trousse pharmacie',        DATE_SUB(NOW(), INTERVAL 2 DAY)),
(11, 1, 'ENTREE',                5, 'Reception LOT-CEF-01 (Laborex)',         DATE_SUB(NOW(), INTERVAL 65 DAY)),
(11, 2, 'VENTE',                 5, 'Facture FAC-2026-0003 (rupture finale)', DATE_SUB(NOW(), INTERVAL 10 DAY));

INSERT INTO historique_action (id_utilisateur, action, cible, description, date_action) VALUES
(1, 'INIT_BDD',    'PharmGest',      'Initialisation de la base MySQL avec donnees de demonstration', DATE_SUB(NOW(), INTERVAL 60 DAY)),
(1, 'PERTE_STOCK', 'LOT-AMX-01',     'Sortie de 5 boites abimees (Amoxicilline 500 mg)',              DATE_SUB(NOW(), INTERVAL 15 DAY)),
(2, 'VENTE',       'FAC-2026-0003',  'Vente sur ordonnance (CHNU de Fann) : 32 500 FCFA',             DATE_SUB(NOW(), INTERVAL 10 DAY)),
(1, 'VENTE',       'FAC-2026-0006',  'Vente sur ordonnance (Hopital Principal de Dakar) : 6 200 FCFA', DATE_SUB(NOW(), INTERVAL 20 MINUTE));