/* =====================================================================
   TuniShop · Ce qu'une nuit a lu et écrit
   Lecture seule. Par défaut : le dernier lot. Pour un autre, remplacer NULL par son numéro.
   ===================================================================== */
SET NOCOUNT ON;
GO
DECLARE @lot INT = NULL;
SET @lot = COALESCE(@lot, (SELECT MAX(id_chargement) FROM [TuniShop_ADMIN].audit.execution_lot));

-- 1. Le lot
SELECT id_chargement, statut, date_debut, date_fin, duree_s, commentaire
FROM [TuniShop_ADMIN].audit.execution_lot WHERE id_chargement = @lot;

-- 2. La position de lecture : une seule valeur pour les 22 tables
SELECT dernier_lsn, id_chargement, COUNT(*) AS tables_suivies, MAX(date_maj) AS mise_a_jour
FROM [TuniShop_ADMIN].audit.cdc_position GROUP BY dernier_lsn, id_chargement;

-- 3. Les tables touchées, couche par couche
SELECT couche, objet, nb_lus, nb_inseres, nb_maj, nb_supprimes, nb_rejetes
FROM [TuniShop_ADMIN].audit.execution_tache
WHERE id_chargement = @lot
  AND ISNULL(nb_inseres, 0) + ISNULL(nb_maj, 0) + ISNULL(nb_supprimes, 0) + ISNULL(nb_rejetes, 0) > 0
ORDER BY CASE couche WHEN 'STG_RAW' THEN 1 WHEN 'STG_CLEAN' THEN 2 ELSE 3 END, objet;
GO
