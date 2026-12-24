/* =====================================================================
   TuniShop · Suppression des bases
   Sarra Abdeljaouad

   Par défaut, ce script ne supprime RIEN : il montre les bases TuniShop, leur dernière sauvegarde et ce qui bloque.
   Pour supprimer vraiment, il faut les trois conditions :
     1. @confirmation = N'SUPPRIMER TUNISHOP' ;
     2. une sauvegarde complète de moins de 24 heures pour chaque base (90_sauvegarder_bases.sql) ;
     3. aucun job TuniShop actif (automatiser.py suspendre).
   La base d'essai de la boutique a son propre script : 03_creer_base_test.sql. Elle n'est pas concernée.
   La base de cubes TuniShop_OLAP se supprime dans SSMS, sur l'instance Analysis Services.
   ===================================================================== */
USE master;
GO
SET NOCOUNT ON;
DECLARE @confirmation NVARCHAR(50) = N'';

DECLARE @b TABLE (ordre INT, base SYSNAME PRIMARY KEY, existe BIT, sauvegarde DATETIME NULL);
INSERT INTO @b (ordre, base, existe) VALUES
    (1, N'TuniShop_ANALYTICS', 0), (2, N'TuniShop_DWH', 0), (3, N'TuniShop_STG_INTEGRATED', 0), (4, N'TuniShop_STG_CLEAN', 0),
    (5, N'TuniShop_STG_RAW', 0), (6, N'TuniShop_ADMIN', 0), (7, N'TuniShop_OLTP', 0);
UPDATE @b SET existe = CASE WHEN DB_ID(base) IS NULL THEN 0 ELSE 1 END;
UPDATE b SET sauvegarde = (SELECT MAX(s.backup_finish_date) FROM msdb.dbo.backupset AS s WHERE s.database_name = b.base AND s.type = 'D')
  FROM @b AS b;

DECLARE @jobs INT = (SELECT COUNT(*) FROM msdb.dbo.sysjobs WHERE name LIKE N'TuniShop%' AND enabled = 1);
DECLARE @sans_sauvegarde INT = (SELECT COUNT(*) FROM @b WHERE existe = 1 AND ISNULL(sauvegarde, '19000101') < DATEADD(HOUR, -24, GETDATE()));

SELECT base, CASE existe WHEN 1 THEN N'présente' ELSE N'absente' END AS etat, sauvegarde AS derniere_sauvegarde,
       CASE WHEN existe = 0 THEN N'-' WHEN ISNULL(sauvegarde, '19000101') < DATEADD(HOUR, -24, GETDATE()) THEN N'trop ancienne : bloque'
            ELSE N'moins de 24 heures' END AS controle
  FROM @b ORDER BY ordre;

IF @confirmation <> N'SUPPRIMER TUNISHOP'
    PRINT N'Rien n''a été supprimé : la confirmation n''est pas donnée.';
ELSE IF @jobs > 0
    RAISERROR(N'Rien n''a été supprimé : %d job(s) TuniShop actif(s).', 16, 1, @jobs);
ELSE IF @sans_sauvegarde > 0
    RAISERROR(N'Rien n''a été supprimé : %d base(s) sans sauvegarde de moins de 24 heures.', 16, 1, @sans_sauvegarde);
ELSE
BEGIN
    DECLARE @base SYSNAME, @sql NVARCHAR(MAX);
    DECLARE c CURSOR LOCAL STATIC FOR SELECT base FROM @b WHERE existe = 1 ORDER BY ordre;
    OPEN c;
    FETCH NEXT FROM c INTO @base;
    WHILE @@FETCH_STATUS = 0
    BEGIN
        SET @sql = N'ALTER DATABASE ' + QUOTENAME(@base) + N' SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE ' + QUOTENAME(@base) + N';';
        EXEC (@sql);
        PRINT @base + N' supprimée.';
        FETCH NEXT FROM c INTO @base;
    END;
    CLOSE c;
    DEALLOCATE c;
END;
GO
