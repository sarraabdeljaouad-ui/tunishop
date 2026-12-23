/* =====================================================================
   TuniShop · Exceptions des contrôles de nuit
   Cas historiques connus, chacun avec son motif. Les données ne sont pas modifiées.
   À jouer une fois, sur un entrepôt déjà chargé : 17 cas pour D-09, 3 pour D-12, 1 pour D-13, 6 paires pour Q-06.
   Rejouer ce script plus tard inscrirait aussi les cas nouveaux : les vérifier avant.
   ===================================================================== */
SET NOCOUNT ON;
GO
USE TuniShop_DWH;
GO
IF OBJECT_ID(N'dw.controle_exception', N'U') IS NULL
BEGIN
    CREATE TABLE dw.controle_exception (
        code_controle VARCHAR(10)   NOT NULL,
        cle           VARCHAR(30)   NOT NULL,      -- commande_id ou client_id
        motif         NVARCHAR(300) NOT NULL,
        date_ajout    DATE          NOT NULL CONSTRAINT DF_controle_exception_date DEFAULT (CAST(SYSDATETIME() AS DATE)),
        CONSTRAINT PK_controle_exception PRIMARY KEY (code_controle, cle)
    );
    PRINT N'Table dw.controle_exception créée.';
END
GO

-- D-09 · remboursement supérieur au montant de la commande
INSERT INTO dw.controle_exception (code_controle, cle, motif)
SELECT 'D-09', c.commande_id,
       CASE WHEN c.montant_rembourse_ttc = 20.000 AND c.montant_total_ttc < 20
            THEN N'Cas historique : remboursement forfaitaire de 20 DT, supérieur à une petite commande'
            ELSE N'Cas historique : retour remboursé en deux fois, frais compris, au-delà du montant de la commande' END
FROM dw.fact_commandes c
WHERE c.est_supprime = 0 AND c.montant_rembourse_ttc > c.montant_total_ttc + 0.01
  AND NOT EXISTS (SELECT 1 FROM dw.controle_exception e WHERE e.code_controle = 'D-09' AND e.cle = c.commande_id);
PRINT N'D-09 : ' + CAST(@@ROWCOUNT AS NVARCHAR(10)) + N' exception(s) ajoutée(s) (attendu au premier passage : 17).';

-- D-12 · clients inscrits avant 18 ans
INSERT INTO dw.controle_exception (code_controle, cle, motif)
SELECT 'D-12', k.client_id, N'Cas historique (2022-2023) : inscrit à 16 ans, avant la règle des 18 ans'
FROM TuniShop_STG_CLEAN.clean.clients k
WHERE k.est_supprime = 0 AND k.date_naissance IS NOT NULL AND k.date_inscription IS NOT NULL
  AND DATEADD(YEAR, 18, k.date_naissance) > k.date_inscription
  AND NOT EXISTS (SELECT 1 FROM dw.controle_exception e WHERE e.code_controle = 'D-12' AND e.cle = k.client_id);
PRINT N'D-12 : ' + CAST(@@ROWCOUNT AS NVARCHAR(10)) + N' exception(s) ajoutée(s) (attendu : 3).';

-- D-13 · commandes annulées, payées, sans remboursement
INSERT INTO dw.controle_exception (code_controle, cle, motif)
SELECT 'D-13', c.commande_id, N'Cas historique : commande annulée après un paiement réussi, sans remboursement enregistré'
FROM dw.fact_commandes c
JOIN dw.dim_statut_commande s ON s.statut_commande_sk = c.statut_commande_sk
WHERE c.est_supprime = 0 AND s.statut_commande = 'annulee'
  AND EXISTS (SELECT 1 FROM dw.fact_paiements p WHERE p.commande_id = c.commande_id AND p.est_reussi = 1 AND p.est_supprime = 0)
  AND NOT EXISTS (SELECT 1 FROM dw.fact_remboursements r WHERE r.commande_id = c.commande_id AND r.est_supprime = 0)
  AND NOT EXISTS (SELECT 1 FROM dw.controle_exception e WHERE e.code_controle = 'D-13' AND e.cle = c.commande_id);
PRINT N'D-13 : ' + CAST(@@ROWCOUNT AS NVARCHAR(10)) + N' exception(s) ajoutée(s) (attendu : 1).';

SELECT code_controle, COUNT(*) AS exceptions, MIN(motif) AS exemple_de_motif FROM dw.controle_exception GROUP BY code_controle ORDER BY code_controle;
GO

-- Q-06 · six paires de clients de même nom et même téléphone, gardées distinctes
USE [TuniShop_ADMIN];
GO
MERGE audit.exception_controle AS t
USING (VALUES ('CLI033504', 'CLI035576'), ('CLI032554', 'CLI036096'), ('CLI032867', 'CLI034854'),
              ('CLI037580', 'CLI039644'), ('CLI035411', 'CLI037077'), ('CLI037138', 'CLI039193')) AS s (cle_1, cle_2)
   ON t.code_controle = 'Q-06' AND t.cle_1 = s.cle_1 AND t.cle_2 = s.cle_2
WHEN NOT MATCHED THEN
    INSERT (code_controle, cle_1, cle_2, motif, reference, date_decision)
    VALUES ('Q-06', s.cle_1, s.cle_2,
            N'Même prénom, nom et téléphone, dates de naissance différentes : deux comptes de la simulation 2026, gardés distincts',
            N'Simulation de 2026', '2026-12-16');
GO
