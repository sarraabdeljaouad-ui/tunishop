/* =====================================================================
   TuniShop · Base des résultats d'analyse
   TuniShop_ANALYTICS : schéma analyse (résultats, une photo par date), schéma courant (vues), et deux journaux.
   Rejouable : chaque objet n'est créé que s'il manque. Les tables de résultats sont créées par Python à la première publication.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE master;
GO
IF DB_ID(N'TuniShop_ANALYTICS') IS NULL
    CREATE DATABASE TuniShop_ANALYTICS COLLATE French_CI_AS;
GO
USE TuniShop_ANALYTICS;
GO
IF SCHEMA_ID(N'analyse') IS NULL EXEC (N'CREATE SCHEMA analyse AUTHORIZATION dbo');
IF SCHEMA_ID(N'courant') IS NULL EXEC (N'CREATE SCHEMA courant AUTHORIZATION dbo');
GO
IF OBJECT_ID(N'analyse.journal_publication', N'U') IS NULL
CREATE TABLE analyse.journal_publication (
    id_publication INT IDENTITY(1, 1) NOT NULL CONSTRAINT PK_analyse_journal_publication PRIMARY KEY,
    table_sql      NVARCHAR(256)  NOT NULL,
    source_fichier NVARCHAR(500)  NULL,
    partage        NVARCHAR(256)  NULL,
    lignes         INT            NOT NULL,
    colonnes       INT            NOT NULL,
    mode_source    NVARCHAR(20)   NOT NULL,
    publie_le      DATETIME2(0)   NOT NULL,
    publie_par     NVARCHAR(128)  NULL,
    date_photo     DATE           NOT NULL,
    version        NVARCHAR(30)   NOT NULL
);
GO
IF OBJECT_ID(N'analyse.journal_execution', N'U') IS NULL
CREATE TABLE analyse.journal_execution (
    id_ligne     INT IDENTITY(1, 1) NOT NULL CONSTRAINT PK_analyse_journal_execution PRIMARY KEY,
    id_execution NVARCHAR(20)   NOT NULL,
    phase        NVARCHAR(20)   NOT NULL,
    notebook     NVARCHAR(200)  NOT NULL,
    statut       NVARCHAR(20)   NOT NULL,
    debut        DATETIME2(0)   NOT NULL,
    fin          DATETIME2(0)   NOT NULL,
    duree_s      INT            NULL,
    message      NVARCHAR(4000) NULL,
    machine      NVARCHAR(128)  NULL
);
GO
