/* =====================================================================
   TuniShop · Restauration de la boutique, avec son suivi des changements (CDC)
   Une restauration ordinaire coupe le CDC : la nuit suivante ne peut plus lire les changements. KEEP_CDC le garde.

   Par défaut, c'est un ESSAI : la dernière sauvegarde est restaurée à côté, dans TuniShop_OLTP_ESSAI, puis vérifiée.
   @supprimer_essai = 1 : supprime la base d'essai, et rien d'autre.
   @base_test = 1 : REMPLACE TuniShop_OLTP_TEST, la base des actions du back-office, par la sauvegarde. Ses actions, son journal
   et ses comptes de recette sont perdus. Après : creer_roles, comptes de recette, puis 01_droits_airflow.sql.

   Pour une vraie restauration : @reel = 1. TuniShop_OLTP est alors REMPLACÉE par la sauvegarde, et ce qui a été
   saisi depuis est perdu. Avant : arrêter la boutique et « automatiser.py suspendre ». Après, dans cet ordre :
       python 04_staging\python\pipeline_nuit.py tout            la position de lecture du CDC ne correspond plus
       python 05_entrepot_dwh\charger_entrepot.py ssis
       python 05_entrepot_dwh\charger_entrepot.py controler
       python 06_cubes_ssas\cubes.py traiter
       python 10_automatisation\automatiser.py lancer            puis « activer »
   ===================================================================== */
USE master;
GO
SET NOCOUNT ON;
DECLARE @reel BIT = 0, @supprimer_essai BIT = 0, @base_test BIT = 0;

DECLARE @source SYSNAME = N'TuniShop_OLTP', @essai SYSNAME = N'TuniShop_OLTP_ESSAI';
DECLARE @cible SYSNAME = CASE WHEN @reel = 1 THEN @source WHEN @base_test = 1 THEN N'TuniShop_OLTP_TEST' ELSE @essai END;
DECLARE @sql NVARCHAR(MAX);

IF @supprimer_essai = 1
BEGIN
    IF DB_ID(@essai) IS NULL
        PRINT N'Aucune base d''essai : rien à supprimer.';
    ELSE
    BEGIN
        ALTER DATABASE TuniShop_OLTP_ESSAI SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
        DROP DATABASE TuniShop_OLTP_ESSAI;
        PRINT N'TuniShop_OLTP_ESSAI supprimée.';
    END;
    RETURN;
END;

IF @reel = 1 AND @base_test = 1
    THROW 50032, N'Choisir @reel ou @base_test, pas les deux.', 1;

-- La dernière sauvegarde complète, telle que SQL Server l'a enregistrée
DECLARE @id INT, @fichier NVARCHAR(600), @fin DATETIME, @place INT;
SELECT TOP (1) @id = s.backup_set_id, @fichier = f.physical_device_name, @fin = s.backup_finish_date, @place = s.position
FROM msdb.dbo.backupset s JOIN msdb.dbo.backupmediafamily f ON f.media_set_id = s.media_set_id
WHERE s.database_name = @source AND s.type = 'D' ORDER BY s.backup_finish_date DESC;
IF @id IS NULL
    THROW 50030, N'Aucune sauvegarde de TuniShop_OLTP : jouer 90_sauvegarder_bases.sql.', 1;
PRINT N'Sauvegarde du ' + CONVERT(NVARCHAR(16), @fin, 120) + N' : ' + @fichier;

-- L'essai a ses propres fichiers ; la vraie base reprend les siens
DECLARE @deplacer NVARCHAR(MAX) = N'';
IF @reel = 0
    SELECT @deplacer += N', MOVE N''' + REPLACE(logical_name, N'''', N'''''') + N''' TO N'''
           + CASE WHEN file_type = 'L' THEN CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS NVARCHAR(400))
                  ELSE CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(400)) END
           + @cible + N'_' + CAST(file_number AS NVARCHAR(10)) + CASE WHEN file_type = 'L' THEN N'.ldf''' ELSE N'.mdf''' END
    FROM msdb.dbo.backupfile WHERE backup_set_id = @id AND is_present = 1;

IF DB_ID(@cible) IS NOT NULL
BEGIN
    SET @sql = N'ALTER DATABASE ' + QUOTENAME(@cible) + N' SET SINGLE_USER WITH ROLLBACK IMMEDIATE;';
    EXEC (@sql);
END;
SET @sql = N'RESTORE DATABASE ' + QUOTENAME(@cible) + N' FROM DISK = N''' + REPLACE(@fichier, N'''', N'''''') + N''' WITH FILE = '
         + CAST(@place AS NVARCHAR(10)) + N', KEEP_CDC, REPLACE, CHECKSUM' + @deplacer + N';';
BEGIN TRY
    EXEC (@sql);
END TRY
BEGIN CATCH
    -- Après un échec, la base ne doit pas rester réservée à une seule connexion
    IF EXISTS (SELECT 1 FROM sys.databases WHERE name = @cible AND state = 0)
    BEGIN
        SET @sql = N'ALTER DATABASE ' + QUOTENAME(@cible) + N' SET MULTI_USER;';
        EXEC (@sql);
    END;
    THROW;
END CATCH;
SET @sql = N'ALTER DATABASE ' + QUOTENAME(@cible) + N' SET MULTI_USER;';
EXEC (@sql);

IF OBJECT_ID(@cible + N'.cdc.change_tables') IS NULL
    THROW 50031, N'Le suivi des changements (CDC) est absent de la base restaurée.', 1;

-- Les deux travaux du CDC (capture, purge) ne sont pas dans la sauvegarde. L'essai n'en a pas besoin
IF @reel = 1
    EXEC (N'USE TuniShop_OLTP;
           IF NOT EXISTS (SELECT 1 FROM msdb.dbo.cdc_jobs WHERE database_id = DB_ID() AND job_type = N''capture'')
               EXEC sys.sp_cdc_add_job @job_type = N''capture'';
           IF NOT EXISTS (SELECT 1 FROM msdb.dbo.cdc_jobs WHERE database_id = DB_ID() AND job_type = N''cleanup'')
               EXEC sys.sp_cdc_add_job @job_type = N''cleanup'', @retention = 10080;');

-- Attendu : CDC actif, 22 tables suivies, et les commandes de la boutique à la date de la sauvegarde
SET @sql = N'SELECT d.name AS base, d.is_cdc_enabled AS cdc_actif,
       (SELECT COUNT(*) FROM ' + QUOTENAME(@cible) + N'.cdc.change_tables) AS tables_suivies,
       (SELECT COUNT(*) FROM ' + QUOTENAME(@cible) + N'.dbo.commande) AS commandes_restaurees,
       (SELECT COUNT(*) FROM ' + QUOTENAME(@source) + N'.dbo.commande) AS commandes_boutique
FROM sys.databases d WHERE d.name = N''' + @cible + N''';';
EXEC (@sql);
GO
