/* =====================================================================
   TuniShop · Sauvegarde des bases
   À lancer d'un seul bloc (F5), hors du passage de 22 h, avant toute modification des bases.
   Ne modifie aucune base. Une sauvegarde complète par base, puis sa vérification.
   Les fichiers vont dans le dossier de sauvegarde par défaut de l'instance.
   Attendu : sauvegarde = OK et verification = OK sur chaque ligne.
   ===================================================================== */
USE master;
GO
SET NOCOUNT ON;

DECLARE @dossier NVARCHAR(400) = CAST(SERVERPROPERTY('InstanceDefaultBackupPath') AS NVARCHAR(400));
IF RIGHT(@dossier, 1) <> N'\' SET @dossier += N'\';
DECLARE @moment NVARCHAR(20) = CONVERT(NVARCHAR(8), GETDATE(), 112) + N'_' + REPLACE(CONVERT(NVARCHAR(5), GETDATE(), 108), N':', N'');

DECLARE @bilan TABLE (base SYSNAME PRIMARY KEY, sauvegarde NVARCHAR(400), verification NVARCHAR(400), taille_mo DECIMAL(12, 1), fichier NVARCHAR(600));
INSERT INTO @bilan (base) VALUES
    (N'TuniShop_OLTP'), (N'TuniShop_STG_RAW'), (N'TuniShop_STG_CLEAN'), (N'TuniShop_STG_INTEGRATED'),
    (N'TuniShop_DWH'), (N'TuniShop_ANALYTICS'), (N'TuniShop_ADMIN');

DECLARE @base SYSNAME, @fichier NVARCHAR(600);
DECLARE c CURSOR LOCAL STATIC FOR SELECT base FROM @bilan;
OPEN c;
FETCH NEXT FROM c INTO @base;
WHILE @@FETCH_STATUS = 0
BEGIN
    IF DB_ID(@base) IS NULL
        UPDATE @bilan SET sauvegarde = N'Base absente' WHERE base = @base;
    ELSE
    BEGIN
        SET @fichier = @dossier + @base + N'_' + @moment + N'.bak';
        UPDATE @bilan SET fichier = @fichier WHERE base = @base;
        BEGIN TRY
            BACKUP DATABASE @base TO DISK = @fichier WITH COPY_ONLY, COMPRESSION, CHECKSUM, INIT;
            UPDATE @bilan SET sauvegarde = N'OK' WHERE base = @base;
            RESTORE VERIFYONLY FROM DISK = @fichier WITH CHECKSUM;
            UPDATE @bilan SET verification = N'OK' WHERE base = @base;
        END TRY
        BEGIN CATCH
            UPDATE @bilan
            SET sauvegarde   = COALESCE(sauvegarde, LEFT(N'ERREUR ' + ERROR_MESSAGE(), 400)),
                verification = CASE WHEN sauvegarde = N'OK' THEN LEFT(N'ERREUR ' + ERROR_MESSAGE(), 400) END
            WHERE base = @base;
        END CATCH;
        UPDATE b
        SET taille_mo = s.compressed_backup_size / 1048576.0
        FROM @bilan b
        CROSS APPLY (SELECT TOP (1) compressed_backup_size FROM msdb.dbo.backupset
                     WHERE database_name = b.base ORDER BY backup_finish_date DESC) s
        WHERE b.base = @base AND b.sauvegarde = N'OK';
    END;
    FETCH NEXT FROM c INTO @base;
END;
CLOSE c;
DEALLOCATE c;

SELECT base, sauvegarde, verification, taille_mo, fichier FROM @bilan ORDER BY base;
GO
