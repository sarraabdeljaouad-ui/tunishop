/* =====================================================================
   TuniShop · Vues du requêteur, dans TuniShop_DWH
   Sarra Abdeljaouad

   Schéma requeteur : les seules vues que lit le requêteur du back-office. Une vue par sujet, avec un seul grain :
   une vue ne mélange jamais la commande et l'article, sinon un montant de commande serait compté plusieurs fois.
   Aucune donnée personnelle : ni nom, ni contact, ni ville, ni âge. Le numéro de client sert seulement à compter.
   Les conditions des indicateurs sont des colonnes à 0 ou 1, prêtes à additionner.
   Une ligne dont une dimension manque est gardée, avec le libellé « Inconnu » : les totaux restent ceux de l'entrepôt.
   Rejouable : CREATE OR ALTER. N'écrit aucune donnée.
   À jouer par : python installer.py deployer
   ===================================================================== */
USE [TuniShop_DWH];
GO
IF SCHEMA_ID(N'requeteur') IS NULL EXEC (N'CREATE SCHEMA requeteur AUTHORIZATION dbo;');
GO

/* Commandes. Grain : une ligne par commande. */
CREATE OR ALTER VIEW requeteur.v_commandes
AS
SELECT f.commande_id, cl.client_id,
       d.[date] AS date_commande, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(ca.libelle_canal, N'Inconnu')                    AS canal,
       COALESCE(ca.appareil, 'Inconnu')                          AS appareil,
       COALESCE(g.gouvernorat, N'Inconnu')                       AS gouvernorat,
       COALESCE(s.libelle_statut, N'Inconnu')                    AS statut,
       COALESCE(cl.segment_fidelite, 'Inconnu')                  AS segment,
       COALESCE(e.nom_entrepot, N'Inconnu')                      AS entrepot,
       COALESCE(m.libelle_mode_paiement, N'Inconnu')             AS mode_paiement,
       f.montant_total_ttc, f.nb_articles,
       f.montant_rembourse_ttc - COALESCE(gc.gestes_ttc, 0)       AS montant_retours_ttc,      -- sans les gestes commerciaux (DEC-02)
       CAST(f.est_ca_reconnu AS INT)                                                                   AS est_reconnue,
       CASE WHEN COALESCE(s.statut_commande, '') <> 'paiement_echoue' THEN 1 ELSE 0 END                AS est_valide,
       CASE WHEN s.statut_commande = 'annulee' THEN 1 ELSE 0 END                                       AS est_annulee,
       CASE WHEN s.statut_commande = 'livraison_echouee' THEN 1 ELSE 0 END                             AS est_refusee,
       CASE WHEN f.motif_annulation = 'rupture_stock' THEN 1 ELSE 0 END                                AS est_annulee_rupture,
       CASE WHEN ca.canal = 'application_mobile' THEN 1 ELSE 0 END                                     AS est_application_mobile,
       CASE WHEN m.mode_paiement = 'paiement_a_la_livraison' THEN 1 ELSE 0 END                         AS est_payable_livraison,
       CASE WHEN m.mode_paiement IN ('carte_bancaire', 'portefeuille_mobile', 'carte_prepayee') THEN 1 ELSE 0 END
                                                                                                       AS est_en_ligne,
       CASE WHEN m.mode_paiement IN ('carte_bancaire', 'portefeuille_mobile', 'carte_prepayee')
             AND s.statut_commande = 'paiement_echoue' THEN 1 ELSE 0 END                               AS est_echec_en_ligne,
       CAST(f.est_premiere_commande AS INT)                                                            AS est_premiere_commande
  FROM bi.v_fact_commandes AS f
  JOIN bi.v_dim_date AS d                  ON d.date_sk = f.date_commande_sk
  LEFT JOIN app.v_canal AS ca              ON ca.canal_sk = f.canal_sk
  LEFT JOIN bi.v_dim_geographie AS g       ON g.geographie_sk = f.geographie_sk
  LEFT JOIN bi.v_dim_statut_commande AS s  ON s.statut_commande_sk = f.statut_commande_sk
  LEFT JOIN bi.v_dim_client AS cl          ON cl.client_sk = f.client_sk
  LEFT JOIN bi.v_dim_entrepot AS e         ON e.entrepot_sk = f.entrepot_sk
  LEFT JOIN bi.v_dim_mode_paiement AS m    ON m.mode_paiement_sk = f.mode_paiement_sk
  LEFT JOIN (SELECT x.commande_id, SUM(x.montant_rembourse_ttc) AS gestes_ttc
               FROM bi.v_fact_remboursements AS x
               JOIN bi.v_dim_motif_retour AS t ON t.motif_retour_sk = x.motif_retour_sk
              WHERE x.statut = 'rembourse' AND t.type_remboursement = 'geste_commercial'
              GROUP BY x.commande_id) AS gc
         ON gc.commande_id = f.commande_id;
GO

/* Ventes. Grain : une ligne par article commandé. Les montants sont ceux de l'article, jamais ceux de la commande. */
CREATE OR ALTER VIEW requeteur.v_ventes
AS
SELECT f.ligne_id, f.commande_id,
       d.[date] AS date_commande, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(p.categorie, N'Inconnu')                         AS univers,
       COALESCE(p.sous_categorie, N'Inconnu')                    AS sous_categorie,
       COALESCE(p.nom_produit, N'Inconnu')                       AS produit,
       COALESCE(fo.nom_fournisseur, N'Inconnu')                  AS fournisseur,
       f.quantite, f.montant_brut_ttc, f.montant_remise_promo_ttc, f.montant_ttc, f.montant_ht, f.cout_achat_ht, f.marge_brute_ht,
       CAST(f.est_ca_reconnu AS INT)                             AS est_reconnue,
       CASE WHEN r.ligne_id IS NOT NULL THEN 1 ELSE 0 END        AS est_retournee,
       p.taux_retour_cible
  FROM bi.v_fact_ventes AS f
  JOIN bi.v_dim_date AS d               ON d.date_sk = f.date_commande_sk
  LEFT JOIN bi.v_dim_produit AS p       ON p.produit_sk = f.produit_sk
  LEFT JOIN bi.v_dim_fournisseur AS fo  ON fo.fournisseur_id = p.fournisseur_id
  LEFT JOIN (SELECT DISTINCT x.ligne_id
               FROM bi.v_fact_remboursements AS x
               JOIN bi.v_dim_motif_retour AS t ON t.motif_retour_sk = x.motif_retour_sk
              WHERE x.ligne_id IS NOT NULL AND t.type_remboursement = 'retour' AND x.statut <> 'refuse') AS r
         ON r.ligne_id = f.ligne_id;
GO

/* Livraisons. Grain : une ligne par colis expédié, à la date d'expédition. */
CREATE OR ALTER VIEW requeteur.v_livraisons
AS
SELECT l.livraison_id, l.commande_id,
       d.[date] AS date_expedition, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(t.nom_transporteur, N'Inconnu')                  AS transporteur,
       COALESCE(e.nom_entrepot, N'Inconnu')                      AS entrepot,
       COALESCE(g.zone_livraison, 'Inconnu')                     AS zone,
       COALESCE(g.gouvernorat, N'Inconnu')                       AS gouvernorat,
       CASE WHEN l.poids_kg IS NULL THEN N'Inconnu'
            WHEN l.poids_kg <= 1    THEN N'Jusqu''à 1 kg'
            WHEN l.poids_kg <= 2    THEN N'De 1 à 2 kg'
            WHEN l.poids_kg <= 5    THEN N'De 2 à 5 kg'
            WHEN l.poids_kg <= 10   THEN N'De 5 à 10 kg'
            WHEN l.poids_kg <= 20   THEN N'De 10 à 20 kg'
            ELSE N'Plus de 20 kg' END                            AS tranche_poids,
       CASE WHEN c.montant_total_ttc IS NULL THEN N'Inconnu'
            WHEN c.montant_total_ttc <= 100  THEN N'Jusqu''à 100 DT'
            WHEN c.montant_total_ttc <= 200  THEN N'De 100 à 200 DT'
            WHEN c.montant_total_ttc <= 400  THEN N'De 200 à 400 DT'
            ELSE N'Plus de 400 DT' END                           AS tranche_panier,
       CASE WHEN c.est_premiere_commande = 1 THEN N'Oui' ELSE N'Non' END AS premiere_commande,
       l.poids_kg, l.cout_transport_ht, l.delai_livraison_j,
       CAST(l.est_livree AS INT)                                 AS est_livree,
       CASE WHEN l.est_livree = 1 AND l.est_livree_a_temps = 1 THEN 1 ELSE 0 END      AS est_livree_a_temps,
       CASE WHEN l.est_livree = 1 AND l.retard_j > 0 THEN 1 ELSE 0 END                AS est_en_retard,
       CASE WHEN l.est_livree = 1 AND l.retard_j > 0 THEN CAST(l.retard_j AS INT) ELSE 0 END AS jours_retard,
       CASE WHEN l.est_livree = 1 AND l.est_premiere_tentative = 1 THEN 1 ELSE 0 END  AS est_livree_premier_passage,
       CASE WHEN l.est_livree = 1 THEN DATEDIFF(DAY, d.[date], dl.[date]) END         AS jours_transport,
       CASE WHEN m.mode_paiement = 'paiement_a_la_livraison'
             AND l.statut_livraison IN ('livree', 'echec_retour_expediteur') THEN 1 ELSE 0 END AS est_payable_close,
       CASE WHEN m.mode_paiement = 'paiement_a_la_livraison'
             AND l.statut_livraison = 'echec_retour_expediteur' THEN 1 ELSE 0 END     AS est_payable_refusee
  FROM bi.v_fact_livraisons AS l
  JOIN bi.v_dim_date AS d                ON d.date_sk = l.date_expedition_sk
  LEFT JOIN bi.v_dim_date AS dl          ON dl.date_sk = l.date_livraison_sk AND l.date_livraison_sk > 0
  LEFT JOIN bi.v_dim_transporteur AS t   ON t.transporteur_sk = l.transporteur_sk
  LEFT JOIN bi.v_dim_entrepot AS e       ON e.entrepot_sk = l.entrepot_sk
  LEFT JOIN bi.v_dim_geographie AS g     ON g.geographie_sk = l.geographie_sk
  LEFT JOIN bi.v_fact_commandes AS c     ON c.commande_id = l.commande_id
  LEFT JOIN bi.v_dim_mode_paiement AS m  ON m.mode_paiement_sk = c.mode_paiement_sk
 WHERE l.date_expedition_sk > 0;
GO

/* Stock. Grain : une ligne par produit, par entrepôt et par fin de mois. Un stock ne s'additionne pas d'un mois à l'autre. */
CREATE OR ALTER VIEW requeteur.v_stock
AS
SELECT d.[date] AS date_inventaire, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(e.nom_entrepot, N'Inconnu')                      AS entrepot,
       COALESCE(p.categorie, N'Inconnu')                         AS univers,
       COALESCE(p.nom_produit, N'Inconnu')                       AS produit,
       f.stock_fin_mois, f.valeur_stock_ht,
       CAST(f.est_rupture AS INT)                                AS est_rupture
  FROM bi.v_fact_stock_mensuel AS f
  JOIN bi.v_dim_date AS d            ON d.date_sk = f.date_sk
  LEFT JOIN bi.v_dim_entrepot AS e   ON e.entrepot_sk = f.entrepot_sk
  LEFT JOIN bi.v_dim_produit AS p    ON p.produit_sk = f.produit_sk;
GO

/* Marketing. Grain : une ligne par campagne et par jour de dépense. */
CREATE OR ALTER VIEW requeteur.v_marketing
AS
SELECT d.[date] AS date_depense, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       CASE c.canal_media WHEN 'instagram_ads' THEN N'Instagram' WHEN 'facebook_ads' THEN N'Facebook'
                          WHEN 'tiktok_ads' THEN N'TikTok' WHEN 'google_ads' THEN N'Google'
                          WHEN 'emailing' THEN N'E-mail' WHEN 'influence' THEN N'Influence' WHEN 'sms' THEN N'SMS'
                          ELSE COALESCE(c.canal_media, 'Inconnu') END                                  AS canal_media,
       COALESCE(CONCAT(c.nom_campagne, N' (', c.campagne_id, N')'), N'Inconnu')                        AS campagne,
       f.depense_ht, f.clics, f.commandes_attribuees, f.nouveaux_clients_attribues, f.ca_attribue_ttc
  FROM bi.v_fact_marketing_quotidien AS f
  JOIN bi.v_dim_date AS d           ON d.date_sk = f.date_sk
  LEFT JOIN bi.v_dim_campagne AS c  ON c.campagne_sk = f.campagne_sk;
GO

/* Paiements. Grain : une ligne par tentative de paiement. */
CREATE OR ALTER VIEW requeteur.v_paiements
AS
SELECT f.paiement_id, d.[date] AS date_paiement, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(m.libelle_mode_paiement, N'Inconnu')             AS mode_paiement,
       CASE WHEN m.mode_paiement = 'paiement_a_la_livraison' THEN COALESCE(f.prestataire, N'Inconnu')
            ELSE N'Sans transporteur' END                        AS transporteur,
       CAST(f.est_reussi AS INT)                                 AS est_reussi,
       CASE WHEN m.mode_paiement = 'paiement_a_la_livraison' AND f.statut_paiement = 'encaisse'
            THEN CAST(f.delai_reversement_j AS INT) END          AS jours_reversement
  FROM bi.v_fact_paiements AS f
  JOIN bi.v_dim_date AS d                ON d.date_sk = f.date_paiement_sk
  LEFT JOIN bi.v_dim_mode_paiement AS m  ON m.mode_paiement_sk = f.mode_paiement_sk
 WHERE f.date_paiement_sk > 0;
GO

/* Avis. Grain : une ligne par avis. Le texte de l'avis n'est pas dans la vue. */
CREATE OR ALTER VIEW requeteur.v_avis
AS
SELECT a.avis_id, d.[date] AS date_avis, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(p.nom_produit, N'Inconnu')                       AS produit,
       COALESCE(t.nom_transporteur, N'Inconnu')                  AS transporteur,
       CAST(a.note AS INT)                                       AS note,
       CASE WHEN a.note <= 2 THEN 1 ELSE 0 END                   AS est_negatif
  FROM bi.v_fact_avis AS a
  JOIN bi.v_dim_date AS d               ON d.date_sk = a.date_avis_sk
  LEFT JOIN bi.v_dim_produit AS p       ON p.produit_sk = a.produit_sk
  LEFT JOIN (SELECT commande_id, MAX(transporteur_sk) AS transporteur_sk
               FROM bi.v_fact_livraisons GROUP BY commande_id) AS l ON l.commande_id = a.commande_id
  LEFT JOIN bi.v_dim_transporteur AS t  ON t.transporteur_sk = l.transporteur_sk;
GO

/* Remboursements. Grain : une ligne par demande, à la date de la demande. */
CREATE OR ALTER VIEW requeteur.v_remboursements
AS
SELECT r.remboursement_id, d.[date] AS date_demande, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(m.libelle_motif, N'Inconnu')                     AS motif,
       CASE WHEN r.statut = 'rembourse' THEN r.montant_rembourse_ttc ELSE 0 END AS montant_verse_ttc,
       CASE WHEN r.statut = 'rembourse' THEN r.delai_traitement_j END           AS jours_traitement
  FROM bi.v_fact_remboursements AS r
  JOIN bi.v_dim_date AS d               ON d.date_sk = r.date_demande_sk
  LEFT JOIN bi.v_dim_motif_retour AS m  ON m.motif_retour_sk = r.motif_retour_sk;
GO

/* Achats. Grain : une ligne par produit commandé à un fournisseur, à la date de la commande. */
CREATE OR ALTER VIEW requeteur.v_achats
AS
SELECT a.ligne_cf_id, a.commande_fournisseur_id,
       d.[date] AS date_commande, d.annee, d.libelle_trimestre AS trimestre, d.annee_mois AS mois,
       COALESCE(f.nom_fournisseur, N'Inconnu')                   AS fournisseur,
       COALESCE(f.pays, N'Inconnu')                              AS pays,
       CASE WHEN a.statut IN ('receptionnee', 'partiellement_receptionnee') THEN a.quantite_commandee ELSE 0 END AS quantite_commandee_recue,
       CASE WHEN a.statut IN ('receptionnee', 'partiellement_receptionnee') THEN a.quantite_recue ELSE 0 END     AS quantite_recue,
       CASE WHEN a.date_reception_sk > 0 THEN 1 ELSE 0 END       AS est_recue,
       CASE WHEN a.date_reception_sk > 0 AND a.quantite_recue < a.quantite_commandee THEN 1 ELSE 0 END           AS est_partielle,
       CASE WHEN a.date_reception_sk > 0 THEN CAST(a.delai_appro_reel_j AS INT) END                              AS jours_appro,
       CASE WHEN a.date_reception_sk > 0 THEN CAST(a.retard_appro_j AS INT) END                                  AS jours_retard,           -- 0 si à l'heure ou en avance
       CASE WHEN a.date_reception_sk > 0
             AND ROW_NUMBER() OVER (PARTITION BY a.commande_fournisseur_id ORDER BY a.ligne_cf_id) = 1
            THEN DATEDIFF(DAY, dp.[date], dr.[date]) END         AS ecart_date_prevue      -- une fois par commande, négatif si en avance
  FROM bi.v_fact_achats_fournisseur AS a
  JOIN bi.v_dim_date AS d              ON d.date_sk = a.date_commande_sk
  LEFT JOIN bi.v_dim_date AS dp        ON dp.date_sk = a.date_prevue_sk AND a.date_prevue_sk > 0
  LEFT JOIN bi.v_dim_date AS dr        ON dr.date_sk = a.date_reception_sk AND a.date_reception_sk > 0
  LEFT JOIN bi.v_dim_fournisseur AS f  ON f.fournisseur_sk = a.fournisseur_sk;
GO
