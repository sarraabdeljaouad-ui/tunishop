/* =====================================================================
   TuniShop · La simulation d'essai et la vraie donnent-elles la même activité ?
   Compare TuniShop_OLTP_ESSAI et TuniShop_OLTP, du 11 au 31/12/2026, table par table. Lecture seule.
   Attendu : 0 dans la colonne « differentes ». Même graine, même point de départ, donc mêmes lignes.
   ===================================================================== */
USE master;
GO
SET NOCOUNT ON;
IF DB_ID(N'TuniShop_OLTP_ESSAI') IS NULL
    THROW 50040, N'TuniShop_OLTP_ESSAI est absente : rien à comparer.', 1;
GO
DECLARE @du DATE = '20261211', @apres DATE = '20270101';
SELECT N'commande' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.commande AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.commande AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.commande_id, t.client_id, t.date_commande, t.statut_commande, t.montant_total_ttc, t.campagne_id, t.code_coupon FROM TuniShop_OLTP_ESSAI.dbo.commande AS t WHERE t.date_commande >= @du AND t.date_commande < @apres
                                  EXCEPT SELECT t.commande_id, t.client_id, t.date_commande, t.statut_commande, t.montant_total_ttc, t.campagne_id, t.code_coupon FROM TuniShop_OLTP.dbo.commande AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.commande_id, t.client_id, t.date_commande, t.statut_commande, t.montant_total_ttc, t.campagne_id, t.code_coupon FROM TuniShop_OLTP.dbo.commande AS t WHERE t.date_commande >= @du AND t.date_commande < @apres
                                  EXCEPT SELECT t.commande_id, t.client_id, t.date_commande, t.statut_commande, t.montant_total_ttc, t.campagne_id, t.code_coupon FROM TuniShop_OLTP_ESSAI.dbo.commande AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS y) AS differentes
UNION ALL
SELECT N'ligne_commande' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.ligne_commande AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.ligne_commande AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.ligne_id, t.commande_id, t.produit_id, t.quantite, t.montant_ligne_ttc FROM TuniShop_OLTP_ESSAI.dbo.ligne_commande AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres
                                  EXCEPT SELECT t.ligne_id, t.commande_id, t.produit_id, t.quantite, t.montant_ligne_ttc FROM TuniShop_OLTP.dbo.ligne_commande AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.ligne_id, t.commande_id, t.produit_id, t.quantite, t.montant_ligne_ttc FROM TuniShop_OLTP.dbo.ligne_commande AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres
                                  EXCEPT SELECT t.ligne_id, t.commande_id, t.produit_id, t.quantite, t.montant_ligne_ttc FROM TuniShop_OLTP_ESSAI.dbo.ligne_commande AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS y) AS differentes
UNION ALL
SELECT N'paiement' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.paiement AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.paiement AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.paiement_id, t.commande_id, t.num_tentative, t.statut_paiement, t.montant_ttc, t.date_paiement FROM TuniShop_OLTP_ESSAI.dbo.paiement AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres
                                  EXCEPT SELECT t.paiement_id, t.commande_id, t.num_tentative, t.statut_paiement, t.montant_ttc, t.date_paiement FROM TuniShop_OLTP.dbo.paiement AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.paiement_id, t.commande_id, t.num_tentative, t.statut_paiement, t.montant_ttc, t.date_paiement FROM TuniShop_OLTP.dbo.paiement AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres
                                  EXCEPT SELECT t.paiement_id, t.commande_id, t.num_tentative, t.statut_paiement, t.montant_ttc, t.date_paiement FROM TuniShop_OLTP_ESSAI.dbo.paiement AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS y) AS differentes
UNION ALL
SELECT N'livraison' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.livraison AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.livraison AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.livraison_id, t.commande_id, t.transporteur_id, t.statut_livraison, t.date_expedition, t.date_livraison_reelle FROM TuniShop_OLTP_ESSAI.dbo.livraison AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres
                                  EXCEPT SELECT t.livraison_id, t.commande_id, t.transporteur_id, t.statut_livraison, t.date_expedition, t.date_livraison_reelle FROM TuniShop_OLTP.dbo.livraison AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.livraison_id, t.commande_id, t.transporteur_id, t.statut_livraison, t.date_expedition, t.date_livraison_reelle FROM TuniShop_OLTP.dbo.livraison AS t JOIN TuniShop_OLTP.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres
                                  EXCEPT SELECT t.livraison_id, t.commande_id, t.transporteur_id, t.statut_livraison, t.date_expedition, t.date_livraison_reelle FROM TuniShop_OLTP_ESSAI.dbo.livraison AS t JOIN TuniShop_OLTP_ESSAI.dbo.commande AS c ON c.commande_id = t.commande_id WHERE c.date_commande >= @du AND c.date_commande < @apres) AS y) AS differentes
UNION ALL
SELECT N'remboursement' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.remboursement AS t WHERE t.date_demande >= @du AND t.date_demande < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.remboursement AS t WHERE t.date_demande >= @du AND t.date_demande < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.remboursement_id, t.commande_id, t.motif, t.statut, t.montant_rembourse_ttc FROM TuniShop_OLTP_ESSAI.dbo.remboursement AS t WHERE t.date_demande >= @du AND t.date_demande < @apres
                                  EXCEPT SELECT t.remboursement_id, t.commande_id, t.motif, t.statut, t.montant_rembourse_ttc FROM TuniShop_OLTP.dbo.remboursement AS t WHERE t.date_demande >= @du AND t.date_demande < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.remboursement_id, t.commande_id, t.motif, t.statut, t.montant_rembourse_ttc FROM TuniShop_OLTP.dbo.remboursement AS t WHERE t.date_demande >= @du AND t.date_demande < @apres
                                  EXCEPT SELECT t.remboursement_id, t.commande_id, t.motif, t.statut, t.montant_rembourse_ttc FROM TuniShop_OLTP_ESSAI.dbo.remboursement AS t WHERE t.date_demande >= @du AND t.date_demande < @apres) AS y) AS differentes
UNION ALL
SELECT N'avis' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.avis AS t WHERE t.date_avis >= @du AND t.date_avis < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.avis AS t WHERE t.date_avis >= @du AND t.date_avis < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.avis_id, t.commande_id, t.note FROM TuniShop_OLTP_ESSAI.dbo.avis AS t WHERE t.date_avis >= @du AND t.date_avis < @apres
                                  EXCEPT SELECT t.avis_id, t.commande_id, t.note FROM TuniShop_OLTP.dbo.avis AS t WHERE t.date_avis >= @du AND t.date_avis < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.avis_id, t.commande_id, t.note FROM TuniShop_OLTP.dbo.avis AS t WHERE t.date_avis >= @du AND t.date_avis < @apres
                                  EXCEPT SELECT t.avis_id, t.commande_id, t.note FROM TuniShop_OLTP_ESSAI.dbo.avis AS t WHERE t.date_avis >= @du AND t.date_avis < @apres) AS y) AS differentes
UNION ALL
SELECT N'client' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.client AS t WHERE t.date_inscription >= @du AND t.date_inscription < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.client AS t WHERE t.date_inscription >= @du AND t.date_inscription < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.client_id, t.type_client, t.gouvernorat_id, t.canal_inscription FROM TuniShop_OLTP_ESSAI.dbo.client AS t WHERE t.date_inscription >= @du AND t.date_inscription < @apres
                                  EXCEPT SELECT t.client_id, t.type_client, t.gouvernorat_id, t.canal_inscription FROM TuniShop_OLTP.dbo.client AS t WHERE t.date_inscription >= @du AND t.date_inscription < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.client_id, t.type_client, t.gouvernorat_id, t.canal_inscription FROM TuniShop_OLTP.dbo.client AS t WHERE t.date_inscription >= @du AND t.date_inscription < @apres
                                  EXCEPT SELECT t.client_id, t.type_client, t.gouvernorat_id, t.canal_inscription FROM TuniShop_OLTP_ESSAI.dbo.client AS t WHERE t.date_inscription >= @du AND t.date_inscription < @apres) AS y) AS differentes
UNION ALL
SELECT N'mouvement_stock' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.mouvement_stock AS t WHERE t.date_mouvement >= @du AND t.date_mouvement < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.mouvement_stock AS t WHERE t.date_mouvement >= @du AND t.date_mouvement < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.mouvement_id, t.produit_id, t.entrepot_id, t.type_mouvement, t.quantite, t.reference_id FROM TuniShop_OLTP_ESSAI.dbo.mouvement_stock AS t WHERE t.date_mouvement >= @du AND t.date_mouvement < @apres
                                  EXCEPT SELECT t.mouvement_id, t.produit_id, t.entrepot_id, t.type_mouvement, t.quantite, t.reference_id FROM TuniShop_OLTP.dbo.mouvement_stock AS t WHERE t.date_mouvement >= @du AND t.date_mouvement < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.mouvement_id, t.produit_id, t.entrepot_id, t.type_mouvement, t.quantite, t.reference_id FROM TuniShop_OLTP.dbo.mouvement_stock AS t WHERE t.date_mouvement >= @du AND t.date_mouvement < @apres
                                  EXCEPT SELECT t.mouvement_id, t.produit_id, t.entrepot_id, t.type_mouvement, t.quantite, t.reference_id FROM TuniShop_OLTP_ESSAI.dbo.mouvement_stock AS t WHERE t.date_mouvement >= @du AND t.date_mouvement < @apres) AS y) AS differentes
UNION ALL
SELECT N'commande_fournisseur' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.commande_fournisseur AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.commande_fournisseur AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.commande_fournisseur_id, t.fournisseur_id, t.montant_total_ht FROM TuniShop_OLTP_ESSAI.dbo.commande_fournisseur AS t WHERE t.date_commande >= @du AND t.date_commande < @apres
                                  EXCEPT SELECT t.commande_fournisseur_id, t.fournisseur_id, t.montant_total_ht FROM TuniShop_OLTP.dbo.commande_fournisseur AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.commande_fournisseur_id, t.fournisseur_id, t.montant_total_ht FROM TuniShop_OLTP.dbo.commande_fournisseur AS t WHERE t.date_commande >= @du AND t.date_commande < @apres
                                  EXCEPT SELECT t.commande_fournisseur_id, t.fournisseur_id, t.montant_total_ht FROM TuniShop_OLTP_ESSAI.dbo.commande_fournisseur AS t WHERE t.date_commande >= @du AND t.date_commande < @apres) AS y) AS differentes
UNION ALL
SELECT N'depense_marketing' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.depense_marketing AS t WHERE t.date >= @du AND t.date < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.depense_marketing AS t WHERE t.date >= @du AND t.date < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.depense_id, t.campagne_id, t.depense_ht, t.clics FROM TuniShop_OLTP_ESSAI.dbo.depense_marketing AS t WHERE t.date >= @du AND t.date < @apres
                                  EXCEPT SELECT t.depense_id, t.campagne_id, t.depense_ht, t.clics FROM TuniShop_OLTP.dbo.depense_marketing AS t WHERE t.date >= @du AND t.date < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.depense_id, t.campagne_id, t.depense_ht, t.clics FROM TuniShop_OLTP.dbo.depense_marketing AS t WHERE t.date >= @du AND t.date < @apres
                                  EXCEPT SELECT t.depense_id, t.campagne_id, t.depense_ht, t.clics FROM TuniShop_OLTP_ESSAI.dbo.depense_marketing AS t WHERE t.date >= @du AND t.date < @apres) AS y) AS differentes
UNION ALL
SELECT N'evenement' AS nom_table,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP_ESSAI.dbo.evenement AS t WHERE t.horodatage >= @du AND t.horodatage < @apres) AS essai,
       (SELECT COUNT_BIG(*) FROM TuniShop_OLTP.dbo.evenement AS t WHERE t.horodatage >= @du AND t.horodatage < @apres) AS reel,
       (SELECT COUNT_BIG(*) FROM (SELECT t.type_evenement, t.client_id, t.horodatage, t.commande_id FROM TuniShop_OLTP_ESSAI.dbo.evenement AS t WHERE t.horodatage >= @du AND t.horodatage < @apres
                                  EXCEPT SELECT t.type_evenement, t.client_id, t.horodatage, t.commande_id FROM TuniShop_OLTP.dbo.evenement AS t WHERE t.horodatage >= @du AND t.horodatage < @apres) AS x)
     + (SELECT COUNT_BIG(*) FROM (SELECT t.type_evenement, t.client_id, t.horodatage, t.commande_id FROM TuniShop_OLTP.dbo.evenement AS t WHERE t.horodatage >= @du AND t.horodatage < @apres
                                  EXCEPT SELECT t.type_evenement, t.client_id, t.horodatage, t.commande_id FROM TuniShop_OLTP_ESSAI.dbo.evenement AS t WHERE t.horodatage >= @du AND t.horodatage < @apres) AS y) AS differentes
ORDER BY nom_table;
GO
