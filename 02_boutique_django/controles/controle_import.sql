/* =====================================================================
   TuniShop · Contrôle de l'import de l'historique
   À lancer juste après « importer_historique », avant toute commande en boutique.
   Les valeurs attendues sont celles des fichiers de 01_donnees_reference/reference.
   Lecture seule : rien n'est modifié dans la base.
   ===================================================================== */
USE TuniShop_OLTP_TEST;
GO
SET NOCOUNT ON;

DROP TABLE IF EXISTS #controle;
CREATE TABLE #controle (numero INT, domaine NVARCHAR(40), controle NVARCHAR(100), obtenu DECIMAL(18, 3), attendu DECIMAL(18, 3));

-- Volumes
INSERT INTO #controle SELECT 1, N'Volumes', N'Lignes de gouvernorat', (
        SELECT COUNT(*) FROM dbo.gouvernorat), 24;
INSERT INTO #controle SELECT 2, N'Volumes', N'Lignes de entrepot', (
        SELECT COUNT(*) FROM dbo.entrepot), 3;
INSERT INTO #controle SELECT 3, N'Volumes', N'Lignes de transporteur', (
        SELECT COUNT(*) FROM dbo.transporteur), 4;
INSERT INTO #controle SELECT 4, N'Volumes', N'Lignes de fournisseur', (
        SELECT COUNT(*) FROM dbo.fournisseur), 40;
INSERT INTO #controle SELECT 5, N'Volumes', N'Lignes de categorie', (
        SELECT COUNT(*) FROM dbo.categorie), 19;
INSERT INTO #controle SELECT 6, N'Volumes', N'Lignes de produit', (
        SELECT COUNT(*) FROM dbo.produit), 596;
INSERT INTO #controle SELECT 7, N'Volumes', N'Lignes de prix_historique', (
        SELECT COUNT(*) FROM dbo.prix_historique), 1601;
INSERT INTO #controle SELECT 8, N'Volumes', N'Lignes de campagne', (
        SELECT COUNT(*) FROM dbo.campagne), 152;
INSERT INTO #controle SELECT 9, N'Volumes', N'Lignes de coupon', (
        SELECT COUNT(*) FROM dbo.coupon), 68;
INSERT INTO #controle SELECT 10, N'Volumes', N'Lignes de depense_marketing', (
        SELECT COUNT(*) FROM dbo.depense_marketing), 3427;
INSERT INTO #controle SELECT 11, N'Volumes', N'Lignes de client', (
        SELECT COUNT(*) FROM dbo.client), 16000;
INSERT INTO #controle SELECT 12, N'Volumes', N'Lignes de commande', (
        SELECT COUNT(*) FROM dbo.commande), 66268;
INSERT INTO #controle SELECT 13, N'Volumes', N'Lignes de ligne_commande', (
        SELECT COUNT(*) FROM dbo.ligne_commande), 115903;
INSERT INTO #controle SELECT 14, N'Volumes', N'Lignes de paiement', (
        SELECT COUNT(*) FROM dbo.paiement), 64493;
INSERT INTO #controle SELECT 15, N'Volumes', N'Lignes de livraison', (
        SELECT COUNT(*) FROM dbo.livraison), 61793;
INSERT INTO #controle SELECT 16, N'Volumes', N'Lignes de remboursement', (
        SELECT COUNT(*) FROM dbo.remboursement), 8815;
INSERT INTO #controle SELECT 17, N'Volumes', N'Lignes de avis', (
        SELECT COUNT(*) FROM dbo.avis), 9314;
INSERT INTO #controle SELECT 18, N'Volumes', N'Lignes de mouvement_stock', (
        SELECT COUNT(*) FROM dbo.mouvement_stock), 140184;
INSERT INTO #controle SELECT 19, N'Volumes', N'Lignes de inventaire_mensuel', (
        SELECT COUNT(*) FROM dbo.inventaire_mensuel), 56562;
INSERT INTO #controle SELECT 20, N'Volumes', N'Lignes de commande_fournisseur', (
        SELECT COUNT(*) FROM dbo.commande_fournisseur), 10370;
INSERT INTO #controle SELECT 21, N'Volumes', N'Lignes de ligne_commande_fournisseur', (
        SELECT COUNT(*) FROM dbo.ligne_commande_fournisseur), 11793;

-- Référentiel et catalogue
INSERT INTO #controle SELECT 22, N'Référentiel et catalogue', N'Gouvernorats sans entrepôt de rattachement', (
        SELECT COUNT(*) FROM dbo.gouvernorat WHERE entrepot_rattachement_id IS NULL), 0;
INSERT INTO #controle SELECT 23, N'Référentiel et catalogue', N'Produits sans fournisseur', (
        SELECT COUNT(*) FROM dbo.produit WHERE fournisseur_id IS NULL), 0;
INSERT INTO #controle SELECT 24, N'Référentiel et catalogue', N'Produits arrêtés sans date d''arrêt', (
        SELECT COUNT(*) FROM dbo.produit WHERE statut_produit <> 'actif' AND date_arret IS NULL), 0;
INSERT INTO #controle SELECT 25, N'Référentiel et catalogue', N'Périodes de prix qui se chevauchent', (
        SELECT COUNT(*) FROM dbo.prix_historique AS a JOIN dbo.prix_historique AS b ON b.produit_id = a.produit_id AND
        b.prix_id <> a.prix_id AND b.date_debut BETWEEN a.date_debut AND a.date_fin), 0;

-- Marketing
INSERT INTO #controle SELECT 26, N'Marketing', N'Coupons liés à une campagne', (
        SELECT COUNT(*) FROM dbo.coupon WHERE campagne_id IS NOT NULL), 67;
INSERT INTO #controle SELECT 27, N'Marketing', N'Dépenses HT 2023', (
        SELECT SUM(depense_ht) FROM dbo.depense_marketing WHERE YEAR([date]) = 2023), 479721.857;
INSERT INTO #controle SELECT 28, N'Marketing', N'Dépenses HT 2024', (
        SELECT SUM(depense_ht) FROM dbo.depense_marketing WHERE YEAR([date]) = 2024), 621817.085;
INSERT INTO #controle SELECT 29, N'Marketing', N'Dépenses HT 2025', (
        SELECT SUM(depense_ht) FROM dbo.depense_marketing WHERE YEAR([date]) = 2025), 789114.235;
INSERT INTO #controle SELECT 30, N'Marketing', N'Campagnes au-delà de leur budget', (
        SELECT COUNT(*) FROM dbo.campagne AS c JOIN (SELECT campagne_id, SUM(depense_ht) AS total FROM
        dbo.depense_marketing GROUP BY campagne_id) AS d ON d.campagne_id = c.campagne_id WHERE d.total - c.budget_ht >
        0.0005), 0;

-- Clients
INSERT INTO #controle SELECT 31, N'Clients', N'Particuliers', (
        SELECT COUNT(*) FROM dbo.client WHERE type_client = 'particulier'), 15703;
INSERT INTO #controle SELECT 32, N'Clients', N'Professionnels', (
        SELECT COUNT(*) FROM dbo.client WHERE type_client = 'professionnel'), 297;
INSERT INTO #controle SELECT 33, N'Clients', N'Professionnels sans raison sociale', (
        SELECT COUNT(*) FROM dbo.client WHERE type_client = 'professionnel' AND raison_sociale IS NULL), 0;
INSERT INTO #controle SELECT 34, N'Clients', N'Particuliers avec raison sociale', (
        SELECT COUNT(*) FROM dbo.client WHERE type_client = 'particulier' AND raison_sociale IS NOT NULL), 0;
INSERT INTO #controle SELECT 35, N'Clients', N'Clients sans e-mail', (
        SELECT COUNT(*) FROM dbo.client WHERE email IS NULL), 374;
INSERT INTO #controle SELECT 36, N'Clients', N'E-mails partagés par plusieurs clients', (
        SELECT COUNT(*) FROM (SELECT email FROM dbo.client WHERE email IS NOT NULL GROUP BY email HAVING COUNT(*) > 1)
        AS d), 21;
INSERT INTO #controle SELECT 37, N'Clients', N'Clients sans compte de connexion', (
        SELECT COUNT(*) FROM dbo.client WHERE compte_id IS NULL), 16000;

-- Commandes
INSERT INTO #controle SELECT 38, N'Commandes', N'Montant TTC commandé 2023', (
        SELECT SUM(montant_total_ttc) FROM dbo.commande WHERE YEAR(date_commande) = 2023), 4048898.725;
INSERT INTO #controle SELECT 39, N'Commandes', N'Montant TTC commandé 2024', (
        SELECT SUM(montant_total_ttc) FROM dbo.commande WHERE YEAR(date_commande) = 2024), 5887757.775;
INSERT INTO #controle SELECT 40, N'Commandes', N'Montant TTC commandé 2025', (
        SELECT SUM(montant_total_ttc) FROM dbo.commande WHERE YEAR(date_commande) = 2025), 8364653.740;
INSERT INTO #controle SELECT 41, N'Commandes', N'Commandes livrées', (
        SELECT COUNT(*) FROM dbo.commande WHERE statut_commande = 'livree'), 52255;
INSERT INTO #controle SELECT 42, N'Commandes', N'Sous-totaux différents de la somme des lignes', (
        SELECT COUNT(*) FROM dbo.commande AS c JOIN (SELECT commande_id, SUM(montant_ligne_ttc) AS somme, COUNT(*) AS nb
        FROM dbo.ligne_commande GROUP BY commande_id) AS l ON l.commande_id = c.commande_id WHERE ABS(c.sous_total_ttc -
        l.somme) > 0.0005), 0;
INSERT INTO #controle SELECT 43, N'Commandes', N'Totaux différents de sous-total, remise et frais', (
        SELECT COUNT(*) FROM dbo.commande WHERE ABS(montant_total_ttc - (sous_total_ttc - remise_coupon_ttc +
        frais_livraison_ttc)) > 0.0005), 0;
INSERT INTO #controle SELECT 44, N'Commandes', N'Nombres de lignes inexacts', (
        SELECT COUNT(*) FROM dbo.commande AS c JOIN (SELECT commande_id, SUM(montant_ligne_ttc) AS somme, COUNT(*) AS nb
        FROM dbo.ligne_commande GROUP BY commande_id) AS l ON l.commande_id = c.commande_id WHERE c.nb_lignes <> l.nb), 0;

-- Livraisons
INSERT INTO #controle SELECT 45, N'Livraisons', N'Livraisons au statut livree', (
        SELECT COUNT(*) FROM dbo.livraison WHERE statut_livraison = 'livree'), 58776;
INSERT INTO #controle SELECT 46, N'Livraisons', N'Livraisons au statut echec_retour_expediteur', (
        SELECT COUNT(*) FROM dbo.livraison WHERE statut_livraison = 'echec_retour_expediteur'), 2756;
INSERT INTO #controle SELECT 47, N'Livraisons', N'Livraisons au statut en_transit', (
        SELECT COUNT(*) FROM dbo.livraison WHERE statut_livraison = 'en_transit'), 211;
INSERT INTO #controle SELECT 48, N'Livraisons', N'Livraisons au statut en_preparation', (
        SELECT COUNT(*) FROM dbo.livraison WHERE statut_livraison = 'en_preparation'), 50;
INSERT INTO #controle SELECT 49, N'Livraisons', N'Livrées sans date réelle', (
        SELECT COUNT(*) FROM dbo.livraison WHERE statut_livraison = 'livree' AND date_livraison_reelle IS NULL), 0;
INSERT INTO #controle SELECT 50, N'Livraisons', N'Livrées avant d''être expédiées', (
        SELECT COUNT(*) FROM dbo.livraison WHERE date_livraison_reelle < date_expedition), 0;

-- Service après-vente
INSERT INTO #controle SELECT 51, N'Service après-vente', N'Remboursements de type retour', (
        SELECT COUNT(*) FROM dbo.remboursement WHERE type_remboursement = 'retour'), 7308;
INSERT INTO #controle SELECT 52, N'Service après-vente', N'Remboursements de type annulation', (
        SELECT COUNT(*) FROM dbo.remboursement WHERE type_remboursement = 'annulation'), 1338;
INSERT INTO #controle SELECT 53, N'Service après-vente', N'Remboursements de type geste_commercial', (
        SELECT COUNT(*) FROM dbo.remboursement WHERE type_remboursement = 'geste_commercial'), 169;
INSERT INTO #controle SELECT 54, N'Service après-vente', N'Lignes remboursées hors de leur commande', (
        SELECT COUNT(*) FROM dbo.remboursement AS r JOIN dbo.ligne_commande AS l ON l.ligne_id = r.ligne_id WHERE
        l.commande_id <> r.commande_id), 0;
INSERT INTO #controle SELECT 55, N'Service après-vente', N'Avis incohérents avec leur ligne', (
        SELECT COUNT(*) FROM dbo.avis AS a JOIN dbo.ligne_commande AS l ON l.ligne_id = a.ligne_id WHERE l.produit_id <>
        a.produit_id OR l.commande_id <> a.commande_id), 0;
INSERT INTO #controle SELECT 56, N'Service après-vente', N'Note moyenne des avis', (
        SELECT ROUND(AVG(CAST(note AS FLOAT)), 3) FROM dbo.avis), 4.053;

-- Stocks et achats
INSERT INTO #controle SELECT 57, N'Stocks et achats', N'Stock calculé par les mouvements', (
        SELECT SUM(quantite) FROM dbo.mouvement_stock), 18156;
INSERT INTO #controle SELECT 58, N'Stocks et achats', N'Stock inventorié au 31/12/2025', (
        SELECT SUM(stock_fin_mois) FROM dbo.inventaire_mensuel WHERE date_inventaire = '2025-12-31'), 18156;
INSERT INTO #controle SELECT 59, N'Stocks et achats', N'Couples produit et entrepôt en écart', (
        SELECT COUNT(*) FROM (SELECT produit_id, entrepot_id, SUM(quantite) AS q FROM (SELECT produit_id, entrepot_id,
        quantite FROM dbo.mouvement_stock UNION ALL SELECT produit_id, entrepot_id, -stock_fin_mois FROM
        dbo.inventaire_mensuel WHERE date_inventaire = '2025-12-31') AS u GROUP BY produit_id, entrepot_id HAVING
        SUM(quantite) <> 0) AS e), 0;
INSERT INTO #controle SELECT 60, N'Stocks et achats', N'Valeur HT du stock au 31/12/2025', (
        SELECT SUM(valeur_stock_ht) FROM dbo.inventaire_mensuel WHERE date_inventaire = '2025-12-31'), 2093374.696;
INSERT INTO #controle SELECT 61, N'Stocks et achats', N'Couples en rupture au 31/12/2025', (
        SELECT COUNT(*) FROM dbo.inventaire_mensuel WHERE date_inventaire = '2025-12-31' AND stock_fin_mois = 0), 42;
INSERT INTO #controle SELECT 62, N'Stocks et achats', N'Achats HT 2023', (
        SELECT SUM(montant_total_ht) FROM dbo.commande_fournisseur WHERE YEAR(date_commande) = 2023), 1874945.057;
INSERT INTO #controle SELECT 63, N'Stocks et achats', N'Achats HT 2024', (
        SELECT SUM(montant_total_ht) FROM dbo.commande_fournisseur WHERE YEAR(date_commande) = 2024), 2943552.147;
INSERT INTO #controle SELECT 64, N'Stocks et achats', N'Achats HT 2025', (
        SELECT SUM(montant_total_ht) FROM dbo.commande_fournisseur WHERE YEAR(date_commande) = 2025), 4181478.376;
INSERT INTO #controle SELECT 65, N'Stocks et achats', N'Quantités reçues selon les achats', (
        SELECT SUM(quantite_recue) FROM dbo.ligne_commande_fournisseur), 148956;
INSERT INTO #controle SELECT 66, N'Stocks et achats', N'Quantités reçues selon les stocks', (
        SELECT SUM(quantite) FROM dbo.mouvement_stock WHERE type_mouvement = 'reception_fournisseur'), 148956;

-- Détail : chaque ligne doit afficher OK
SELECT numero, domaine, controle, obtenu, attendu,
       CASE WHEN obtenu = attendu THEN 'OK' ELSE 'ECART' END AS statut
FROM #controle
ORDER BY CASE WHEN obtenu = attendu THEN 1 ELSE 0 END, numero;

-- Verdict
SELECT COUNT(*) AS controles,
       SUM(CASE WHEN obtenu = attendu THEN 1 ELSE 0 END) AS reussis,
       CASE WHEN SUM(CASE WHEN obtenu = attendu THEN 1 ELSE 0 END) = COUNT(*) THEN 'IMPORT CONFORME' ELSE 'IMPORT NON CONFORME' END AS verdict
FROM #controle;
