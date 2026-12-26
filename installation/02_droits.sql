/* =====================================================================
   TuniShop · Droits de lecture
   Sarra Abdeljaouad

   Crée un rôle « tunishop_lecture » dans trois bases, limité à ce que lisent les écrans et les rapports.
   Un compte ajouté à ce rôle lit les vues, jamais les tables, et ne peut rien écrire.
   Un second rôle, « tunishop_requeteur », est réservé au compte de l'application. Dans TuniShop_DWH, il ouvre l'éditeur SQL.
   Il enregistre aussi les requêtes du requêteur dans TuniShop_ADMIN. Il ajoute et modifie
   des requêtes, ajoute au journal, et ne supprime rien.
   Rejouable. À jouer dans SSMS, en administrateur, une fois les bases créées.

   Les deux autres comptes ont leurs droits à côté de leur outil :
     service SSAS     06_cubes_ssas/sql/01_vues_olap.sql                          lecture du schéma olap
     Airflow          10_automatisation/airflow_docker/sql/01_droits_airflow.sql   lecture de ce qui est copié
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_DWH;
GO
IF DATABASE_PRINCIPAL_ID(N'tunishop_lecture') IS NULL CREATE ROLE tunishop_lecture AUTHORIZATION dbo;
GRANT SELECT ON SCHEMA::bi  TO tunishop_lecture;
GRANT SELECT ON SCHEMA::app TO tunishop_lecture;
IF SCHEMA_ID(N'requeteur') IS NOT NULL GRANT SELECT ON SCHEMA::requeteur TO tunishop_lecture;
-- éditeur SQL : le compte de l'application peut prendre l'identité requeteur_sql, qui ne lit que le schéma requeteur
IF DATABASE_PRINCIPAL_ID(N'tunishop_requeteur') IS NULL CREATE ROLE tunishop_requeteur AUTHORIZATION dbo;
IF DATABASE_PRINCIPAL_ID(N'requeteur_sql') IS NOT NULL GRANT IMPERSONATE ON USER::requeteur_sql TO tunishop_requeteur;
GO
USE TuniShop_ANALYTICS;
GO
IF DATABASE_PRINCIPAL_ID(N'tunishop_lecture') IS NULL CREATE ROLE tunishop_lecture AUTHORIZATION dbo;
GRANT SELECT ON SCHEMA::courant TO tunishop_lecture;
GRANT SELECT ON SCHEMA::app     TO tunishop_lecture;
GO
USE TuniShop_ADMIN;
GO
IF DATABASE_PRINCIPAL_ID(N'tunishop_lecture') IS NULL CREATE ROLE tunishop_lecture AUTHORIZATION dbo;
GRANT SELECT ON SCHEMA::audit TO tunishop_lecture;
IF DATABASE_PRINCIPAL_ID(N'tunishop_requeteur') IS NULL CREATE ROLE tunishop_requeteur AUTHORIZATION dbo;
IF SCHEMA_ID(N'suivi_requeteur') IS NOT NULL
BEGIN
    GRANT SELECT, INSERT, UPDATE ON OBJECT::suivi_requeteur.requete           TO tunishop_requeteur;
    GRANT SELECT, INSERT         ON OBJECT::suivi_requeteur.journal_execution TO tunishop_requeteur;
END;
GO

/* Donner ces droits à un compte Windows : remplacer DOMAINE\compte, enlever les commentaires, jouer le bloc.

CREATE LOGIN [DOMAINE\compte] FROM WINDOWS;
USE TuniShop_DWH;       CREATE USER [DOMAINE\compte] FOR LOGIN [DOMAINE\compte]; ALTER ROLE tunishop_lecture ADD MEMBER [DOMAINE\compte];
                        ALTER ROLE tunishop_requeteur ADD MEMBER [DOMAINE\compte];      -- le compte de l'application seulement
USE TuniShop_ANALYTICS; CREATE USER [DOMAINE\compte] FOR LOGIN [DOMAINE\compte]; ALTER ROLE tunishop_lecture ADD MEMBER [DOMAINE\compte];
USE TuniShop_ADMIN;     CREATE USER [DOMAINE\compte] FOR LOGIN [DOMAINE\compte]; ALTER ROLE tunishop_lecture ADD MEMBER [DOMAINE\compte];
                        ALTER ROLE tunishop_requeteur ADD MEMBER [DOMAINE\compte];      -- le compte de l'application seulement
*/

-- Bilan : les droits accordés aux comptes de TuniShop. Attendu : SELECT partout, sauf suivi_requeteur (INSERT, et UPDATE sur requete)
-- et IMPERSONATE sur requeteur_sql
SELECT base, compte, droit, objet FROM (
    SELECT N'TuniShop_DWH' AS base, p.name AS compte, d.permission_name AS droit, s.name AS objet
      FROM TuniShop_DWH.sys.database_permissions AS d
      JOIN TuniShop_DWH.sys.database_principals AS p ON p.principal_id = d.grantee_principal_id
      JOIN TuniShop_DWH.sys.schemas AS s ON d.class = 3 AND s.schema_id = d.major_id
    UNION ALL
    SELECT N'TuniShop_DWH', p.name, d.permission_name, N'utilisateur ' + u.name
      FROM TuniShop_DWH.sys.database_permissions AS d
      JOIN TuniShop_DWH.sys.database_principals AS p ON p.principal_id = d.grantee_principal_id
      JOIN TuniShop_DWH.sys.database_principals AS u ON d.class = 4 AND u.principal_id = d.major_id
    UNION ALL
    SELECT N'TuniShop_ANALYTICS', p.name, d.permission_name, s.name
      FROM TuniShop_ANALYTICS.sys.database_permissions AS d
      JOIN TuniShop_ANALYTICS.sys.database_principals AS p ON p.principal_id = d.grantee_principal_id
      JOIN TuniShop_ANALYTICS.sys.schemas AS s ON d.class = 3 AND s.schema_id = d.major_id
    UNION ALL
    SELECT N'TuniShop_ADMIN', p.name, d.permission_name, s.name
      FROM TuniShop_ADMIN.sys.database_permissions AS d
      JOIN TuniShop_ADMIN.sys.database_principals AS p ON p.principal_id = d.grantee_principal_id
      JOIN TuniShop_ADMIN.sys.schemas AS s ON d.class = 3 AND s.schema_id = d.major_id
    UNION ALL
    SELECT N'TuniShop_ADMIN', p.name, d.permission_name, s.name + N'.' + o.name
      FROM TuniShop_ADMIN.sys.database_permissions AS d
      JOIN TuniShop_ADMIN.sys.database_principals AS p ON p.principal_id = d.grantee_principal_id
      JOIN TuniShop_ADMIN.sys.objects AS o ON d.class = 1 AND o.object_id = d.major_id
      JOIN TuniShop_ADMIN.sys.schemas AS s ON s.schema_id = o.schema_id AND s.name = N'suivi_requeteur') AS t
ORDER BY base, compte, objet;
