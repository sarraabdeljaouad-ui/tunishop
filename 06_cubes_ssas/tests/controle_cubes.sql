/* =====================================================================
   TuniShop · Valeurs attendues dans les cubes
   Une requête par fait, sur les vues bi : cube, année, puis une colonne par mesure. Lecture seule.
   Les noms des colonnes sont ceux des mesures. Joué par « cubes.py controler ».
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_DWH;
GO
SELECT 'Ventes' AS cube, c.date_commande_sk / 10000 AS annee,
       COUNT(*) AS [Nb Commandes],
       SUM(c.montant_total_ttc) AS [CA Commande TTC],
       SUM(CASE WHEN c.est_ca_reconnu = 1 THEN c.montant_total_ttc ELSE 0 END) AS [CA Reconnu TTC],
       SUM(CAST(c.est_ca_reconnu AS INT)) AS [Commandes Reconnues],
       AVG(CASE WHEN s.statut_commande = 'annulee' THEN 1.0E0 ELSE 0 END) AS [Taux Annulation],
       SUM(CASE WHEN s.statut_commande = 'livraison_echouee' THEN 1.0E0 ELSE 0 END)
         / SUM(CASE WHEN s.statut_commande = 'livraison_echouee' OR c.est_ca_reconnu = 1 THEN 1 ELSE 0 END) AS [Taux Refus Tous Modes],
       SUM(CASE WHEN m.mode_paiement IN ('carte_bancaire', 'portefeuille_mobile', 'carte_prepayee') AND s.statut_commande = 'paiement_echoue' THEN 1.0E0 ELSE 0 END)
         / SUM(CASE WHEN m.mode_paiement IN ('carte_bancaire', 'portefeuille_mobile', 'carte_prepayee') THEN 1 ELSE 0 END) AS [Taux Echec Paiement En Ligne],
       AVG(CASE WHEN c.motif_annulation = 'rupture_stock' THEN 1.0E0 ELSE 0 END) AS [Taux Annulation Rupture]
FROM bi.v_fact_commandes c
JOIN bi.v_dim_statut_commande s ON s.statut_commande_sk = c.statut_commande_sk
JOIN bi.v_dim_mode_paiement m ON m.mode_paiement_sk = c.mode_paiement_sk
GROUP BY c.date_commande_sk / 10000;
GO
SELECT 'Ventes' AS cube, date_commande_sk / 10000 AS annee,
       COUNT(*) AS [Nb Lignes Vente],
       SUM(CASE WHEN est_ca_reconnu = 1 THEN montant_ht ELSE 0 END) AS [CA HT Reconnu],
       SUM(CASE WHEN est_ca_reconnu = 1 THEN marge_brute_ht ELSE 0 END) AS [Marge Brute Reconnue HT]
FROM bi.v_fact_ventes GROUP BY date_commande_sk / 10000;
GO
SELECT 'Ventes' AS cube, date_paiement_sk / 10000 AS annee,
       COUNT(*) AS [Nb Tentatives Paiement],
       1 - AVG(CASE WHEN est_reussi = 1 THEN 1.0E0 ELSE 0 END) AS [Taux Echec Par Tentative]
FROM bi.v_fact_paiements WHERE date_paiement_sk > 0 GROUP BY date_paiement_sk / 10000;
GO
SELECT 'Livraisons' AS cube, l.date_expedition_sk / 10000 AS annee,
       COUNT(*) AS [Nb Livraisons],
       SUM(CAST(l.est_livree AS INT)) AS [Nb Livrees],
       SUM(CASE WHEN l.est_livree = 1 THEN CAST(l.delai_livraison_j AS FLOAT) END) / SUM(CAST(l.est_livree AS INT)) AS [Delai Commande Livraison J],
       SUM(CASE WHEN m.mode_paiement = 'paiement_a_la_livraison' AND l.statut_livraison = 'echec_retour_expediteur' THEN 1.0E0 ELSE 0 END)
         / SUM(CASE WHEN m.mode_paiement = 'paiement_a_la_livraison' AND l.statut_livraison IN ('livree', 'echec_retour_expediteur') THEN 1 ELSE 0 END) AS [Taux Refus A La Livraison]
FROM bi.v_fact_livraisons l
JOIN bi.v_fact_commandes c ON c.commande_id = l.commande_id
JOIN bi.v_dim_mode_paiement m ON m.mode_paiement_sk = c.mode_paiement_sk
WHERE l.date_expedition_sk > 0 GROUP BY l.date_expedition_sk / 10000;
GO
WITH retours AS (
    SELECT DISTINCT x.ligne_id
    FROM bi.v_fact_remboursements x JOIN bi.v_dim_motif_retour t ON t.motif_retour_sk = x.motif_retour_sk
    WHERE x.ligne_id IS NOT NULL AND t.type_remboursement = 'retour' AND x.statut <> 'refuse'
), lignes AS (
    SELECT v.date_commande_sk / 10000 AS annee, p.categorie, p.sous_categorie, COUNT(*) AS n, COUNT(r.ligne_id) AS retournees,
           SUM(CAST(p.taux_retour_cible AS FLOAT)) AS cible
    FROM bi.v_fact_ventes v JOIN bi.v_dim_produit p ON p.produit_sk = v.produit_sk LEFT JOIN retours r ON r.ligne_id = v.ligne_id
    WHERE v.est_ca_reconnu = 1
    GROUP BY v.date_commande_sk / 10000, p.categorie, p.sous_categorie
)
SELECT 'Livraisons' AS cube, annee,
       SUM(n) AS [Nb Lignes Livrees],
       SUM(retournees) AS [Nb Lignes Retournees],
       SUM(retournees) * 1.0E0 / SUM(n) AS [Taux Retour Lignes],
       SUM(cible) / SUM(n) AS [Taux Retour Cible],
       100 * (SUM(retournees) - SUM(cible)) / SUM(n) AS [Ecart Retour Cible],
       SUM(CASE WHEN retournees - cible > 0.000001 THEN 1 ELSE 0 END) AS [Sous Categories Au Dessus Cible]
FROM lignes GROUP BY annee;
GO
SELECT 'Livraisons' AS cube, d.annee, d.retours * 1.0E0 / l.livrees AS [Retours Par Colis Livre]
FROM (SELECT r.date_demande_sk / 10000 AS annee, SUM(CASE WHEN t.type_remboursement = 'retour' AND r.statut <> 'refuse' THEN 1 ELSE 0 END) AS retours
      FROM bi.v_fact_remboursements r JOIN bi.v_dim_motif_retour t ON t.motif_retour_sk = r.motif_retour_sk GROUP BY r.date_demande_sk / 10000) d
JOIN (SELECT date_expedition_sk / 10000 AS annee, SUM(CAST(est_livree AS INT)) AS livrees FROM bi.v_fact_livraisons GROUP BY date_expedition_sk / 10000) l ON l.annee = d.annee;
GO
SELECT 'Achats' AS cube, date_commande_sk / 10000 AS annee,
       COUNT(*) AS [Nb Lignes Achat],
       SUM(montant_ht) AS [Montant Achat HT],
       SUM(CASE WHEN date_reception_sk > 0 THEN CAST(retard_appro_j AS INT) END) * 1.0E0 / SUM(CASE WHEN date_reception_sk > 0 THEN 1 ELSE 0 END) AS [Retard Appro Par Ligne J]
FROM bi.v_fact_achats_fournisseur GROUP BY date_commande_sk / 10000;
GO
SELECT 'Stock' AS cube, date_sk / 10000 AS annee, COUNT(*) AS [Nb Mouvements]
FROM bi.v_fact_mouvements_stock GROUP BY date_sk / 10000;
GO
SELECT 'Stock' AS cube, date_sk / 10000 AS annee, COUNT(*) AS [Nb Inventaires], SUM(CAST(est_rupture AS INT)) AS [Nb Ruptures]
FROM bi.v_fact_stock_mensuel GROUP BY date_sk / 10000;
GO
SELECT 'Marketing Clients' AS cube, date_sk / 10000 AS annee, SUM(depense_ht) AS [Depense HT], SUM(CAST(clics AS BIGINT)) AS [Clics]
FROM bi.v_fact_marketing_quotidien GROUP BY date_sk / 10000;
GO
SELECT 'Direction' AS cube, date_commande_sk / 10000 AS annee, COUNT(*) AS [Nb Commandes],
       SUM(CASE WHEN est_ca_reconnu = 1 THEN montant_total_ttc ELSE 0 END) AS [CA Reconnu TTC]
FROM bi.v_fact_commandes GROUP BY date_commande_sk / 10000;
GO
/* Un client qui a plusieurs fiches (client_sk) compte une fois. Hors paiement échoué. */
WITH x AS (
    SELECT c.date_commande_sk / 10000 AS annee, k.client_id, COUNT(*) AS commandes
    FROM bi.v_fact_commandes c
    JOIN bi.v_dim_client k ON k.client_sk = c.client_sk
    JOIN bi.v_dim_statut_commande s ON s.statut_commande_sk = c.statut_commande_sk
    WHERE s.statut_commande <> 'paiement_echoue' GROUP BY c.date_commande_sk / 10000, k.client_id)
SELECT 'Marketing Clients' AS cube, annee, COUNT(*) AS [Clients Actifs], SUM(CASE WHEN commandes >= 2 THEN 1 ELSE 0 END) AS [Clients Fideles]
FROM x GROUP BY annee;
GO
SELECT 'Direction' AS cube, c.date_commande_sk / 10000 AS annee, COUNT(DISTINCT k.client_id) AS [Clients Actifs]
FROM bi.v_fact_commandes c
JOIN bi.v_dim_client k ON k.client_sk = c.client_sk
JOIN bi.v_dim_statut_commande s ON s.statut_commande_sk = c.statut_commande_sk
WHERE s.statut_commande <> 'paiement_echoue' GROUP BY c.date_commande_sk / 10000;
GO
