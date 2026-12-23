/* =====================================================================
   TuniShop · Contrôle du parcours d'achat
   À lancer après au moins une commande passée en boutique dans la base d'essai.
   Question posée : une commande fait-elle baisser le stock et laisse-t-elle ses événements ?
   Lecture seule : rien n'est modifié dans la base.
   ===================================================================== */
USE TuniShop_OLTP_TEST;
GO
SET NOCOUNT ON;

DROP TABLE IF EXISTS #controle;
CREATE TABLE #controle (numero INT, controle NVARCHAR(100), obtenu INT, attendu NVARCHAR(20), reussi BIT);

INSERT INTO #controle SELECT 1, N'Commandes passées en boutique', x.n, N'au moins 1', CASE WHEN x.n >= 1 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268') AS x;
INSERT INTO #controle SELECT 2, N'Commandes confirmées', x.n, N'au moins 1', CASE WHEN x.n >= 1 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande <>
        'paiement_echoue') AS x;
INSERT INTO #controle SELECT 3, N'Commandes confirmées qui n''ont pas fait baisser le stock d''autant', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande <>
        'paiement_echoue' AND COALESCE((SELECT SUM(l.quantite) FROM dbo.ligne_commande AS l WHERE l.commande_id =
        c.commande_id), 0) + COALESCE((SELECT SUM(m.quantite) FROM dbo.mouvement_stock AS m WHERE m.reference_id =
        c.commande_id AND m.type_mouvement = 'vente'), 0) <> 0) AS x;
INSERT INTO #controle SELECT 4, N'Paiements échoués qui ont touché au stock', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande =
        'paiement_echoue' AND COALESCE((SELECT SUM(m.quantite) FROM dbo.mouvement_stock AS m WHERE m.reference_id =
        c.commande_id AND m.type_mouvement = 'vente'), 0) <> 0) AS x;
INSERT INTO #controle SELECT 5, N'Sous-totaux faux', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c JOIN (SELECT commande_id, SUM(montant_ligne_ttc) AS somme, COUNT(*)
        AS nb FROM dbo.ligne_commande GROUP BY commande_id) AS l ON l.commande_id = c.commande_id WHERE c.commande_id >
        'CMD0066268' AND ABS(c.sous_total_ttc - l.somme) > 0.0005) AS x;
INSERT INTO #controle SELECT 6, N'Totaux faux', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND ABS(c.montant_total_ttc -
        (c.sous_total_ttc - c.remise_coupon_ttc + c.frais_livraison_ttc)) > 0.0005) AS x;
INSERT INTO #controle SELECT 7, N'Frais de livraison faux (7 DT, offerts dès 150 DT)', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND ABS(c.frais_livraison_ttc -
        CASE WHEN c.sous_total_ttc - c.remise_coupon_ttc >= 150 THEN 0 ELSE 7 END) > 0.0005) AS x;
INSERT INTO #controle SELECT 8, N'Commandes en préparation sans livraison', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande =
        'en_preparation' AND (SELECT COUNT(*) FROM dbo.livraison AS lv WHERE lv.commande_id = c.commande_id) = 0) AS x;
INSERT INTO #controle SELECT 9, N'Paiements échoués avec livraison ou paiement réussi', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande =
        'paiement_echoue' AND (SELECT COUNT(*) FROM dbo.livraison AS lv WHERE lv.commande_id = c.commande_id) + (SELECT
        COUNT(*) FROM dbo.paiement AS pa WHERE pa.commande_id = c.commande_id AND pa.statut_paiement = 'reussi') > 0) AS x;
INSERT INTO #controle SELECT 10, N'Commandes payées en ligne sans paiement réussi unique', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande =
        'en_preparation' AND c.mode_paiement NOT IN ('paiement_a_la_livraison', 'virement') AND (SELECT COUNT(*) FROM
        dbo.paiement AS pa WHERE pa.commande_id = c.commande_id AND pa.statut_paiement = 'reussi') <> 1) AS x;
INSERT INTO #controle SELECT 11, N'Commandes confirmées sans leur événement', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande <>
        'paiement_echoue' AND (SELECT COUNT(*) FROM dbo.evenement AS e WHERE e.commande_id = c.commande_id AND
        e.type_evenement = 'commande_confirmee') <> 1) AS x;
INSERT INTO #controle SELECT 12, N'Commandes annulées dont le stock n''est pas rendu', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande = 'annulee'
        AND COALESCE((SELECT SUM(m.quantite) FROM dbo.mouvement_stock AS m WHERE m.reference_id = c.commande_id AND
        m.type_mouvement = 'annulation_commande'), 0) <> COALESCE((SELECT SUM(l.quantite) FROM dbo.ligne_commande AS l
        WHERE l.commande_id = c.commande_id), 0)) AS x;
INSERT INTO #controle SELECT 13, N'Commandes annulées qui gardent une livraison', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande = 'annulee'
        AND (SELECT COUNT(*) FROM dbo.livraison AS lv WHERE lv.commande_id = c.commande_id) > 0) AS x;
INSERT INTO #controle SELECT 14, N'Commandes payées puis annulées sans remboursement du total', x.n, N'0', CASE WHEN x.n = 0 THEN 1 ELSE 0 END FROM (
        SELECT COUNT(*) AS n FROM dbo.commande AS c WHERE c.commande_id > 'CMD0066268' AND c.statut_commande = 'annulee'
        AND (SELECT COUNT(*) FROM dbo.paiement AS pa WHERE pa.commande_id = c.commande_id AND pa.statut_paiement =
        'reussi') > 0 AND (SELECT COUNT(*) FROM dbo.remboursement AS r WHERE r.commande_id = c.commande_id AND
        r.type_remboursement = 'annulation' AND ABS(r.montant_rembourse_ttc - c.montant_total_ttc) <= 0.0005) <> 1) AS x;

-- Détail : chaque ligne doit afficher OK
SELECT numero, controle, obtenu, attendu, CASE WHEN reussi = 1 THEN 'OK' ELSE 'ECART' END AS statut
FROM #controle ORDER BY reussi, numero;

-- Verdict
SELECT COUNT(*) AS controles, SUM(CAST(reussi AS INT)) AS reussis,
       CASE WHEN SUM(CAST(reussi AS INT)) = COUNT(*) THEN 'PARCOURS CONFORME' ELSE 'PARCOURS NON CONFORME' END AS verdict
FROM #controle;

-- Les commandes passées en boutique
SELECT TOP 20 c.commande_id, c.date_commande, c.client_id, c.statut_commande, c.mode_paiement, c.nb_articles, c.montant_total_ttc
FROM dbo.commande AS c
WHERE c.commande_id > 'CMD0066268'
ORDER BY c.commande_id DESC;

-- Le journal du parcours, étape par étape
SELECT type_evenement, COUNT(*) AS evenements
FROM dbo.evenement
GROUP BY type_evenement
ORDER BY evenements DESC;
