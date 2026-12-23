/* =====================================================================
   TuniShop · Base d'essai de la boutique
   TuniShop_OLTP_TEST reçoit les commandes d'essai. TuniShop_OLTP n'est jamais touchée par ce script.

   @repartir_de_zero = 0 : crée la base si elle n'existe pas, ne modifie rien sinon.
   @repartir_de_zero = 1 : SUPPRIME la base d'essai et tout son contenu, puis la recrée vide.
   ===================================================================== */
USE master;
GO
SET NOCOUNT ON;
DECLARE @repartir_de_zero BIT = 0;

IF @repartir_de_zero = 1 AND DB_ID(N'TuniShop_OLTP_TEST') IS NOT NULL
BEGIN
    ALTER DATABASE TuniShop_OLTP_TEST SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE TuniShop_OLTP_TEST;
    PRINT N'Ancienne base d''essai supprimée.';
END;

IF DB_ID(N'TuniShop_OLTP_TEST') IS NULL
BEGIN
    CREATE DATABASE TuniShop_OLTP_TEST;
    PRINT N'Base TuniShop_OLTP_TEST créée.';
END
ELSE
    PRINT N'La base TuniShop_OLTP_TEST existe déjà : rien n''a été modifié.';
GO

-- Les deux bases doivent avoir le même classement (collation), sinon les tris de texte diffèrent
SELECT name, collation_name
FROM sys.databases
WHERE name IN (N'TuniShop_OLTP', N'TuniShop_OLTP_TEST');
