/* =====================================================================
   TuniShop · La boutique comparée à l'entrepôt
   20 contrôles : 11 faits, clients et produits, montants, et les 2 colonnes ajoutées. Lecture seule.
   À lancer après un chargement, boutique au repos. Aussi joué par « charger_entrepot.py controler ».
   ===================================================================== */
SET NOCOUNT ON;
GO
WITH mesures AS (
    SELECT 1 AS n, N'Commandes' AS controle, CONVERT(DECIMAL(18, 3), (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.commande)) AS boutique,
           CONVERT(DECIMAL(18, 3), (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_commandes WHERE est_supprime = 0)) AS entrepot
    UNION ALL SELECT 2, N'Lignes de vente', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.ligne_commande),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_ventes WHERE est_supprime = 0)
    UNION ALL SELECT 3, N'Paiements', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.paiement),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_paiements WHERE est_supprime = 0)
    UNION ALL SELECT 4, N'Livraisons', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.livraison),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_livraisons WHERE est_supprime = 0)
    UNION ALL SELECT 5, N'Remboursements', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.remboursement),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_remboursements WHERE est_supprime = 0)
    UNION ALL SELECT 6, N'Avis', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.avis),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_avis WHERE est_supprime = 0)
    UNION ALL SELECT 7, N'Dépenses marketing', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.depense_marketing),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_marketing_quotidien WHERE est_supprime = 0)
    UNION ALL SELECT 8, N'Lignes d''achat', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.ligne_commande_fournisseur),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_achats_fournisseur WHERE est_supprime = 0)
    UNION ALL SELECT 9, N'Mouvements de stock', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.mouvement_stock),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_mouvements_stock WHERE est_supprime = 0)
    UNION ALL SELECT 10, N'Inventaires mensuels', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.inventaire_mensuel),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_stock_mensuel WHERE est_supprime = 0)
    UNION ALL SELECT 11, N'Événements', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.evenement),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.fact_evenements WHERE est_supprime = 0)
    UNION ALL SELECT 12, N'Clients', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.client),
           (SELECT COUNT(*) FROM [TuniShop_DWH].dw.dim_client WHERE est_supprime = 0 AND est_courant = 1 AND client_sk > 0)
    UNION ALL SELECT 13, N'Produits', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.produit),
           (SELECT COUNT(DISTINCT produit_id) FROM [TuniShop_DWH].dw.dim_produit WHERE est_supprime = 0 AND produit_sk > 0)
    UNION ALL SELECT 14, N'Montant TTC commandé', (SELECT SUM(montant_total_ttc) FROM TuniShop_OLTP.dbo.commande),
           (SELECT SUM(montant_total_ttc) FROM [TuniShop_DWH].dw.fact_commandes WHERE est_supprime = 0)
    UNION ALL SELECT 15, N'Montant TTC vendu', (SELECT SUM(montant_ligne_ttc) FROM TuniShop_OLTP.dbo.ligne_commande),
           (SELECT SUM(montant_ttc) FROM [TuniShop_DWH].dw.fact_ventes WHERE est_supprime = 0)
    UNION ALL SELECT 16, N'CA TTC reconnu', (SELECT SUM(montant_total_ttc) FROM TuniShop_OLTP.dbo.commande WHERE statut_commande IN ('livree', 'partiellement_retournee', 'retournee')),
           (SELECT SUM(montant_total_ttc) FROM [TuniShop_DWH].dw.fact_commandes WHERE est_supprime = 0 AND est_ca_reconnu = 1)
    UNION ALL SELECT 17, N'Montant remboursé', (SELECT SUM(montant_rembourse_ttc) FROM TuniShop_OLTP.dbo.remboursement),
           (SELECT SUM(montant_rembourse_ttc) FROM [TuniShop_DWH].dw.fact_remboursements WHERE est_supprime = 0)
    UNION ALL SELECT 18, N'Dépense marketing HT', (SELECT SUM(depense_ht) FROM TuniShop_OLTP.dbo.depense_marketing),
           (SELECT SUM(depense_ht) FROM [TuniShop_DWH].dw.fact_marketing_quotidien WHERE est_supprime = 0)
    UNION ALL SELECT 19, N'Commandes avec motif d''annulation', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.commande WHERE NULLIF(motif_annulation, '') IS NOT NULL),
           (SELECT COUNT(motif_annulation) FROM [TuniShop_DWH].dw.fact_commandes WHERE est_supprime = 0)
    UNION ALL SELECT 20, N'Remboursements liés à une ligne', (SELECT COUNT(*) FROM TuniShop_OLTP.dbo.remboursement WHERE NULLIF(ligne_id, '') IS NOT NULL),
           (SELECT COUNT(ligne_id) FROM [TuniShop_DWH].dw.fact_remboursements WHERE est_supprime = 0)
)
SELECT controle, boutique, entrepot, CASE WHEN boutique = entrepot THEN 'OK' ELSE 'ECART' END AS statut
FROM mesures
ORDER BY CASE WHEN boutique = entrepot THEN 1 ELSE 0 END, n;
GO
