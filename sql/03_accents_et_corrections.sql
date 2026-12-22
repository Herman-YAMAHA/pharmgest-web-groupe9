SET NAMES utf8mb4;

UPDATE utilisateur SET question_securite = 'Quel est le sigle de votre école ?'
WHERE id_utilisateur IN (2, 3);

UPDATE categorie SET description = 'Médicaments antibactériens soumis à prescription' WHERE id_categorie = 1;
UPDATE categorie SET description = 'Traitement de la douleur et de la fièvre' WHERE id_categorie = 2;
UPDATE categorie SET description = 'AINS et corticoïdes' WHERE id_categorie = 3;
UPDATE categorie SET description = 'Traitements antipaludéens de première ligne' WHERE id_categorie = 4;
UPDATE categorie SET nom_categorie = 'Vitamines & Compléments', description = 'Suppléments nutritionnels et tonifiants' WHERE id_categorie = 5;
UPDATE categorie SET description = 'Soins cutanés, pommades et crèmes' WHERE id_categorie = 6;
UPDATE categorie SET nom_categorie = 'Pédiatrie', description = 'Formes adaptées aux nourrissons et enfants' WHERE id_categorie = 7;

UPDATE fournisseur SET nom_fournisseur = 'Laborex Sénégal' WHERE id_fournisseur = 1;
UPDATE fournisseur SET nom_fournisseur = 'Ubipharm Sénégal' WHERE id_fournisseur = 2;

UPDATE produit SET nom_produit = 'Amoxicilline 500 mg (boîte de 12)', description = 'Antibiotique bêta-lactamine à large spectre' WHERE id_produit = 1;
UPDATE produit SET nom_produit = 'Azithromycine 250 mg (boîte de 6)' WHERE id_produit = 2;
UPDATE produit SET nom_produit = 'Paracétamol 1000 mg (boîte de 8)', description = 'Antalgique et antipyrétique' WHERE id_produit = 3;
UPDATE produit SET nom_produit = 'Ibuprofène 400 mg (boîte de 20)', description = 'Anti-inflammatoire non stéroïdien' WHERE id_produit = 4;
UPDATE produit SET nom_produit = 'Artéméther-Luméfantrine 20/120 mg', description = 'Association thérapeutique antipaludique' WHERE id_produit = 5;
UPDATE produit SET description = 'Acide ascorbique, tube de 10 comprimés' WHERE id_produit = 6;
UPDATE produit SET nom_produit = 'Crème Hydrocortisone 1 % (tube 30 g)', description = 'Dermocorticoïde d''usage local' WHERE id_produit = 7;
UPDATE produit SET nom_produit = 'Sérum physiologique (30 unidoses)', description = 'Solution stérile de chlorure de sodium 0,9 %' WHERE id_produit = 8;
UPDATE produit SET nom_produit = 'Céfixime 200 mg (boîte de 8)', description = 'Céphalosporine de 3e génération' WHERE id_produit = 9;
UPDATE produit SET nom_produit = 'Doliprane Sirop Pédiatrique 2,4 %' WHERE id_produit = 10;

UPDATE lot SET description = 'Réception standard trimestrielle' WHERE id_lot = 1;
UPDATE lot SET description = 'Stock faible à recommander' WHERE id_lot = 3;
UPDATE lot SET description = 'Lot expiré à isoler' WHERE id_lot = 5;
UPDATE lot SET description = 'Lot épuisé (rupture)' WHERE id_lot = 11;
UPDATE lot SET description = 'Sirops pédiatriques' WHERE id_lot = 12;

UPDATE structure_hospitaliere SET nom_structure = 'Hôpital Principal de Dakar' WHERE id_structure = 1;
UPDATE structure_hospitaliere SET nom_structure = 'Centre de Santé de Pikine' WHERE id_structure = 3;

UPDATE mouvement_stock SET description = REPLACE(description, 'Reception', 'Réception');
UPDATE mouvement_stock SET description = REPLACE(description, 'Laborex Senegal', 'Laborex Sénégal');
UPDATE mouvement_stock SET description = REPLACE(description, 'Boites abimees', 'Boîtes abîmées');

UPDATE historique_action SET description = REPLACE(description, 'donnees de demonstration', 'données de démonstration');
UPDATE historique_action SET description = REPLACE(description, 'boites abimees', 'boîtes abîmées');
UPDATE historique_action SET description = REPLACE(description, 'Hopital Principal', 'Hôpital Principal');