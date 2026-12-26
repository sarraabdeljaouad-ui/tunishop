/* =====================================================================
   TuniShop · Identité de l'éditeur SQL, dans TuniShop_DWH
   Sarra Abdeljaouad

   L'éditeur SQL du requêteur exécute chaque requête sous l'utilisateur requeteur_sql.
   Il n'a ni connexion ni mot de passe : personne ne peut ouvrir une session avec lui.
   Son seul droit est de lire le schéma requeteur. Ni les tables, ni les autres schémas, ni les autres bases, ni aucune écriture.
   Rejouable. N'écrit aucune donnée.
   À jouer par : python installer.py deployer
   ===================================================================== */
USE [TuniShop_DWH];
GO
IF DATABASE_PRINCIPAL_ID(N'requeteur_sql') IS NULL CREATE USER requeteur_sql WITHOUT LOGIN WITH DEFAULT_SCHEMA = requeteur;
GO
GRANT SELECT ON SCHEMA::requeteur TO requeteur_sql;
GO
