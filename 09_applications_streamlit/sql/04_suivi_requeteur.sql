/* =====================================================================
   TuniShop · Suivi du requêteur, dans TuniShop_ADMIN
   Sarra Abdeljaouad

   Schéma suivi_requeteur : requêtes enregistrées et journal des exécutions.
   L'application ajoute et modifie des requêtes, elle n'en supprime jamais : une requête retirée est archivée.
   Le journal ne se modifie pas et ne s'efface pas : un déclencheur le refuse.
   Rejouable : ce qui existe est gardé, rien n'est vidé.
   À jouer par : python installer.py deployer
   ===================================================================== */
USE [TuniShop_ADMIN];
GO
IF SCHEMA_ID(N'suivi_requeteur') IS NULL EXEC (N'CREATE SCHEMA suivi_requeteur AUTHORIZATION dbo;');
GO
IF OBJECT_ID(N'suivi_requeteur.requete', N'U') IS NULL
CREATE TABLE suivi_requeteur.requete (
    requete_id          INT IDENTITY(1, 1) NOT NULL,
    proprietaire        NVARCHAR(150)      NOT NULL,          -- compte de la boutique
    nom                 NVARCHAR(120)      NOT NULL,
    mode                VARCHAR(10)        NOT NULL CONSTRAINT DF_requete_mode DEFAULT ('guide'),
    configuration       NVARCHAR(MAX)      NOT NULL,          -- JSON : choix de l'écran, ou texte SQL si mode = 'sql'
    est_epinglee        BIT                NOT NULL CONSTRAINT DF_requete_epinglee DEFAULT (0),
    est_partagee        BIT                NOT NULL CONSTRAINT DF_requete_partagee DEFAULT (0),
    est_archivee        BIT                NOT NULL CONSTRAINT DF_requete_archivee DEFAULT (0),
    cree_le             DATETIME2(0)       NOT NULL CONSTRAINT DF_requete_cree DEFAULT (SYSDATETIME()),
    modifiee_le         DATETIME2(0)       NOT NULL CONSTRAINT DF_requete_modifiee DEFAULT (SYSDATETIME()),
    CONSTRAINT PK_requete PRIMARY KEY CLUSTERED (requete_id),
    CONSTRAINT CK_requete_configuration CHECK (ISJSON(configuration) = 1),
    CONSTRAINT CK_requete_mode CHECK (mode IN ('guide', 'question', 'sql'))
);
GO
IF OBJECT_ID(N'suivi_requeteur.journal_execution', N'U') IS NULL
CREATE TABLE suivi_requeteur.journal_execution (
    execution_id        BIGINT IDENTITY(1, 1) NOT NULL,
    execute_le          DATETIME2(0)       NOT NULL CONSTRAINT DF_journal_execute DEFAULT (SYSDATETIME()),
    utilisateur         NVARCHAR(150)      NULL,              -- vide : lecture sans compte
    mode                VARCHAR(10)        NOT NULL,
    requete_id          INT                NULL,              -- vide : requête non enregistrée
    configuration       NVARCHAR(MAX)      NOT NULL,
    statut              VARCHAR(10)        NOT NULL,
    nb_lignes           INT                NULL,
    duree_ms            INT                NULL,
    message             NVARCHAR(400)      NULL,
    CONSTRAINT PK_journal_execution PRIMARY KEY CLUSTERED (execution_id),
    CONSTRAINT CK_journal_execution_statut CHECK (statut IN ('reussie', 'refusee', 'erreur'))
);
GO
-- questions posées en français : ce qui a été écrit, et les mots que le requêteur n'a pas compris
IF COL_LENGTH(N'suivi_requeteur.journal_execution', N'question') IS NULL
    ALTER TABLE suivi_requeteur.journal_execution ADD question NVARCHAR(300) NULL, mots_inconnus NVARCHAR(200) NULL;
GO
CREATE OR ALTER TRIGGER suivi_requeteur.trg_journal_execution_ajout_seul ON suivi_requeteur.journal_execution
INSTEAD OF UPDATE, DELETE
AS
BEGIN
    SET NOCOUNT ON;
    THROW 50001, N'Le journal des exécutions ne se modifie pas et ne s''efface pas.', 1;
END;
GO
