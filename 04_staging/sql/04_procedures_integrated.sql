/* =====================================================================
   TuniShop · Intégration : CLEAN vers INTEGRATED
   23 procédures, plus leur enchaînement. Client maître, rattachements, délais, marges, indicateurs.
   Prérequis : 03_procedures_clean.sql.
   ===================================================================== */
SET NOCOUNT ON;
GO
/* =====================================================================
   PARTIE 2 : CLEAN → INTEGRATED  (base TuniShop_STG_INTEGRATED)  :  chargement INCRÉMENTAL
   Lecture des vues clean.v_* (lignes actives) ; fusion (MERGE) table par table
   dans l'ordre des clés étrangères. En mode « supprimer », les lignes disparues
   sont d'abord marquées puis supprimées en fin de traitement, dans l'ordre inverse.
   ===================================================================== */
USE [TuniShop_STG_INTEGRATED];
GO

/* integ.usp_integrer_calendrier : Calendrier conformé (grain : 1 ligne par jour) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_calendrier
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [date], [annee], [trimestre], [mois], [nom_mois], [semaine_iso], [jour_semaine], [nom_jour], [est_weekend], [est_jour_ferie], [nom_jour_ferie], [est_ramadan], [periode_commerciale], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[calendrier];

    INSERT INTO #nouveau ([date], annee, trimestre, mois, nom_mois, semaine_iso, jour_semaine, nom_jour, est_weekend, est_jour_ferie,
                                  nom_jour_ferie, est_ramadan, periode_commerciale, id_chargement, date_integration)
    SELECT [date], annee, trimestre, mois, nom_mois, semaine_iso, jour_semaine, nom_jour, est_weekend, est_jour_ferie,
           nom_jour_ferie, est_ramadan, periode_commerciale, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_dim_calendrier;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [date], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [annee]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [trimestre]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [mois]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_mois]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [semaine_iso]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [jour_semaine]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_jour]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_weekend]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_jour_ferie]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_jour_ferie]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_ramadan]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [periode_commerciale]), N'∅')));
    MERGE integ.[calendrier] AS c
    USING #nouveau AS n
       ON c.[date] = n.[date]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [annee] = n.[annee], [trimestre] = n.[trimestre], [mois] = n.[mois], [nom_mois] = n.[nom_mois], [semaine_iso] = n.[semaine_iso], [jour_semaine] = n.[jour_semaine], [nom_jour] = n.[nom_jour], [est_weekend] = n.[est_weekend], [est_jour_ferie] = n.[est_jour_ferie], [nom_jour_ferie] = n.[nom_jour_ferie], [est_ramadan] = n.[est_ramadan], [periode_commerciale] = n.[periode_commerciale],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([date], [annee], [trimestre], [mois], [nom_mois], [semaine_iso], [jour_semaine], [nom_jour], [est_weekend], [est_jour_ferie], [nom_jour_ferie], [est_ramadan], [periode_commerciale], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[date], n.[annee], n.[trimestre], n.[mois], n.[nom_mois], n.[semaine_iso], n.[jour_semaine], n.[nom_jour], n.[est_weekend], n.[est_jour_ferie], n.[nom_jour_ferie], n.[est_ramadan], n.[periode_commerciale], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.calendrier',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_geographie : Gouvernorats, régions, zones et entrepôt de rattachement (grain : 1 ligne par gouvernorat) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_geographie
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [gouvernorat_id], [gouvernorat], [region], [zone_livraison], [entrepot_rattachement_id], [nom_entrepot_rattachement], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[geographie];

    INSERT INTO #nouveau (gouvernorat_id, gouvernorat, region, zone_livraison, entrepot_rattachement_id, nom_entrepot_rattachement, id_chargement, date_integration)
    SELECT g.gouvernorat_id, g.gouvernorat, g.region, g.zone_livraison, g.entrepot_rattachement_id, e.nom_entrepot, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_ref_gouvernorats g
    JOIN [TuniShop_STG_CLEAN].clean.v_entrepots e ON e.entrepot_id = g.entrepot_rattachement_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [gouvernorat_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [gouvernorat]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [region]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [zone_livraison]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_rattachement_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_entrepot_rattachement]), N'∅')));
    MERGE integ.[geographie] AS c
    USING #nouveau AS n
       ON c.[gouvernorat_id] = n.[gouvernorat_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [gouvernorat] = n.[gouvernorat], [region] = n.[region], [zone_livraison] = n.[zone_livraison], [entrepot_rattachement_id] = n.[entrepot_rattachement_id], [nom_entrepot_rattachement] = n.[nom_entrepot_rattachement],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([gouvernorat_id], [gouvernorat], [region], [zone_livraison], [entrepot_rattachement_id], [nom_entrepot_rattachement], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[gouvernorat_id], n.[gouvernorat], n.[region], n.[zone_livraison], n.[entrepot_rattachement_id], n.[nom_entrepot_rattachement], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.geographie',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_entrepot : Entrepôts (grain : 1 ligne par entrepôt) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_entrepot
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [entrepot_id], [nom_entrepot], [ville], [gouvernorat_id], [region], [date_ouverture], [surface_m2], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[entrepot];

    INSERT INTO #nouveau (entrepot_id, nom_entrepot, ville, gouvernorat_id, region, date_ouverture, surface_m2, id_chargement, date_integration)
    SELECT e.entrepot_id, e.nom_entrepot, e.ville, e.gouvernorat_id, g.region, e.date_ouverture, e.surface_m2, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_entrepots e
    JOIN [TuniShop_STG_CLEAN].clean.v_ref_gouvernorats g ON g.gouvernorat_id = e.gouvernorat_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_entrepot]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ville]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [gouvernorat_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [region]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_ouverture], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [surface_m2]), N'∅')));
    MERGE integ.[entrepot] AS c
    USING #nouveau AS n
       ON c.[entrepot_id] = n.[entrepot_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [nom_entrepot] = n.[nom_entrepot], [ville] = n.[ville], [gouvernorat_id] = n.[gouvernorat_id], [region] = n.[region], [date_ouverture] = n.[date_ouverture], [surface_m2] = n.[surface_m2],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([entrepot_id], [nom_entrepot], [ville], [gouvernorat_id], [region], [date_ouverture], [surface_m2], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[entrepot_id], n.[nom_entrepot], n.[ville], n.[gouvernorat_id], n.[region], n.[date_ouverture], n.[surface_m2], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.entrepot',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_transporteur : Transporteurs (grain : 1 ligne par transporteur) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_transporteur
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [transporteur_id], [nom_transporteur], [couverture], [cout_base_ht], [ecart_delai_moyen_j], [date_debut_contrat], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[transporteur];

    INSERT INTO #nouveau (transporteur_id, nom_transporteur, couverture, cout_base_ht, ecart_delai_moyen_j, date_debut_contrat, id_chargement, date_integration)
    SELECT transporteur_id, nom_transporteur, couverture, cout_base_ht, ecart_delai_moyen_j, date_debut_contrat, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_transporteurs;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [transporteur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_transporteur]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [couverture]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_base_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ecart_delai_moyen_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_debut_contrat], 121), N'∅')));
    MERGE integ.[transporteur] AS c
    USING #nouveau AS n
       ON c.[transporteur_id] = n.[transporteur_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [nom_transporteur] = n.[nom_transporteur], [couverture] = n.[couverture], [cout_base_ht] = n.[cout_base_ht], [ecart_delai_moyen_j] = n.[ecart_delai_moyen_j], [date_debut_contrat] = n.[date_debut_contrat],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([transporteur_id], [nom_transporteur], [couverture], [cout_base_ht], [ecart_delai_moyen_j], [date_debut_contrat], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[transporteur_id], n.[nom_transporteur], n.[couverture], n.[cout_base_ht], n.[ecart_delai_moyen_j], n.[date_debut_contrat], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.transporteur',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_fournisseur : Fournisseurs (grain : 1 ligne par fournisseur) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_fournisseur
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [fournisseur_id], [nom_fournisseur], [pays], [est_local], [delai_appro_moyen_j], [conditions_paiement], [fiabilite_livraison], [email_contact], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[fournisseur];

    INSERT INTO #nouveau (fournisseur_id, nom_fournisseur, pays, est_local, delai_appro_moyen_j, conditions_paiement, fiabilite_livraison, email_contact, id_chargement, date_integration)
    SELECT fournisseur_id, nom_fournisseur, pays, CASE WHEN pays = N'Tunisie' THEN 1 ELSE 0 END, delai_appro_moyen_j, conditions_paiement,
           fiabilite_livraison, LOWER(email_contact), @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_fournisseurs;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [fournisseur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_fournisseur]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [pays]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_local]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [delai_appro_moyen_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [conditions_paiement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [fiabilite_livraison]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [email_contact]), N'∅')));
    MERGE integ.[fournisseur] AS c
    USING #nouveau AS n
       ON c.[fournisseur_id] = n.[fournisseur_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [nom_fournisseur] = n.[nom_fournisseur], [pays] = n.[pays], [est_local] = n.[est_local], [delai_appro_moyen_j] = n.[delai_appro_moyen_j], [conditions_paiement] = n.[conditions_paiement], [fiabilite_livraison] = n.[fiabilite_livraison], [email_contact] = n.[email_contact],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([fournisseur_id], [nom_fournisseur], [pays], [est_local], [delai_appro_moyen_j], [conditions_paiement], [fiabilite_livraison], [email_contact], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[fournisseur_id], n.[nom_fournisseur], n.[pays], n.[est_local], n.[delai_appro_moyen_j], n.[conditions_paiement], n.[fiabilite_livraison], n.[email_contact], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.fournisseur',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_coupon : Coupons (grain : 1 ligne par code) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_coupon
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [code_coupon], [type_remise], [valeur], [montant_min_ttc], [plafond_remise_ttc], [date_debut], [date_fin], [campagne_id], [reserve_premiere_commande], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[coupon];

    INSERT INTO #nouveau (code_coupon, type_remise, valeur, montant_min_ttc, plafond_remise_ttc, date_debut, date_fin, campagne_id, reserve_premiere_commande, id_chargement, date_integration)
    SELECT code_coupon, type_remise, valeur, montant_min_ttc, plafond_remise_ttc, date_debut, date_fin, NULL /* renseigné après integ.v_campagne */, reserve_premiere_commande, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_coupons;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [code_coupon]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [type_remise]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [valeur]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_min_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [plafond_remise_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_debut], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_fin], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [campagne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [reserve_premiere_commande]), N'∅')));
    MERGE integ.[coupon] AS c
    USING #nouveau AS n
       ON c.[code_coupon] = n.[code_coupon]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [type_remise] = n.[type_remise], [valeur] = n.[valeur], [montant_min_ttc] = n.[montant_min_ttc], [plafond_remise_ttc] = n.[plafond_remise_ttc], [date_debut] = n.[date_debut], [date_fin] = n.[date_fin], [campagne_id] = n.[campagne_id], [reserve_premiere_commande] = n.[reserve_premiere_commande],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([code_coupon], [type_remise], [valeur], [montant_min_ttc], [plafond_remise_ttc], [date_debut], [date_fin], [campagne_id], [reserve_premiere_commande], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[code_coupon], n.[type_remise], n.[valeur], n.[montant_min_ttc], n.[plafond_remise_ttc], n.[date_debut], n.[date_fin], n.[campagne_id], n.[reserve_premiere_commande], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.coupon',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_campagne : Campagnes marketing (grain : 1 ligne par campagne) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_campagne
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [campagne_id], [nom_campagne], [canal], [type_canal], [objectif], [theme], [categorie_ciblee_id], [code_coupon], [date_debut], [date_fin], [duree_jours], [budget_ht], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[campagne];

    INSERT INTO #nouveau (campagne_id, nom_campagne, canal, type_canal, objectif, theme, categorie_ciblee_id, code_coupon, date_debut, date_fin, duree_jours, budget_ht, id_chargement, date_integration)
    SELECT c.campagne_id, c.nom_campagne, c.canal,
           CASE WHEN c.canal IN ('emailing','sms') THEN 'owned' ELSE 'payant' END,
           c.objectif, c.theme, c.categorie_ciblee_id,
           CASE WHEN EXISTS (SELECT 1 FROM integ.v_coupon k WHERE k.code_coupon = c.code_coupon) THEN c.code_coupon END,
           c.date_debut, c.date_fin, DATEDIFF(DAY, c.date_debut, c.date_fin) + 1, c.budget_ht, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_campagnes_marketing c;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [campagne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_campagne]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [canal]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [type_canal]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [objectif]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [theme]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [categorie_ciblee_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [code_coupon]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_debut], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_fin], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [duree_jours]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [budget_ht]), N'∅')));
    MERGE integ.[campagne] AS c
    USING #nouveau AS n
       ON c.[campagne_id] = n.[campagne_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [nom_campagne] = n.[nom_campagne], [canal] = n.[canal], [type_canal] = n.[type_canal], [objectif] = n.[objectif], [theme] = n.[theme], [categorie_ciblee_id] = n.[categorie_ciblee_id], [code_coupon] = n.[code_coupon], [date_debut] = n.[date_debut], [date_fin] = n.[date_fin], [duree_jours] = n.[duree_jours], [budget_ht] = n.[budget_ht],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([campagne_id], [nom_campagne], [canal], [type_canal], [objectif], [theme], [categorie_ciblee_id], [code_coupon], [date_debut], [date_fin], [duree_jours], [budget_ht], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[campagne_id], n.[nom_campagne], n.[canal], n.[type_canal], n.[objectif], n.[theme], n.[categorie_ciblee_id], n.[code_coupon], n.[date_debut], n.[date_fin], n.[duree_jours], n.[budget_ht], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    -- Rattachement retour coupon → campagne (FK circulaire résolue en deux temps)
    UPDATE k SET campagne_id = s.campagne_id
    FROM integ.v_coupon k
    JOIN [TuniShop_STG_CLEAN].clean.v_coupons s ON s.code_coupon = k.code_coupon
    WHERE EXISTS (SELECT 1 FROM integ.v_campagne c WHERE c.campagne_id = s.campagne_id);
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.campagne',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_client_correspondance : Table de correspondance identifiant source → client maître (résolution d'identité) (grain : 1 ligne par client_id source) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_client_correspondance
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [client_id_source], [client_id_maitre], [methode_rapprochement], [est_doublon], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[client_correspondance];

    -- QR27 : paires de particuliers de même prénom + nom, même téléphone normalisé,
    --        et même date de naissance (ou absente d'un côté). Maître = identifiant hors plage CLI9xxxxx, sinon le plus petit.
    ;WITH c AS (
        SELECT client_id, prenom, nom, date_naissance, telephone,
               CASE WHEN client_id LIKE 'CLI9[0-9][0-9][0-9][0-9][0-9]' THEN 1 ELSE 0 END AS est_plage_suspecte
        FROM [TuniShop_STG_CLEAN].clean.v_clients
        WHERE type_client = 'particulier' AND telephone IS NOT NULL
    ), paires AS (
        SELECT a.client_id AS id_a, b.client_id AS id_b, a.est_plage_suspecte AS sus_a, b.est_plage_suspecte AS sus_b
        FROM c a
        JOIN c b ON b.prenom = a.prenom AND b.nom = a.nom AND b.telephone = a.telephone AND a.client_id < b.client_id
               AND (a.date_naissance = b.date_naissance OR a.date_naissance IS NULL OR b.date_naissance IS NULL)
    ), doublons AS (
        SELECT CASE WHEN sus_a <= sus_b THEN id_b ELSE id_a END AS doublon,
               CASE WHEN sus_a <= sus_b THEN id_a ELSE id_b END AS maitre
        FROM paires
    ), d1 AS (   -- un doublon n'est rattaché qu'à un seul maître (le plus petit)
        SELECT doublon, MIN(maitre) AS maitre FROM doublons GROUP BY doublon
    )
    INSERT INTO #nouveau (client_id_source, client_id_maitre, methode_rapprochement, est_doublon, id_chargement, date_integration)
    SELECT s.client_id,
           COALESCE(d1.maitre, s.client_id),
           CASE WHEN d1.maitre IS NULL THEN 'identite' ELSE 'prenom_nom_telephone' END,
           CASE WHEN d1.maitre IS NULL THEN 0 ELSE 1 END,
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_clients s
    LEFT JOIN d1 ON d1.doublon = s.client_id
    -- un maître ne peut pas être lui-même doublon d'un autre (chaîne) : contrôle Q-06
    ;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [client_id_source]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [client_id_maitre]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [methode_rapprochement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_doublon]), N'∅')));
    MERGE integ.[client_correspondance] AS c
    USING #nouveau AS n
       ON c.[client_id_source] = n.[client_id_source]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [client_id_maitre] = n.[client_id_maitre], [methode_rapprochement] = n.[methode_rapprochement], [est_doublon] = n.[est_doublon],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([client_id_source], [client_id_maitre], [methode_rapprochement], [est_doublon], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[client_id_source], n.[client_id_maitre], n.[methode_rapprochement], n.[est_doublon], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'client', client_id_source, N'client_id', client_id_source, 'QR27', 'SIGNALEMENT', CONCAT(N'Doublon fusionné dans ', client_id_maitre)
    FROM integ.v_client_correspondance WHERE est_doublon = 1;
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.client_correspondance',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_client : Clients maîtres dédoublonnés et enrichis (grain : 1 ligne par client maître) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_client
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [client_id], [type_client], [prenom], [nom], [nom_complet], [genre], [genre_impute], [date_naissance], [raison_sociale], [matricule_fiscal], [email], [telephone], [gouvernorat_id], [ville], [date_inscription], [canal_inscription], [campagne_acquisition_id], [opt_in_email], [opt_in_sms], [segment_fidelite], [tranche_age], [nb_identifiants_fusionnes], [date_premiere_commande], [date_derniere_commande], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[client];

    ;WITH m AS (   -- attributs du maître, complétés par ceux du doublon (survivance)
        SELECT cc.client_id_maitre AS client_id,
               MAX(CASE WHEN cc.est_doublon = 0 THEN s.email END)     AS email_m,  MAX(CASE WHEN cc.est_doublon = 1 THEN s.email END)     AS email_d,
               MAX(CASE WHEN cc.est_doublon = 0 THEN s.telephone END) AS tel_m,    MAX(CASE WHEN cc.est_doublon = 1 THEN s.telephone END) AS tel_d,
               COUNT(*) AS nb_ids
        FROM integ.v_client_correspondance cc
        JOIN [TuniShop_STG_CLEAN].clean.v_clients s ON s.client_id = cc.client_id_source
        GROUP BY cc.client_id_maitre
    ), cmd AS (
        SELECT cc.client_id_maitre AS client_id, MIN(o.date_commande) AS premiere, MAX(o.date_commande) AS derniere
        FROM [TuniShop_STG_CLEAN].clean.v_commandes o JOIN integ.v_client_correspondance cc ON cc.client_id_source = o.client_id
        GROUP BY cc.client_id_maitre
    )
    INSERT INTO #nouveau (client_id, type_client, prenom, nom, nom_complet, genre, genre_impute, date_naissance, raison_sociale, matricule_fiscal,
                              email, telephone, gouvernorat_id, ville, date_inscription, canal_inscription, campagne_acquisition_id, opt_in_email,
                              opt_in_sms, segment_fidelite, tranche_age, nb_identifiants_fusionnes, date_premiere_commande, date_derniere_commande,
                              id_chargement, date_integration)
    SELECT s.client_id, s.type_client, s.prenom, s.nom,
           COALESCE(s.raison_sociale, CONCAT(s.prenom, N' ', s.nom)),
           s.genre, s.genre_impute, s.date_naissance, s.raison_sociale, s.matricule_fiscal,
           COALESCE(m.email_m, m.email_d), COALESCE(m.tel_m, m.tel_d),
           s.gouvernorat_id, s.ville, s.date_inscription, s.canal_inscription,
           CASE WHEN EXISTS (SELECT 1 FROM integ.v_campagne k WHERE k.campagne_id = s.campagne_acquisition_id) THEN s.campagne_acquisition_id END,
           s.opt_in_email, s.opt_in_sms, s.segment_fidelite,
           CASE WHEN s.date_naissance IS NULL THEN NULL
                ELSE CASE WHEN a.age < 25 THEN '<25' WHEN a.age < 35 THEN '25-34' WHEN a.age < 45 THEN '35-44'
                          WHEN a.age < 55 THEN '45-54' WHEN a.age < 65 THEN '55-64' ELSE '65+' END END,
           m.nb_ids, cmd.premiere, cmd.derniere, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_clients s
    JOIN m ON m.client_id = s.client_id
    LEFT JOIN cmd ON cmd.client_id = s.client_id
    CROSS APPLY (SELECT DATEDIFF(YEAR, s.date_naissance, '2025-12-31')
                        - CASE WHEN DATEADD(YEAR, DATEDIFF(YEAR, s.date_naissance, '2025-12-31'), s.date_naissance) > '2025-12-31' THEN 1 ELSE 0 END AS age) a;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [client_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [type_client]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prenom]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_complet]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [genre]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [genre_impute]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_naissance], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [raison_sociale]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [matricule_fiscal]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [email]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [telephone]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [gouvernorat_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ville]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_inscription], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [canal_inscription]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [campagne_acquisition_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [opt_in_email]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [opt_in_sms]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [segment_fidelite]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [tranche_age]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nb_identifiants_fusionnes]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_premiere_commande], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_derniere_commande], 121), N'∅')));
    MERGE integ.[client] AS c
    USING #nouveau AS n
       ON c.[client_id] = n.[client_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [type_client] = n.[type_client], [prenom] = n.[prenom], [nom] = n.[nom], [nom_complet] = n.[nom_complet], [genre] = n.[genre], [genre_impute] = n.[genre_impute], [date_naissance] = n.[date_naissance], [raison_sociale] = n.[raison_sociale], [matricule_fiscal] = n.[matricule_fiscal], [email] = n.[email], [telephone] = n.[telephone], [gouvernorat_id] = n.[gouvernorat_id], [ville] = n.[ville], [date_inscription] = n.[date_inscription], [canal_inscription] = n.[canal_inscription], [campagne_acquisition_id] = n.[campagne_acquisition_id], [opt_in_email] = n.[opt_in_email], [opt_in_sms] = n.[opt_in_sms], [segment_fidelite] = n.[segment_fidelite], [tranche_age] = n.[tranche_age], [nb_identifiants_fusionnes] = n.[nb_identifiants_fusionnes], [date_premiere_commande] = n.[date_premiere_commande], [date_derniere_commande] = n.[date_derniere_commande],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([client_id], [type_client], [prenom], [nom], [nom_complet], [genre], [genre_impute], [date_naissance], [raison_sociale], [matricule_fiscal], [email], [telephone], [gouvernorat_id], [ville], [date_inscription], [canal_inscription], [campagne_acquisition_id], [opt_in_email], [opt_in_sms], [segment_fidelite], [tranche_age], [nb_identifiants_fusionnes], [date_premiere_commande], [date_derniere_commande], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[client_id], n.[type_client], n.[prenom], n.[nom], n.[nom_complet], n.[genre], n.[genre_impute], n.[date_naissance], n.[raison_sociale], n.[matricule_fiscal], n.[email], n.[telephone], n.[gouvernorat_id], n.[ville], n.[date_inscription], n.[canal_inscription], n.[campagne_acquisition_id], n.[opt_in_email], n.[opt_in_sms], n.[segment_fidelite], n.[tranche_age], n.[nb_identifiants_fusionnes], n.[date_premiere_commande], n.[date_derniere_commande], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    -- QR38 : date d'inscription future résiduelle
    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'client', client_id, N'date_inscription', CONVERT(NVARCHAR(30), date_inscription, 120), 'QR38', 'SIGNALEMENT', N'Date d''inscription postérieure au chargement'
    FROM integ.v_client WHERE date_inscription > SYSDATETIME();
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.client',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_produit : Produits conformés avec leur catégorie (grain : 1 ligne par produit) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_produit
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [produit_id], [sku], [nom_produit], [marque], [categorie_id], [categorie], [sous_categorie], [taux_retour_cible], [marge_brute_cible], [fournisseur_id], [taux_tva], [poids_kg], [date_lancement], [date_arret], [statut_produit], [prix_catalogue_ttc_actuel], [cout_achat_unitaire_ht_actuel], [gamme_prix], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[produit];

    INSERT INTO #nouveau (produit_id, sku, nom_produit, marque, categorie_id, categorie, sous_categorie, taux_retour_cible, marge_brute_cible, fournisseur_id,
                               taux_tva, poids_kg, date_lancement, date_arret, statut_produit, prix_catalogue_ttc_actuel, cout_achat_unitaire_ht_actuel, gamme_prix,
                               id_chargement, date_integration)
    SELECT p.produit_id, p.sku, p.nom_produit, p.marque, p.categorie_id, c.categorie, c.sous_categorie, c.taux_retour_cible, c.marge_brute_cible, p.fournisseur_id,
           p.taux_tva, p.poids_kg, p.date_lancement, p.date_arret, p.statut_produit, p.prix_catalogue_ttc_actuel, p.cout_achat_unitaire_ht_actuel,
           CASE WHEN p.prix_catalogue_ttc_actuel < 50 THEN 'entree' WHEN p.prix_catalogue_ttc_actuel < 200 THEN 'moyenne'
                WHEN p.prix_catalogue_ttc_actuel < 1000 THEN 'haute' ELSE 'premium' END,
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_produits p
    JOIN [TuniShop_STG_CLEAN].clean.v_categories c ON c.categorie_id = p.categorie_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [sku]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nom_produit]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [marque]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [categorie_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [categorie]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [sous_categorie]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [taux_retour_cible]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [marge_brute_cible]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [fournisseur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [taux_tva]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [poids_kg]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_lancement], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_arret], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [statut_produit]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prix_catalogue_ttc_actuel]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_achat_unitaire_ht_actuel]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [gamme_prix]), N'∅')));
    MERGE integ.[produit] AS c
    USING #nouveau AS n
       ON c.[produit_id] = n.[produit_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [sku] = n.[sku], [nom_produit] = n.[nom_produit], [marque] = n.[marque], [categorie_id] = n.[categorie_id], [categorie] = n.[categorie], [sous_categorie] = n.[sous_categorie], [taux_retour_cible] = n.[taux_retour_cible], [marge_brute_cible] = n.[marge_brute_cible], [fournisseur_id] = n.[fournisseur_id], [taux_tva] = n.[taux_tva], [poids_kg] = n.[poids_kg], [date_lancement] = n.[date_lancement], [date_arret] = n.[date_arret], [statut_produit] = n.[statut_produit], [prix_catalogue_ttc_actuel] = n.[prix_catalogue_ttc_actuel], [cout_achat_unitaire_ht_actuel] = n.[cout_achat_unitaire_ht_actuel], [gamme_prix] = n.[gamme_prix],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([produit_id], [sku], [nom_produit], [marque], [categorie_id], [categorie], [sous_categorie], [taux_retour_cible], [marge_brute_cible], [fournisseur_id], [taux_tva], [poids_kg], [date_lancement], [date_arret], [statut_produit], [prix_catalogue_ttc_actuel], [cout_achat_unitaire_ht_actuel], [gamme_prix], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[produit_id], n.[sku], n.[nom_produit], n.[marque], n.[categorie_id], n.[categorie], n.[sous_categorie], n.[taux_retour_cible], n.[marge_brute_cible], n.[fournisseur_id], n.[taux_tva], n.[poids_kg], n.[date_lancement], n.[date_arret], n.[statut_produit], n.[prix_catalogue_ttc_actuel], n.[cout_achat_unitaire_ht_actuel], n.[gamme_prix], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'produit', p.produit_id, N'categorie_id', p.categorie_id, 'QR16', 'REJET', N'Catégorie inconnue : produit exclu'
    FROM [TuniShop_STG_CLEAN].clean.v_produits p WHERE NOT EXISTS (SELECT 1 FROM [TuniShop_STG_CLEAN].clean.v_categories c WHERE c.categorie_id = p.categorie_id);
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.produit',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_produit_version_prix : Versions de prix datées (préparation SCD2) (grain : 1 ligne par produit et période de prix) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_produit_version_prix
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [prix_id], [produit_id], [date_debut], [date_fin], [prix_catalogue_ttc], [prix_catalogue_ht], [cout_achat_unitaire_ht], [taux_marge_theorique], [num_version], [est_prix_actuel], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[produit_version_prix];

    INSERT INTO #nouveau (prix_id, produit_id, date_debut, date_fin, prix_catalogue_ttc, prix_catalogue_ht, cout_achat_unitaire_ht,
                                            taux_marge_theorique, num_version, est_prix_actuel, id_chargement, date_integration)
    SELECT h.prix_id, h.produit_id, h.date_debut, h.date_fin, h.prix_catalogue_ttc,
           ROUND(h.prix_catalogue_ttc / (1 + p.taux_tva / 100.0), 3), h.cout_achat_unitaire_ht,
           ROUND((h.prix_catalogue_ttc / (1 + p.taux_tva / 100.0) - h.cout_achat_unitaire_ht) / NULLIF(h.prix_catalogue_ttc / (1 + p.taux_tva / 100.0), 0), 4),
           ROW_NUMBER() OVER (PARTITION BY h.produit_id ORDER BY h.date_debut),
           CASE WHEN h.date_fin = MAX(h.date_fin) OVER (PARTITION BY h.produit_id) THEN 1 ELSE 0 END,   -- QR40
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_produits_prix_historique h
    JOIN integ.v_produit p ON p.produit_id = h.produit_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [prix_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_debut], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_fin], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prix_catalogue_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prix_catalogue_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_achat_unitaire_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [taux_marge_theorique]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [num_version]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_prix_actuel]), N'∅')));
    MERGE integ.[produit_version_prix] AS c
    USING #nouveau AS n
       ON c.[prix_id] = n.[prix_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [produit_id] = n.[produit_id], [date_debut] = n.[date_debut], [date_fin] = n.[date_fin], [prix_catalogue_ttc] = n.[prix_catalogue_ttc], [prix_catalogue_ht] = n.[prix_catalogue_ht], [cout_achat_unitaire_ht] = n.[cout_achat_unitaire_ht], [taux_marge_theorique] = n.[taux_marge_theorique], [num_version] = n.[num_version], [est_prix_actuel] = n.[est_prix_actuel],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([prix_id], [produit_id], [date_debut], [date_fin], [prix_catalogue_ttc], [prix_catalogue_ht], [cout_achat_unitaire_ht], [taux_marge_theorique], [num_version], [est_prix_actuel], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[prix_id], n.[produit_id], n.[date_debut], n.[date_fin], n.[prix_catalogue_ttc], n.[prix_catalogue_ht], n.[cout_achat_unitaire_ht], n.[taux_marge_theorique], n.[num_version], n.[est_prix_actuel], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.produit_version_prix',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_depense_marketing : Dépenses et performances quotidiennes rattachées (grain : 1 ligne par campagne et jour) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_depense_marketing
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [depense_id], [campagne_id], [campagne_id_source], [date], [canal], [depense_ht], [impressions], [clics], [commandes_attribuees], [nouveaux_clients_attribues], [ca_attribue_ttc], [est_rattachement_corrige], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[depense_marketing];

    ;WITH res AS (   -- QR25 : résolution des campagnes orphelines par canal + date
        SELECT d.depense_id,
               CASE WHEN EXISTS (SELECT 1 FROM integ.v_campagne c WHERE c.campagne_id = d.campagne_id) THEN d.campagne_id
                    ELSE (SELECT CASE WHEN COUNT(*) = 1 THEN MIN(c.campagne_id) END
                          FROM integ.v_campagne c
                          WHERE c.canal = d.canal AND d.[date] BETWEEN c.date_debut AND c.date_fin) END AS campagne_resolue
        FROM [TuniShop_STG_CLEAN].clean.v_marketing_depenses_quotidiennes d
    )
    INSERT INTO #nouveau (depense_id, campagne_id, campagne_id_source, [date], canal, depense_ht, impressions, clics, commandes_attribuees,
                                         nouveaux_clients_attribues, ca_attribue_ttc, est_rattachement_corrige, id_chargement, date_integration)
    SELECT d.depense_id, r.campagne_resolue, d.campagne_id, d.[date], d.canal, d.depense_ht, d.impressions, d.clics, d.commandes_attribuees,
           d.nouveaux_clients_attribues, d.ca_attribue_ttc,
           CASE WHEN r.campagne_resolue IS NOT NULL AND r.campagne_resolue <> d.campagne_id THEN 1 ELSE 0 END,
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_marketing_depenses_quotidiennes d
    JOIN res r ON r.depense_id = d.depense_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [depense_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [campagne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [campagne_id_source]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [canal]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [depense_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [impressions]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [clics]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commandes_attribuees]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nouveaux_clients_attribues]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ca_attribue_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_rattachement_corrige]), N'∅')));
    MERGE integ.[depense_marketing] AS c
    USING #nouveau AS n
       ON c.[depense_id] = n.[depense_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [campagne_id] = n.[campagne_id], [campagne_id_source] = n.[campagne_id_source], [date] = n.[date], [canal] = n.[canal], [depense_ht] = n.[depense_ht], [impressions] = n.[impressions], [clics] = n.[clics], [commandes_attribuees] = n.[commandes_attribuees], [nouveaux_clients_attribues] = n.[nouveaux_clients_attribues], [ca_attribue_ttc] = n.[ca_attribue_ttc], [est_rattachement_corrige] = n.[est_rattachement_corrige],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([depense_id], [campagne_id], [campagne_id_source], [date], [canal], [depense_ht], [impressions], [clics], [commandes_attribuees], [nouveaux_clients_attribues], [ca_attribue_ttc], [est_rattachement_corrige], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[depense_id], n.[campagne_id], n.[campagne_id_source], n.[date], n.[canal], n.[depense_ht], n.[impressions], n.[clics], n.[commandes_attribuees], n.[nouveaux_clients_attribues], n.[ca_attribue_ttc], n.[est_rattachement_corrige], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'depense_marketing', depense_id, N'campagne_id', campagne_id_source, 'QR25', 'SIGNALEMENT',
           CASE WHEN campagne_id IS NULL THEN N'Campagne inconnue, rattachement ambigu : membre inconnu' ELSE CONCAT(N'Campagne corrigée en ', campagne_id) END
    FROM integ.v_depense_marketing WHERE campagne_id IS NULL OR est_rattachement_corrige = 1;
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.depense_marketing',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_commande : Commandes conformées (client maître, intégrité, indicateurs) (grain : 1 ligne par commande) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_commande
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [commande_id], [client_id], [client_id_source], [date_commande], [canal], [appareil], [gouvernorat_livraison_id], [ville_livraison], [entrepot_id], [campagne_id], [code_coupon], [mode_paiement], [nb_lignes], [nb_articles], [sous_total_ttc], [sous_total_ht], [remise_coupon_ttc], [frais_livraison_ttc], [montant_total_ttc], [cout_achat_total_ht], [statut_commande], [motif_annulation], [date_annulation], [est_premiere_commande], [est_ca_reconnu], [est_client_orphelin], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[commande];

    ;WITH l AS (
        SELECT commande_id, COUNT(*) AS nb_lignes, SUM(quantite) AS nb_articles, SUM(montant_ligne_ttc) AS st_ttc,
               SUM(montant_ligne_ht) AS st_ht, SUM(quantite * cout_achat_unitaire_ht) AS cout
        FROM [TuniShop_STG_CLEAN].clean.v_lignes_commande GROUP BY commande_id
    )
    INSERT INTO #nouveau (commande_id, client_id, client_id_source, date_commande, canal, appareil, gouvernorat_livraison_id, ville_livraison, entrepot_id,
                                campagne_id, code_coupon, mode_paiement, nb_lignes, nb_articles, sous_total_ttc, sous_total_ht, remise_coupon_ttc,
                                frais_livraison_ttc, montant_total_ttc, cout_achat_total_ht, statut_commande, motif_annulation, date_annulation,
                                est_premiere_commande, est_ca_reconnu, est_client_orphelin, id_chargement, date_integration)
    SELECT o.commande_id, cc.client_id_maitre, o.client_id, o.date_commande, o.canal, o.appareil, o.gouvernorat_livraison_id, o.ville_livraison,
           o.entrepot_id,
           CASE WHEN EXISTS (SELECT 1 FROM integ.v_campagne k WHERE k.campagne_id = o.campagne_id) THEN o.campagne_id END,
           CASE WHEN EXISTS (SELECT 1 FROM integ.v_coupon k WHERE k.code_coupon = o.code_coupon) THEN o.code_coupon END,
           o.mode_paiement,
           COALESCE(l.nb_lignes, o.nb_lignes), COALESCE(l.nb_articles, o.nb_articles),                        -- QR41
           COALESCE(l.st_ttc, o.sous_total_ttc), COALESCE(l.st_ht, 0),
           o.remise_coupon_ttc, o.frais_livraison_ttc,
           COALESCE(l.st_ttc, o.sous_total_ttc) - o.remise_coupon_ttc + o.frais_livraison_ttc,
           COALESCE(l.cout, 0),
           o.statut_commande, o.motif_annulation, o.date_annulation, o.est_premiere_commande,
           CASE WHEN o.statut_commande IN ('livree','partiellement_retournee','retournee') THEN 1 ELSE 0 END,   -- même règle que l'entrepôt : une commande expédiée n'est pas encore du CA
           CASE WHEN cc.client_id_maitre IS NULL THEN 1 ELSE 0 END,                                         -- QR23
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_commandes o
    LEFT JOIN integ.v_client_correspondance cc ON cc.client_id_source = o.client_id
    LEFT JOIN l ON l.commande_id = o.commande_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [client_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [client_id_source]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_commande], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [canal]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [appareil]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [gouvernorat_livraison_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ville_livraison]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [campagne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [code_coupon]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [mode_paiement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nb_lignes]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nb_articles]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [sous_total_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [sous_total_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [remise_coupon_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [frais_livraison_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_total_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_achat_total_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [statut_commande]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [motif_annulation]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_annulation], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_premiere_commande]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_ca_reconnu]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_client_orphelin]), N'∅')));
    MERGE integ.[commande] AS c
    USING #nouveau AS n
       ON c.[commande_id] = n.[commande_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [client_id] = n.[client_id], [client_id_source] = n.[client_id_source], [date_commande] = n.[date_commande], [canal] = n.[canal], [appareil] = n.[appareil], [gouvernorat_livraison_id] = n.[gouvernorat_livraison_id], [ville_livraison] = n.[ville_livraison], [entrepot_id] = n.[entrepot_id], [campagne_id] = n.[campagne_id], [code_coupon] = n.[code_coupon], [mode_paiement] = n.[mode_paiement], [nb_lignes] = n.[nb_lignes], [nb_articles] = n.[nb_articles], [sous_total_ttc] = n.[sous_total_ttc], [sous_total_ht] = n.[sous_total_ht], [remise_coupon_ttc] = n.[remise_coupon_ttc], [frais_livraison_ttc] = n.[frais_livraison_ttc], [montant_total_ttc] = n.[montant_total_ttc], [cout_achat_total_ht] = n.[cout_achat_total_ht], [statut_commande] = n.[statut_commande], [motif_annulation] = n.[motif_annulation], [date_annulation] = n.[date_annulation], [est_premiere_commande] = n.[est_premiere_commande], [est_ca_reconnu] = n.[est_ca_reconnu], [est_client_orphelin] = n.[est_client_orphelin],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([commande_id], [client_id], [client_id_source], [date_commande], [canal], [appareil], [gouvernorat_livraison_id], [ville_livraison], [entrepot_id], [campagne_id], [code_coupon], [mode_paiement], [nb_lignes], [nb_articles], [sous_total_ttc], [sous_total_ht], [remise_coupon_ttc], [frais_livraison_ttc], [montant_total_ttc], [cout_achat_total_ht], [statut_commande], [motif_annulation], [date_annulation], [est_premiere_commande], [est_ca_reconnu], [est_client_orphelin], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[commande_id], n.[client_id], n.[client_id_source], n.[date_commande], n.[canal], n.[appareil], n.[gouvernorat_livraison_id], n.[ville_livraison], n.[entrepot_id], n.[campagne_id], n.[code_coupon], n.[mode_paiement], n.[nb_lignes], n.[nb_articles], n.[sous_total_ttc], n.[sous_total_ht], n.[remise_coupon_ttc], n.[frais_livraison_ttc], n.[montant_total_ttc], n.[cout_achat_total_ht], n.[statut_commande], n.[motif_annulation], n.[date_annulation], n.[est_premiere_commande], n.[est_ca_reconnu], n.[est_client_orphelin], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'commande', commande_id, N'client_id', client_id_source, 'QR23', 'SIGNALEMENT', N'Client inconnu : membre inconnu en DWH'
    FROM integ.v_commande WHERE est_client_orphelin = 1
    UNION ALL
    SELECT @id_chargement, N'commande', o.commande_id, N'sous_total_ttc', CONVERT(NVARCHAR(30), o.sous_total_ttc), 'QR41', 'SIGNALEMENT', N'En-tête recalculé depuis les lignes'
    FROM [TuniShop_STG_CLEAN].clean.v_commandes o JOIN integ.v_commande i ON i.commande_id = o.commande_id
    WHERE ABS(o.sous_total_ttc - i.sous_total_ttc) > 0.01 OR o.nb_lignes <> i.nb_lignes OR o.nb_articles <> i.nb_articles;
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.commande',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_ligne_commande : Lignes de commande conformées avec marge (grain : 1 ligne par ligne de commande) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_ligne_commande
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [ligne_id], [commande_id], [num_ligne], [produit_id], [produit_id_source], [quantite], [prix_catalogue_ttc], [remise_promo_unitaire_ttc], [prix_unitaire_ttc], [taux_tva], [montant_ligne_ttc], [montant_ligne_ht], [montant_tva], [montant_remise_promo_ttc], [cout_achat_unitaire_ht], [cout_achat_total_ht], [marge_brute_ht], [est_produit_orphelin], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[ligne_commande];

    INSERT INTO #nouveau (ligne_id, commande_id, num_ligne, produit_id, produit_id_source, quantite, prix_catalogue_ttc, remise_promo_unitaire_ttc,
                                      prix_unitaire_ttc, taux_tva, montant_ligne_ttc, montant_ligne_ht, montant_tva, montant_remise_promo_ttc,
                                      cout_achat_unitaire_ht, cout_achat_total_ht, marge_brute_ht, est_produit_orphelin, id_chargement, date_integration)
    SELECT l.ligne_id, l.commande_id, l.num_ligne, p.produit_id, l.produit_id, l.quantite, l.prix_catalogue_ttc, l.remise_promo_unitaire_ttc,
           l.prix_unitaire_ttc, l.taux_tva, l.montant_ligne_ttc, l.montant_ligne_ht, l.montant_tva, l.quantite * l.remise_promo_unitaire_ttc,
           l.cout_achat_unitaire_ht, l.quantite * l.cout_achat_unitaire_ht, l.montant_ligne_ht - l.quantite * l.cout_achat_unitaire_ht,
           CASE WHEN p.produit_id IS NULL THEN 1 ELSE 0 END,                                                 -- QR24
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_lignes_commande l
    JOIN integ.v_commande c ON c.commande_id = l.commande_id
    LEFT JOIN integ.v_produit p ON p.produit_id = l.produit_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [ligne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [num_ligne]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id_source]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [quantite]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prix_catalogue_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [remise_promo_unitaire_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prix_unitaire_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [taux_tva]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_ligne_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_ligne_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_tva]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_remise_promo_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_achat_unitaire_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_achat_total_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [marge_brute_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_produit_orphelin]), N'∅')));
    MERGE integ.[ligne_commande] AS c
    USING #nouveau AS n
       ON c.[ligne_id] = n.[ligne_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [commande_id] = n.[commande_id], [num_ligne] = n.[num_ligne], [produit_id] = n.[produit_id], [produit_id_source] = n.[produit_id_source], [quantite] = n.[quantite], [prix_catalogue_ttc] = n.[prix_catalogue_ttc], [remise_promo_unitaire_ttc] = n.[remise_promo_unitaire_ttc], [prix_unitaire_ttc] = n.[prix_unitaire_ttc], [taux_tva] = n.[taux_tva], [montant_ligne_ttc] = n.[montant_ligne_ttc], [montant_ligne_ht] = n.[montant_ligne_ht], [montant_tva] = n.[montant_tva], [montant_remise_promo_ttc] = n.[montant_remise_promo_ttc], [cout_achat_unitaire_ht] = n.[cout_achat_unitaire_ht], [cout_achat_total_ht] = n.[cout_achat_total_ht], [marge_brute_ht] = n.[marge_brute_ht], [est_produit_orphelin] = n.[est_produit_orphelin],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([ligne_id], [commande_id], [num_ligne], [produit_id], [produit_id_source], [quantite], [prix_catalogue_ttc], [remise_promo_unitaire_ttc], [prix_unitaire_ttc], [taux_tva], [montant_ligne_ttc], [montant_ligne_ht], [montant_tva], [montant_remise_promo_ttc], [cout_achat_unitaire_ht], [cout_achat_total_ht], [marge_brute_ht], [est_produit_orphelin], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[ligne_id], n.[commande_id], n.[num_ligne], n.[produit_id], n.[produit_id_source], n.[quantite], n.[prix_catalogue_ttc], n.[remise_promo_unitaire_ttc], n.[prix_unitaire_ttc], n.[taux_tva], n.[montant_ligne_ttc], n.[montant_ligne_ht], n.[montant_tva], n.[montant_remise_promo_ttc], n.[cout_achat_unitaire_ht], n.[cout_achat_total_ht], n.[marge_brute_ht], n.[est_produit_orphelin], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'ligne_commande', ligne_id, N'produit_id', produit_id_source, 'QR24', 'SIGNALEMENT', N'Produit inconnu : membre inconnu en DWH'
    FROM integ.v_ligne_commande WHERE est_produit_orphelin = 1;
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.ligne_commande',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_paiement : Tentatives de paiement rattachées (grain : 1 ligne par tentative) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_paiement
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [paiement_id], [commande_id], [num_tentative], [mode_paiement], [montant_ttc], [statut_paiement], [code_erreur], [date_paiement], [prestataire], [reference_transaction], [date_reversement], [delai_reversement_j], [est_reussi], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[paiement];

    -- QR26 : rattachement des paiements orphelins ; QR47 : montants multipliés par 1 000
    -- Paiements et commandes sont copiés dans des tables temporaires indexées, puis joints entre eux.
    -- Lues directement, les vues donnaient un plan en boucles imbriquées, sans fin sur 100 000 paiements.
    SELECT paiement_id, commande_id, num_tentative, mode_paiement, montant_ttc, statut_paiement, code_erreur,
           date_paiement, prestataire, reference_transaction, date_reversement
    INTO #p
    FROM [TuniShop_STG_CLEAN].clean.v_paiements;
    CREATE UNIQUE CLUSTERED INDEX ix_p ON #p (paiement_id);
    CREATE INDEX ix_p_cmd ON #p (commande_id);

    SELECT commande_id, montant_total_ttc, mode_paiement, date_commande
    INTO #c
    FROM integ.v_commande;
    CREATE UNIQUE CLUSTERED INDEX ix_c ON #c (commande_id);

    -- QR26 : paiements orphelins et commandes candidates au rapprochement
    SELECT p.paiement_id, p.montant_ttc, p.mode_paiement, p.date_paiement
    INTO #orph
    FROM #p p
    WHERE NOT EXISTS (SELECT 1 FROM #c c WHERE c.commande_id = p.commande_id);

    SELECT o.paiement_id, c.commande_id, COUNT(*) OVER (PARTITION BY o.paiement_id) AS nb
    INTO #cand
    FROM #orph o
    JOIN #c c
      ON (ABS(c.montant_total_ttc - o.montant_ttc) < 0.01 OR ABS(c.montant_total_ttc - o.montant_ttc / 1000) < 0.01)
     AND c.mode_paiement = o.mode_paiement
     AND c.date_commande <= o.date_paiement AND c.date_commande >= DATEADD(DAY, -15, o.date_paiement)
     AND NOT EXISTS (SELECT 1 FROM #p p2 WHERE p2.commande_id = c.commande_id);

    SELECT p.paiement_id, COALESCE(k.commande_id, ca.commande_id) AS commande_id
    INTO #res
    FROM #p p
    LEFT JOIN #c k ON k.commande_id = p.commande_id
    LEFT JOIN #cand ca ON ca.paiement_id = p.paiement_id AND ca.nb = 1;
    CREATE UNIQUE CLUSTERED INDEX ix_res ON #res (paiement_id);

    -- QR47 : montants multipliés par 1 000
    INSERT INTO #nouveau (paiement_id, commande_id, num_tentative, mode_paiement, montant_ttc, statut_paiement, code_erreur, date_paiement, prestataire,
                                reference_transaction, date_reversement, delai_reversement_j, est_reussi, id_chargement, date_integration)
    SELECT p.paiement_id, r.commande_id, p.num_tentative, p.mode_paiement,
           CASE WHEN ABS(p.montant_ttc / 1000 - c.montant_total_ttc) < 0.01 THEN p.montant_ttc / 1000 ELSE p.montant_ttc END,
           p.statut_paiement, p.code_erreur, p.date_paiement, p.prestataire,
           p.reference_transaction, p.date_reversement, DATEDIFF(DAY, p.date_paiement, p.date_reversement),
           CASE WHEN p.statut_paiement IN ('reussi','encaisse') THEN 1 ELSE 0 END, @id_chargement, SYSDATETIME()
    FROM #p p
    JOIN #res r ON r.paiement_id = p.paiement_id
    JOIN #c c ON c.commande_id = r.commande_id
    OPTION (RECOMPILE);
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [paiement_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [num_tentative]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [mode_paiement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [statut_paiement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [code_erreur]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_paiement], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [prestataire]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [reference_transaction]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_reversement], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [delai_reversement_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_reussi]), N'∅')));
    MERGE integ.[paiement] AS c
    USING #nouveau AS n
       ON c.[paiement_id] = n.[paiement_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [commande_id] = n.[commande_id], [num_tentative] = n.[num_tentative], [mode_paiement] = n.[mode_paiement], [montant_ttc] = n.[montant_ttc], [statut_paiement] = n.[statut_paiement], [code_erreur] = n.[code_erreur], [date_paiement] = n.[date_paiement], [prestataire] = n.[prestataire], [reference_transaction] = n.[reference_transaction], [date_reversement] = n.[date_reversement], [delai_reversement_j] = n.[delai_reversement_j], [est_reussi] = n.[est_reussi],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([paiement_id], [commande_id], [num_tentative], [mode_paiement], [montant_ttc], [statut_paiement], [code_erreur], [date_paiement], [prestataire], [reference_transaction], [date_reversement], [delai_reversement_j], [est_reussi], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[paiement_id], n.[commande_id], n.[num_tentative], n.[mode_paiement], n.[montant_ttc], n.[statut_paiement], n.[code_erreur], n.[date_paiement], n.[prestataire], n.[reference_transaction], n.[date_reversement], n.[delai_reversement_j], n.[est_reussi], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)


    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'paiement', p.paiement_id, N'commande_id', p.commande_id, 'QR26',
           CASE WHEN i.paiement_id IS NULL THEN 'REJET' ELSE 'SIGNALEMENT' END,
           CASE WHEN i.paiement_id IS NULL THEN N'Paiement sans commande, rapprochement impossible : exclu'
                ELSE CONCAT(N'Paiement rattaché par rapprochement à ', i.commande_id) END
    FROM #p p
    LEFT JOIN integ.v_paiement i ON i.paiement_id = p.paiement_id
    WHERE NOT EXISTS (SELECT 1 FROM #c c WHERE c.commande_id = p.commande_id)
    UNION ALL
    SELECT @id_chargement, N'paiement', i.paiement_id, N'montant_ttc', CONVERT(NVARCHAR(30), p.montant_ttc), 'QR47', 'SIGNALEMENT',
           CASE WHEN i.montant_ttc <> p.montant_ttc THEN N'Montant divisé par 1 000' ELSE N'Montant différent du total de la commande' END
    FROM integ.v_paiement i
    JOIN #p p ON p.paiement_id = i.paiement_id
    JOIN #c c ON c.commande_id = i.commande_id
    WHERE i.montant_ttc <> p.montant_ttc OR ABS(i.montant_ttc - c.montant_total_ttc) > 0.01
    OPTION (RECOMPILE);
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.paiement',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_livraison : Expéditions avec délais calculés (grain : 1 ligne par expédition) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_livraison
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [livraison_id], [commande_id], [entrepot_id], [transporteur_id], [gouvernorat_destination_id], [date_expedition], [date_livraison_prevue], [date_livraison_reelle], [date_dernier_evenement], [statut_livraison], [nb_tentatives], [poids_kg], [cout_transport_ht], [delai_preparation_h], [delai_livraison_j], [retard_j], [est_livree_a_temps], [est_premiere_tentative], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[livraison];

    INSERT INTO #nouveau (livraison_id, commande_id, entrepot_id, transporteur_id, gouvernorat_destination_id, date_expedition, date_livraison_prevue,
                                 date_livraison_reelle, date_dernier_evenement, statut_livraison, nb_tentatives, poids_kg, cout_transport_ht,
                                 delai_preparation_h, delai_livraison_j, retard_j, est_livree_a_temps, est_premiere_tentative, id_chargement, date_integration)
    SELECT v.livraison_id, v.commande_id, v.entrepot_id, v.transporteur_id, v.gouvernorat_destination_id, v.date_expedition, v.date_livraison_prevue,
           v.date_livraison_reelle, v.date_dernier_evenement, v.statut_livraison, v.nb_tentatives, v.poids_kg, v.cout_transport_ht,
           DATEDIFF(MINUTE, c.date_commande, v.date_expedition) / 60.0,
           DATEDIFF(MINUTE, c.date_commande, v.date_livraison_reelle) / 1440.0,
           CASE WHEN v.date_livraison_reelle IS NULL THEN NULL
                WHEN DATEDIFF(DAY, v.date_livraison_prevue, v.date_livraison_reelle) > 0 THEN DATEDIFF(DAY, v.date_livraison_prevue, v.date_livraison_reelle) ELSE 0 END,
           CASE WHEN v.date_livraison_reelle IS NULL THEN NULL WHEN CAST(v.date_livraison_reelle AS DATE) <= v.date_livraison_prevue THEN 1 ELSE 0 END,
           CASE WHEN v.statut_livraison <> 'livree' THEN NULL WHEN v.nb_tentatives = 1 THEN 1 ELSE 0 END,
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_livraisons v
    JOIN integ.v_commande c ON c.commande_id = v.commande_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [livraison_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [transporteur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [gouvernorat_destination_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_expedition], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_livraison_prevue], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_livraison_reelle], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_dernier_evenement], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [statut_livraison]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [nb_tentatives]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [poids_kg]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_transport_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [delai_preparation_h]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [delai_livraison_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [retard_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_livree_a_temps]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_premiere_tentative]), N'∅')));
    MERGE integ.[livraison] AS c
    USING #nouveau AS n
       ON c.[livraison_id] = n.[livraison_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [commande_id] = n.[commande_id], [entrepot_id] = n.[entrepot_id], [transporteur_id] = n.[transporteur_id], [gouvernorat_destination_id] = n.[gouvernorat_destination_id], [date_expedition] = n.[date_expedition], [date_livraison_prevue] = n.[date_livraison_prevue], [date_livraison_reelle] = n.[date_livraison_reelle], [date_dernier_evenement] = n.[date_dernier_evenement], [statut_livraison] = n.[statut_livraison], [nb_tentatives] = n.[nb_tentatives], [poids_kg] = n.[poids_kg], [cout_transport_ht] = n.[cout_transport_ht], [delai_preparation_h] = n.[delai_preparation_h], [delai_livraison_j] = n.[delai_livraison_j], [retard_j] = n.[retard_j], [est_livree_a_temps] = n.[est_livree_a_temps], [est_premiere_tentative] = n.[est_premiere_tentative],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([livraison_id], [commande_id], [entrepot_id], [transporteur_id], [gouvernorat_destination_id], [date_expedition], [date_livraison_prevue], [date_livraison_reelle], [date_dernier_evenement], [statut_livraison], [nb_tentatives], [poids_kg], [cout_transport_ht], [delai_preparation_h], [delai_livraison_j], [retard_j], [est_livree_a_temps], [est_premiere_tentative], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[livraison_id], n.[commande_id], n.[entrepot_id], n.[transporteur_id], n.[gouvernorat_destination_id], n.[date_expedition], n.[date_livraison_prevue], n.[date_livraison_reelle], n.[date_dernier_evenement], n.[statut_livraison], n.[nb_tentatives], n.[poids_kg], n.[cout_transport_ht], n.[delai_preparation_h], n.[delai_livraison_j], n.[retard_j], n.[est_livree_a_temps], n.[est_premiere_tentative], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.livraison',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_remboursement : Remboursements conformés (grain : 1 ligne par remboursement) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_remboursement
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [remboursement_id], [commande_id], [ligne_id], [produit_id], [type_remboursement], [motif], [quantite], [montant_demande_ttc], [montant_rembourse_ttc], [date_demande], [date_reception_retour], [date_remboursement], [delai_traitement_j], [mode_remboursement], [statut], [etat_article], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[remboursement];

    INSERT INTO #nouveau (remboursement_id, commande_id, ligne_id, produit_id, type_remboursement, motif, quantite, montant_demande_ttc,
                                     montant_rembourse_ttc, date_demande, date_reception_retour, date_remboursement, delai_traitement_j,
                                     mode_remboursement, statut, etat_article, id_chargement, date_integration)
    SELECT r.remboursement_id, r.commande_id, l.ligne_id, l.produit_id, r.type_remboursement, r.motif, r.quantite, r.montant_demande_ttc,
           r.montant_rembourse_ttc, r.date_demande, r.date_reception_retour, r.date_remboursement,
           DATEDIFF(MINUTE, r.date_demande, r.date_remboursement) / 1440.0,
           r.mode_remboursement, r.statut, r.etat_article, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_remboursements r
    JOIN integ.v_commande c ON c.commande_id = r.commande_id
    LEFT JOIN integ.v_ligne_commande l ON l.ligne_id = r.ligne_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [remboursement_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ligne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [type_remboursement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [motif]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [quantite]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_demande_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_rembourse_ttc]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_demande], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_reception_retour], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_remboursement], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [delai_traitement_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [mode_remboursement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [statut]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [etat_article]), N'∅')));
    MERGE integ.[remboursement] AS c
    USING #nouveau AS n
       ON c.[remboursement_id] = n.[remboursement_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [commande_id] = n.[commande_id], [ligne_id] = n.[ligne_id], [produit_id] = n.[produit_id], [type_remboursement] = n.[type_remboursement], [motif] = n.[motif], [quantite] = n.[quantite], [montant_demande_ttc] = n.[montant_demande_ttc], [montant_rembourse_ttc] = n.[montant_rembourse_ttc], [date_demande] = n.[date_demande], [date_reception_retour] = n.[date_reception_retour], [date_remboursement] = n.[date_remboursement], [delai_traitement_j] = n.[delai_traitement_j], [mode_remboursement] = n.[mode_remboursement], [statut] = n.[statut], [etat_article] = n.[etat_article],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([remboursement_id], [commande_id], [ligne_id], [produit_id], [type_remboursement], [motif], [quantite], [montant_demande_ttc], [montant_rembourse_ttc], [date_demande], [date_reception_retour], [date_remboursement], [delai_traitement_j], [mode_remboursement], [statut], [etat_article], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[remboursement_id], n.[commande_id], n.[ligne_id], n.[produit_id], n.[type_remboursement], n.[motif], n.[quantite], n.[montant_demande_ttc], n.[montant_rembourse_ttc], n.[date_demande], n.[date_reception_retour], n.[date_remboursement], n.[delai_traitement_j], n.[mode_remboursement], n.[statut], n.[etat_article], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.remboursement',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_avis : Avis clients rattachés au client maître (grain : 1 ligne par avis) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_avis
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [avis_id], [commande_id], [ligne_id], [produit_id], [client_id], [date_avis], [note], [commentaire], [a_commentaire], [sentiment], [achat_verifie], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[avis];

    INSERT INTO #nouveau (avis_id, commande_id, ligne_id, produit_id, client_id, date_avis, note, commentaire, a_commentaire, sentiment, achat_verifie,
                            id_chargement, date_integration)
    SELECT a.avis_id, a.commande_id, a.ligne_id, a.produit_id, cc.client_id_maitre, a.date_avis, a.note, a.commentaire,
           CASE WHEN a.commentaire IS NULL THEN 0 ELSE 1 END,
           CASE WHEN a.note IS NULL THEN NULL WHEN a.note <= 2 THEN 'negatif' WHEN a.note = 3 THEN 'neutre' ELSE 'positif' END,
           a.achat_verifie, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_avis_clients a
    JOIN integ.v_client_correspondance cc ON cc.client_id_source = a.client_id
    JOIN integ.v_ligne_commande l ON l.ligne_id = a.ligne_id
    JOIN integ.v_produit p ON p.produit_id = a.produit_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [avis_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [ligne_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [client_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_avis], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [note]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commentaire]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [a_commentaire]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [sentiment]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [achat_verifie]), N'∅')));
    MERGE integ.[avis] AS c
    USING #nouveau AS n
       ON c.[avis_id] = n.[avis_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [commande_id] = n.[commande_id], [ligne_id] = n.[ligne_id], [produit_id] = n.[produit_id], [client_id] = n.[client_id], [date_avis] = n.[date_avis], [note] = n.[note], [commentaire] = n.[commentaire], [a_commentaire] = n.[a_commentaire], [sentiment] = n.[sentiment], [achat_verifie] = n.[achat_verifie],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([avis_id], [commande_id], [ligne_id], [produit_id], [client_id], [date_avis], [note], [commentaire], [a_commentaire], [sentiment], [achat_verifie], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[avis_id], n.[commande_id], n.[ligne_id], n.[produit_id], n.[client_id], n.[date_avis], n.[note], n.[commentaire], n.[a_commentaire], n.[sentiment], n.[achat_verifie], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.avis',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_commande_fournisseur : Commandes fournisseurs (grain : 1 ligne par commande fournisseur) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_commande_fournisseur
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [commande_fournisseur_id], [fournisseur_id], [entrepot_id], [date_commande], [date_livraison_prevue], [date_reception], [statut], [montant_total_ht], [delai_appro_reel_j], [retard_appro_j], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[commande_fournisseur];

    INSERT INTO #nouveau (commande_fournisseur_id, fournisseur_id, entrepot_id, date_commande, date_livraison_prevue, date_reception, statut,
                                            montant_total_ht, delai_appro_reel_j, retard_appro_j, id_chargement, date_integration)
    SELECT f.commande_fournisseur_id, f.fournisseur_id, f.entrepot_id, f.date_commande, f.date_livraison_prevue, r.date_reception, f.statut, f.montant_total_ht,
           DATEDIFF(DAY, f.date_commande, r.date_reception),
           CASE WHEN r.date_reception IS NULL THEN NULL WHEN DATEDIFF(DAY, f.date_livraison_prevue, r.date_reception) > 0
                THEN DATEDIFF(DAY, f.date_livraison_prevue, r.date_reception) ELSE 0 END,
           @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_commandes_fournisseurs f
    -- QR48 : réception antérieure à la commande → date de la dernière entrée en stock rattachée à la commande fournisseur
    OUTER APPLY (SELECT MAX(m.date_mouvement) AS date_mvt FROM [TuniShop_STG_CLEAN].clean.v_mouvements_stock m
                 WHERE m.reference_id = f.commande_fournisseur_id AND m.type_mouvement = 'reception_fournisseur') mv
    CROSS APPLY (SELECT CASE WHEN f.date_reception < f.date_commande THEN mv.date_mvt ELSE f.date_reception END AS date_reception) r;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_fournisseur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [fournisseur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_commande], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_livraison_prevue], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_reception], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [statut]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_total_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [delai_appro_reel_j]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [retard_appro_j]), N'∅')));
    MERGE integ.[commande_fournisseur] AS c
    USING #nouveau AS n
       ON c.[commande_fournisseur_id] = n.[commande_fournisseur_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [fournisseur_id] = n.[fournisseur_id], [entrepot_id] = n.[entrepot_id], [date_commande] = n.[date_commande], [date_livraison_prevue] = n.[date_livraison_prevue], [date_reception] = n.[date_reception], [statut] = n.[statut], [montant_total_ht] = n.[montant_total_ht], [delai_appro_reel_j] = n.[delai_appro_reel_j], [retard_appro_j] = n.[retard_appro_j],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([commande_fournisseur_id], [fournisseur_id], [entrepot_id], [date_commande], [date_livraison_prevue], [date_reception], [statut], [montant_total_ht], [delai_appro_reel_j], [retard_appro_j], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[commande_fournisseur_id], n.[fournisseur_id], n.[entrepot_id], n.[date_commande], n.[date_livraison_prevue], n.[date_reception], n.[statut], n.[montant_total_ht], n.[delai_appro_reel_j], n.[retard_appro_j], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)

    INSERT INTO integ.rejets (id_chargement, table_source, cle_enregistrement, colonne, valeur_recue, regle_id, niveau, message)
    SELECT @id_chargement, N'commande_fournisseur', f.commande_fournisseur_id, N'date_reception', CONVERT(NVARCHAR(30), f.date_reception, 120), 'QR48', 'SIGNALEMENT',
           CONCAT(N'Réception antérieure à la commande : remplacée par ', CONVERT(NVARCHAR(30), i.date_reception, 120))
    FROM [TuniShop_STG_CLEAN].clean.v_commandes_fournisseurs f JOIN integ.v_commande_fournisseur i ON i.commande_fournisseur_id = f.commande_fournisseur_id
    WHERE f.date_reception < f.date_commande;
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.commande_fournisseur',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_ligne_commande_fournisseur : Lignes de commandes fournisseurs (grain : 1 ligne par ligne fournisseur) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_ligne_commande_fournisseur
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [ligne_cf_id], [commande_fournisseur_id], [produit_id], [quantite_commandee], [quantite_recue], [taux_service], [cout_unitaire_ht], [montant_ligne_ht], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[ligne_commande_fournisseur];

    INSERT INTO #nouveau (ligne_cf_id, commande_fournisseur_id, produit_id, quantite_commandee, quantite_recue, taux_service,
                                                  cout_unitaire_ht, montant_ligne_ht, id_chargement, date_integration)
    SELECT l.ligne_cf_id, l.commande_fournisseur_id, l.produit_id, l.quantite_commandee, l.quantite_recue,
           CAST(l.quantite_recue AS DECIMAL(12,4)) / NULLIF(l.quantite_commandee, 0), l.cout_unitaire_ht, l.montant_ligne_ht, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_lignes_commande_fournisseur l
    JOIN integ.v_produit p ON p.produit_id = l.produit_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [ligne_cf_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [commande_fournisseur_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [quantite_commandee]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [quantite_recue]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [taux_service]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_unitaire_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [montant_ligne_ht]), N'∅')));
    MERGE integ.[ligne_commande_fournisseur] AS c
    USING #nouveau AS n
       ON c.[ligne_cf_id] = n.[ligne_cf_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [commande_fournisseur_id] = n.[commande_fournisseur_id], [produit_id] = n.[produit_id], [quantite_commandee] = n.[quantite_commandee], [quantite_recue] = n.[quantite_recue], [taux_service] = n.[taux_service], [cout_unitaire_ht] = n.[cout_unitaire_ht], [montant_ligne_ht] = n.[montant_ligne_ht],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([ligne_cf_id], [commande_fournisseur_id], [produit_id], [quantite_commandee], [quantite_recue], [taux_service], [cout_unitaire_ht], [montant_ligne_ht], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[ligne_cf_id], n.[commande_fournisseur_id], n.[produit_id], n.[quantite_commandee], n.[quantite_recue], n.[taux_service], n.[cout_unitaire_ht], n.[montant_ligne_ht], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.ligne_commande_fournisseur',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_mouvement_stock : Mouvements de stock signés (grain : 1 ligne par mouvement) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_mouvement_stock
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [mouvement_id], [date_mouvement], [produit_id], [entrepot_id], [type_mouvement], [sens], [quantite], [reference_id], [cout_unitaire_ht], [valeur_mouvement_ht], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[mouvement_stock];

    INSERT INTO #nouveau (mouvement_id, date_mouvement, produit_id, entrepot_id, type_mouvement, sens, quantite, reference_id, cout_unitaire_ht,
                                       valeur_mouvement_ht, id_chargement, date_integration)
    SELECT m.mouvement_id, m.date_mouvement, m.produit_id, m.entrepot_id, m.type_mouvement, CASE WHEN m.quantite < 0 THEN 'S' ELSE 'E' END,
           m.quantite, m.reference_id, m.cout_unitaire_ht, m.quantite * m.cout_unitaire_ht, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_mouvements_stock m
    JOIN integ.v_produit p ON p.produit_id = m.produit_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [mouvement_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_mouvement], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [type_mouvement]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [sens]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [quantite]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [reference_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_unitaire_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [valeur_mouvement_ht]), N'∅')));
    MERGE integ.[mouvement_stock] AS c
    USING #nouveau AS n
       ON c.[mouvement_id] = n.[mouvement_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [date_mouvement] = n.[date_mouvement], [produit_id] = n.[produit_id], [entrepot_id] = n.[entrepot_id], [type_mouvement] = n.[type_mouvement], [sens] = n.[sens], [quantite] = n.[quantite], [reference_id] = n.[reference_id], [cout_unitaire_ht] = n.[cout_unitaire_ht], [valeur_mouvement_ht] = n.[valeur_mouvement_ht],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([mouvement_id], [date_mouvement], [produit_id], [entrepot_id], [type_mouvement], [sens], [quantite], [reference_id], [cout_unitaire_ht], [valeur_mouvement_ht], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[mouvement_id], n.[date_mouvement], n.[produit_id], n.[entrepot_id], n.[type_mouvement], n.[sens], n.[quantite], n.[reference_id], n.[cout_unitaire_ht], n.[valeur_mouvement_ht], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.mouvement_stock',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

/* integ.usp_integrer_stock_mensuel : Inventaires de fin de mois (grain : 1 ligne par produit, entrepôt et mois) : INCRÉMENTAL */
CREATE OR ALTER PROCEDURE integ.usp_integrer_stock_mensuel
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT, @nb_doublons INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    -- 1. Données intégrées dans une table de travail (#nouveau)
    SELECT TOP (0) [inventaire_id], [date_inventaire], [produit_id], [entrepot_id], [stock_fin_mois], [quantite_en_commande], [cout_unitaire_ht], [valeur_stock_ht], [est_rupture], id_chargement, date_integration, CAST(NULL AS BINARY(32)) AS hash_ligne INTO #nouveau FROM integ.[stock_mensuel];

    INSERT INTO #nouveau (inventaire_id, date_inventaire, produit_id, entrepot_id, stock_fin_mois, quantite_en_commande, cout_unitaire_ht,
                                     valeur_stock_ht, est_rupture, id_chargement, date_integration)
    SELECT s.inventaire_id, s.date_inventaire, s.produit_id, s.entrepot_id, s.stock_fin_mois, s.quantite_en_commande, s.cout_unitaire_ht,
           s.stock_fin_mois * s.cout_unitaire_ht, CASE WHEN s.stock_fin_mois = 0 THEN 1 ELSE 0 END, @id_chargement, SYSDATETIME()
    FROM [TuniShop_STG_CLEAN].clean.v_stocks_mensuels s
    JOIN integ.v_produit p ON p.produit_id = s.produit_id;
    SET @nb_lus = (SELECT COUNT(*) FROM #nouveau);
    -- 2. Empreinte puis fusion dans la table cible
    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 COALESCE(CONVERT(NVARCHAR(4000), [inventaire_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [date_inventaire], 121), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [produit_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [entrepot_id]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [stock_fin_mois]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [quantite_en_commande]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [cout_unitaire_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [valeur_stock_ht]), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(4000), [est_rupture]), N'∅')));
    MERGE integ.[stock_mensuel] AS c
    USING #nouveau AS n
       ON c.[inventaire_id] = n.[inventaire_id]
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN      -- ligne modifiée (ou réapparue)
        UPDATE SET [date_inventaire] = n.[date_inventaire], [produit_id] = n.[produit_id], [entrepot_id] = n.[entrepot_id], [stock_fin_mois] = n.[stock_fin_mois], [quantite_en_commande] = n.[quantite_en_commande], [cout_unitaire_ht] = n.[cout_unitaire_ht], [valeur_stock_ht] = n.[valeur_stock_ht], [est_rupture] = n.[est_rupture],
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN                                                                    -- ligne nouvelle
        INSERT ([inventaire_id], [date_inventaire], [produit_id], [entrepot_id], [stock_fin_mois], [quantite_en_commande], [cout_unitaire_ht], [valeur_stock_ht], [est_rupture], hash_ligne, est_supprime, date_creation, id_chargement, [date_integration])
        VALUES (n.[inventaire_id], n.[date_inventaire], n.[produit_id], n.[entrepot_id], n.[stock_fin_mois], n.[quantite_en_commande], n.[cout_unitaire_ht], n.[valeur_stock_ht], n.[est_rupture], n.hash_ligne, 0, SYSDATETIME(), @id_chargement, SYSDATETIME())
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN           -- ligne disparue : marquée
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, [date_integration] = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN                                -- ligne disparue : supprimée
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;   -- colonnes de @actions dans le même ordre
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    -- 3. Contrôles et signalements (sur les lignes actives)
    -- aucun
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.stock_mensuel',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        THROW;   -- journalisé par integ.usp_integrer_tout après ROLLBACK (une écriture est impossible dans une transaction condamnée)
    END CATCH
END;
GO

CREATE OR ALTER PROCEDURE integ.usp_integrer_tout
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @mode_merge VARCHAR(10) = CASE WHEN @mode_suppression = 'supprimer' THEN 'marquer' ELSE @mode_suppression END;
    BEGIN TRY
    BEGIN TRANSACTION;
    DELETE FROM integ.rejets WHERE id_chargement = @id_chargement;
    EXEC integ.usp_integrer_calendrier @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_geographie @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_entrepot @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_transporteur @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_fournisseur @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_coupon @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_campagne @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_client_correspondance @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_client @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_produit @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_produit_version_prix @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_depense_marketing @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_commande @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_ligne_commande @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_paiement @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_livraison @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_remboursement @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_avis @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_commande_fournisseur @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_ligne_commande_fournisseur @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_mouvement_stock @id_chargement = @id_chargement, @mode_suppression = @mode_merge;
    EXEC integ.usp_integrer_stock_mensuel @id_chargement = @id_chargement, @mode_suppression = @mode_merge;

    IF @mode_suppression = 'supprimer'
    BEGIN
        -- références circulaires vers des campagnes supprimées
        UPDATE integ.coupon SET campagne_id = NULL WHERE campagne_id IN (SELECT campagne_id FROM integ.campagne WHERE est_supprime = 1);
        UPDATE integ.campagne SET code_coupon = NULL WHERE code_coupon IN (SELECT code_coupon FROM integ.coupon WHERE est_supprime = 1);
        DELETE FROM integ.[stock_mensuel] WHERE est_supprime = 1;
        DELETE FROM integ.[mouvement_stock] WHERE est_supprime = 1;
        DELETE FROM integ.[ligne_commande_fournisseur] WHERE est_supprime = 1;
        DELETE FROM integ.[commande_fournisseur] WHERE est_supprime = 1;
        DELETE FROM integ.[avis] WHERE est_supprime = 1;
        DELETE FROM integ.[remboursement] WHERE est_supprime = 1;
        DELETE FROM integ.[livraison] WHERE est_supprime = 1;
        DELETE FROM integ.[paiement] WHERE est_supprime = 1;
        DELETE FROM integ.[ligne_commande] WHERE est_supprime = 1;
        DELETE FROM integ.[commande] WHERE est_supprime = 1;
        DELETE FROM integ.[depense_marketing] WHERE est_supprime = 1;
        DELETE FROM integ.[produit_version_prix] WHERE est_supprime = 1;
        DELETE FROM integ.[produit] WHERE est_supprime = 1;
        DELETE FROM integ.[client] WHERE est_supprime = 1;
        DELETE FROM integ.[client_correspondance] WHERE est_supprime = 1;
        DELETE FROM integ.[campagne] WHERE est_supprime = 1;
        DELETE FROM integ.[coupon] WHERE est_supprime = 1;
        DELETE FROM integ.[fournisseur] WHERE est_supprime = 1;
        DELETE FROM integ.[transporteur] WHERE est_supprime = 1;
        DELETE FROM integ.[entrepot] WHERE est_supprime = 1;
        DELETE FROM integ.[geographie] WHERE est_supprime = 1;
        DELETE FROM integ.[calendrier] WHERE est_supprime = 1;
    END
    COMMIT TRANSACTION;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        DECLARE @proc NVARCHAR(200) = CONCAT(N'integ.usp_integrer_tout > ', ERROR_PROCEDURE());
        EXEC [TuniShop_ADMIN].audit.usp_journaliser_erreur @id_chargement = @id_chargement, @objet = @proc;
        THROW;
    END CATCH
END;
GO

/* integ.usp_integrer_evenement : événements de la boutique, avec leur propre transaction.
   Appelée par pipeline_nuit.py après integ.usp_integrer_tout. */
CREATE OR ALTER PROCEDURE integ.usp_integrer_evenement
    @id_chargement INT,
    @mode_suppression VARCHAR(10) = 'marquer'
AS
BEGIN
    SET NOCOUNT ON;
    SET XACT_ABORT ON;
    DECLARE @nb_lus INT, @nb_ins INT, @nb_maj INT, @nb_sup INT;
    DECLARE @actions TABLE (action NVARCHAR(10), supp_avant BIT, supp_apres BIT);
    IF @mode_suppression NOT IN ('marquer','supprimer','ignorer')
        THROW 50030, N'@mode_suppression doit valoir marquer, supprimer ou ignorer', 1;
    BEGIN TRY
    BEGIN TRANSACTION;
    SELECT TOP (0) * INTO #nouveau FROM integ.[evenement];   -- date_creation et est_supprime : remplis mais non utilisés

    INSERT INTO #nouveau (evenement_id, horodatage, date_evenement, heure, session_cle, type_evenement, valeur, client_id, client_id_source,
                          commande_id, produit_id, panier_id, quantite, nb_articles, taille, [source], commande_origine, gouvernorat,
                          mode_paiement, transporteur_id, tentative, resultat_paiement, code_erreur, motif, note, page, rayon, campagne_id,
                          texte_recherche, texte_corrige, nb_resultats, recherche_exacte, details, id_chargement, date_integration,
                          date_creation, est_supprime)
    SELECT e.evenement_id, e.horodatage, CAST(e.horodatage AS DATE), DATEPART(HOUR, e.horodatage), e.session_cle, e.type_evenement, e.valeur,
           COALESCE(cc.client_id_maitre, e.client_id), e.client_id, e.commande_id, e.produit_id,
           TRY_CONVERT(INT, j.panier), TRY_CONVERT(INT, j.quantite), TRY_CONVERT(INT, j.nb_articles),
           LEFT(j.taille, 20), LEFT(j.[source], 40), UPPER(LEFT(j.commande_origine, 12)), LEFT(j.gouvernorat, 40),
           LEFT(LOWER(j.mode_paiement), 30), UPPER(LEFT(j.transporteur, 5)), TRY_CONVERT(TINYINT, j.tentative),
           LEFT(LOWER(j.resultat), 20), LEFT(j.code_erreur, 40), LEFT(LOWER(j.motif), 50), TRY_CONVERT(TINYINT, j.note),
           LEFT(LOWER(j.page), 40), LEFT(j.rayon, 80), UPPER(LEFT(j.campagne, 10)),
           LEFT(j.texte, 200), LEFT(j.texte_corrige, 200), TRY_CONVERT(INT, j.resultats),
           CASE LOWER(j.exact) WHEN 'true' THEN 1 WHEN 'false' THEN 0 END,
           e.details, @id_chargement, SYSDATETIME(), SYSDATETIME(), 0
    FROM [TuniShop_STG_CLEAN].clean.v_evenements e
    LEFT JOIN integ.v_client_correspondance cc ON cc.client_id_source = e.client_id
    OUTER APPLY OPENJSON(e.details) WITH (
        panier NVARCHAR(40) '$.panier', quantite NVARCHAR(40) '$.quantite', nb_articles NVARCHAR(40) '$.nb_articles',
        taille NVARCHAR(100) '$.taille', [source] NVARCHAR(100) '$.source', commande_origine NVARCHAR(100) '$.commande_origine',
        gouvernorat NVARCHAR(100) '$.gouvernorat', mode_paiement NVARCHAR(100) '$.mode_paiement', transporteur NVARCHAR(100) '$.transporteur',
        tentative NVARCHAR(40) '$.tentative', resultat NVARCHAR(100) '$.resultat', code_erreur NVARCHAR(100) '$.code_erreur',
        motif NVARCHAR(100) '$.motif', note NVARCHAR(40) '$.note', page NVARCHAR(100) '$.page', rayon NVARCHAR(200) '$.rayon',
        campagne NVARCHAR(100) '$.campagne', texte NVARCHAR(400) '$.texte', texte_corrige NVARCHAR(400) '$.texte_corrige',
        resultats NVARCHAR(40) '$.resultats', exact NVARCHAR(10) '$.exact') j;
    SET @nb_lus = @@ROWCOUNT;

    UPDATE #nouveau SET hash_ligne = HASHBYTES('SHA2_256', CONCAT_WS(N'|',
                 CONVERT(NVARCHAR(30), evenement_id), CONVERT(NVARCHAR(30), horodatage, 121),
                 COALESCE(CONVERT(NVARCHAR(60), session_cle), N'∅'), COALESCE(CONVERT(NVARCHAR(40), type_evenement), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(40), valeur), N'∅'), COALESCE(CONVERT(NVARCHAR(20), client_id), N'∅'),
                 COALESCE(CONVERT(NVARCHAR(20), commande_id), N'∅'), COALESCE(CONVERT(NVARCHAR(20), produit_id), N'∅'),
                 COALESCE(details, N'∅')));

    MERGE integ.[evenement] AS c
    USING #nouveau AS n
       ON c.evenement_id = n.evenement_id
    WHEN MATCHED AND (c.hash_ligne IS NULL OR c.hash_ligne <> n.hash_ligne OR c.est_supprime = 1) THEN
        UPDATE SET horodatage = n.horodatage, date_evenement = n.date_evenement, heure = n.heure, session_cle = n.session_cle,
                   type_evenement = n.type_evenement, valeur = n.valeur, client_id = n.client_id, client_id_source = n.client_id_source,
                   commande_id = n.commande_id, produit_id = n.produit_id, panier_id = n.panier_id, quantite = n.quantite,
                   nb_articles = n.nb_articles, taille = n.taille, [source] = n.[source], commande_origine = n.commande_origine,
                   gouvernorat = n.gouvernorat, mode_paiement = n.mode_paiement, transporteur_id = n.transporteur_id, tentative = n.tentative,
                   resultat_paiement = n.resultat_paiement, code_erreur = n.code_erreur, motif = n.motif, note = n.note, page = n.page,
                   rayon = n.rayon, campagne_id = n.campagne_id, texte_recherche = n.texte_recherche, texte_corrige = n.texte_corrige,
                   nb_resultats = n.nb_resultats, recherche_exacte = n.recherche_exacte, details = n.details,
                   hash_ligne = n.hash_ligne, est_supprime = 0, id_chargement = @id_chargement, date_integration = SYSDATETIME()
    WHEN NOT MATCHED BY TARGET THEN
        INSERT (evenement_id, horodatage, date_evenement, heure, session_cle, type_evenement, valeur, client_id, client_id_source,
                commande_id, produit_id, panier_id, quantite, nb_articles, taille, [source], commande_origine, gouvernorat,
                mode_paiement, transporteur_id, tentative, resultat_paiement, code_erreur, motif, note, page, rayon, campagne_id,
                texte_recherche, texte_corrige, nb_resultats, recherche_exacte, details, id_chargement, date_integration, hash_ligne, est_supprime)
        VALUES (n.evenement_id, n.horodatage, n.date_evenement, n.heure, n.session_cle, n.type_evenement, n.valeur, n.client_id, n.client_id_source,
                n.commande_id, n.produit_id, n.panier_id, n.quantite, n.nb_articles, n.taille, n.[source], n.commande_origine, n.gouvernorat,
                n.mode_paiement, n.transporteur_id, n.tentative, n.resultat_paiement, n.code_erreur, n.motif, n.note, n.page, n.rayon, n.campagne_id,
                n.texte_recherche, n.texte_corrige, n.nb_resultats, n.recherche_exacte, n.details, @id_chargement, SYSDATETIME(), n.hash_ligne, 0)
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'marquer' AND c.est_supprime = 0 THEN
        UPDATE SET est_supprime = 1, id_chargement = @id_chargement, date_integration = SYSDATETIME()
    WHEN NOT MATCHED BY SOURCE AND @mode_suppression = 'supprimer' THEN
        DELETE
    OUTPUT $action, deleted.est_supprime, inserted.est_supprime INTO @actions;
    SELECT @nb_ins = COUNT(CASE WHEN action = 'INSERT' THEN 1 END),
           @nb_maj = COUNT(CASE WHEN action = 'UPDATE' AND supp_apres = 0 THEN 1 END),
           @nb_sup = COUNT(CASE WHEN action = 'DELETE' OR (action = 'UPDATE' AND supp_apres = 1 AND supp_avant = 0) THEN 1 END)
    FROM @actions;
    COMMIT TRANSACTION;
    EXEC [TuniShop_ADMIN].audit.usp_journaliser_tache @id_chargement = @id_chargement, @couche = 'STG_INTEGRATED', @objet = N'integ.evenement',
         @nb_lus = @nb_lus, @nb_inseres = @nb_ins, @nb_maj = @nb_maj, @nb_supprimes = @nb_sup, @nb_rejetes = NULL;
    END TRY
    BEGIN CATCH
        IF @@TRANCOUNT > 0 ROLLBACK TRANSACTION;
        EXEC [TuniShop_ADMIN].audit.usp_journaliser_erreur @id_chargement = @id_chargement, @objet = N'integ.usp_integrer_evenement';
        THROW;
    END CATCH
END;
GO
