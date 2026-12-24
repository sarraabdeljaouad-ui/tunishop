/* =====================================================================
   TuniShop · Vues sur la dernière photo publiée
   Schéma courant : ce que lisent la boutique, Power BI et les applications. Chaque vue donne la photo la plus récente.
   À lancer après la première publication complète. Rejouable. Ne modifie aucune table.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_ANALYTICS;
GO
DECLARE @manquantes NVARCHAR(2000) = N'';
SELECT @manquantes = @manquantes + t.nom + N' '
FROM (VALUES (N'dm01_actions_segments'), (N'dm02_profil_clusters'), (N'dm_clusters_clients'), (N'dm_recos_achetent_aussi'),
             (N'dm_regles_association'), (N'dm_segments_rfm'), (N'eda00_synthese_qualite'), (N'eda_g03_vue_ensemble_annuelle'),
             (N'eda_hypotheses'), (N'ml03_importance'), (N'ml_metriques_churn'), (N'ml_metriques_demande'),
             (N'ml_metriques_retard'), (N'ml_metriques_ventes'), (N'ml_pred_churn_test'), (N'ml_pred_demande_test'),
             (N'ml_pred_retard_test'), (N'ml_pred_ventes_prevision'), (N'ml_pred_ventes_test'), (N'ml_registre_modeles'),
             (N'ml_scores_churn_actuels'), (N'ml_scores_demande'), (N'ml_scores_retard_en_cours'), (N'ml_suivi'),
             (N'ml_suivi_historique'), (N'ml_valeur_clients'), (N'tm_avis'), (N'tm_avis_themes'),
             (N'tm_verification_faits')) AS t(nom)
WHERE OBJECT_ID(N'analyse.' + t.nom, N'U') IS NULL;
IF @manquantes <> N''
BEGIN
    RAISERROR(N'Tables absentes du schéma analyse : %s. Lancer d''abord executer_analyse.py. Rien n''est créé.', 16, 1, @manquantes);
    SET NOEXEC ON;
END
GO
/* ================================================================ 1. Data mining */
/* --- Segments RFM et groupes k-means (fiche client, Clients, Marketing) */
CREATE OR ALTER VIEW courant.v_dm_clients
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.dm_segments_rfm)
SELECT s.client_sk, s.date_observation, s.periode,
       s.score_r, s.score_f, s.score_m, s.code_rfm, s.segment_rfm,
       k.cluster,
       CASE WHEN s.date_observation = MAX(s.date_observation) OVER () THEN 1 ELSE 0 END AS est_derniere_observation,
       s.date_photo,
       N'photo du ' + CONVERT(NCHAR(10), s.date_photo, 103) AS source
FROM analyse.dm_segments_rfm AS s
JOIN photo AS p ON s.date_photo = p.d
LEFT JOIN analyse.dm_clusters_clients AS k
       ON k.client_sk = s.client_sk AND k.date_observation = s.date_observation AND k.date_photo = s.date_photo;
GO

/* --- Règles d'association par catégorie (« Achetés avec ») ; colonnes de validation sur l'année de test */
CREATE OR ALTER VIEW courant.v_dm_regles
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.dm_regles_association)
SELECT r.niveau, r.antecedents, r.consequents, r.support, r.confidence, r.lift,
       r.support_test, r.confidence_test, r.lift_test, r.stable,
       r.date_photo, N'photo du ' + CONVERT(NCHAR(10), r.date_photo, 103) AS source
FROM analyse.dm_regles_association AS r
JOIN photo AS p ON r.date_photo = p.d;
GO

/* --- Avis analysés (Voix du client, fiche produit) */
CREATE OR ALTER VIEW courant.v_tm_avis
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.tm_avis),
premiere_livraison AS (
    SELECT l.commande_id, t.nom_transporteur,
           ROW_NUMBER() OVER (PARTITION BY l.commande_id ORDER BY l.livraison_id) AS rang
    FROM TuniShop_DWH.bi.v_fact_livraisons AS l
    JOIN TuniShop_DWH.bi.v_dim_transporteur AS t ON t.transporteur_sk = l.transporteur_sk
)
SELECT a.avis_id, a.commande_id, a.client_sk, c.client_id, a.produit_id, a.categorie,
       a.date_avis, a.note, a.sentiment_dwh, a.langue, a.texte_nettoye, a.texte_fr,
       a.themes, a.nb_themes, a.polarite_globale, a.coherence,
       tr.nom_transporteur AS transporteur,
       a.date_photo, N'photo du ' + CONVERT(NCHAR(10), a.date_photo, 103) AS source
FROM analyse.tm_avis AS a
JOIN photo AS p ON a.date_photo = p.d
LEFT JOIN TuniShop_DWH.bi.v_dim_client AS c ON c.client_sk = a.client_sk
LEFT JOIN premiere_livraison AS tr ON tr.commande_id = a.commande_id AND tr.rang = 1;
GO

CREATE OR ALTER VIEW courant.v_tm_avis_themes
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.tm_avis_themes)
SELECT t.avis_id, t.theme, t.polarite, t.langue,
       a.commande_id, a.client_id, a.produit_id, a.categorie, a.date_avis,
       DATEFROMPARTS(YEAR(a.date_avis), MONTH(a.date_avis), 1) AS mois,
       a.note, a.transporteur, a.date_photo, a.source
FROM analyse.tm_avis_themes AS t
JOIN photo AS p ON t.date_photo = p.d
JOIN courant.v_tm_avis AS a ON a.avis_id = t.avis_id;
GO

CREATE OR ALTER VIEW courant.v_tm_verification_faits
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.tm_verification_faits)
SELECT v.theme, v.polarite, v.avis, v.part_colis_en_retard, v.part_retour,
       v.motifs_lies, v.part_retour_motif_lie,
       v.date_photo, N'photo du ' + CONVERT(NCHAR(10), v.date_photo, 103) AS source
FROM analyse.tm_verification_faits AS v
JOIN photo AS p ON v.date_photo = p.d;
GO

/* ================================================================ 2. Boutique */
-- Une ligne par client, celle de sa version courante
CREATE OR ALTER VIEW courant.v_boutique_recos
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.dm_recos_achetent_aussi)
SELECT r.produit_id, r.rang, r.produit_reco_id, r.regle, r.date_photo
FROM analyse.dm_recos_achetent_aussi AS r
JOIN photo AS p ON r.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_boutique_fidelite
AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.dm_segments_rfm),
jour AS (SELECT MAX(s.date_observation) AS j FROM analyse.dm_segments_rfm AS s JOIN photo AS p ON s.date_photo = p.d),
lignes AS (
    SELECT c.client_id, s.segment_rfm, s.date_observation, s.date_photo,
           ROW_NUMBER() OVER (PARTITION BY c.client_id ORDER BY c.est_courant DESC, s.client_sk DESC) AS rang
    FROM analyse.dm_segments_rfm AS s
    JOIN photo AS p ON s.date_photo = p.d
    JOIN jour AS j ON s.date_observation = j.j
    JOIN TuniShop_DWH.bi.v_dim_client AS c ON c.client_sk = s.client_sk
)
SELECT client_id, segment_rfm, date_observation, date_photo
FROM lignes WHERE rang = 1;
GO

/* ================================================================ 3. Dimensions (Power BI) */
CREATE OR ALTER VIEW courant.v_dim_client AS
SELECT c.client_sk, c.client_id, c.type_client, c.genre, c.tranche_age, c.gouvernorat, c.region, c.ville,
       c.canal_inscription, c.cohorte_inscription, c.segment_fidelite, c.est_courant
FROM TuniShop_DWH.bi.v_dim_client AS c;
GO
CREATE OR ALTER VIEW courant.v_dim_produit AS
SELECT p.produit_id, p.sku, p.nom_produit, p.marque, p.categorie, p.sous_categorie, p.gamme_prix, p.statut_produit,
       p.prix_catalogue_ttc
FROM TuniShop_DWH.bi.v_dim_produit AS p
WHERE p.est_courant = 1;
GO
-- La prévision va jusqu'à fin 2027
CREATE OR ALTER VIEW courant.v_dim_mois AS
SELECT DATEFROMPARTS(d.annee, d.mois, 1) AS mois, d.annee, d.trimestre, d.mois AS numero_mois,
       MIN(d.nom_mois) AS nom_mois, MIN(d.annee_mois) AS annee_mois,
       SUM(CASE WHEN d.est_ramadan = 1 THEN 1 ELSE 0 END) AS jours_ramadan
FROM TuniShop_DWH.bi.v_dim_date AS d
WHERE d.annee BETWEEN 2023 AND 2027
GROUP BY d.annee, d.trimestre, d.mois;
GO

/* ================================================================ 4. EDA */
CREATE OR ALTER VIEW courant.v_eda_hypotheses AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.eda_hypotheses)
SELECT h.question, CAST(SUBSTRING(h.question, 2, 3) AS INT) AS ordre, h.theme, h.question_metier, h.hypothese,
       h.verdict, h.constat, h.notebook, h.date_photo, N'photo du ' + CONVERT(NCHAR(10), h.date_photo, 103) AS source
FROM analyse.eda_hypotheses AS h JOIN photo AS p ON h.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_eda_qualite AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.eda00_synthese_qualite)
SELECT q.controle, q.libelle, q.verifications, q.ok, q.ecart, q.info, q.statut,
       q.date_photo, N'photo du ' + CONVERT(NCHAR(10), q.date_photo, 103) AS source
FROM analyse.eda00_synthese_qualite AS q JOIN photo AS p ON q.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_eda_vue_ensemble AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.eda_g03_vue_ensemble_annuelle)
SELECT v.annee, v.commandes_passees, v.commandes_reconnues, v.ca_reconnu_ttc, v.clients_actifs, v.panier_moyen_ttc,
       v.taux_retard, v.note_moyenne, v.date_photo, N'photo du ' + CONVERT(NCHAR(10), v.date_photo, 103) AS source
FROM analyse.eda_g03_vue_ensemble_annuelle AS v JOIN photo AS p ON v.date_photo = p.d;
GO

/* ================================================================ 5. Data mining */
CREATE OR ALTER VIEW courant.v_dm02_profil_clusters AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.dm02_profil_clusters)
SELECT c.cluster, c.clients, c.recence_mediane_j, c.frequence_mediane, c.montant_median_ttc, c.panier_median_ttc,
       c.part_mobile, c.part_coupon, c.categories_medianes, c.part_retard, c.professionnels, c.part_clients,
       c.date_photo, N'photo du ' + CONVERT(NCHAR(10), c.date_photo, 103) AS source
FROM analyse.dm02_profil_clusters AS c JOIN photo AS p ON c.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_dm01_actions_segments AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.dm01_actions_segments)
SELECT s.segment_rfm, s.part_clients, s.part_montant, s.montant_median_ttc, s.churn_apprentissage, s.churn_test,
       s.action_recommandee, s.date_photo, N'photo du ' + CONVERT(NCHAR(10), s.date_photo, 103) AS source
FROM analyse.dm01_actions_segments AS s JOIN photo AS p ON s.date_photo = p.d;
GO

/* ================================================================ 6. Prédictions sur l'année de test */
CREATE OR ALTER VIEW courant.v_ml_ventes AS
WITH pt AS (SELECT MAX(date_photo) AS d FROM analyse.ml_pred_ventes_test),
     pp AS (SELECT MAX(date_photo) AS d FROM analyse.ml_pred_ventes_prevision)
SELECT v.mois, v.categorie, CONCAT(N'Test ', YEAR(v.mois)) AS periode, v.reel AS ca_reel_ttc,
       v.prevision AS ca_prevu_ttc, v.[Holt-Winters (référence)] AS ca_reference_ttc, v.prevision - v.reel AS ecart_ttc,
       v.date_photo, N'photo du ' + CONVERT(NCHAR(10), v.date_photo, 103) AS source
FROM analyse.ml_pred_ventes_test AS v JOIN pt ON v.date_photo = pt.d
UNION ALL
SELECT f.mois, f.categorie, N'Prévision', NULL, f.prevision_ca_ttc, NULL, NULL,
       f.date_photo, N'photo du ' + CONVERT(NCHAR(10), f.date_photo, 103)
FROM analyse.ml_pred_ventes_prevision AS f JOIN pp ON f.date_photo = pp.d;
GO
CREATE OR ALTER VIEW courant.v_ml_churn AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_pred_churn_test),
     seg AS (SELECT MAX(date_photo) AS d FROM analyse.dm_segments_rfm)
SELECT c.client_sk, c.date_observation, c.churn AS churn_reel, c.proba_churn, c.prediction AS alerte_churn,
       NTILE(10) OVER (PARTITION BY c.date_observation ORDER BY c.proba_churn DESC) AS decile_risque,
       s.segment_rfm, k.cluster, c.date_photo, N'photo du ' + CONVERT(NCHAR(10), c.date_photo, 103) AS source
FROM analyse.ml_pred_churn_test AS c
JOIN photo AS p ON c.date_photo = p.d
LEFT JOIN analyse.dm_segments_rfm AS s
       ON s.client_sk = c.client_sk AND s.date_observation = c.date_observation AND s.date_photo = (SELECT d FROM seg)
LEFT JOIN analyse.dm_clusters_clients AS k
       ON k.client_sk = c.client_sk AND k.date_observation = c.date_observation AND k.date_photo = (SELECT d FROM seg);
GO
CREATE OR ALTER VIEW courant.v_ml_demande AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_pred_demande_test)
SELECT d.produit_id, d.mois, d.categorie, d.quantite AS quantite_reelle, d.prevision_retenue AS quantite_prevue,
       d.[Gradient boosting (Poisson)] AS quantite_gb_poisson, d.[Naïf saisonnier] AS quantite_naif,
       ABS(d.prevision_retenue - d.quantite) AS erreur_absolue,
       d.[Moyenne de l'année précédente (référence)] AS quantite_reference,
       d.date_photo, N'photo du ' + CONVERT(NCHAR(10), d.date_photo, 103) AS source
FROM analyse.ml_pred_demande_test AS d JOIN photo AS p ON d.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_ml_retard AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_pred_retard_test)
SELECT r.livraison_id, r.date_expedition, DATEFROMPARTS(YEAR(r.date_expedition), MONTH(r.date_expedition), 1) AS mois,
       r.transporteur, r.en_retard AS retard_reel, r.proba_retard,
       NTILE(5) OVER (ORDER BY r.proba_retard DESC) AS quintile_risque,
       f.client_sk, e.nom_entrepot, g.region, g.zone_livraison, f.retard_j, f.statut_livraison,
       r.date_photo, N'photo du ' + CONVERT(NCHAR(10), r.date_photo, 103) AS source
FROM analyse.ml_pred_retard_test AS r
JOIN photo AS p ON r.date_photo = p.d
LEFT JOIN TuniShop_DWH.bi.v_fact_livraisons AS f ON f.livraison_id = r.livraison_id
LEFT JOIN TuniShop_DWH.bi.v_dim_entrepot    AS e ON e.entrepot_sk = f.entrepot_sk
LEFT JOIN TuniShop_DWH.bi.v_dim_geographie  AS g ON g.geographie_sk = f.geographie_sk;
GO

/* ================================================================ 7. Comparaison des modèles */
CREATE OR ALTER VIEW courant.v_ml_modeles AS
WITH pv AS (SELECT MAX(date_photo) AS d FROM analyse.ml_metriques_ventes),
     pc AS (SELECT MAX(date_photo) AS d FROM analyse.ml_metriques_churn),
     pd AS (SELECT MAX(date_photo) AS d FROM analyse.ml_metriques_demande),
     pr AS (SELECT MAX(date_photo) AS d FROM analyse.ml_metriques_retard)
SELECT N'Prévision des ventes' AS cas, modele, role, N'MAPE' AS mesure, N'plus bas = mieux' AS sens,
       MAPE_validation AS valeur_validation, MAPE_total AS valeur_test, gain_vs_reference, CAST(retenu AS BIT) AS retenu,
       date_photo, N'photo du ' + CONVERT(NCHAR(10), date_photo, 103) AS source
FROM analyse.ml_metriques_ventes WHERE date_photo = (SELECT d FROM pv)
UNION ALL
SELECT N'Churn', modele, role, N'AUC', N'plus haut = mieux', AUC_validation, AUC, NULL, CAST(retenu AS BIT),
       date_photo, N'photo du ' + CONVERT(NCHAR(10), date_photo, 103)
FROM analyse.ml_metriques_churn WHERE date_photo = (SELECT d FROM pc)
UNION ALL
SELECT N'Demande par produit', modele, role, N'WAPE', N'plus bas = mieux', WAPE_validation, WAPE_produit_mois,
       gain_vs_reference, CAST(retenu AS BIT), date_photo, N'photo du ' + CONVERT(NCHAR(10), date_photo, 103)
FROM analyse.ml_metriques_demande WHERE date_photo = (SELECT d FROM pd)
UNION ALL
SELECT N'Retard de livraison', modele, role, N'AUC', N'plus haut = mieux', AUC_validation, AUC, NULL, CAST(retenu AS BIT),
       date_photo, N'photo du ' + CONVERT(NCHAR(10), date_photo, 103)
FROM analyse.ml_metriques_retard WHERE date_photo = (SELECT d FROM pr);
GO
CREATE OR ALTER VIEW courant.v_ml03_importance AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml03_importance)
SELECT i.cle, i.perte_AUC, i.date_photo, N'photo du ' + CONVERT(NCHAR(10), i.date_photo, 103) AS source
FROM analyse.ml03_importance AS i JOIN photo AS p ON i.date_photo = p.d;
GO

/* ================================================================ 8. Scores du jour, valeur client, registre, suivi */
CREATE OR ALTER VIEW courant.v_ml_scores_churn AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_scores_churn_actuels)
SELECT s.client_sk, s.date_scoring, s.segment_rfm, s.cluster, s.recence_j, s.frequence, s.montant_reconnu_ttc,
       s.proba_churn, s.alerte_churn, s.decile_risque, s.version_modele,
       c.client_id, c.type_client, c.region, c.ville, c.canal_inscription,
       s.date_photo, N'photo du ' + CONVERT(NCHAR(10), s.date_photo, 103) AS source
FROM analyse.ml_scores_churn_actuels AS s
JOIN photo AS p ON s.date_photo = p.d
LEFT JOIN TuniShop_DWH.bi.v_dim_client AS c ON c.client_sk = s.client_sk;
GO
CREATE OR ALTER VIEW courant.v_ml_scores_retard AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_scores_retard_en_cours)
SELECT r.livraison_id, r.commande_id, r.date_expedition, r.transporteur, r.region, r.zone_livraison, r.entrepot,
       r.proba_retard, r.alerte_retard, r.date_scoring, r.version_modele,
       r.date_photo, N'photo du ' + CONVERT(NCHAR(10), r.date_photo, 103) AS source
FROM analyse.ml_scores_retard_en_cours AS r JOIN photo AS p ON r.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_ml_scores_demande AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_scores_demande)
SELECT d.produit_id, p.nom_produit, d.categorie, d.mois, d.quantite_prevue, d.stock_depart, d.demande_cumulee,
       d.rupture_sans_reappro, d.date_scoring, d.version_modele, d.quantite_plancher,
       d.date_photo, N'photo du ' + CONVERT(NCHAR(10), d.date_photo, 103) AS source
FROM analyse.ml_scores_demande AS d
JOIN photo AS ph ON d.date_photo = ph.d
LEFT JOIN TuniShop_DWH.bi.v_dim_produit AS p ON p.produit_id = d.produit_id AND p.est_courant = 1;
GO
CREATE OR ALTER VIEW courant.v_ml_valeur_clients AS
-- Toutes les colonnes publiées par le notebook 10, plus le client_id du DWH
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_valeur_clients)
SELECT c.client_id, v.*, N'photo du ' + CONVERT(NCHAR(10), v.date_photo, 103) AS source
FROM analyse.ml_valeur_clients AS v
JOIN photo AS p ON v.date_photo = p.d
LEFT JOIN TuniShop_DWH.bi.v_dim_client AS c ON c.client_sk = v.client_sk;
GO
CREATE OR ALTER VIEW courant.v_ml_registre AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_registre_modeles)
SELECT r.nom, r.cas, r.role, r.version_modele AS version, r.appris_le, r.periode_apprentissage, r.lignes_apprentissage,
       r.nb_variables, r.seuil, r.empreinte_donnees, r.source, r.notes,
       r.date_photo, N'photo du ' + CONVERT(NCHAR(10), r.date_photo, 103) AS source_photo
FROM analyse.ml_registre_modeles AS r JOIN photo AS p ON r.date_photo = p.d;
GO
CREATE OR ALTER VIEW courant.v_ml_suivi AS
WITH photo AS (SELECT MAX(date_photo) AS d FROM analyse.ml_suivi)
SELECT s.cas, s.objet, s.periode, s.indicateur, s.valeur, s.seuil, s.statut,
       s.date_photo, N'photo du ' + CONVERT(NCHAR(10), s.date_photo, 103) AS source
FROM analyse.ml_suivi AS s JOIN photo AS p ON s.date_photo = p.d;
GO
-- Historique : toutes les photos
CREATE OR ALTER VIEW courant.v_ml_suivi_historique AS
SELECT h.date_donnees, h.calcule_le, h.cas, h.objet, h.periode, h.indicateur, h.valeur, h.seuil, h.statut,
       h.date_photo, N'photo du ' + CONVERT(NCHAR(10), h.date_photo, 103) AS source
FROM analyse.ml_suivi_historique AS h;
GO

/* ================================================================ 9. Client */
CREATE OR ALTER VIEW courant.v_client_identite AS
WITH dernier_score AS (
    SELECT s.*, ROW_NUMBER() OVER (PARTITION BY s.client_id ORDER BY s.date_scoring DESC) AS rang
    FROM courant.v_ml_scores_churn AS s
)
SELECT c.client_id, c.nom_complet, c.type_client, c.genre, c.tranche_age, c.gouvernorat, c.region, c.ville,
       c.canal_inscription, c.date_inscription, c.cohorte_inscription, c.segment_fidelite, c.opt_in_email, c.opt_in_sms,
       ds.date_scoring, ds.proba_churn, ds.alerte_churn, ds.decile_risque, ds.segment_rfm, ds.cluster, ds.recence_j,
       ds.frequence, ds.montant_reconnu_ttc, ds.version_modele, a.action_recommandee, ds.source
FROM TuniShop_DWH.bi.v_dim_client AS c
LEFT JOIN dernier_score AS ds ON ds.client_id = c.client_id AND ds.rang = 1
LEFT JOIN courant.v_dm01_actions_segments AS a ON a.segment_rfm = ds.segment_rfm
WHERE c.est_courant = 1 AND c.est_supprime = 0 AND c.client_sk > 0;
GO

/* ================================================================ 10. Publications et photo */
CREATE OR ALTER VIEW courant.v_publications AS
WITH d AS (SELECT j.*, ROW_NUMBER() OVER (PARTITION BY j.table_sql ORDER BY j.publie_le DESC, j.id_publication DESC) AS rang
           FROM analyse.journal_publication AS j)
SELECT d.table_sql,
       CASE WHEN d.table_sql LIKE N'%.eda%' THEN N'EDA' WHEN d.table_sql LIKE N'%.dm%' OR d.table_sql LIKE N'%.tm%'
            THEN N'Data mining' ELSE N'Machine learning' END AS phase,
       d.source_fichier AS notebook, d.partage, d.lignes, d.mode_source, d.publie_le, d.publie_par,
       d.date_photo, N'photo du ' + CONVERT(NCHAR(10), d.date_photo, 103) AS source
FROM d WHERE d.rang = 1 AND OBJECT_ID(d.table_sql) IS NOT NULL;   -- une table renommée ou supprimée reste au journal, pas à l'écran
GO
-- Une ligne : date et libellé de la photo des modèles (lus par les écrans), dernière photo RFM et dernière année
-- du text mining
CREATE OR ALTER VIEW courant.v_photo AS
SELECT x.date_photo,
       N'photo du ' + CONVERT(NCHAR(10), x.date_photo, 103) AS source,
       (SELECT MAX(date_observation) FROM courant.v_dm_clients) AS date_rfm,
       (SELECT YEAR(MAX(date_avis)) FROM courant.v_tm_avis) AS derniere_annee_tm
FROM (SELECT MAX(date_photo) AS date_photo FROM analyse.ml_scores_churn_actuels) AS x;
GO
SET NOEXEC OFF;
GO
SET NOEXEC OFF;
GO
