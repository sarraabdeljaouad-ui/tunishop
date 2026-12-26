/* =====================================================================
   TuniShop · Vues et fonctions de l'application, dans TuniShop_DWH
   Sarra Abdeljaouad

   Schéma app : ce que lisent le back-office et la vue 360. Les calculs sont ici, pas dans les écrans.
   Rejouable : CREATE OR ALTER. N'écrit aucune donnée.
   À jouer par : python installer.py deployer
   ===================================================================== */
USE [TuniShop_DWH];
GO
IF SCHEMA_ID(N'app') IS NULL EXEC (N'CREATE SCHEMA app AUTHORIZATION dbo;');
GO

/* ---------- État des données ---------- */

/* Date des données et derniers lots de la chaîne de nuit : une ligne. */
CREATE OR ALTER VIEW app.v_etat_donnees
AS
SELECT
    (SELECT MAX(d.[date])
       FROM bi.v_fact_commandes AS f
       JOIN bi.v_dim_date AS d ON d.date_sk = f.date_commande_sk)        AS date_derniere_commande,
    dl.id_chargement                                                       AS id_dernier_lot,
    dl.statut                                                              AS statut_dernier_lot,
    dl.date_debut                                                          AS date_debut_dernier_lot,
    dl.date_fin                                                            AS date_fin_dernier_lot,
    dl.duree_s                                                             AS duree_s_dernier_lot,
    dr.id_chargement                                                       AS id_dernier_lot_reussi,
    dr.statut                                                              AS statut_dernier_lot_reussi,
    dr.date_fin                                                            AS date_fin_dernier_lot_reussi
FROM (SELECT 1 AS un) AS u
OUTER APPLY (SELECT TOP (1) id_chargement, statut, date_debut, date_fin, duree_s
               FROM TuniShop_ADMIN.audit.execution_lot
              WHERE date_fin IS NOT NULL
              ORDER BY id_chargement DESC) AS dl
OUTER APPLY (SELECT TOP (1) id_chargement, statut, date_fin
               FROM TuniShop_ADMIN.audit.execution_lot
              WHERE date_fin IS NOT NULL AND statut IN ('SUCCES', 'AVERTISSEMENT')
              ORDER BY id_chargement DESC) AS dr;
GO

/* ---------- Dashboard ---------- */

/* Les 11 cartes KPI. */
CREATE OR ALTER FUNCTION app.fn_dashboard_kpi (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH c AS (
    SELECT f.commande_id, f.est_ca_reconnu, f.montant_total_ttc, f.montant_rembourse_ttc,
           s.statut_commande, cl.client_id
      FROM bi.v_fact_commandes AS f
      JOIN bi.v_dim_date AS d             ON d.date_sk = f.date_commande_sk
      JOIN bi.v_dim_statut_commande AS s  ON s.statut_commande_sk = f.statut_commande_sk
      JOIN bi.v_dim_client AS cl          ON cl.client_sk = f.client_sk
     WHERE d.[date] BETWEEN @debut AND @fin
)
SELECT
    (SELECT COUNT(*) FROM c)                                                             AS commandes_passees,
    (SELECT SUM(CAST(est_ca_reconnu AS INT)) FROM c)                                     AS commandes_reconnues,
    (SELECT SUM(CASE WHEN est_ca_reconnu = 1 THEN montant_total_ttc END) FROM c)         AS ca_reconnu_ttc,
    (SELECT COUNT(DISTINCT CASE WHEN statut_commande <> 'paiement_echoue' AND client_id LIKE 'CLI%' THEN client_id END) FROM c)
                                                                                         AS clients_actifs,
    (SELECT SUM(CASE WHEN est_ca_reconnu = 1 THEN montant_rembourse_ttc END) FROM c)     AS rembourse_ttc,
    (SELECT SUM(CASE WHEN statut_commande = 'livraison_echouee' THEN 1 ELSE 0 END) FROM c) AS livraisons_echouees,
    (SELECT SUM(CASE WHEN statut_commande = 'paiement_echoue' THEN 1 ELSE 0 END) FROM c)   AS paiements_echoues,
    (SELECT COUNT(DISTINCT client_id) FROM bi.v_dim_client
      WHERE client_id LIKE 'CLI%' AND date_inscription <= @fin)                          AS clients_inscrits,
    l.livraisons_livrees, l.livraisons_en_retard,
    a.nb_avis, a.note_moyenne,
    v.ca_ht_reconnu, v.marge_brute_ht,
    h.achats_ht, h.commandes_fournisseur
FROM (SELECT SUM(CASE WHEN lv.est_livree = 1 THEN 1 ELSE 0 END)  AS livraisons_livrees,
             SUM(CASE WHEN lv.retard_j > 0 THEN 1 ELSE 0 END)    AS livraisons_en_retard
        FROM bi.v_fact_livraisons AS lv
        JOIN bi.v_dim_date AS d ON d.date_sk = lv.date_expedition_sk
       WHERE d.[date] BETWEEN @debut AND @fin) AS l
CROSS JOIN (SELECT COUNT(*) AS nb_avis, AVG(1.0 * av.note) AS note_moyenne
              FROM bi.v_fact_avis AS av
              JOIN bi.v_dim_date AS d ON d.date_sk = av.date_avis_sk
             WHERE d.[date] BETWEEN @debut AND @fin) AS a
CROSS JOIN (SELECT SUM(CASE WHEN fv.est_ca_reconnu = 1 THEN fv.montant_ht END)     AS ca_ht_reconnu,
                   SUM(CASE WHEN fv.est_ca_reconnu = 1 THEN fv.marge_brute_ht END) AS marge_brute_ht
              FROM bi.v_fact_ventes AS fv
              JOIN bi.v_dim_date AS d ON d.date_sk = fv.date_commande_sk
             WHERE d.[date] BETWEEN @debut AND @fin) AS v
CROSS JOIN (SELECT SUM(fa.montant_ht) AS achats_ht, COUNT(DISTINCT fa.commande_fournisseur_id) AS commandes_fournisseur
              FROM bi.v_fact_achats_fournisseur AS fa
              JOIN bi.v_dim_date AS d ON d.date_sk = fa.date_commande_sk
             WHERE d.[date] BETWEEN @debut AND @fin) AS h;
GO

/* CA reconnu TTC par mois (numéro du mois, pour superposer N et N-1). */
CREATE OR ALTER FUNCTION app.fn_dashboard_ca_mensuel (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT d.mois, SUM(f.montant_total_ttc) AS ca_reconnu_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d ON d.date_sk = f.date_commande_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1
 GROUP BY d.mois;
GO

/* Statut des commandes de la période. */
CREATE OR ALTER FUNCTION app.fn_dashboard_statuts (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT s.statut_commande, s.libelle_statut, COUNT(*) AS commandes
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d            ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_statut_commande AS s ON s.statut_commande_sk = f.statut_commande_sk
 WHERE d.[date] BETWEEN @debut AND @fin
 GROUP BY s.statut_commande, s.libelle_statut;
GO

/* Top 5 produits par CA reconnu TTC (lignes de vente). */
CREATE OR ALTER FUNCTION app.fn_dashboard_top_produits (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT TOP (5) p.produit_id, p.nom_produit, p.categorie,
       SUM(fv.montant_ttc)                                         AS ca_ttc,
       SUM(fv.quantite)                                            AS quantite,
       SUM(fv.marge_brute_ht) / NULLIF(SUM(fv.montant_ht), 0)      AS taux_marge
  FROM bi.v_fact_ventes AS fv
  JOIN bi.v_dim_date AS d    ON d.date_sk = fv.date_commande_sk
  JOIN bi.v_dim_produit AS p ON p.produit_sk = fv.produit_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND fv.est_ca_reconnu = 1
 GROUP BY p.produit_id, p.nom_produit, p.categorie
 ORDER BY SUM(fv.montant_ttc) DESC, p.produit_id;
GO

/* Chiffre d'affaires par mode de paiement. */
CREATE OR ALTER FUNCTION app.fn_dashboard_paiements (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT CASE WHEN m.mode_paiement_sk > 0 THEN m.libelle_mode_paiement ELSE 'Non renseigné' END AS mode_paiement,
       SUM(f.montant_total_ttc) AS ca_reconnu_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d          ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_mode_paiement AS m ON m.mode_paiement_sk = f.mode_paiement_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1
 GROUP BY CASE WHEN m.mode_paiement_sk > 0 THEN m.libelle_mode_paiement ELSE 'Non renseigné' END;
GO

/* Chiffre d'affaires par canal de vente. */
CREATE OR ALTER FUNCTION app.fn_dashboard_canaux (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT g.groupe_canal, SUM(f.montant_total_ttc) AS ca_reconnu_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d  ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_canal AS c ON c.canal_sk = f.canal_sk
 CROSS APPLY (SELECT CASE WHEN c.canal = 'application_mobile'                         THEN 'Application mobile'
                          WHEN c.canal = 'site_web' AND c.appareil = 'mobile'         THEN 'Site web mobile'
                          WHEN c.canal = 'site_web' AND c.appareil = 'ordinateur'     THEN 'Site web ordinateur'
                          WHEN c.canal = 'reseaux_sociaux'                            THEN 'Réseaux sociaux'
                          ELSE 'Autres' END AS groupe_canal) AS g
 WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1
 GROUP BY g.groupe_canal;
GO

/* Ventes par catégorie : réel et prévu, sur les mois complets de la période. */
CREATE OR ALTER FUNCTION app.fn_dashboard_categories (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH mois_complets AS (
    SELECT DISTINCT DATEFROMPARTS(d.annee, d.mois, 1) AS mois
      FROM bi.v_dim_date AS d
     WHERE d.[date] BETWEEN @debut AND @fin AND EOMONTH(d.[date]) <= @fin
), reel AS (
    SELECT p.categorie, SUM(fv.montant_ttc) AS ca_reel_ttc
      FROM bi.v_fact_ventes AS fv
      JOIN bi.v_dim_date AS d    ON d.date_sk = fv.date_commande_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = fv.produit_sk
     WHERE fv.est_ca_reconnu = 1 AND DATEFROMPARTS(d.annee, d.mois, 1) IN (SELECT mois FROM mois_complets)
     GROUP BY p.categorie
), prevu AS (
    SELECT v.categorie, SUM(v.ca_prevu_ttc) AS ca_prevu_ttc
      FROM TuniShop_ANALYTICS.courant.v_ml_ventes AS v
     WHERE CAST(v.mois AS DATE) IN (SELECT mois FROM mois_complets)
     GROUP BY v.categorie
)
SELECT COALESCE(r.categorie, p.categorie) AS categorie, r.ca_reel_ttc, p.ca_prevu_ttc,
       (SELECT COUNT(*) FROM mois_complets) AS nb_mois
  FROM reel AS r
  FULL JOIN prevu AS p ON p.categorie = r.categorie;
GO

/* À traiter, partie sans modèle :
   - commandes en préparation ou expédiées : état actuel, quelle que soit la période ;
   - fournisseurs dont la ponctualité a baissé de plus de 5 points par rapport à la même période de l'année précédente.
     Ponctualité = part des lignes reçues sans retard, parmi celles commandées au moins 60 jours avant la fin. */
CREATE OR ALTER FUNCTION app.fn_dashboard_a_traiter (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH lignes AS (
    SELECT fo.fournisseur_id,
           CASE WHEN d.[date] BETWEEN @debut AND DATEADD(DAY, -60, @fin) THEN 'N'
                WHEN d.[date] BETWEEN DATEADD(YEAR, -1, @debut) AND DATEADD(DAY, -60, DATEADD(YEAR, -1, @fin)) THEN 'N1'
           END AS periode,
           CASE WHEN fa.retard_appro_j > 0 THEN 0.0 ELSE 1.0 END AS a_l_heure
      FROM bi.v_fact_achats_fournisseur AS fa
      JOIN bi.v_dim_date AS d         ON d.date_sk = fa.date_commande_sk
      JOIN bi.v_dim_fournisseur AS fo ON fo.fournisseur_sk = fa.fournisseur_sk
     WHERE fa.date_reception_sk > 0
), f AS (
    SELECT fournisseur_id,
           AVG(CASE WHEN periode = 'N'  THEN a_l_heure END) AS ponctualite,
           AVG(CASE WHEN periode = 'N1' THEN a_l_heure END) AS ponctualite_n1
      FROM lignes
     WHERE periode IS NOT NULL
     GROUP BY fournisseur_id
)
SELECT
    (SELECT COUNT(*) FROM bi.v_fact_commandes AS c
       JOIN bi.v_dim_statut_commande AS s ON s.statut_commande_sk = c.statut_commande_sk
      WHERE s.statut_commande IN ('en_preparation', 'expediee'))                           AS commandes_en_cours,
    (SELECT COUNT(*) FROM f WHERE ponctualite < ponctualite_n1 - 0.05)                     AS fournisseurs_degrades,
    (SELECT COUNT(*) FROM f WHERE ponctualite IS NOT NULL AND ponctualite_n1 IS NOT NULL)  AS fournisseurs_mesures;
GO

/* ---------- Commandes, clients et marketing ---------- */

/* Canal de vente regroupé. */
CREATE OR ALTER VIEW app.v_canal
AS
SELECT c.canal_sk, c.canal, c.appareil,
       CASE WHEN c.canal = 'application_mobile'                     THEN 'Application mobile'
            WHEN c.canal = 'site_web' AND c.appareil = 'mobile'     THEN 'Site web mobile'
            WHEN c.canal = 'site_web' AND c.appareil = 'ordinateur' THEN 'Site web ordinateur'
            WHEN c.canal = 'site_web' AND c.appareil = 'tablette'   THEN 'Site web tablette'
            WHEN c.canal = 'reseaux_sociaux'                        THEN 'Réseaux sociaux'
            WHEN c.canal = 'non_renseigne'                          THEN 'Non renseigné'
            ELSE 'Inconnu' END AS libelle_canal
  FROM bi.v_dim_canal AS c;
GO

/* Version courante de chaque client (SCD2 : une ligne par client_id). */
CREATE OR ALTER VIEW app.v_client_courant
AS
SELECT c.client_sk, c.client_id, c.nom_complet, c.type_client, c.genre, c.tranche_age, c.gouvernorat, c.region,
       c.ville, c.canal_inscription, c.date_inscription, c.segment_fidelite
  FROM bi.v_dim_client AS c
 WHERE c.est_courant = 1 AND c.client_id LIKE 'CLI%';
GO

/* Segment RFM et groupe K-means de la dernière photo, par client_id. */
CREATE OR ALTER VIEW app.v_client_segment
AS
SELECT d.client_id, m.segment_rfm, m.cluster, m.date_observation
  FROM TuniShop_ANALYTICS.courant.v_dm_clients AS m
  JOIN TuniShop_ANALYTICS.courant.v_dim_client AS d ON d.client_sk = m.client_sk
 WHERE m.est_derniere_observation = 1;
GO

/* Transporteur de chaque commande (dernière expédition). */
CREATE OR ALTER VIEW app.v_commande_transporteur
AS
SELECT l.commande_id, t.nom_transporteur, l.livraison_id
  FROM (SELECT commande_id, livraison_id, transporteur_sk,
               ROW_NUMBER() OVER (PARTITION BY commande_id ORDER BY date_expedition_sk DESC, livraison_id DESC) AS rang
          FROM bi.v_fact_livraisons) AS l
  JOIN bi.v_dim_transporteur AS t ON t.transporteur_sk = l.transporteur_sk
 WHERE l.rang = 1;
GO

/* Liste des commandes : l'écran filtre et pagine dessus. */
CREATE OR ALTER VIEW app.v_commande_liste
AS
SELECT f.commande_id, d.[date] AS date_commande, cl.client_id, cl.nom_complet AS nom_client,
       g.gouvernorat, ca.libelle_canal AS canal,
       CASE WHEN m.mode_paiement_sk > 0 THEN m.libelle_mode_paiement ELSE 'Non renseigné' END AS mode_paiement,
       f.nb_articles, f.montant_total_ttc, t.nom_transporteur AS transporteur,
       s.statut_commande, s.libelle_statut, f.est_ca_reconnu, f.delai_livraison_j
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d               ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_client AS cl            ON cl.client_sk = f.client_sk
  JOIN bi.v_dim_statut_commande AS s    ON s.statut_commande_sk = f.statut_commande_sk
  JOIN app.v_canal AS ca                ON ca.canal_sk = f.canal_sk
  JOIN bi.v_dim_mode_paiement AS m      ON m.mode_paiement_sk = f.mode_paiement_sk
  LEFT JOIN bi.v_dim_geographie AS g    ON g.geographie_sk = f.geographie_sk
  LEFT JOIN app.v_commande_transporteur AS t ON t.commande_id = f.commande_id;
GO

/* Cartes de l'écran Commandes. */
CREATE OR ALTER FUNCTION app.fn_commandes_kpi (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT COUNT(*)                                                              AS commandes,
       SUM(CAST(f.est_ca_reconnu AS INT))                                    AS commandes_reconnues,
       SUM(CASE WHEN f.est_ca_reconnu = 1 THEN f.montant_total_ttc END)      AS ca_reconnu_ttc,
       AVG(CASE WHEN s.statut_commande IN ('livree', 'partiellement_retournee', 'retournee')
                THEN 1.0 * f.delai_livraison_j END)                          AS delai_moyen_livraison_j,
       SUM(CASE WHEN s.statut_commande IN ('annulee', 'livraison_echouee', 'paiement_echoue') THEN 1 ELSE 0 END)
                                                                             AS annulees_ou_echouees
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d            ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_statut_commande AS s ON s.statut_commande_sk = f.statut_commande_sk
 WHERE d.[date] BETWEEN @debut AND @fin;
GO

/* Motifs de retour : demandes de remboursement d'articles de la période (produit_sk > 0).
   Les remboursements de commandes entières (annulation client, produit « Non applicable ») n'en font pas partie. */
CREATE OR ALTER FUNCTION app.fn_commandes_motifs (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT CASE WHEN mr.motif_retour_sk > 0 THEN mr.libelle_motif ELSE 'Non renseigné' END AS motif,
       COUNT(*) AS lignes
  FROM bi.v_fact_remboursements AS r
  JOIN bi.v_dim_date AS d         ON d.date_sk = r.date_demande_sk
  JOIN bi.v_dim_motif_retour AS mr ON mr.motif_retour_sk = r.motif_retour_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND r.produit_sk > 0
 GROUP BY CASE WHEN mr.motif_retour_sk > 0 THEN mr.libelle_motif ELSE 'Non renseigné' END;
GO

/* Produits les plus retournés, avec leur premier motif. */
CREATE OR ALTER FUNCTION app.fn_commandes_produits_retournes (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH r AS (
    SELECT p.produit_id, p.nom_produit,
           CASE WHEN mr.motif_retour_sk > 0 THEN mr.libelle_motif ELSE 'Non renseigné' END AS motif
      FROM bi.v_fact_remboursements AS rb
      JOIN bi.v_dim_date AS d          ON d.date_sk = rb.date_demande_sk
      JOIN bi.v_dim_produit AS p       ON p.produit_sk = rb.produit_sk
      JOIN bi.v_dim_motif_retour AS mr ON mr.motif_retour_sk = rb.motif_retour_sk
     WHERE d.[date] BETWEEN @debut AND @fin AND rb.produit_sk > 0
), par_motif AS (
    SELECT produit_id, motif, COUNT(*) AS n,
           ROW_NUMBER() OVER (PARTITION BY produit_id ORDER BY COUNT(*) DESC, motif) AS rang
      FROM r GROUP BY produit_id, motif
)
SELECT TOP (5) r.produit_id, MAX(r.nom_produit) AS nom_produit, COUNT(*) AS retours,
       MAX(CASE WHEN pm.rang = 1 THEN pm.motif END) AS premier_motif,
       MAX(CASE WHEN pm.rang = 1 THEN pm.n END)     AS premier_motif_n
  FROM r
  JOIN par_motif AS pm ON pm.produit_id = r.produit_id AND pm.rang = 1
 GROUP BY r.produit_id
 ORDER BY COUNT(*) DESC, r.produit_id;
GO

/* En-tête d'une commande. */
CREATE OR ALTER FUNCTION app.fn_commande_entete (@commande_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT f.commande_id, d.[date] AS date_commande, cl.client_id, cl.nom_complet AS nom_client, cl.type_client,
       cl.ville, g.gouvernorat, g.region, s.statut_commande, s.libelle_statut, f.est_ca_reconnu,
       f.nb_lignes, f.nb_articles, f.sous_total_ttc, f.remise_coupon_ttc, f.frais_livraison_ttc,
       f.montant_total_ttc, f.montant_rembourse_ttc, f.nb_tentatives_paiement,
       CASE WHEN m.mode_paiement_sk > 0 THEN m.libelle_mode_paiement ELSE 'Non renseigné' END AS mode_paiement,
       ca.libelle_canal AS canal, ca.appareil
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d            ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_client AS cl         ON cl.client_sk = f.client_sk
  JOIN bi.v_dim_statut_commande AS s ON s.statut_commande_sk = f.statut_commande_sk
  JOIN bi.v_dim_mode_paiement AS m   ON m.mode_paiement_sk = f.mode_paiement_sk
  JOIN app.v_canal AS ca             ON ca.canal_sk = f.canal_sk
  LEFT JOIN bi.v_dim_geographie AS g ON g.geographie_sk = f.geographie_sk
 WHERE f.commande_id = @commande_id;
GO

/* Lignes, avec le stock du dernier mois connu (tous entrepôts). */
CREATE OR ALTER FUNCTION app.fn_commande_lignes (@commande_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
WITH dernier AS (SELECT MAX(date_sk) AS date_sk FROM bi.v_fact_stock_mensuel)
SELECT p.produit_id, p.nom_produit, p.categorie, v.quantite, v.prix_unitaire_ttc, v.montant_ttc,
       st.stock, dd.[date] AS date_stock
  FROM bi.v_fact_ventes AS v
  JOIN bi.v_dim_produit AS p ON p.produit_sk = v.produit_sk
  CROSS JOIN dernier
  JOIN bi.v_dim_date AS dd ON dd.date_sk = dernier.date_sk
  OUTER APPLY (SELECT SUM(sm.stock_fin_mois) AS stock
                 FROM bi.v_fact_stock_mensuel AS sm
                 JOIN bi.v_dim_produit AS p2 ON p2.produit_sk = sm.produit_sk
                WHERE sm.date_sk = dernier.date_sk AND p2.produit_id = p.produit_id) AS st
 WHERE v.commande_id = @commande_id;
GO

/* Livraisons d'une commande. */
CREATE OR ALTER FUNCTION app.fn_commande_livraisons (@commande_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT l.livraison_id, t.nom_transporteur, g.region, g.gouvernorat, l.statut_livraison, l.nb_tentatives,
       de.[date] AS date_expedition, dp.[date] AS date_prevue, dl.[date] AS date_livraison,
       l.retard_j, l.est_livree, l.est_livree_a_temps, YEAR(de.[date]) AS annee_expedition
  FROM bi.v_fact_livraisons AS l
  JOIN bi.v_dim_transporteur AS t     ON t.transporteur_sk = l.transporteur_sk
  LEFT JOIN bi.v_dim_geographie AS g  ON g.geographie_sk = l.geographie_sk
  LEFT JOIN bi.v_dim_date AS de       ON de.date_sk = l.date_expedition_sk
  LEFT JOIN bi.v_dim_date AS dp       ON dp.date_sk = l.date_prevue_sk
  LEFT JOIN bi.v_dim_date AS dl       ON dl.date_sk = l.date_livraison_sk
 WHERE l.commande_id = @commande_id;
GO

/* Retards des transporteurs dans une région, sur une année (encadré de la fiche commande). */
CREATE OR ALTER FUNCTION app.fn_transporteurs_region (@region NVARCHAR(60), @annee INT)
RETURNS TABLE
AS RETURN
SELECT t.nom_transporteur, SUM(CAST(l.est_livree AS INT)) AS livrees,
       1.0 * SUM(CASE WHEN l.retard_j > 0 THEN 1 ELSE 0 END) / NULLIF(SUM(CAST(l.est_livree AS INT)), 0) AS taux_retard
  FROM bi.v_fact_livraisons AS l
  JOIN bi.v_dim_transporteur AS t ON t.transporteur_sk = l.transporteur_sk
  JOIN bi.v_dim_geographie AS g   ON g.geographie_sk = l.geographie_sk
  JOIN bi.v_dim_date AS d         ON d.date_sk = l.date_expedition_sk
 WHERE g.region = @region AND d.annee = @annee
 GROUP BY t.nom_transporteur;
GO

/* Tentatives de paiement d'une commande. */
CREATE OR ALTER FUNCTION app.fn_commande_paiements (@commande_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT p.paiement_id, p.num_tentative, d.[date] AS date_paiement, p.statut_paiement, p.est_reussi,
       p.code_erreur, p.prestataire, p.montant_ttc
  FROM bi.v_fact_paiements AS p
  LEFT JOIN bi.v_dim_date AS d ON d.date_sk = p.date_paiement_sk
 WHERE p.commande_id = @commande_id;
GO

/* Événements de la boutique liés à la commande (2026 seulement : aucun événement avant). */
CREATE OR ALTER FUNCTION app.fn_commande_evenements (@commande_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT e.horodatage, te.type_evenement, te.libelle_type_evenement, e.resultat_paiement, e.code_erreur
  FROM bi.v_fact_evenements AS e
  JOIN bi.v_dim_type_evenement AS te ON te.type_evenement_sk = e.type_evenement_sk
 WHERE e.commande_id = @commande_id;
GO

/* Une ligne par client : identité courante, cumuls de toutes les années, dernière photo des analyses. */
CREATE OR ALTER VIEW app.v_client_liste
AS
WITH c AS (
    SELECT cl.client_id,
           COUNT(*)                                                        AS commandes,
           SUM(CAST(f.est_ca_reconnu AS INT))                              AS commandes_reconnues,
           SUM(CASE WHEN f.est_ca_reconnu = 1 THEN f.montant_total_ttc END) AS ca_reconnu_ttc,
           MAX(d.[date])                                                   AS derniere_commande
      FROM bi.v_fact_commandes AS f
      JOIN bi.v_dim_client AS cl ON cl.client_sk = f.client_sk
      JOIN bi.v_dim_date AS d    ON d.date_sk = f.date_commande_sk
     GROUP BY cl.client_id
)
SELECT k.client_id, k.nom_complet, k.type_client, k.ville, k.gouvernorat, k.date_inscription,
       k.segment_fidelite, ISNULL(c.commandes, 0) AS commandes, ISNULL(c.commandes_reconnues, 0) AS commandes_reconnues,
       ISNULL(c.ca_reconnu_ttc, 0) AS ca_reconnu_ttc, c.derniere_commande,
       s.segment_rfm AS segment_rfm, s.cluster AS groupe
  FROM app.v_client_courant AS k
  LEFT JOIN c ON c.client_id = k.client_id
  LEFT JOIN app.v_client_segment AS s ON s.client_id = k.client_id;
GO

/* Cartes et onglets de l'écran Clients. */
CREATE OR ALTER FUNCTION app.fn_clients_kpi (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT (SELECT COUNT(*) FROM app.v_client_courant WHERE date_inscription <= @fin)                       AS clients,
       (SELECT COUNT(*) FROM app.v_client_courant
         WHERE date_inscription <= @fin AND type_client NOT LIKE 'particulier%')                          AS professionnels,
       (SELECT COUNT(*) FROM app.v_client_courant WHERE date_inscription BETWEEN @debut AND @fin)          AS nouveaux;
GO

/* En-tête de la fiche client. */
CREATE OR ALTER FUNCTION app.fn_client_entete (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT l.*, k.canal_inscription, k.region
  FROM app.v_client_liste AS l
  JOIN app.v_client_courant AS k ON k.client_id = l.client_id
 WHERE l.client_id = @client_id;
GO

/* Historique SCD2 : une ligne par version du client (déménagement, segment de fidélité). */
CREATE OR ALTER FUNCTION app.fn_client_versions (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT c.client_sk, c.gouvernorat, c.ville, c.segment_fidelite, c.date_debut_validite, c.date_fin_validite, c.est_courant
  FROM bi.v_dim_client AS c
 WHERE c.client_id = @client_id;
GO

/* Commandes d'un client. */
CREATE OR ALTER FUNCTION app.fn_client_commandes (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT commande_id, date_commande, libelle_statut, statut_commande, transporteur, montant_total_ttc,
       est_ca_reconnu, mode_paiement, canal
  FROM app.v_commande_liste
 WHERE client_id = @client_id;
GO

/* Produits achetés par un client. */
CREATE OR ALTER FUNCTION app.fn_client_produits (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT p.produit_id, p.nom_produit, p.categorie, SUM(v.quantite) AS quantite, SUM(v.montant_ttc) AS montant_ttc,
       MAX(d.[date]) AS dernier_achat
  FROM bi.v_fact_ventes AS v
  JOIN bi.v_dim_client AS cl  ON cl.client_sk = v.client_sk
  JOIN bi.v_dim_produit AS p  ON p.produit_sk = v.produit_sk
  JOIN bi.v_dim_date AS d     ON d.date_sk = v.date_commande_sk
 WHERE cl.client_id = @client_id AND v.est_ca_reconnu = 1
 GROUP BY p.produit_id, p.nom_produit, p.categorie;
GO

/* Expérience client : livraisons, retards, remboursements, paiements échoués. */
CREATE OR ALTER FUNCTION app.fn_client_experience (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT (SELECT SUM(CAST(l.est_livree AS INT)) FROM bi.v_fact_livraisons AS l
          JOIN bi.v_dim_client AS c ON c.client_sk = l.client_sk WHERE c.client_id = @client_id)  AS livrees,
       (SELECT SUM(CASE WHEN l.retard_j > 0 THEN 1 ELSE 0 END) FROM bi.v_fact_livraisons AS l
          JOIN bi.v_dim_client AS c ON c.client_sk = l.client_sk WHERE c.client_id = @client_id)  AS en_retard,
       (SELECT COUNT(*) FROM bi.v_fact_remboursements AS r
          JOIN bi.v_dim_client AS c ON c.client_sk = r.client_sk WHERE c.client_id = @client_id)  AS remboursements,
       (SELECT SUM(CASE WHEN p.est_reussi = 0 THEN 1 ELSE 0 END) FROM bi.v_fact_paiements AS p
          JOIN bi.v_dim_client AS c ON c.client_sk = p.client_sk WHERE c.client_id = @client_id)  AS paiements_echoues;
GO

/* Avis d'un client. */
CREATE OR ALTER FUNCTION app.fn_client_avis (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT a.avis_id, d.[date] AS date_avis, a.note, a.commentaire, a.commande_id, p.nom_produit
  FROM bi.v_fact_avis AS a
  JOIN bi.v_dim_client AS c  ON c.client_sk = a.client_sk
  JOIN bi.v_dim_date AS d    ON d.date_sk = a.date_avis_sk
  LEFT JOIN bi.v_dim_produit AS p ON p.produit_sk = a.produit_sk
 WHERE c.client_id = @client_id;
GO

/* Segments RFM successifs d'un client, une ligne par photo. */
CREATE OR ALTER FUNCTION app.fn_client_parcours_rfm (@client_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT m.date_observation, m.segment_rfm
  FROM TuniShop_ANALYTICS.courant.v_dm_clients AS m
  JOIN TuniShop_ANALYTICS.courant.v_dim_client AS d ON d.client_sk = m.client_sk
 WHERE d.client_id = @client_id;
GO

/* Dépenses, commandes et CA attribués par canal média. */
CREATE OR ALTER FUNCTION app.fn_marketing_canaux (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT ca.libelle_canal AS canal, COUNT(*) AS commandes, SUM(CAST(f.est_ca_reconnu AS INT)) AS reconnues,
       SUM(CASE WHEN f.est_ca_reconnu = 1 THEN f.montant_total_ttc END) AS ca_reconnu_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d ON d.date_sk = f.date_commande_sk
  JOIN app.v_canal AS ca  ON ca.canal_sk = f.canal_sk
 WHERE d.[date] BETWEEN @debut AND @fin
 GROUP BY ca.libelle_canal;
GO

/* Utilisation des coupons. */
CREATE OR ALTER FUNCTION app.fn_marketing_coupons (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT cp.type_remise, cp.valeur, COUNT(*) AS commandes, SUM(f.remise_coupon_ttc) AS remise_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d    ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_coupon AS cp ON cp.coupon_sk = f.coupon_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1 AND f.coupon_sk > 0
 GROUP BY cp.type_remise, cp.valeur;
GO

/* Thèmes des avis de la période. */
CREATE OR ALTER FUNCTION app.fn_marketing_themes (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT t.theme, COUNT(*) AS mentions, SUM(CASE WHEN t.polarite = 'negatif' OR t.polarite LIKE 'n%g%' THEN 1 ELSE 0 END) AS negatives
  FROM TuniShop_ANALYTICS.courant.v_tm_avis_themes AS t
 WHERE CAST(t.date_avis AS DATE) BETWEEN @debut AND @fin
 GROUP BY t.theme;
GO

/* ---------- Produits, stocks, fournisseurs et achats ---------- */

/* Version courante de chaque produit. */
CREATE OR ALTER VIEW app.v_produit_courant
AS
SELECT produit_id, sku, nom_produit, marque, categorie, sous_categorie, fournisseur_id, gamme_prix,
       statut_produit, prix_catalogue_ttc, cout_achat_unitaire_ht
  FROM (SELECT p.*, ROW_NUMBER() OVER (PARTITION BY p.produit_id ORDER BY p.produit_sk DESC) AS rang
          FROM bi.v_dim_produit AS p
         WHERE p.produit_sk > 0) AS x
 WHERE x.rang = 1;
GO

/* Une ligne par fournisseur. */
CREATE OR ALTER VIEW app.v_fournisseur_courant
AS
SELECT fournisseur_id, nom_fournisseur, pays, est_local, delai_appro_moyen_j, conditions_paiement,
       fiabilite_livraison
  FROM (SELECT f.*, ROW_NUMBER() OVER (PARTITION BY f.fournisseur_id ORDER BY f.fournisseur_sk DESC) AS rang
          FROM bi.v_dim_fournisseur AS f
         WHERE f.fournisseur_sk > 0) AS x
 WHERE x.rang = 1;
GO

/* Une ligne par produit sur une période. CA, quantités et marge : lignes reconnues, comme le Dashboard. */
CREATE OR ALTER FUNCTION app.fn_produits (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH v AS (
    SELECT p.produit_id, SUM(fv.montant_ttc) AS ca_ttc, SUM(fv.quantite) AS quantite,
           SUM(fv.montant_ht) AS ca_ht, SUM(fv.marge_brute_ht) AS marge_ht, COUNT(*) AS lignes_vendues
      FROM bi.v_fact_ventes AS fv
      JOIN bi.v_dim_date AS d    ON d.date_sk = fv.date_commande_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = fv.produit_sk
     WHERE d.[date] BETWEEN @debut AND @fin AND fv.est_ca_reconnu = 1
     GROUP BY p.produit_id
), r AS (
    SELECT p.produit_id, COUNT(*) AS lignes_retour
      FROM bi.v_fact_remboursements AS rb
      JOIN bi.v_dim_date AS d    ON d.date_sk = rb.date_demande_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = rb.produit_sk
     WHERE d.[date] BETWEEN @debut AND @fin AND rb.produit_sk > 0
     GROUP BY p.produit_id
), a AS (
    SELECT p.produit_id, COUNT(*) AS nb_avis, AVG(1.0 * av.note) AS note_moyenne
      FROM bi.v_fact_avis AS av
      JOIN bi.v_dim_date AS d    ON d.date_sk = av.date_avis_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = av.produit_sk
     WHERE d.[date] BETWEEN @debut AND @fin
     GROUP BY p.produit_id
)
SELECT pc.produit_id, pc.sku, pc.nom_produit, pc.marque, pc.categorie, pc.sous_categorie, pc.statut_produit,
       pc.prix_catalogue_ttc, pc.fournisseur_id, fc.nom_fournisseur, fc.pays,
       ISNULL(v.ca_ttc, 0) AS ca_ttc, ISNULL(v.quantite, 0) AS quantite, ISNULL(v.ca_ht, 0) AS ca_ht,
       ISNULL(v.marge_ht, 0) AS marge_ht, ISNULL(v.lignes_vendues, 0) AS lignes_vendues,
       ISNULL(r.lignes_retour, 0) AS lignes_retour,
       ISNULL(a.nb_avis, 0) AS nb_avis, a.note_moyenne
  FROM app.v_produit_courant AS pc
  LEFT JOIN app.v_fournisseur_courant AS fc ON fc.fournisseur_id = pc.fournisseur_id
  LEFT JOIN v ON v.produit_id = pc.produit_id
  LEFT JOIN r ON r.produit_id = pc.produit_id
  LEFT JOIN a ON a.produit_id = pc.produit_id;
GO

/* Ventes mensuelles d'un produit (unités, commandes reconnues), toutes années. */
CREATE OR ALTER FUNCTION app.fn_produit_ventes_mois (@produit_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT d.annee, d.mois, SUM(fv.quantite) AS quantite, SUM(fv.montant_ttc) AS ca_ttc
  FROM bi.v_fact_ventes AS fv
  JOIN bi.v_dim_date AS d    ON d.date_sk = fv.date_commande_sk
  JOIN bi.v_dim_produit AS p ON p.produit_sk = fv.produit_sk
 WHERE p.produit_id = @produit_id AND fv.est_ca_reconnu = 1
 GROUP BY d.annee, d.mois;
GO

/* Prévision d'un produit : année de test (prévision faite sans les ventes de l'année) puis année suivante. */
CREATE OR ALTER FUNCTION app.fn_produit_prevision (@produit_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT CAST(t.mois AS DATE) AS mois, SUM(t.quantite_prevue) AS quantite_prevue
  FROM TuniShop_ANALYTICS.courant.v_ml_demande AS t
 WHERE t.produit_id = @produit_id
 GROUP BY CAST(t.mois AS DATE)
UNION ALL
SELECT CAST(s.mois AS DATE), SUM(s.quantite_prevue)
  FROM TuniShop_ANALYTICS.courant.v_ml_scores_demande AS s
 WHERE s.produit_id = @produit_id
   AND CAST(s.mois AS DATE) NOT IN (SELECT CAST(mois AS DATE) FROM TuniShop_ANALYTICS.courant.v_ml_demande WHERE produit_id = @produit_id)
 GROUP BY CAST(s.mois AS DATE);
GO

/* Règle de réapprovisionnement à une date : une ligne par produit. */
CREATE OR ALTER FUNCTION app.fn_stock (@fin DATE)
RETURNS TABLE
AS RETURN
WITH mois AS (
    SELECT MAX(d.[date]) AS date_stock
      FROM bi.v_fact_stock_mensuel AS sm
      JOIN bi.v_dim_date AS d ON d.date_sk = sm.date_sk
     WHERE d.[date] <= @fin
), base AS (
    SELECT p.produit_id, SUM(sm.stock_fin_mois) AS stock_mois
      FROM bi.v_fact_stock_mensuel AS sm
      JOIN bi.v_dim_date AS d    ON d.date_sk = sm.date_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = sm.produit_sk
      CROSS JOIN mois
     WHERE d.[date] = mois.date_stock
     GROUP BY p.produit_id
), ventes AS (
    SELECT p.produit_id, SUM(fv.quantite) AS vendu_90j
      FROM bi.v_fact_ventes AS fv
      JOIN bi.v_fact_commandes AS c        ON c.commande_id = fv.commande_id
      JOIN bi.v_dim_statut_commande AS s   ON s.statut_commande_sk = c.statut_commande_sk
      JOIN bi.v_dim_date AS d              ON d.date_sk = fv.date_commande_sk
      JOIN bi.v_dim_produit AS p           ON p.produit_sk = fv.produit_sk
     WHERE s.statut_commande NOT IN ('annulee', 'paiement_echoue')
       AND d.[date] > DATEADD(DAY, -90, @fin) AND d.[date] <= @fin
     GROUP BY p.produit_id
), mouvements AS (              -- quantités signées : une vente est négative, une réception positive
    SELECT p.produit_id, SUM(ms.quantite) AS mouvements_depuis
      FROM bi.v_fact_mouvements_stock AS ms
      JOIN bi.v_dim_date AS d    ON d.date_sk = ms.date_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = ms.produit_sk
      CROSS JOIN mois
     WHERE d.[date] > mois.date_stock AND d.[date] <= @fin
     GROUP BY p.produit_id
), achats AS (
    SELECT p.produit_id,
           SUM(CASE WHEN (dr.[date] IS NULL OR dr.[date] > @fin) AND ISNULL(fa.statut, '') NOT LIKE '%annul%'
                    THEN fa.quantite_commandee ELSE 0 END)                                     AS en_commande
      FROM bi.v_fact_achats_fournisseur AS fa
      JOIN bi.v_dim_date AS dc          ON dc.date_sk = fa.date_commande_sk
      LEFT JOIN bi.v_dim_date AS dr     ON dr.date_sk = fa.date_reception_sk AND fa.date_reception_sk > 0
      JOIN bi.v_dim_produit AS p        ON p.produit_sk = fa.produit_sk
     WHERE dc.[date] <= @fin
     GROUP BY p.produit_id
), delai AS (
    SELECT fo.fournisseur_id, AVG(1.0 * fa.delai_appro_reel_j) AS delai_reel_j
      FROM bi.v_fact_achats_fournisseur AS fa
      JOIN bi.v_dim_date AS dc          ON dc.date_sk = fa.date_commande_sk
      JOIN bi.v_dim_fournisseur AS fo   ON fo.fournisseur_sk = fa.fournisseur_sk
     WHERE fa.date_reception_sk > 0
       AND dc.[date] BETWEEN DATEADD(DAY, -365, @fin) AND DATEADD(DAY, -60, @fin)
     GROUP BY fo.fournisseur_id
), calcul AS (
    SELECT pc.produit_id, pc.sku, pc.nom_produit, pc.categorie, pc.statut_produit, pc.fournisseur_id,
           fc.nom_fournisseur, fc.pays, mois.date_stock,
           ISNULL(b.stock_mois, 0) AS stock_mois, ISNULL(m.mouvements_depuis, 0) AS mouvements_depuis,
           ISNULL(a.en_commande, 0) AS en_commande,
           ISNULL(v.vendu_90j, 0) AS vendu_90j,
           ISNULL(v.vendu_90j, 0) / 90.0 AS conso_j,
           CAST(COALESCE(dl.delai_reel_j, fc.delai_appro_moyen_j) AS DECIMAL(9, 1)) AS delai_j,
           CASE WHEN dl.delai_reel_j IS NULL THEN 'annoncé' ELSE 'réel' END AS source_delai,
           ISNULL(b.stock_mois, 0) + ISNULL(m.mouvements_depuis, 0) AS stock_estime,
           CASE WHEN ISNULL(b.stock_mois, 0) + ISNULL(m.mouvements_depuis, 0) > 0
                THEN ISNULL(b.stock_mois, 0) + ISNULL(m.mouvements_depuis, 0) ELSE 0 END
                                                                                        AS stock_positif
      FROM app.v_produit_courant AS pc
      LEFT JOIN app.v_fournisseur_courant AS fc ON fc.fournisseur_id = pc.fournisseur_id
      CROSS JOIN mois
      LEFT JOIN base AS b   ON b.produit_id = pc.produit_id
      LEFT JOIN ventes AS v ON v.produit_id = pc.produit_id
      LEFT JOIN mouvements AS m ON m.produit_id = pc.produit_id
      LEFT JOIN achats AS a ON a.produit_id = pc.produit_id
      LEFT JOIN delai AS dl ON dl.fournisseur_id = pc.fournisseur_id
)
SELECT c.*,
       c.conso_j * c.delai_j AS point_commande,
       CASE WHEN c.conso_j > 0 THEN c.stock_positif / c.conso_j END                       AS couverture_j,
       c.stock_positif + c.en_commande                                                   AS position_stock,
       CASE WHEN c.conso_j = 0                                          THEN 'sans_vente'
            WHEN c.stock_estime <= 0                                    THEN 'rupture'
            WHEN c.stock_positif + c.en_commande <= c.conso_j * c.delai_j THEN 'a_commander'
            WHEN c.stock_positif <= c.conso_j * c.delai_j               THEN 'en_reception'
            ELSE 'ok' END                                                               AS etat,
       CASE WHEN c.conso_j > 0 AND c.stock_positif + c.en_commande <= c.conso_j * c.delai_j
            THEN CEILING(c.conso_j * (c.delai_j + 30) - c.stock_positif - c.en_commande)
            ELSE 0 END                                                                  AS quantite_proposee
  FROM calcul AS c;
GO

/* Une ligne par fournisseur sur une période. Ponctualité et réception : lignes commandées au moins 60 jours avant la fin. */
CREATE OR ALTER FUNCTION app.fn_fournisseurs (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH l AS (
    SELECT fo.fournisseur_id, fa.commande_fournisseur_id, fa.montant_ht, fa.quantite_commandee,
           fa.quantite_recue, fa.delai_appro_reel_j, fa.retard_appro_j, fa.date_reception_sk, fa.statut,
           CASE WHEN dc.[date] <= DATEADD(DAY, -60, @fin) THEN 1 ELSE 0 END AS mesurable
      FROM bi.v_fact_achats_fournisseur AS fa
      JOIN bi.v_dim_date AS dc        ON dc.date_sk = fa.date_commande_sk
      JOIN bi.v_dim_fournisseur AS fo ON fo.fournisseur_sk = fa.fournisseur_sk
     WHERE dc.[date] BETWEEN @debut AND @fin
), agr AS (
    SELECT fournisseur_id,
           SUM(montant_ht)                                                                     AS achats_ht,
           COUNT(DISTINCT commande_fournisseur_id)                                             AS commandes,
           SUM(CASE WHEN mesurable = 1 AND date_reception_sk > 0 THEN 1 ELSE 0 END)            AS lignes_mesurees,
           AVG(CASE WHEN mesurable = 1 AND date_reception_sk > 0
                    THEN CASE WHEN retard_appro_j > 0 THEN 0.0 ELSE 1.0 END END)               AS ponctualite,
           AVG(CASE WHEN mesurable = 1 AND date_reception_sk > 0 THEN 1.0 * delai_appro_reel_j END) AS delai_reel_j,
           SUM(CASE WHEN mesurable = 1 AND ISNULL(statut, '') NOT LIKE '%annul%' THEN 1.0 * quantite_recue END)
             / NULLIF(SUM(CASE WHEN mesurable = 1 AND ISNULL(statut, '') NOT LIKE '%annul%' THEN 1.0 * quantite_commandee END), 0)
                                                                                               AS taux_reception
      FROM l GROUP BY fournisseur_id
), ca AS (
    SELECT p.fournisseur_id, SUM(fv.montant_ttc) AS ca_genere_ttc
      FROM bi.v_fact_ventes AS fv
      JOIN bi.v_dim_date AS d    ON d.date_sk = fv.date_commande_sk
      JOIN bi.v_dim_produit AS p ON p.produit_sk = fv.produit_sk
     WHERE d.[date] BETWEEN @debut AND @fin AND fv.est_ca_reconnu = 1
     GROUP BY p.fournisseur_id
), prod AS (
    SELECT fournisseur_id, COUNT(*) AS produits FROM app.v_produit_courant GROUP BY fournisseur_id
)
SELECT fc.fournisseur_id, fc.nom_fournisseur, fc.pays, fc.est_local, fc.conditions_paiement,
       fc.delai_appro_moyen_j AS delai_annonce_j, fc.fiabilite_livraison AS fiabilite_annoncee,
       ISNULL(prod.produits, 0) AS produits, ISNULL(agr.achats_ht, 0) AS achats_ht,
       ISNULL(agr.commandes, 0) AS commandes, ISNULL(agr.lignes_mesurees, 0) AS lignes_mesurees,
       agr.ponctualite, agr.delai_reel_j, agr.taux_reception, ISNULL(ca.ca_genere_ttc, 0) AS ca_genere_ttc
  FROM app.v_fournisseur_courant AS fc
  LEFT JOIN agr  ON agr.fournisseur_id = fc.fournisseur_id
  LEFT JOIN ca   ON ca.fournisseur_id = fc.fournisseur_id
  LEFT JOIN prod ON prod.fournisseur_id = fc.fournisseur_id;
GO

/* Achats HT par mois et par fournisseur (date de commande). */
CREATE OR ALTER FUNCTION app.fn_achats_mois (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT fo.fournisseur_id, d.annee, d.mois, SUM(fa.montant_ht) AS achats_ht,
       COUNT(DISTINCT fa.commande_fournisseur_id) AS commandes
  FROM bi.v_fact_achats_fournisseur AS fa
  JOIN bi.v_dim_date AS d         ON d.date_sk = fa.date_commande_sk
  JOIN bi.v_dim_fournisseur AS fo ON fo.fournisseur_sk = fa.fournisseur_sk
 WHERE d.[date] BETWEEN @debut AND @fin
 GROUP BY fo.fournisseur_id, d.annee, d.mois;
GO

/* Thèmes des avis d'un produit. */
CREATE OR ALTER FUNCTION app.fn_produit_themes (@produit_id NVARCHAR(20))
RETURNS TABLE
AS RETURN
SELECT t.theme, COUNT(*) AS mentions,
       SUM(CASE WHEN t.polarite = 'negatif' OR t.polarite LIKE 'n%g%' THEN 1 ELSE 0 END) AS negatives
  FROM TuniShop_ANALYTICS.courant.v_tm_avis_themes AS t
 WHERE t.produit_id = @produit_id
 GROUP BY t.theme;
GO

/* ---------- Livraisons et finance ---------- */

/* Une ligne par livraison, avec ses dates et le jour d'expédition (1 = lundi, 7 = dimanche). */
CREATE OR ALTER VIEW app.v_livraison
AS
SELECT l.livraison_id, l.commande_id, t.nom_transporteur, g.region, g.gouvernorat, l.statut_livraison,
       l.nb_tentatives, de.[date] AS date_expedition, dp.[date] AS date_prevue, dl.[date] AS date_livraison,
       l.retard_j, CAST(l.est_livree AS INT) AS est_livree,
       DATEDIFF(DAY, '19000101', de.[date]) % 7 + 1 AS jour_expedition
  FROM bi.v_fact_livraisons AS l
  JOIN bi.v_dim_transporteur AS t     ON t.transporteur_sk = l.transporteur_sk
  LEFT JOIN bi.v_dim_geographie AS g  ON g.geographie_sk = l.geographie_sk
  LEFT JOIN bi.v_dim_date AS de       ON de.date_sk = l.date_expedition_sk
  LEFT JOIN bi.v_dim_date AS dp       ON dp.date_sk = l.date_prevue_sk
  LEFT JOIN bi.v_dim_date AS dl       ON dl.date_sk = l.date_livraison_sk;
GO

/* Cartes : par date d'expédition. */
CREATE OR ALTER FUNCTION app.fn_livraisons_kpi (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT COUNT(*)                                                                   AS expediees,
       SUM(est_livree)                                                            AS livrees,
       SUM(CASE WHEN est_livree = 1 AND retard_j > 0 THEN 1 ELSE 0 END)           AS en_retard,
       AVG(CASE WHEN est_livree = 1 AND retard_j > 0 THEN 1.0 * retard_j END)     AS retard_moyen_j,
       AVG(CASE WHEN est_livree = 1 THEN 1.0 * DATEDIFF(DAY, date_expedition, date_livraison) END)
                                                                                  AS transit_moyen_j,
       SUM(CASE WHEN statut_livraison = 'echec_retour_expediteur' THEN 1 ELSE 0 END) AS echecs
  FROM app.v_livraison
 WHERE date_expedition BETWEEN @debut AND @fin;
GO

/* Par transporteur, et par transporteur et région. */
CREATE OR ALTER FUNCTION app.fn_livraisons_transporteurs (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT nom_transporteur, ISNULL(region, 'Non renseignée') AS region,
       COUNT(*)                                                                AS expediees,
       SUM(est_livree)                                                         AS livrees,
       SUM(CASE WHEN est_livree = 1 AND retard_j > 0 THEN 1 ELSE 0 END)        AS en_retard,
       SUM(CASE WHEN est_livree = 1 AND retard_j > 0 THEN retard_j ELSE 0 END) AS jours_retard,
       SUM(CASE WHEN statut_livraison = 'echec_retour_expediteur' THEN 1 ELSE 0 END) AS echecs
  FROM app.v_livraison
 WHERE date_expedition BETWEEN @debut AND @fin
 GROUP BY nom_transporteur, ISNULL(region, 'Non renseignée');
GO

/* Par jour d'expédition. */
CREATE OR ALTER FUNCTION app.fn_livraisons_jour (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT jour_expedition, SUM(est_livree) AS livrees,
       SUM(CASE WHEN est_livree = 1 AND retard_j > 0 THEN 1 ELSE 0 END) AS en_retard
  FROM app.v_livraison
 WHERE date_expedition BETWEEN @debut AND @fin
 GROUP BY jour_expedition;
GO

/* Colis pas encore livrés (en préparation, en transit), avec le client de la commande. */
CREATE OR ALTER VIEW app.v_livraison_en_cours
AS
SELECT l.livraison_id, l.commande_id, cl.client_id, cl.nom_complet AS nom_client, l.nom_transporteur, l.region,
       l.gouvernorat, l.statut_livraison, l.nb_tentatives, l.date_expedition, l.date_prevue
  FROM app.v_livraison AS l
  JOIN bi.v_fact_commandes AS f ON f.commande_id = l.commande_id
  JOIN bi.v_dim_client AS cl    ON cl.client_sk = f.client_sk
 WHERE l.statut_livraison IN ('en_transit', 'en_preparation');
GO

/* Passage du CA reconnu au CA net, par date de commande. Les gestes commerciaux ne sont pas déduits (DEC-02). */
CREATE OR ALTER FUNCTION app.fn_finance_kpi (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT c.commandes_reconnues, c.ca_reconnu_ttc, c.rembourse_ttc, c.sous_total_ttc, c.remise_coupon_ttc,
       c.frais_livraison_ttc, v.lignes_ttc, v.ca_ht, v.marge_ht, h.achats_ht
  FROM (SELECT COUNT(*) AS commandes_reconnues, SUM(f.montant_total_ttc) AS ca_reconnu_ttc,
               SUM(f.montant_rembourse_ttc - COALESCE(gc.gestes_ttc, 0)) AS rembourse_ttc, SUM(f.sous_total_ttc) AS sous_total_ttc,
               SUM(f.remise_coupon_ttc) AS remise_coupon_ttc, SUM(f.frais_livraison_ttc) AS frais_livraison_ttc
          FROM bi.v_fact_commandes AS f
          JOIN bi.v_dim_date AS d ON d.date_sk = f.date_commande_sk
          LEFT JOIN (SELECT x.commande_id, SUM(x.montant_rembourse_ttc) AS gestes_ttc
               FROM bi.v_fact_remboursements AS x
               JOIN bi.v_dim_motif_retour AS t ON t.motif_retour_sk = x.motif_retour_sk
              WHERE x.statut = 'rembourse' AND t.type_remboursement = 'geste_commercial'
              GROUP BY x.commande_id) AS gc
                 ON gc.commande_id = f.commande_id
         WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1) AS c
 CROSS JOIN (SELECT SUM(fv.montant_ttc) AS lignes_ttc, SUM(fv.montant_ht) AS ca_ht, SUM(fv.marge_brute_ht) AS marge_ht
               FROM bi.v_fact_ventes AS fv
               JOIN bi.v_dim_date AS d ON d.date_sk = fv.date_commande_sk
              WHERE d.[date] BETWEEN @debut AND @fin AND fv.est_ca_reconnu = 1) AS v
 CROSS JOIN (SELECT SUM(fa.montant_ht) AS achats_ht
               FROM bi.v_fact_achats_fournisseur AS fa
               JOIN bi.v_dim_date AS d ON d.date_sk = fa.date_commande_sk
              WHERE d.[date] BETWEEN @debut AND @fin) AS h;
GO

/* CA reconnu et retours remboursés par mois, sans les gestes commerciaux. */
CREATE OR ALTER FUNCTION app.fn_finance_mensuel (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT d.annee, d.mois, SUM(f.montant_total_ttc) AS ca_reconnu_ttc, SUM(f.montant_rembourse_ttc - COALESCE(gc.gestes_ttc, 0)) AS rembourse_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d ON d.date_sk = f.date_commande_sk
  LEFT JOIN (SELECT x.commande_id, SUM(x.montant_rembourse_ttc) AS gestes_ttc
               FROM bi.v_fact_remboursements AS x
               JOIN bi.v_dim_motif_retour AS t ON t.motif_retour_sk = x.motif_retour_sk
              WHERE x.statut = 'rembourse' AND t.type_remboursement = 'geste_commercial'
              GROUP BY x.commande_id) AS gc
         ON gc.commande_id = f.commande_id
 WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1
 GROUP BY d.annee, d.mois;
GO

/* Marge par catégorie (lignes reconnues). */
CREATE OR ALTER FUNCTION app.fn_finance_categories (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT p.categorie, SUM(fv.montant_ttc) AS ca_ttc, SUM(fv.montant_ht) AS ca_ht, SUM(fv.marge_brute_ht) AS marge_ht
  FROM bi.v_fact_ventes AS fv
  JOIN bi.v_dim_date AS d    ON d.date_sk = fv.date_commande_sk
  JOIN bi.v_dim_produit AS p ON p.produit_sk = fv.produit_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND fv.est_ca_reconnu = 1
 GROUP BY p.categorie;
GO

/* Encaissements par mode de paiement (commandes reconnues). */
CREATE OR ALTER FUNCTION app.fn_finance_paiements (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT CASE WHEN m.mode_paiement_sk > 0 THEN m.libelle_mode_paiement ELSE 'Non renseigné' END AS mode_paiement,
       COUNT(*) AS commandes, SUM(f.montant_total_ttc) AS ca_ttc
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d          ON d.date_sk = f.date_commande_sk
  JOIN bi.v_dim_mode_paiement AS m ON m.mode_paiement_sk = f.mode_paiement_sk
 WHERE d.[date] BETWEEN @debut AND @fin AND f.est_ca_reconnu = 1
 GROUP BY CASE WHEN m.mode_paiement_sk > 0 THEN m.libelle_mode_paiement ELSE 'Non renseigné' END;
GO

/* ---------- Entonnoir de conversion ---------- */

/* Une ligne par session : date, marche la plus haute atteinte, client connecté, campagne. */
CREATE OR ALTER VIEW app.v_session
AS
SELECT e.session_cle,
       CAST(MIN(e.horodatage) AS DATE) AS date_session,
       MAX(CASE te.type_evenement
               WHEN 'vue_produit'        THEN 2
               WHEN 'ajout_panier'       THEN 3
               WHEN 'debut_commande'     THEN 4
               WHEN 'choix_livraison'    THEN 5
               WHEN 'commande_confirmee' THEN 6
               ELSE 1 END)                                              AS marche_max,
       MAX(CASE WHEN e.client_sk > 0 THEN 1 ELSE 0 END)                 AS client_connecte,
       MAX(CASE WHEN e.campagne_sk > 0 THEN 1 ELSE 0 END)               AS depuis_campagne,
       SUM(CASE WHEN te.type_evenement = 'retrait_panier' THEN 1 ELSE 0 END) AS retraits_panier
  FROM bi.v_fact_evenements AS e
  JOIN bi.v_dim_type_evenement AS te ON te.type_evenement_sk = e.type_evenement_sk
 WHERE e.session_cle IS NOT NULL
 GROUP BY e.session_cle;
GO

/* Les marches de l'entonnoir sur une période. Une seule lecture des sessions : les 6 compteurs sont calculés ensemble, puis mis en lignes.
   Une jointure avec les 6 marches laissait SQL Server relire les sessions pour chacune. */
CREATE OR ALTER FUNCTION app.fn_entonnoir (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT m.marche, m.code, m.libelle, ISNULL(m.sessions, 0) AS sessions
  FROM (SELECT COUNT(*)                                             AS n1,
               SUM(CASE WHEN marche_max >= 2 THEN 1 ELSE 0 END)     AS n2,
               SUM(CASE WHEN marche_max >= 3 THEN 1 ELSE 0 END)     AS n3,
               SUM(CASE WHEN marche_max >= 4 THEN 1 ELSE 0 END)     AS n4,
               SUM(CASE WHEN marche_max >= 5 THEN 1 ELSE 0 END)     AS n5,
               SUM(CASE WHEN marche_max >= 6 THEN 1 ELSE 0 END)     AS n6
          FROM app.v_session
         WHERE date_session BETWEEN @debut AND @fin) AS t
 CROSS APPLY (VALUES (1, 'session', 'Session', t.n1), (2, 'vue_produit', 'Vue d''une fiche produit', t.n2),
                     (3, 'ajout_panier', 'Ajout au panier', t.n3), (4, 'debut_commande', 'Début de commande', t.n4),
                     (5, 'choix_livraison', 'Choix de la livraison', t.n5),
                     (6, 'commande_confirmee', 'Commande confirmée', t.n6)) AS m(marche, code, libelle, sessions);
GO

/* Par mois et par segment (client connecté, campagne). */
CREATE OR ALTER FUNCTION app.fn_entonnoir_detail (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT YEAR(s.date_session) AS annee, MONTH(s.date_session) AS mois, s.client_connecte, s.depuis_campagne,
       COUNT(*)                                                      AS sessions,
       SUM(CASE WHEN s.marche_max >= 3 THEN 1 ELSE 0 END)            AS paniers,
       SUM(CASE WHEN s.marche_max >= 4 THEN 1 ELSE 0 END)            AS debuts_commande,
       SUM(CASE WHEN s.marche_max >= 6 THEN 1 ELSE 0 END)            AS commandes,
       SUM(s.retraits_panier)                                        AS retraits_panier
  FROM app.v_session AS s
 WHERE s.date_session BETWEEN @debut AND @fin
 GROUP BY YEAR(s.date_session), MONTH(s.date_session), s.client_connecte, s.depuis_campagne;
GO

/* Paiements tentés et refusés, par code d'erreur. */
CREATE OR ALTER FUNCTION app.fn_entonnoir_paiements (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
SELECT te.type_evenement, ISNULL(NULLIF(e.code_erreur, ''), '–') AS code_erreur, COUNT(*) AS evenements
  FROM bi.v_fact_evenements AS e
  JOIN bi.v_dim_type_evenement AS te ON te.type_evenement_sk = e.type_evenement_sk
 WHERE te.type_evenement IN ('paiement_tente', 'paiement_refuse')
   AND e.horodatage >= @debut AND e.horodatage < DATEADD(DAY, 1, @fin)
 GROUP BY te.type_evenement, ISNULL(NULLIF(e.code_erreur, ''), '–');
GO

/* Recherches : les termes les plus cherchés, avec les totaux de la période. */
CREATE OR ALTER FUNCTION app.fn_entonnoir_recherches (@debut DATE, @fin DATE)
RETURNS TABLE
AS RETURN
WITH r AS (
    SELECT LOWER(LTRIM(RTRIM(e.texte_recherche))) AS terme, e.nb_resultats, e.texte_corrige
      FROM bi.v_fact_evenements AS e
      JOIN bi.v_dim_type_evenement AS te ON te.type_evenement_sk = e.type_evenement_sk
     WHERE te.type_evenement = 'recherche' AND e.horodatage >= @debut AND e.horodatage < DATEADD(DAY, 1, @fin)
), t AS (
    SELECT COUNT(*) AS total, SUM(CASE WHEN nb_resultats = 0 THEN 1 ELSE 0 END) AS total_sans_resultat,
           SUM(CASE WHEN NULLIF(texte_corrige, '') IS NOT NULL THEN 1 ELSE 0 END) AS total_corrigees
      FROM r
)
SELECT TOP (10) r.terme, COUNT(*) AS recherches, SUM(CASE WHEN r.nb_resultats = 0 THEN 1 ELSE 0 END) AS sans_resultat,
       AVG(1.0 * r.nb_resultats) AS resultats_moyens, t.total, t.total_sans_resultat, t.total_corrigees
  FROM r CROSS JOIN t
 GROUP BY r.terme, t.total, t.total_sans_resultat, t.total_corrigees
 ORDER BY COUNT(*) DESC, r.terme;
GO
