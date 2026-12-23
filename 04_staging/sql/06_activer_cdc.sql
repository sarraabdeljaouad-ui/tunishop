/* =====================================================================
   TuniShop · Suivi des changements de la boutique (CDC)
   Active le CDC sur TuniShop_OLTP et sur les 22 tables lues par le staging. Rejouable : ce qui est déjà suivi est gardé.
   À lancer en sysadmin, SQL Server Agent démarré. Sur une installation neuve : l'activer avant « pipeline_nuit.py tout ».
   Après une restauration de TuniShop_OLTP sans KEEP_CDC : relancer ce script, puis « pipeline_nuit.py tout ».
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_OLTP;
GO
IF (SELECT is_cdc_enabled FROM sys.databases WHERE name = DB_NAME()) = 0
    EXEC sys.sp_cdc_enable_db;
GO
DECLARE @table SYSNAME;
DECLARE tables_suivies CURSOR LOCAL FAST_FORWARD FOR
    SELECT v.nom FROM (VALUES
        (N'categorie'), (N'fournisseur'), (N'produit'), (N'prix_historique'), (N'client'), (N'entrepot'),
        (N'transporteur'), (N'livraison'), (N'campagne'), (N'coupon'), (N'depense_marketing'), (N'gouvernorat'),
        (N'remboursement'), (N'mouvement_stock'), (N'inventaire_mensuel'), (N'commande_fournisseur'), (N'ligne_commande_fournisseur'),
        (N'avis'), (N'commande'), (N'ligne_commande'), (N'paiement'), (N'evenement')) AS v (nom)
    WHERE NOT EXISTS (SELECT 1 FROM cdc.change_tables c WHERE c.capture_instance = N'dbo_' + v.nom);
OPEN tables_suivies; FETCH NEXT FROM tables_suivies INTO @table;
WHILE @@FETCH_STATUS = 0
BEGIN
    EXEC sys.sp_cdc_enable_table @source_schema = N'dbo', @source_name = @table, @role_name = NULL, @supports_net_changes = 1;
    PRINT N'Suivi activé : ' + @table;
    FETCH NEXT FROM tables_suivies INTO @table;
END
CLOSE tables_suivies; DEALLOCATE tables_suivies;
GO
-- Les changements sont gardés 7 jours (10 080 minutes)
EXEC sys.sp_cdc_change_job @job_type = N'cleanup', @retention = 10080;
GO
-- Vérification : 22 tables suivies, puis les deux travaux de l'Agent
SELECT t.capture_instance, OBJECT_NAME(t.source_object_id) AS table_suivie, t.supports_net_changes, t.create_date
FROM cdc.change_tables t ORDER BY 1;
SELECT j.job_type, j.retention, s.name AS travail_agent, s.enabled
FROM msdb.dbo.cdc_jobs j JOIN msdb.dbo.sysjobs s ON s.job_id = j.job_id
WHERE j.database_id = DB_ID();
