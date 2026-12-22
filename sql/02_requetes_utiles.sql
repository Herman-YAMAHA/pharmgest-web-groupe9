-- ============================================================================
-- PharmGest Web (Groupe 9 - ISE2 ENSAE Dakar)
-- 02_requetes_utiles.sql : Requetes SQL utiles a l'equipe de developpement
-- Compatible MySQL 8.0+ / ONLY_FULL_GROUP_BY
-- ============================================================================

-- R01. Authentification : recuperer un compte actif par nom d'utilisateur
-- (En Python, le mot de passe est verifie hors SQL via hash salé)
SELECT id_utilisateur, nom_utilisateur, email, mot_de_passe_hash,
       role, doit_changer_mdp
FROM utilisateur
WHERE nom_utilisateur = 'admin'
  AND actif = 1;

-- R02. Catalogue et statut de stock vendable (exclut les lots perimes)
SELECT id_produit, nom_produit, nom_categorie, prix_unitaire,
       seuil_alerte, sur_ordonnance,
       stock_vendable, stock_perime, prochaine_peremption,
       CASE
           WHEN stock_vendable = 0 THEN 'RUPTURE'
           WHEN stock_vendable <= seuil_alerte THEN 'BAS'
           ELSE 'NORMAL'
       END AS statut_stock
FROM v_stock_produits
WHERE actif = 1
ORDER BY nom_produit ASC;

-- R03. Recherche multicriteres de produits (ex. : antibiotiques sur ordonnance)
SELECT id_produit, nom_produit, nom_categorie, prix_unitaire, stock_vendable
FROM v_stock_produits
WHERE actif = 1
  AND sur_ordonnance = 1
  AND stock_vendable > 0
ORDER BY nom_categorie ASC, nom_produit ASC;

-- R04. Selection FEFO (First Expired, First Out) des lots vendables d'un produit
-- Exemple pour id_produit = 1 (Amoxicilline 500 mg) : LOT-AMX-02 sort avant LOT-AMX-01
SELECT l.id_lot, l.numero_lot, p.nom_produit, l.quantite_restante,
       l.date_peremption, DATEDIFF(l.date_peremption, CURDATE()) AS jours_restants
FROM lot l
JOIN produit p ON p.id_produit = l.id_produit
WHERE l.id_produit = 1
  AND l.quantite_restante > 0
  AND l.date_peremption >= CURDATE()
ORDER BY l.date_peremption ASC;

-- R05. Alertes de peremption : lots perimes ou expirant dans les 30 prochains jours
SELECT numero_lot, nom_produit, nom_fournisseur, quantite_restante,
       date_peremption, jours_restants, niveau_alerte
FROM v_alertes_peremption
WHERE niveau_alerte IN ('PERIME', 'URGENT')
ORDER BY date_peremption ASC;

-- R06. Valeur financiere du stock immobilise (au prix de vente vs cout d'achat)
SELECT
    SUM(CASE WHEN l.date_peremption >= CURDATE() THEN l.quantite_restante * l.prix_achat_unitaire ELSE 0 END) AS valeur_achat_vendable,
    SUM(CASE WHEN l.date_peremption >= CURDATE() THEN l.quantite_restante * p.prix_unitaire ELSE 0 END) AS valeur_vente_potentielle,
    SUM(CASE WHEN l.date_peremption < CURDATE() THEN l.quantite_restante * l.prix_achat_unitaire ELSE 0 END) AS perte_perimes_achat
FROM lot l
JOIN produit p ON p.id_produit = l.id_produit
WHERE l.quantite_restante > 0;

-- R07. Indicateurs du jour (regle metier : journee comptable de 05h00 a 05h00)
SELECT
    COUNT(*) AS nb_ventes_jour,
    COALESCE(SUM(montant_total), 0) AS ca_jour_fcfa
FROM v_ventes
WHERE statut = 'VALIDEE'
  AND DATE(DATE_SUB(date_vente, INTERVAL 5 HOUR)) = DATE(DATE_SUB(NOW(), INTERVAL 5 HOUR));

-- R08. Chiffre d'affaires mensuel sur les 12 derniers mois (hors ventes annulees)
SELECT
    DATE_FORMAT(DATE_SUB(date_vente, INTERVAL 5 HOUR), '%Y-%m') AS mois_comptable,
    COUNT(*) AS nb_factures,
    SUM(montant_total) AS ca_fcfa
FROM v_ventes
WHERE statut = 'VALIDEE'
  AND date_vente >= DATE_SUB(CURDATE(), INTERVAL 12 MONTH)
GROUP BY DATE_FORMAT(DATE_SUB(date_vente, INTERVAL 5 HOUR), '%Y-%m')
ORDER BY mois_comptable ASC;

-- R09. Top produits vendus (quantite et CA) — rendu possible par la table ligne_vente (1FN)
SELECT
    p.id_produit,
    p.nom_produit,
    c.nom_categorie,
    SUM(lv.quantite) AS unites_vendues,
    SUM(lv.quantite * lv.prix_unitaire_applique) AS ca_produit_fcfa
FROM ligne_vente lv
JOIN vente v ON v.id_vente = lv.id_vente
JOIN lot l ON l.id_lot = lv.id_lot
JOIN produit p ON p.id_produit = l.id_produit
JOIN categorie c ON c.id_categorie = p.id_categorie
WHERE v.statut = 'VALIDEE'
GROUP BY p.id_produit, p.nom_produit, c.nom_categorie
ORDER BY ca_produit_fcfa DESC;

-- R10. Contribution de chaque categorie au chiffre d'affaires total
SELECT
    c.nom_categorie,
    SUM(lv.quantite) AS unites_vendues,
    SUM(lv.quantite * lv.prix_unitaire_applique) AS ca_categorie_fcfa
FROM ligne_vente lv
JOIN vente v ON v.id_vente = lv.id_vente
JOIN lot l ON l.id_lot = lv.id_lot
JOIN produit p ON p.id_produit = l.id_produit
JOIN categorie c ON c.id_categorie = p.id_categorie
WHERE v.statut = 'VALIDEE'
GROUP BY c.id_categorie, c.nom_categorie
ORDER BY ca_categorie_fcfa DESC;

-- R11. Performance des vendeurs (nombre de ventes, CA genere et ventes annulees)
SELECT
    u.nom_utilisateur,
    u.role,
    SUM(CASE WHEN vv.statut = 'VALIDEE' THEN 1 ELSE 0 END) AS ventes_validees,
    SUM(CASE WHEN vv.statut = 'ANNULEE' THEN 1 ELSE 0 END) AS ventes_annulees,
    COALESCE(SUM(CASE WHEN vv.statut = 'VALIDEE' THEN vv.montant_total ELSE 0 END), 0) AS ca_valide_fcfa
FROM utilisateur u
LEFT JOIN v_ventes vv ON vv.id_utilisateur = u.id_utilisateur
GROUP BY u.id_utilisateur, u.nom_utilisateur, u.role
ORDER BY ca_valide_fcfa DESC;

-- R12. Detail complet d'une facture (ex. : FAC-2026-0003)
SELECT
    v.numero_facture, v.date_vente, v.statut,
    u.nom_utilisateur AS vendeur,
    cl.nom_complet AS client,
    sh.nom_structure AS structure_hospitaliere,
    p.nom_produit, p.sur_ordonnance, l.numero_lot,
    lv.quantite, lv.prix_unitaire_applique,
    (lv.quantite * lv.prix_unitaire_applique) AS sous_total
FROM vente v
JOIN utilisateur u ON u.id_utilisateur = v.id_utilisateur
LEFT JOIN client cl ON cl.id_client = v.id_client
LEFT JOIN structure_hospitaliere sh ON sh.id_structure = v.id_structure
JOIN ligne_vente lv ON lv.id_vente = v.id_vente
JOIN lot l ON l.id_lot = lv.id_lot
JOIN produit p ON p.id_produit = l.id_produit
WHERE v.numero_facture = 'FAC-2026-0003';

-- R13. Factures encore annulables (statut VALIDEE et age <= 3 heures = 10 800 secondes)
SELECT
    numero_facture, vendeur, montant_total, date_vente,
    TIMESTAMPDIFF(MINUTE, date_vente, NOW()) AS minutes_ecoulees,
    (180 - TIMESTAMPDIFF(MINUTE, date_vente, NOW())) AS minutes_restantes
FROM v_ventes
WHERE statut = 'VALIDEE'
  AND TIMESTAMPDIFF(SECOND, date_vente, NOW()) <= 10800
ORDER BY date_vente DESC;

-- R14. Journal des mouvements de stock et journal d'audit recents
SELECT m.date_mouvement, l.numero_lot, p.nom_produit,
       m.type_mouvement, m.quantite, u.nom_utilisateur, m.description
FROM mouvement_stock m
JOIN lot l ON l.id_lot = m.id_lot
JOIN produit p ON p.id_produit = l.id_produit
JOIN utilisateur u ON u.id_utilisateur = m.id_utilisateur
ORDER BY m.date_mouvement DESC
LIMIT 50;

-- ============================================================================
-- MODELES TRANSACTIONNELS (appliques dans app.py avec COMMIT / ROLLBACK)
-- ============================================================================
/*
-- T1. Validation atomique d'une vente (exemple sur un lot) :
START TRANSACTION;
SELECT quantite_restante, date_peremption FROM lot WHERE id_lot = 1 FOR UPDATE;
-- Controle cote application : date_peremption >= CURDATE() et quantite_restante >= 2
INSERT INTO vente (numero_facture, id_utilisateur, id_client, id_structure, statut)
VALUES ('FAC-2026-XXXX', 2, 1, 1, 'VALIDEE');
INSERT INTO ligne_vente (id_vente, id_lot, quantite, prix_unitaire_applique)
VALUES (LAST_INSERT_ID(), 1, 2, 1500.00);
UPDATE lot SET quantite_restante = quantite_restante - 2 WHERE id_lot = 1;
INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description)
VALUES (1, 2, 'VENTE', 2, 'Facture FAC-2026-XXXX');
COMMIT;

-- T2. Annulation atomique d'une vente (< 3h) :
START TRANSACTION;
SELECT statut, TIMESTAMPDIFF(SECOND, date_vente, NOW()) AS age_sec
FROM vente WHERE id_vente = 6 FOR UPDATE;
-- Si statut = 'VALIDEE' ET age_sec <= 10800 :
UPDATE vente SET statut = 'ANNULEE', date_annulation = NOW(), motif_annulation = 'Erreur de saisie'
WHERE id_vente = 6;
-- Pour chaque ligne (id_lot, quantite) de ligne_vente WHERE id_vente = 6 :
UPDATE lot SET quantite_restante = quantite_restante + <qte> WHERE id_lot = <id_lot>;
INSERT INTO mouvement_stock (id_lot, id_utilisateur, type_mouvement, quantite, description)
VALUES (<id_lot>, 1, 'ANNULATION', <qte>, 'Annulation facture FAC-2026-0006');
COMMIT;
*/