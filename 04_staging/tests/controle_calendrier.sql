/* =====================================================================
   TuniShop · Calendrier chargé
   Attendu : 1 826 jours de 2023 à 2027, dont 30 jours de Ramadan et 15 jours fériés en 2027. Lecture seule.
   ===================================================================== */
SET NOCOUNT ON;
GO
SELECT annee, COUNT(*) AS jours,
       SUM(CASE WHEN est_ramadan = 1 THEN 1 ELSE 0 END)    AS jours_ramadan,
       SUM(CASE WHEN est_jour_ferie = 1 THEN 1 ELSE 0 END) AS jours_feries,
       COUNT(DISTINCT periode_commerciale)                 AS periodes
FROM [TuniShop_STG_INTEGRATED].integ.v_calendrier
GROUP BY annee
ORDER BY annee;
GO
