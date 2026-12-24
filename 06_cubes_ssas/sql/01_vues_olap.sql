/* =====================================================================
   TuniShop · Vues lues par les cubes
   Schéma olap de l'entrepôt : 15 dimensions et 11 faits. Aucune table n'est modifiée.
   Rejouable. Les colonnes déjà lues par les cubes gardent leur nom et leur valeur.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_DWH;
GO
IF SCHEMA_ID(N'olap') IS NULL EXEC (N'CREATE SCHEMA olap AUTHORIZATION dbo;');
GO
CREATE OR ALTER VIEW olap.v_dim_date AS
SELECT date_sk, [date], annee, trimestre, libelle_trimestre, mois, nom_mois, annee_mois,
       CASE WHEN date_sk > 0 THEN CONCAT(nom_mois, N' ', annee) ELSE nom_mois END AS libelle_mois,
       CASE WHEN date_sk > 0 THEN CONCAT(annee, N'-S', CASE WHEN mois <= 6 THEN 1 ELSE 2 END) ELSE libelle_trimestre END AS libelle_semestre,
       semaine_iso, jour_mois, jour_semaine, nom_jour,
       CASE WHEN date_sk > 0 THEN CONVERT(NVARCHAR(10), [date], 103) ELSE nom_mois END AS libelle_jour,
       CAST(est_weekend AS INT) AS est_weekend, CAST(est_jour_ferie AS INT) AS est_jour_ferie,
       COALESCE(nom_jour_ferie, N':') AS nom_jour_ferie,
       CASE WHEN est_ramadan = 1 THEN N'Ramadan' ELSE N'Hors Ramadan' END AS periode_ramadan,
       periode_commerciale
FROM bi.v_dim_date;
GO
CREATE OR ALTER VIEW olap.v_dim_client AS
SELECT client_sk, client_id, type_client, nom_complet, genre, COALESCE(NULLIF(tranche_age, ''), 'Inconnu') AS tranche_age, gouvernorat, region, ville,
       canal_inscription, cohorte_inscription, segment_fidelite, est_courant
FROM bi.v_dim_client;
GO
CREATE OR ALTER VIEW olap.v_dim_produit AS
SELECT produit_sk, produit_id, sku, nom_produit, marque, categorie, sous_categorie, gamme_prix, statut_produit,
       prix_catalogue_ttc, date_debut_validite, date_fin_validite, est_courant
FROM bi.v_dim_produit;
GO
CREATE OR ALTER VIEW olap.v_dim_fournisseur AS
SELECT fournisseur_sk, fournisseur_id, nom_fournisseur, pays,
       CASE WHEN est_local = 1 THEN N'Local' ELSE N'Étranger' END AS origine
FROM bi.v_dim_fournisseur;
GO
CREATE OR ALTER VIEW olap.v_dim_geographie AS
SELECT geographie_sk, gouvernorat_id, gouvernorat, region, zone_livraison FROM bi.v_dim_geographie;
GO
CREATE OR ALTER VIEW olap.v_dim_entrepot AS
SELECT entrepot_sk, entrepot_id, nom_entrepot, ville, region FROM bi.v_dim_entrepot;
GO
CREATE OR ALTER VIEW olap.v_dim_transporteur AS
SELECT transporteur_sk, transporteur_id, nom_transporteur, couverture FROM bi.v_dim_transporteur;
GO
CREATE OR ALTER VIEW olap.v_dim_campagne AS
SELECT campagne_sk, campagne_id, nom_campagne, canal_media, type_canal, objectif, theme FROM bi.v_dim_campagne;
GO
CREATE OR ALTER VIEW olap.v_dim_coupon AS
SELECT coupon_sk, code_coupon, type_remise FROM bi.v_dim_coupon;
GO
CREATE OR ALTER VIEW olap.v_dim_canal AS
SELECT canal_sk, canal, appareil, libelle_canal FROM bi.v_dim_canal;
GO
CREATE OR ALTER VIEW olap.v_dim_mode_paiement AS
SELECT mode_paiement_sk, mode_paiement, libelle_mode_paiement FROM bi.v_dim_mode_paiement;
GO
CREATE OR ALTER VIEW olap.v_dim_statut_commande AS
SELECT statut_commande_sk, statut_commande, libelle_statut, famille_statut FROM bi.v_dim_statut_commande;
GO
CREATE OR ALTER VIEW olap.v_dim_motif_retour AS
SELECT motif_retour_sk, type_remboursement, motif, libelle_motif, responsabilite FROM bi.v_dim_motif_retour;
GO
-- Dimension « Type de mouvement » (cube Stock) : construite à partir des valeurs présentes dans les mouvements
CREATE OR ALTER VIEW olap.v_dim_type_mouvement AS
SELECT DISTINCT type_mouvement,
       CASE WHEN type_mouvement IN ('reception_fournisseur','retour_client','retour_client_non_revendable','retour_echec_livraison','annulation_commande','stock_initial')
            THEN N'Entrée' WHEN type_mouvement IN ('vente','mise_au_rebut') THEN N'Sortie'
            ELSE N'Ajustement' END AS famille_mouvement   -- d'après le signe des quantités du jeu de données
FROM bi.v_fact_mouvements_stock;
GO

-- Dimension « Profil commande » (cube Livraisons) : 2 x 4 profils fixes, et 0 si la commande manque
CREATE OR ALTER VIEW olap.v_dim_profil_commande AS
SELECT p.profil_commande_sk, CAST(p.premiere + N' · ' + p.tranche AS NVARCHAR(40)) AS libelle_profil,
       CAST(p.premiere AS NVARCHAR(10)) AS premiere_commande, p.ordre_tranche, CAST(p.tranche AS NVARCHAR(20)) AS tranche_panier
FROM (VALUES (0, N'Inconnu', 0, N'Inconnue'),
             (1, N'Oui', 1, N'Jusqu''à 100 DT'), (2, N'Oui', 2, N'De 100 à 200 DT'), (3, N'Oui', 3, N'De 200 à 400 DT'), (4, N'Oui', 4, N'Plus de 400 DT'),
             (5, N'Non', 1, N'Jusqu''à 100 DT'), (6, N'Non', 2, N'De 100 à 200 DT'), (7, N'Non', 3, N'De 200 à 400 DT'), (8, N'Non', 4, N'Plus de 400 DT')
     ) AS p (profil_commande_sk, premiere, ordre_tranche, tranche);
GO

-- Faits : les colonnes 0/1 deviennent des entiers additionnables, et chaque ligne compte pour 1
CREATE OR ALTER VIEW olap.v_fact_ventes AS
SELECT ligne_id, commande_id, date_commande_sk, client_sk, produit_sk, geographie_sk, entrepot_sk, canal_sk,
       campagne_sk, coupon_sk, statut_commande_sk,
       1 AS nb_lignes, quantite, montant_brut_ttc, montant_remise_promo_ttc, montant_ttc, montant_ht, montant_tva,
       cout_achat_ht, marge_brute_ht
FROM bi.v_fact_ventes;
GO
/* Montant remboursé hors gestes commerciaux : les gestes, versés en bons d'achat, ne sont pas déduits du CA net.
   Paiement en ligne : carte, portefeuille mobile ou carte prépayée. */
CREATE OR ALTER VIEW olap.v_fact_commandes AS
SELECT c.commande_id, c.date_commande_sk, c.date_livraison_sk, c.client_sk, ISNULL(u.client_unique_sk, c.client_sk) AS client_unique_sk, c.geographie_sk, c.entrepot_sk, c.canal_sk,
       c.campagne_sk, c.coupon_sk, c.mode_paiement_sk, c.statut_commande_sk,
       1 AS nb_commandes, c.nb_articles, c.sous_total_ttc, c.remise_coupon_ttc, c.frais_livraison_ttc, c.montant_total_ttc,
       c.cout_achat_ht, c.cout_transport_ht,
       c.montant_rembourse_ttc - ISNULL(g.gestes_ttc, 0) AS montant_rembourse_ttc,
       CAST(c.est_premiere_commande AS INT) AS nb_premieres_commandes,
       CASE WHEN mp.mode_paiement IN ('carte_bancaire', 'portefeuille_mobile', 'carte_prepayee') THEN 1 ELSE 0 END AS nb_commandes_en_ligne,
       CASE WHEN mp.mode_paiement IN ('carte_bancaire', 'portefeuille_mobile', 'carte_prepayee')
             AND st.statut_commande = 'paiement_echoue' THEN 1 ELSE 0 END AS nb_echecs_en_ligne,
       CASE WHEN c.motif_annulation = 'rupture_stock' THEN 1 ELSE 0 END AS nb_annulations_rupture
FROM bi.v_fact_commandes c
LEFT JOIN bi.v_dim_mode_paiement mp ON mp.mode_paiement_sk = c.mode_paiement_sk
LEFT JOIN bi.v_dim_statut_commande st ON st.statut_commande_sk = c.statut_commande_sk
OUTER APPLY (SELECT SUM(r.montant_rembourse_ttc) AS gestes_ttc
             FROM bi.v_fact_remboursements r
             JOIN bi.v_dim_motif_retour m ON m.motif_retour_sk = r.motif_retour_sk
             WHERE r.commande_id = c.commande_id AND r.statut = 'rembourse'
               AND m.type_remboursement = 'geste_commercial') g
LEFT JOIN (SELECT k.client_sk, MIN(k.client_sk) OVER (PARTITION BY k.client_id) AS client_unique_sk FROM bi.v_dim_client k) u
       ON u.client_sk = c.client_sk;   -- une seule clé par client, quel que soit le nombre de ses fiches
GO
CREATE OR ALTER VIEW olap.v_fact_paiements AS
SELECT paiement_id, commande_id, date_paiement_sk, client_sk, mode_paiement_sk,
       1 AS nb_tentatives, CAST(est_reussi AS INT) AS nb_reussies, montant_ttc
FROM bi.v_fact_paiements;
GO
/* Colis payables à la livraison : « clos » = livré ou revenu à l'expéditeur.
   Profil : première commande ou non, et tranche du montant total de la commande (borne haute incluse). */
CREATE OR ALTER VIEW olap.v_fact_livraisons AS
SELECT l.livraison_id, l.commande_id, l.date_expedition_sk, l.date_livraison_sk, l.client_sk, l.entrepot_sk, l.transporteur_sk, l.geographie_sk,
       1 AS nb_livraisons,
       CAST(l.est_livree AS INT) AS nb_livrees,
       CASE WHEN l.est_livree = 1 AND l.est_livree_a_temps = 1 THEN 1 ELSE 0 END AS nb_livrees_a_temps,
       CASE WHEN l.est_livree = 1 AND l.retard_j > 0 THEN 1 ELSE 0 END AS nb_livrees_en_retard,
       CASE WHEN l.est_livree = 1 AND l.est_premiere_tentative = 1 THEN 1 ELSE 0 END AS nb_livrees_1er_passage,
       CASE WHEN l.est_livree = 1 THEN l.delai_livraison_j END AS delai_livraison_j,
       CAST(CASE WHEN l.est_livree = 1 AND l.retard_j > 0 THEN l.retard_j END AS INT) AS retard_j,
       l.cout_transport_ht, l.poids_kg,
       CASE WHEN c.commande_id IS NULL THEN 0
            ELSE CASE WHEN c.est_premiere_commande = 1 THEN 0 ELSE 4 END
               + CASE WHEN c.montant_total_ttc <= 100 THEN 1 WHEN c.montant_total_ttc <= 200 THEN 2
                      WHEN c.montant_total_ttc <= 400 THEN 3 ELSE 4 END END AS profil_commande_sk,
       CASE WHEN mp.mode_paiement = 'paiement_a_la_livraison' AND l.statut_livraison IN ('livree', 'echec_retour_expediteur') THEN 1 ELSE 0 END AS nb_colis_cod_clos,
       CASE WHEN mp.mode_paiement = 'paiement_a_la_livraison' AND l.statut_livraison = 'echec_retour_expediteur' THEN 1 ELSE 0 END AS nb_colis_cod_refuses
FROM bi.v_fact_livraisons l
LEFT JOIN bi.v_fact_commandes c ON c.commande_id = l.commande_id
LEFT JOIN bi.v_dim_mode_paiement mp ON mp.mode_paiement_sk = c.mode_paiement_sk;
GO
CREATE OR ALTER VIEW olap.v_fact_remboursements AS
SELECT r.remboursement_id, r.commande_id, r.date_demande_sk, r.client_sk, r.produit_sk, r.motif_retour_sk,
       1 AS nb_demandes,
       CASE WHEN m.type_remboursement = 'retour' AND r.statut <> 'refuse' THEN 1 ELSE 0 END AS nb_retours,
       CASE WHEN r.statut = 'rembourse' THEN 1 ELSE 0 END AS nb_rembourses,
       CASE WHEN r.statut = 'rembourse' AND r.delai_traitement_j IS NOT NULL THEN 1 ELSE 0 END AS nb_delais_rembourses,
       r.quantite, r.montant_demande_ttc,
       CASE WHEN r.statut = 'rembourse' THEN r.montant_rembourse_ttc ELSE 0 END AS montant_rembourse_ttc,
       CASE WHEN r.statut = 'rembourse' THEN r.delai_traitement_j END AS delai_traitement_j
FROM bi.v_fact_remboursements r
LEFT JOIN bi.v_dim_motif_retour m ON m.motif_retour_sk = r.motif_retour_sk;
GO
/* Une ligne par ligne de commande livrée, à la date de commande. Retournée : retour demandé et non refusé.
   La cible est celle de la sous-catégorie du produit. */
CREATE OR ALTER VIEW olap.v_fact_lignes_livrees AS
SELECT v.ligne_id, v.commande_id, v.date_commande_sk, v.client_sk, v.produit_sk, v.geographie_sk, v.entrepot_sk,
       1 AS nb_lignes_livrees,
       CASE WHEN r.ligne_id IS NULL THEN 0 ELSE 1 END AS nb_lignes_retournees,
       p.taux_retour_cible AS cible_retour
FROM bi.v_fact_ventes v
JOIN bi.v_dim_produit p ON p.produit_sk = v.produit_sk
LEFT JOIN (SELECT DISTINCT x.ligne_id
           FROM bi.v_fact_remboursements x
           JOIN bi.v_dim_motif_retour m ON m.motif_retour_sk = x.motif_retour_sk
           WHERE x.ligne_id IS NOT NULL AND m.type_remboursement = 'retour' AND x.statut <> 'refuse') r ON r.ligne_id = v.ligne_id
WHERE v.est_ca_reconnu = 1;
GO
CREATE OR ALTER VIEW olap.v_fact_avis AS
SELECT avis_id, commande_id, date_avis_sk, client_sk, produit_sk,
       1 AS nb_avis,
       CASE WHEN note IS NOT NULL THEN 1 ELSE 0 END AS nb_avis_notes,
       CASE WHEN note <= 2 THEN 1 ELSE 0 END AS nb_avis_negatifs,
       CAST(note AS INT) AS note
FROM bi.v_fact_avis;
GO
CREATE OR ALTER VIEW olap.v_fact_marketing_quotidien AS
SELECT depense_id, date_sk, campagne_sk,
       depense_ht, impressions, clics, commandes_attribuees, nouveaux_clients_attribues, ca_attribue_ttc
FROM bi.v_fact_marketing_quotidien;
GO
CREATE OR ALTER VIEW olap.v_fact_achats_fournisseur AS
SELECT ligne_cf_id, commande_fournisseur_id, date_commande_sk, fournisseur_sk, produit_sk, entrepot_sk,
       1 AS nb_lignes_cf,
       CASE WHEN date_reception_sk > 0 THEN 1 ELSE 0 END AS nb_lignes_recues,
       CASE WHEN date_reception_sk > 0 AND quantite_recue < quantite_commandee THEN 1 ELSE 0 END AS nb_receptions_partielles,
       quantite_commandee,
       CASE WHEN date_reception_sk > 0 THEN quantite_commandee ELSE 0 END AS quantite_commandee_recue,
       COALESCE(quantite_recue, 0) AS quantite_recue,
       montant_ht,
       CAST(CASE WHEN date_reception_sk > 0 THEN delai_appro_reel_j END AS INT) AS delai_appro_j,
       CAST(CASE WHEN date_reception_sk > 0 THEN retard_appro_j END AS INT) AS retard_appro_j
FROM bi.v_fact_achats_fournisseur;
GO
CREATE OR ALTER VIEW olap.v_fact_mouvements_stock AS
SELECT mouvement_id, date_sk, produit_sk, entrepot_sk, type_mouvement, sens,
       1 AS nb_mouvements, quantite, valeur_ht,
       CASE WHEN type_mouvement = 'vente' THEN ABS(quantite) ELSE 0 END AS quantite_vendue,
       CASE WHEN type_mouvement = 'vente' THEN ABS(valeur_ht) ELSE 0 END AS cout_des_ventes_ht
FROM bi.v_fact_mouvements_stock;
GO
CREATE OR ALTER VIEW olap.v_fact_stock_mensuel AS
SELECT inventaire_id, date_sk, produit_sk, entrepot_sk,
       1 AS nb_inventaires, CAST(est_rupture AS INT) AS nb_ruptures,
       stock_fin_mois, quantite_en_commande, valeur_stock_ht
FROM bi.v_fact_stock_mensuel;
GO

/* Droit de lecture du service SSAS, limité au schéma olap. Compte de l'instance « DEV ».
   Pour une autre instance : NT Service\MSOLAP$<nom>, ou NT Service\MSSQLServerOLAPService. */
USE master;
GO
IF SUSER_ID(N'NT Service\MSOLAP$DEV') IS NULL
    CREATE LOGIN [NT Service\MSOLAP$DEV] FROM WINDOWS;
GO
USE TuniShop_DWH;
GO
IF USER_ID(N'NT Service\MSOLAP$DEV') IS NULL
    CREATE USER [NT Service\MSOLAP$DEV] FOR LOGIN [NT Service\MSOLAP$DEV];
GRANT SELECT ON SCHEMA::olap TO [NT Service\MSOLAP$DEV];
GO
