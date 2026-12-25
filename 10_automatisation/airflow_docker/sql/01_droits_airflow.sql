/* =====================================================================
   TuniShop · Compte d'Airflow, en lecture seule
   Sarra Abdeljaouad

   Crée le compte SQL airflow_tunishop, ou change son mot de passe, puis limite ses droits à ce que la copie lit.
   Rejouable. À jouer dans SSMS, en administrateur. Ne jamais enregistrer le fichier avec un vrai mot de passe.
   ===================================================================== */
SET NOCOUNT ON;
DECLARE @mdp NVARCHAR(128) = N'A_REMPLACER';      -- le même que SQLSERVER_MDP dans .env : lettres et chiffres

IF @mdp = N'A_REMPLACER'
BEGIN
    RAISERROR(N'Remplacer d''abord A_REMPLACER par un mot de passe.', 16, 1);
    SET NOEXEC ON;                                -- rien d'autre n'est exécuté
END;

DECLARE @sql NVARCHAR(MAX) = CASE WHEN SUSER_ID(N'airflow_tunishop') IS NULL THEN N'CREATE' ELSE N'ALTER' END
    + N' LOGIN airflow_tunishop WITH PASSWORD = N''' + REPLACE(@mdp, N'''', N'''''') + N''', DEFAULT_DATABASE = master;';
EXEC (@sql);
ALTER LOGIN airflow_tunishop ENABLE;
IF CAST(SERVERPROPERTY('IsIntegratedSecurityOnly') AS INT) = 1
    PRINT N'ATTENTION : le serveur n''accepte que les comptes Windows. Activer le mode mixte, puis redémarrer SQL Server.';
GO

USE TuniShop_DWH;
IF USER_ID(N'airflow_tunishop') IS NULL CREATE USER airflow_tunishop FOR LOGIN airflow_tunishop;
GRANT SELECT ON SCHEMA::dw  TO airflow_tunishop;
GRANT SELECT ON SCHEMA::bi  TO airflow_tunishop;
GRANT SELECT ON SCHEMA::app TO airflow_tunishop;
GRANT SELECT ON SCHEMA::requeteur TO airflow_tunishop;
GO
USE TuniShop_ANALYTICS;
IF USER_ID(N'airflow_tunishop') IS NULL CREATE USER airflow_tunishop FOR LOGIN airflow_tunishop;
GRANT SELECT ON SCHEMA::analyse TO airflow_tunishop;
GRANT SELECT ON SCHEMA::courant TO airflow_tunishop;
GRANT SELECT ON SCHEMA::app     TO airflow_tunishop;
GO
USE TuniShop_ADMIN;
IF USER_ID(N'airflow_tunishop') IS NULL CREATE USER airflow_tunishop FOR LOGIN airflow_tunishop;
GRANT SELECT ON SCHEMA::audit TO airflow_tunishop;
GO
-- Boutique : quatre colonnes de la table des comptes. Ni nom, ni adresse, ni mot de passe.
USE TuniShop_OLTP;
IF USER_ID(N'airflow_tunishop') IS NULL CREATE USER airflow_tunishop FOR LOGIN airflow_tunishop;
GRANT SELECT ON dbo.auth_user (id, is_active, is_staff, is_superuser) TO airflow_tunishop;
GO
USE TuniShop_OLTP_TEST;
IF USER_ID(N'airflow_tunishop') IS NULL CREATE USER airflow_tunishop FOR LOGIN airflow_tunishop;
GRANT SELECT ON dbo.auth_group       TO airflow_tunishop;
GRANT SELECT ON dbo.auth_user_groups TO airflow_tunishop;
GO
-- SQL Server Agent : lire l'historique. Le compte ne peut plus démarrer de job.
USE msdb;
IF USER_ID(N'airflow_tunishop') IS NULL CREATE USER airflow_tunishop FOR LOGIN airflow_tunishop;
IF IS_ROLEMEMBER(N'SQLAgentOperatorRole', N'airflow_tunishop') = 1
    ALTER ROLE SQLAgentOperatorRole DROP MEMBER airflow_tunishop;
GRANT SELECT ON dbo.sysjobs         TO airflow_tunishop;
GRANT SELECT ON dbo.sysjobhistory   TO airflow_tunishop;
GRANT SELECT ON dbo.sysjobsteps     TO airflow_tunishop;
GRANT SELECT ON dbo.sysjobschedules TO airflow_tunishop;
GRANT SELECT ON dbo.sysschedules    TO airflow_tunishop;
GO
SET NOEXEC OFF;
GO
PRINT N'Fin. Si aucun message rouge : compte prêt, en lecture seule.';
GO
