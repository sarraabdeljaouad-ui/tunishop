/* =====================================================================
   TuniShop · La boutique comparée au staging
   27 contrôles : volumes de 21 tables, puis 6 montants. Lecture seule.
   À lancer après un chargement, boutique au repos. Aussi joué par « pipeline_nuit.py controler ».
   ===================================================================== */
SET NOCOUNT ON;
GO
WITH mesures AS (
    SELECT 1 AS n, N'Fournisseurs' AS controle, CONVERT(DECIMAL(18, 3), (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.fournisseur)) AS boutique,
           CONVERT(DECIMAL(18, 3), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_fournisseur)) AS staging
    UNION ALL SELECT 2, N'Produits', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.produit), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_produit)
    UNION ALL SELECT 3, N'Versions de prix', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.prix_historique), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_produit_version_prix)
    UNION ALL SELECT 4, N'Clients', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.client), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_client)
    UNION ALL SELECT 5, N'Entrepôts', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.entrepot), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_entrepot)
    UNION ALL SELECT 6, N'Transporteurs', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.transporteur), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_transporteur)
    UNION ALL SELECT 7, N'Gouvernorats', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.gouvernorat), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_geographie)
    UNION ALL SELECT 8, N'Campagnes', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.campagne), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_campagne)
    UNION ALL SELECT 9, N'Coupons', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.coupon), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_coupon)
    UNION ALL SELECT 10, N'Dépenses marketing', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.depense_marketing), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_depense_marketing)
    UNION ALL SELECT 11, N'Commandes', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.commande), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_commande)
    UNION ALL SELECT 12, N'Lignes de commande', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.ligne_commande), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_ligne_commande)
    UNION ALL SELECT 13, N'Paiements', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.paiement), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_paiement)
    UNION ALL SELECT 14, N'Livraisons', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.livraison), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_livraison)
    UNION ALL SELECT 15, N'Remboursements', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.remboursement), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_remboursement)
    UNION ALL SELECT 16, N'Avis', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.avis), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_avis)
    UNION ALL SELECT 17, N'Commandes fournisseurs', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.commande_fournisseur), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_commande_fournisseur)
    UNION ALL SELECT 18, N'Lignes fournisseurs', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.ligne_commande_fournisseur), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_ligne_commande_fournisseur)
    UNION ALL SELECT 19, N'Mouvements de stock', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.mouvement_stock), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_mouvement_stock)
    UNION ALL SELECT 20, N'Inventaires mensuels', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.inventaire_mensuel), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_stock_mensuel)
    UNION ALL SELECT 21, N'Événements', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.evenement), (SELECT COUNT(*) FROM [TuniShop_STG_INTEGRATED].integ.v_evenement)
    UNION ALL SELECT 22, N'Montant TTC commandé', (SELECT SUM(montant_total_ttc) FROM TuniShop_OLTP.dbo.commande), (SELECT SUM(montant_total_ttc) FROM [TuniShop_STG_INTEGRATED].integ.v_commande)
    UNION ALL SELECT 23, N'Montant TTC des lignes', (SELECT SUM(montant_ligne_ttc) FROM TuniShop_OLTP.dbo.ligne_commande), (SELECT SUM(montant_ligne_ttc) FROM [TuniShop_STG_INTEGRATED].integ.v_ligne_commande)
    UNION ALL SELECT 24, N'Montant TTC payé', (SELECT SUM(montant_ttc) FROM TuniShop_OLTP.dbo.paiement), (SELECT SUM(montant_ttc) FROM [TuniShop_STG_INTEGRATED].integ.v_paiement)
    UNION ALL SELECT 25, N'Montant remboursé', (SELECT SUM(montant_rembourse_ttc) FROM TuniShop_OLTP.dbo.remboursement), (SELECT SUM(montant_rembourse_ttc) FROM [TuniShop_STG_INTEGRATED].integ.v_remboursement)
    UNION ALL SELECT 26, N'Dépense marketing HT', (SELECT SUM(depense_ht) FROM TuniShop_OLTP.dbo.depense_marketing), (SELECT SUM(depense_ht) FROM [TuniShop_STG_INTEGRATED].integ.v_depense_marketing)
    UNION ALL SELECT 27, N'Achats HT', (SELECT SUM(montant_total_ht) FROM TuniShop_OLTP.dbo.commande_fournisseur), (SELECT SUM(montant_total_ht) FROM [TuniShop_STG_INTEGRATED].integ.v_commande_fournisseur)
)
SELECT controle, boutique, staging, CASE WHEN boutique = staging THEN 'OK' ELSE 'ECART' END AS statut
FROM mesures
ORDER BY CASE WHEN boutique = staging THEN 1 ELSE 0 END, n;
GO
