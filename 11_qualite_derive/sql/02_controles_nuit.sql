/* =====================================================================
   TuniShop · Contrôles de nuit
   dw.usp_controles_nuit, jouée après le chargement de l'entrepôt et avant les cubes.
   D-09, D-12 et D-13 ne comptent pas les cas inscrits dans dw.controle_exception (01_exceptions.sql).
   @lever_erreur = 1 : un contrôle bloquant en échec arrête la nuit, les cubes gardent la veille.
   
   Contrôles D-01 à D-14 (lignes actives : est_supprime = 0) :
     D-01 FRAICHEUR       Jours depuis la dernière commande                         seuil 2      avertissement
     D-02 VOLUMETRIE      Commandes actives, pas moins qu'au lot précédent          >= lot préc.  BLOQUANT
     D-03 REFERENTIEL     Lignes de vente actives sans commande active              0            BLOQUANT
     D-04 QUALITE         Commandes reconnues actives sans ligne de vente active    0            avertissement
     D-05 QUALITE         Montants négatifs ou quantités <= 0                       0            BLOQUANT
     D-06 QUALITE         Commandes datées après aujourd'hui                        0            BLOQUANT
     D-07 REFERENTIEL     Commandes à date ou statut inconnu (-1)                   0            BLOQUANT
     D-08 RECONCILIATION  Écart de CA reconnu entre le DWH et les vues olap (cubes)  0,01 DT      avertissement
     D-09 QUALITE         Commandes remboursées au-delà de leur montant             0            avertissement
     D-10 DERIVE          Indicateurs de suivi des modèles en alerte 0            avertissement
     D-11 DERIVE          Jours de données non analysés : dernière commande − photo  7            avertissement
     D-12 QUALITE         Clients inscrits avant 18 ans (hors exceptions)          0            avertissement
     D-13 QUALITE         Commandes annulées payées sans remboursement (hors exc.)  0            avertissement
     D-14 FRAICHEUR       Colis en transit depuis plus de 10 jours avant la dernière commande  0  avertissement
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_DWH;
GO
CREATE OR ALTER PROCEDURE dw.usp_controles_nuit
    @id_chargement INT = NULL,
    @lever_erreur  BIT = 1
AS
BEGIN
    SET NOCOUNT ON;
    IF ISNULL(@id_chargement, 0) = 0
        SELECT @id_chargement = MAX(id_chargement) FROM TuniShop_ADMIN.audit.execution_lot;
    IF @id_chargement IS NULL
        THROW 50020, N'Aucun lot dans TuniShop_ADMIN.audit.execution_lot : contrôles impossibles.', 1;

    -- Garde : on ne contrôle qu'un lot fini et chargé dans le DWH. Un lot interrompu
    -- (staging arrêté, DWH non lancé) n'est ni contrôlé ni clôturé ici : l'étape échoue, les cubes ne tournent pas.
    DECLARE @statut_lot VARCHAR(13) = (SELECT statut FROM TuniShop_ADMIN.audit.execution_lot WHERE id_chargement = @id_chargement);
    IF @statut_lot = 'EN_COURS'
       OR NOT EXISTS (SELECT 1 FROM TuniShop_ADMIN.audit.execution_tache WHERE id_chargement = @id_chargement AND couche = 'DWH')
    BEGIN
        DECLARE @msg_lot NVARCHAR(400) = N'Lot ' + CAST(@id_chargement AS NVARCHAR(10)) + N' non chargé dans le DWH (statut '
            + ISNULL(@statut_lot, N'?') + N', aucune tâche DWH) : contrôles et cubes non lancés.';
        THROW 50022, @msg_lot, 1;
    END

    DECLARE @v DECIMAL(18,4), @seuil DECIMAL(18,4),
            @aujourdhui DATE = CAST(SYSDATETIME() AS DATE),
            @ca_max DECIMAL(18,4) = ISNULL((SELECT valeur FROM TuniShop_ADMIN.audit.parametre WHERE cle = 'ecart_ca_max'), 0.01);

    -- D-01 Fraîcheur : jours depuis la dernière commande active
    SELECT @v = DATEDIFF(DAY, MAX(d.[date]), @aujourdhui)
    FROM dw.fact_commandes f JOIN dw.dim_date d ON d.date_sk = f.date_commande_sk
    WHERE f.est_supprime = 0 AND f.date_commande_sk > 0;
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-01', 'FRAICHEUR', N'[TuniShop_DWH].dw.fact_commandes',
         N'Jours depuis la dernière commande', @v, 2, 0;

    -- D-02 Volumétrie : le nombre de commandes actives ne baisse pas d'un lot à l'autre
    SELECT @v = COUNT_BIG(*) FROM dw.fact_commandes WHERE est_supprime = 0;
    SELECT TOP (1) @seuil = valeur_mesuree FROM TuniShop_ADMIN.audit.controle_resultat
    WHERE code_controle = 'D-02' AND id_chargement < @id_chargement ORDER BY id_chargement DESC, id_controle DESC;
    SET @seuil = ISNULL(@seuil, 0);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-02', 'VOLUMETRIE', N'[TuniShop_DWH].dw.fact_commandes',
         N'Commandes actives (pas moins qu''au lot précédent)', @v, @seuil, 1, '>=';

    -- D-03 Lignes de vente actives sans commande active
    SELECT @v = COUNT_BIG(*) FROM dw.fact_ventes v
    WHERE v.est_supprime = 0
      AND NOT EXISTS (SELECT 1 FROM dw.fact_commandes c WHERE c.commande_id = v.commande_id AND c.est_supprime = 0);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-03', 'REFERENTIEL', N'[TuniShop_DWH].dw.fact_ventes',
         N'Lignes de vente actives sans commande active', @v, 0, 1;

    -- D-04 Commandes reconnues actives sans ligne de vente active
    SELECT @v = COUNT_BIG(*) FROM dw.fact_commandes c
    WHERE c.est_supprime = 0 AND c.est_ca_reconnu = 1
      AND NOT EXISTS (SELECT 1 FROM dw.fact_ventes v WHERE v.commande_id = c.commande_id AND v.est_supprime = 0);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-04', 'QUALITE', N'[TuniShop_DWH].dw.fact_commandes',
         N'Commandes reconnues sans ligne de vente', @v, 0, 0;

    -- D-05 Montants négatifs ou quantités nulles
    SELECT @v = (SELECT COUNT_BIG(*) FROM dw.fact_commandes WHERE est_supprime = 0
                 AND (montant_total_ttc < 0 OR sous_total_ttc < 0 OR frais_livraison_ttc < 0 OR montant_rembourse_ttc < 0))
              + (SELECT COUNT_BIG(*) FROM dw.fact_ventes WHERE est_supprime = 0 AND (quantite <= 0 OR montant_ttc < 0));
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-05', 'QUALITE', N'[TuniShop_DWH].dw.fact_commandes, fact_ventes',
         N'Montants négatifs ou quantités <= 0', @v, 0, 1;

    -- D-06 Commandes datées après aujourd'hui
    SELECT @v = COUNT_BIG(*) FROM dw.fact_commandes f JOIN dw.dim_date d ON d.date_sk = f.date_commande_sk
    WHERE f.est_supprime = 0 AND d.[date] > @aujourdhui;
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-06', 'QUALITE', N'[TuniShop_DWH].dw.fact_commandes',
         N'Commandes datées après aujourd''hui', @v, 0, 1;

    -- D-07 Commandes à date ou statut inconnu
    SELECT @v = COUNT_BIG(*) FROM dw.fact_commandes
    WHERE est_supprime = 0 AND (date_commande_sk < 0 OR statut_commande_sk < 0);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-07', 'REFERENTIEL', N'[TuniShop_DWH].dw.fact_commandes',
         N'Commandes à date ou statut inconnu', @v, 0, 1;

    -- D-08 CA reconnu : DWH face aux vues olap que lisent les cubes
    SET @v = NULL;                                     -- vues des cubes absentes : le contrôle sort en avertissement
    IF OBJECT_ID(N'olap.v_fact_commandes') IS NOT NULL
    SELECT @v = ABS(ISNULL((SELECT SUM(montant_total_ttc) FROM dw.fact_commandes WHERE est_supprime = 0 AND est_ca_reconnu = 1), 0)
                  - ISNULL((SELECT SUM(f.montant_total_ttc) FROM olap.v_fact_commandes f
                            JOIN olap.v_dim_statut_commande s ON s.statut_commande_sk = f.statut_commande_sk
                            WHERE s.famille_statut = 'aboutie'), 0));
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-08', 'RECONCILIATION', N'[TuniShop_DWH].olap.v_fact_commandes',
         N'Écart de CA reconnu entre le DWH et la source des cubes', @v, @ca_max, 0;

    -- D-09 Remboursements supérieurs au montant de la commande
    SELECT @v = COUNT_BIG(*) FROM dw.fact_commandes c
    WHERE c.est_supprime = 0 AND c.montant_rembourse_ttc > c.montant_total_ttc + 0.01
      AND NOT EXISTS (SELECT 1 FROM dw.controle_exception e WHERE e.code_controle = 'D-09' AND e.cle = c.commande_id);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-09', 'QUALITE', N'[TuniShop_DWH].dw.fact_commandes',
         N'Commandes remboursées au-delà de leur montant (hors exceptions)', @v, 0, 0;

    -- D-10 Dérive : indicateurs du suivi des modèles en alerte (calculés par 09_Suivi_Modeles à chaque photo)
    SET @v = NULL;
    IF OBJECT_ID(N'TuniShop_ANALYTICS.courant.v_ml_suivi') IS NOT NULL
    BEGIN TRY
        SELECT @v = COUNT_BIG(*) FROM TuniShop_ANALYTICS.courant.v_ml_suivi WHERE statut = 'alerte';
    END TRY
    BEGIN CATCH
        SET @v = NULL;
    END CATCH;
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-10', 'DERIVE', N'[TuniShop_ANALYTICS].courant.v_ml_suivi',
         N'Indicateurs de suivi des modèles en alerte', @v, 0, 0;

    -- D-11 Photo des analyses en retard sur les données (le recalcul hebdomadaire n'a pas suivi)
    SET @v = NULL;
    IF OBJECT_ID(N'TuniShop_ANALYTICS.courant.v_photo') IS NOT NULL
    BEGIN TRY
        SELECT @v = DATEDIFF(DAY, (SELECT date_photo FROM TuniShop_ANALYTICS.courant.v_photo),
                             (SELECT MAX(d.[date]) FROM dw.fact_commandes f JOIN dw.dim_date d ON d.date_sk = f.date_commande_sk
                              WHERE f.est_supprime = 0 AND f.date_commande_sk > 0));
    END TRY
    BEGIN CATCH
        SET @v = NULL;
    END CATCH;
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-11', 'DERIVE', N'[TuniShop_ANALYTICS].courant.v_photo',
         N'Jours de données non analysés (dernière commande moins date de la photo)', @v, 7, 0;

    -- D-12 Clients inscrits avant 18 ans, hors cas historiques (règle des 18 ans)
    SELECT @v = COUNT_BIG(*) FROM TuniShop_STG_CLEAN.clean.clients k
    WHERE k.est_supprime = 0 AND k.date_naissance IS NOT NULL AND k.date_inscription IS NOT NULL
      AND DATEADD(YEAR, 18, k.date_naissance) > k.date_inscription
      AND NOT EXISTS (SELECT 1 FROM dw.controle_exception e WHERE e.code_controle = 'D-12' AND e.cle = k.client_id);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-12', 'QUALITE', N'[TuniShop_STG_CLEAN].clean.clients',
         N'Clients inscrits avant 18 ans (hors exceptions)', @v, 0, 0;

    -- D-13 Commandes annulées après un paiement réussi, sans remboursement, hors cas historiques
    SELECT @v = COUNT_BIG(*) FROM dw.fact_commandes c
    JOIN dw.dim_statut_commande s ON s.statut_commande_sk = c.statut_commande_sk
    WHERE c.est_supprime = 0 AND s.statut_commande = 'annulee'
      AND EXISTS (SELECT 1 FROM dw.fact_paiements p WHERE p.commande_id = c.commande_id AND p.est_reussi = 1 AND p.est_supprime = 0)
      AND NOT EXISTS (SELECT 1 FROM dw.fact_remboursements r WHERE r.commande_id = c.commande_id AND r.est_supprime = 0)
      AND NOT EXISTS (SELECT 1 FROM dw.controle_exception e WHERE e.code_controle = 'D-13' AND e.cle = c.commande_id);
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-13', 'QUALITE', N'[TuniShop_DWH].dw.fact_commandes',
         N'Commandes annulées payées sans remboursement (hors exceptions)', @v, 0, 0;

    -- D-14 Colis figés : en transit depuis plus de 10 jours avant la dernière commande (horloge des données)
    SELECT @v = COUNT_BIG(*) FROM dw.fact_livraisons l
    JOIN dw.dim_date d ON d.date_sk = l.date_expedition_sk
    WHERE l.est_supprime = 0 AND l.est_livree = 0 AND l.statut_livraison = 'en_transit'
      AND d.[date] < DATEADD(DAY, -10, (SELECT MAX(dd.[date]) FROM dw.fact_commandes f JOIN dw.dim_date dd ON dd.date_sk = f.date_commande_sk
                                         WHERE f.est_supprime = 0 AND f.date_commande_sk > 0));
    EXEC TuniShop_ADMIN.audit.usp_enregistrer_controle @id_chargement, 'D-14', 'FRAICHEUR', N'[TuniShop_DWH].dw.fact_livraisons',
         N'Colis en transit depuis plus de 10 jours', @v, 0, 0;

    -- Statut du lot recalculé avec ces contrôles (bloquant en échec → ECHEC ; autre écart → AVERTISSEMENT)
    EXEC TuniShop_ADMIN.audit.usp_fermer_lot @id_chargement = @id_chargement;

    SELECT c.code_controle, c.categorie, c.description, c.valeur_mesuree, c.seuil, c.resultat, c.bloquant
    FROM TuniShop_ADMIN.audit.controle_resultat c
    WHERE c.id_chargement = @id_chargement AND c.code_controle LIKE 'D-%'
      AND c.id_controle IN (SELECT MAX(id_controle) FROM TuniShop_ADMIN.audit.controle_resultat
                            WHERE id_chargement = @id_chargement GROUP BY code_controle)
    ORDER BY c.code_controle;

    IF @lever_erreur = 1 AND EXISTS (SELECT 1 FROM TuniShop_ADMIN.audit.controle_resultat
                                     WHERE id_chargement = @id_chargement AND resultat = 'ECHEC' AND bloquant = 1)
    BEGIN
        DECLARE @codes NVARCHAR(400);
        SELECT @codes = COALESCE(@codes + N', ', N'') + CAST(code_controle AS NVARCHAR(20))
        FROM (SELECT DISTINCT code_controle FROM TuniShop_ADMIN.audit.controle_resultat
              WHERE id_chargement = @id_chargement AND resultat = 'ECHEC' AND bloquant = 1) x;
        DECLARE @msg NVARCHAR(600) = N'Contrôle bloquant en échec sur le lot ' + CAST(@id_chargement AS NVARCHAR(10))
                                   + N' (' + @codes + N') : cubes non traités, ils gardent les données de la veille.';
        THROW 50021, @msg, 1;
    END
END;
GO
