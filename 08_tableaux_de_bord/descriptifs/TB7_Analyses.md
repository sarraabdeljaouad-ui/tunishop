# TB-7 Analyses

Public : Data et direction.

Question : Que disent les analyses et les modèles, et peut-on s'y fier ?

Source : vues `courant` de TuniShop_ANALYTICS, en import.

## Page « Qualité et EDA »

| Carte | Mesure |
|---|---|
| Contrôles sans anomalie | `Contrôles sans écart` |
| Hypothèses confirmées | `Hypothèses confirmées` |
| CA reconnu 2025 | `CA reconnu 2025` |
| Croissance du CA 2023-2025 | `Croissance du CA 2023-2025` |
| Taux de retard 2025 (EDA) | `Taux de retard 2025 (EDA)` |

| Visuel | Type |
|---|---|
| CA reconnu TTC par année (DT) | colonnes |
| Part des livraisons en retard par année | colonnes |
| Contrôles de qualité C01-C11 | tableau |
| Verdict des 21 hypothèses de l'EDA | tableau |

## Page « Clients : RFM, groupes, churn »

| Carte | Mesure |
|---|---|
| Clients (dernière observation) | `Clients (dernière observation)` |
| Part des Champions | `Part des Champions` |
| Taux de churn réel | `Taux de churn réel` |
| Rappel churn | `Rappel churn` |
| AUC churn (test) | `AUC churn (test)` |

| Visuel | Type |
|---|---|
| Clients par segment RFM (dernière observation) | barres |
| Churn réel et prévu par segment (année de test) | colonnes |
| Churn par décile de risque (1 = plus risqués) | colonnes |
| Groupes k-means × segments RFM (dernière observation) | matrice |
| Churn réel et prévu par type de client | colonnes |

## Page « Ventes et demande »

| Carte | Mesure |
|---|---|
| MAPE ventes (test) | `MAPE ventes (test)` |
| CA réel (ML) | `CA réel (ML)` |
| CA prévu (test) | `CA prévu (test)` |
| CA prévu (année suivante) | `CA prévu (année suivante)` |
| WAPE demande | `WAPE demande` |

| Visuel | Type |
|---|---|
| CA TTC mensuel : réel, prévu et référence (test, puis prévision) | courbe |
| Écart de la prévision par catégorie (test) | barres |
| Demande par catégorie (test) : réelle et prévue | colonnes |
| Demande par produit (test) | tableau |

## Page « Logistique : retards de livraison »

| Carte | Mesure |
|---|---|
| Expéditions scorées | `Expéditions scorées` |
| Taux de retard réel | `Taux de retard réel` |
| Taux de retard prévu | `Taux de retard prévu` |
| Part des retards captés (top 20 %) | `Part des retards captés (top 20 %)` |
| AUC retard (test) | `AUC retard (test)` |

| Visuel | Type |
|---|---|
| Retard réel et prévu par transporteur (test) | colonnes |
| Retard réel et prévu par mois (test) | courbe |
| Retards par entrepôt et région | tableau |
| Retard réel par quintile de risque (1 = 20 % les plus risquées) | colonnes |

## Page « Modèles et publications »

| Carte | Mesure |
|---|---|
| Photo des données | `Photo des données` |
| Modèles retenus | `Modèles retenus` |
| Tables publiées | `Tables publiées` |
| Dernière publication | `Dernière publication` |

| Visuel | Type |
|---|---|
| Comparaison des modèles (choix sur la validation, mesure sur le test) | tableau |
| Publications dans TuniShop_ANALYTICS | tableau |
| Tables publiées par phase | barres |

## Page « Scores du jour et suivi des modèles »

| Carte | Mesure |
|---|---|
| Date de scoring | `Date de scoring` |
| Clients actifs scorés | `Clients actifs scorés` |
| Clients en alerte (jour) | `Clients en alerte (jour)` |
| Clients à cibler (déciles 4 à 7) | `Clients à cibler (déciles 4 à 7)` |
| Colis en transit | `Colis en transit` |
| Alertes du suivi | `Alertes du suivi` |

| Visuel | Type |
|---|---|
| Probabilité de churn par décile (1 = plus risqués) | colonnes |
| Clients en alerte par segment RFM | barres |
| Colis en transit et en alerte par transporteur | colonnes |
| Suivi des modèles (alertes en premier) | tableau |
| Registre des modèles | tableau |

## Page « Demande prévue et risque de rupture »

| Carte | Mesure |
|---|---|
| Produits prévus (année suivante) | `Produits prévus` |
| Quantité prévue (année suivante) | `Quantité prévue (année suivante)` |
| Évolution vs réel (test) | `Évolution prévue vs réel (test)` |
| Épuisés au 1er trimestre | `Produits épuisés au 1er trimestre` |
| Part épuisée sur l'année | `Part des produits épuisés sur l'année` |

| Visuel | Type |
|---|---|
| Demande mensuelle : réel et prévu (test), puis prévision | courbe |
| Produits épuisés avant la fin de l'année, par catégorie | barres |
| Produits épuisés sans réapprovisionnement (les plus urgents en premier) | tableau |

## À savoir

- « Contrôles sans anomalie » compte aussi les contrôles d'information et l'écart expliqué. Le détail est dans le tableau de la page 1.
- Ce rapport importe ses données. Il faut l'actualiser après chaque publication des analyses.
- La carte « Photo des données » donne la date des données affichées.
- « Test » désigne l'année que le modèle n'a pas vue pendant l'apprentissage.
