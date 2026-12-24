/* =====================================================================
   TuniShop · Vues de la vue 360, dans TuniShop_ANALYTICS
   Sarra Abdeljaouad

   Schéma app : fiches client et fournisseur, recherche. Les résultats des modèles sont dans le schéma courant.
   Rejouable : CREATE OR ALTER. N'écrit aucune donnée.
   À jouer par : python installer.py deployer
   ===================================================================== */
USE [TuniShop_ANALYTICS];
GO
IF SCHEMA_ID(N'app') IS NULL EXEC (N'CREATE SCHEMA app AUTHORIZATION dbo;');
GO

/* Index de la recherche floue : une ligne par client, produit et fournisseur. */
CREATE OR ALTER VIEW app.v_index_recherche AS
SELECT 'Client' AS type_entite, c.client_id AS id, c.nom_complet AS libelle,
       c.ville AS detail, CAST(NULL AS varchar(30)) AS sku
FROM TuniShop_DWH.bi.v_dim_client AS c
WHERE c.est_courant = 1 AND c.est_supprime = 0 AND c.client_sk > 0
UNION ALL
SELECT 'Produit', p.produit_id, p.nom_produit,
       p.marque, p.sku
FROM TuniShop_DWH.bi.v_dim_produit AS p
WHERE p.est_courant = 1 AND p.est_supprime = 0 AND p.produit_sk > 0
UNION ALL
SELECT 'Fournisseur', f.fournisseur_id, f.nom_fournisseur,
       f.pays, CAST(NULL AS varchar(30))
FROM TuniShop_DWH.bi.v_dim_fournisseur AS f
WHERE f.est_supprime = 0 AND f.fournisseur_sk > 0;
GO

/* Cumuls d'un client sur toute sa vie. */
CREATE OR ALTER VIEW app.v_client_kpi AS
SELECT d.client_id,
       COUNT(*)                                                            AS nb_commandes,
       SUM(CASE WHEN f.est_ca_reconnu = 1 THEN 1 ELSE 0 END)               AS nb_commandes_reconnues,
       SUM(CASE WHEN f.est_ca_reconnu = 1 THEN f.montant_total_ttc ELSE 0 END) AS ca_reconnu_ttc,
       SUM(CASE WHEN f.est_ca_reconnu = 1 THEN f.montant_total_ttc ELSE 0 END)
         / NULLIF(SUM(CASE WHEN f.est_ca_reconnu = 1 THEN 1 ELSE 0 END), 0) AS panier_moyen_ttc,
       SUM(ISNULL(f.montant_rembourse_ttc, 0))                             AS montant_rembourse_ttc,
       AVG(CASE WHEN f.est_livree_a_temps IS NULL THEN NULL
                WHEN f.est_livree_a_temps = 1 THEN 1.0 ELSE 0.0 END)       AS taux_livre_a_temps,
       MIN(dt.[date])                                                      AS premiere_commande,
       MAX(dt.[date])                                                      AS derniere_commande
FROM TuniShop_DWH.bi.v_fact_commandes AS f
JOIN TuniShop_DWH.bi.v_dim_client     AS d  ON d.client_sk = f.client_sk
JOIN TuniShop_DWH.bi.v_dim_date       AS dt ON dt.date_sk  = f.date_commande_sk
GROUP BY d.client_id;
GO

/* Chiffres d'un client par année. */
CREATE OR ALTER VIEW app.v_client_annee AS
WITH cmd AS (
    SELECT d.client_id, dt.annee,
           COUNT(*)                                                             AS nb_commandes,
           SUM(CASE WHEN f.est_ca_reconnu = 1 THEN 1 ELSE 0 END)                AS nb_commandes_reconnues,
           SUM(CASE WHEN f.est_ca_reconnu = 1 THEN f.montant_total_ttc ELSE 0 END) AS ca_reconnu_ttc,
           SUM(CASE WHEN s.statut_commande = 'annulee' THEN 1 ELSE 0 END)       AS nb_annulees
    FROM TuniShop_DWH.bi.v_fact_commandes      AS f
    JOIN TuniShop_DWH.bi.v_dim_client          AS d  ON d.client_sk = f.client_sk
    JOIN TuniShop_DWH.bi.v_dim_date            AS dt ON dt.date_sk  = f.date_commande_sk
    JOIN TuniShop_DWH.bi.v_dim_statut_commande AS s  ON s.statut_commande_sk = f.statut_commande_sk
    GROUP BY d.client_id, dt.annee
), ven AS (
    SELECT d.client_id, dt.annee,
           SUM(v.quantite) AS quantite_vendue, SUM(v.marge_brute_ht) AS marge_brute_ht
    FROM TuniShop_DWH.bi.v_fact_ventes AS v
    JOIN TuniShop_DWH.bi.v_dim_client  AS d  ON d.client_sk = v.client_sk
    JOIN TuniShop_DWH.bi.v_dim_date    AS dt ON dt.date_sk  = v.date_commande_sk
    WHERE v.est_ca_reconnu = 1
    GROUP BY d.client_id, dt.annee
), rmb AS (
    SELECT d.client_id, dt.annee,
           SUM(r.quantite) AS quantite_retournee, SUM(r.montant_rembourse_ttc) AS montant_rembourse_ttc
    FROM TuniShop_DWH.bi.v_fact_remboursements AS r
    JOIN TuniShop_DWH.bi.v_dim_client          AS d  ON d.client_sk = r.client_sk
    JOIN TuniShop_DWH.bi.v_dim_date            AS dt ON dt.date_sk  = r.date_demande_sk
    GROUP BY d.client_id, dt.annee
), avi AS (
    SELECT d.client_id, dt.annee, COUNT(*) AS nb_avis, AVG(CAST(a.note AS float)) AS note_moyenne
    FROM TuniShop_DWH.bi.v_fact_avis  AS a
    JOIN TuniShop_DWH.bi.v_dim_client AS d  ON d.client_sk = a.client_sk
    JOIN TuniShop_DWH.bi.v_dim_date   AS dt ON dt.date_sk  = a.date_avis_sk
    GROUP BY d.client_id, dt.annee
)
SELECT cm.client_id, cm.annee, cm.nb_commandes, cm.nb_commandes_reconnues, cm.ca_reconnu_ttc,
       cm.ca_reconnu_ttc / NULLIF(cm.nb_commandes_reconnues, 0)            AS panier_moyen_ttc,
       CAST(cm.nb_annulees AS float) / NULLIF(cm.nb_commandes, 0)          AS taux_annulation,
       ISNULL(vn.marge_brute_ht, 0)                                       AS marge_brute_ht,
       ISNULL(vn.quantite_vendue, 0)                                      AS quantite_vendue,
       ISNULL(rb.quantite_retournee, 0)                                   AS quantite_retournee,
       CAST(rb.quantite_retournee AS float) / NULLIF(vn.quantite_vendue, 0) AS taux_retour,
       ISNULL(rb.montant_rembourse_ttc, 0)                                AS montant_rembourse_ttc,
       ISNULL(av.nb_avis, 0)                                              AS nb_avis,
       av.note_moyenne
FROM cmd AS cm
LEFT JOIN ven AS vn ON vn.client_id = cm.client_id AND vn.annee = cm.annee
LEFT JOIN rmb AS rb ON rb.client_id = cm.client_id AND rb.annee = cm.annee
LEFT JOIN avi AS av ON av.client_id = cm.client_id AND av.annee = cm.annee;
GO

/* Habitudes d'un client : canal, appareil, paiement, transporteur (en commandes), catégorie (en CA). */
CREATE OR ALTER VIEW app.v_client_habitudes AS
SELECT d.client_id, N'canal' AS dimension, c.libelle_canal AS valeur,
       COUNT(*) AS nb_commandes, SUM(f.montant_total_ttc) AS montant_ttc
FROM TuniShop_DWH.bi.v_fact_commandes AS f
JOIN TuniShop_DWH.bi.v_dim_client     AS d ON d.client_sk = f.client_sk
JOIN TuniShop_DWH.bi.v_dim_canal      AS c ON c.canal_sk  = f.canal_sk
GROUP BY d.client_id, c.libelle_canal
UNION ALL
SELECT d.client_id, N'appareil', c.appareil, COUNT(*), SUM(f.montant_total_ttc)
FROM TuniShop_DWH.bi.v_fact_commandes AS f
JOIN TuniShop_DWH.bi.v_dim_client     AS d ON d.client_sk = f.client_sk
JOIN TuniShop_DWH.bi.v_dim_canal      AS c ON c.canal_sk  = f.canal_sk
GROUP BY d.client_id, c.appareil
UNION ALL
SELECT d.client_id, N'mode de paiement', m.libelle_mode_paiement, COUNT(*), SUM(f.montant_total_ttc)
FROM TuniShop_DWH.bi.v_fact_commandes    AS f
JOIN TuniShop_DWH.bi.v_dim_client        AS d ON d.client_sk = f.client_sk
JOIN TuniShop_DWH.bi.v_dim_mode_paiement AS m ON m.mode_paiement_sk = f.mode_paiement_sk
GROUP BY d.client_id, m.libelle_mode_paiement
UNION ALL
SELECT d.client_id, N'catégorie', p.categorie, COUNT(DISTINCT v.commande_id), SUM(v.montant_ttc)
FROM TuniShop_DWH.bi.v_fact_ventes AS v
JOIN TuniShop_DWH.bi.v_dim_client  AS d ON d.client_sk  = v.client_sk
JOIN TuniShop_DWH.bi.v_dim_produit AS p ON p.produit_sk = v.produit_sk
WHERE v.est_ca_reconnu = 1
GROUP BY d.client_id, p.categorie
UNION ALL
SELECT d.client_id, N'transporteur', t.nom_transporteur, COUNT(DISTINCT l.commande_id), NULL
FROM TuniShop_DWH.bi.v_fact_livraisons  AS l
JOIN TuniShop_DWH.bi.v_dim_client       AS d ON d.client_sk = l.client_sk
JOIN TuniShop_DWH.bi.v_dim_transporteur AS t ON t.transporteur_sk = l.transporteur_sk
GROUP BY d.client_id, t.nom_transporteur;
GO

/* Remboursements, avec le motif. */
CREATE OR ALTER VIEW app.v_client_remboursements AS
SELECT d.client_id, r.remboursement_id, r.commande_id, p.produit_id, p.nom_produit,
       dt.[date] AS date_demande, m.libelle_motif, m.responsabilite, r.statut,
       r.quantite, r.montant_demande_ttc, r.montant_rembourse_ttc
FROM TuniShop_DWH.bi.v_fact_remboursements AS r
JOIN TuniShop_DWH.bi.v_dim_client          AS d  ON d.client_sk  = r.client_sk
JOIN TuniShop_DWH.bi.v_dim_produit         AS p  ON p.produit_sk = r.produit_sk
JOIN TuniShop_DWH.bi.v_dim_date            AS dt ON dt.date_sk   = r.date_demande_sk
JOIN TuniShop_DWH.bi.v_dim_motif_retour    AS m  ON m.motif_retour_sk = r.motif_retour_sk;
GO

/* Chiffres d'un fournisseur par année. Un retard compte au-delà de 3 jours ou de 25 % du délai annoncé. */
CREATE OR ALTER VIEW app.v_fournisseur_annee AS
WITH ach AS (
    SELECT f.fournisseur_id, dt.annee,
           COUNT(DISTINCT a.commande_fournisseur_id)  AS nb_commandes,
           SUM(a.montant_ht)                          AS montant_achete_ht,
           SUM(a.quantite_commandee)                  AS quantite_commandee,
           SUM(a.quantite_recue)                      AS quantite_recue,
           AVG(CAST(a.delai_appro_reel_j AS float))   AS delai_reel_moyen_j,
           AVG(CASE WHEN a.retard_appro_j IS NULL THEN NULL
                    WHEN a.retard_appro_j > CASE WHEN 0.25 * f.delai_appro_moyen_j > 3
                                                 THEN 0.25 * f.delai_appro_moyen_j ELSE 3 END
                    THEN 1.0 ELSE 0.0 END)            AS taux_retard
    FROM TuniShop_DWH.bi.v_fact_achats_fournisseur AS a
    JOIN TuniShop_DWH.bi.v_dim_fournisseur         AS f  ON f.fournisseur_sk = a.fournisseur_sk
    JOIN TuniShop_DWH.bi.v_dim_date                AS dt ON dt.date_sk = a.date_commande_sk
    WHERE f.fournisseur_sk > 0
    GROUP BY f.fournisseur_id, dt.annee
), ven AS (
    SELECT p.fournisseur_id, dt.annee,
           SUM(v.montant_ttc) AS ca_aval_ttc,
           SUM(v.quantite)    AS quantite_vendue
    FROM TuniShop_DWH.bi.v_fact_ventes AS v
    JOIN TuniShop_DWH.bi.v_dim_produit AS p  ON p.produit_sk = v.produit_sk
    JOIN TuniShop_DWH.bi.v_dim_date    AS dt ON dt.date_sk   = v.date_commande_sk
    WHERE v.est_ca_reconnu = 1 AND p.produit_sk > 0 AND p.fournisseur_id IS NOT NULL
    GROUP BY p.fournisseur_id, dt.annee
), rmb AS (
    SELECT p.fournisseur_id, dt.annee, SUM(r.quantite) AS quantite_retournee
    FROM TuniShop_DWH.bi.v_fact_remboursements AS r
    JOIN TuniShop_DWH.bi.v_dim_produit         AS p  ON p.produit_sk = r.produit_sk
    JOIN TuniShop_DWH.bi.v_dim_date            AS dt ON dt.date_sk   = r.date_demande_sk
    WHERE p.produit_sk > 0 AND p.fournisseur_id IS NOT NULL
    GROUP BY p.fournisseur_id, dt.annee
), cles AS (
    SELECT fournisseur_id, annee FROM ach
    UNION SELECT fournisseur_id, annee FROM ven
)
SELECT k.fournisseur_id, k.annee,
       ISNULL(ac.nb_commandes, 0)                                          AS nb_commandes,
       ISNULL(ac.montant_achete_ht, 0)                                     AS montant_achete_ht,
       ac.delai_reel_moyen_j,
       CAST(ac.quantite_recue AS float) / NULLIF(ac.quantite_commandee, 0) AS taux_reception,
       1 - ac.taux_retard                                                  AS fiabilite_reelle,
       ISNULL(vn.ca_aval_ttc, 0)                                           AS ca_aval_ttc,
       ISNULL(vn.quantite_vendue, 0)                                       AS quantite_vendue,
       ISNULL(rb.quantite_retournee, 0)                                    AS quantite_retournee,
       CAST(rb.quantite_retournee AS float) / NULLIF(vn.quantite_vendue, 0) AS taux_retour
FROM cles AS k
LEFT JOIN ach AS ac ON ac.fournisseur_id = k.fournisseur_id AND ac.annee = k.annee
LEFT JOIN ven AS vn ON vn.fournisseur_id = k.fournisseur_id AND vn.annee = k.annee
LEFT JOIN rmb AS rb ON rb.fournisseur_id = k.fournisseur_id AND rb.annee = k.annee;
GO
