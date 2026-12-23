# Fiche modèle · retard_production

*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*

## Identité

| Champ | Valeur |
|---|---|
| Cas | retard |
| Rôle | production |
| Version | 2026.12.24.0035 |
| Appris le | 2026-12-24 00:35:19 |
| Période d'apprentissage | expéditions du 2025-12-01 au 2026-11-30 (12 derniers mois) |
| Lignes d'apprentissage | 37 490 |
| Taux de la cible | 0,152 |
| Seuil | 0,240 |
| Empreinte des données | `34493707aa5ce8b0` |
| Source | TuniShop_DWH |
| Fichier | `exports/modeles/retard_production.joblib` |

## Usage prévu

Noter les colis en cours : probabilité de retard et alerte (fiche commande, Dashboard).

## Mesures enregistrées

| Mesure | Valeur |
|---|---|
| AUC_test | 0,815 |
| capture_top_20_test | 0,557 |
| F1_production_rejouee | 0,490 |
| seuil_modele_evalue | 0,320 |

## Variables (15)

`poids_kg`, `delai_preparation_h`, `montant_total_ttc`, `nb_articles`, `jour_semaine`, `mois`, `est_weekend`, `est_ramadan`, `transporteur`, `region`, `zone_livraison`, `entrepot`, `mode_paiement`, `canal`, `periode_commerciale`

## Réglages

`HistGradientBoostingClassifier(categorical_features=from_dtype, early_stopping=auto, l2_regularization=0.0, learning_rate=0.05, loss=log_loss, max_bins=255, max_features=1.0, max_iter=300, max_leaf_nodes=15, min_samples_leaf=20, n_iter_no_change=10, random_state=0, scoring=loss, tol=1e-07, validation_fraction=0.1, verbose=0, warm_start=False)`

## Comparaison des modèles

Source : `exports/tables/ML_metriques_retard.csv`.

| cas | modele | fenetre | role | AUC_validation | AUC | precision_moyenne | precision | rappel | F1 | seuil | taux_reel | taux_prevu | capture_top_20 | taux_positifs_top_20 | AUC_apprentissage | retenu |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| retard | Règle transporteur 6 mois (référence) | 6 derniers mois | référence | 0,7349682035925631 | 0,7386951025258862 | 0,2738617959388666 | 0,32895845875978325 | 0,5388560157790927 | 0,4085233644859813 | 0,19 | 0,1456980286223346 | 0,1717901278395054 | 0,4437869822485207 | 0,32332231642477366 |  | False |
| retard | Régression logistique (12 derniers mois) | 12 derniers mois | candidat | 0,84848497761387 | 0,8090252609855988 | 0,4270018862649388 | 0,3801449809558914 | 0,6102564102564103 | 0,46846846846846846 | 0,25999999999999995 | 0,1456980286223346 | 0,16428744387946737 | 0,5461538461538461 | 0,39790199741342147 | 0,8419357433130251 | False |
| retard | Gradient boosting (12 derniers mois) | 12 derniers mois | candidat | 0,8542952993485118 | 0,8154752829334421 | 0,4261647223966134 | 0,4317014720985964 | 0,49743589743589745 | 0,46224340175953077 | 0,31999999999999995 | 0,1456980286223346 | 0,16318533364487087 | 0,5566074950690335 | 0,4055180342003161 | 0,8696949480289514 | True |

## Limites connues

- Seuls les colis en cours à la date de la photo sont notés.

## Notes

modèle évalué : Gradient boosting (12 derniers mois) ; production : réappris chaque mois sur les 12 derniers mois ; seuil 0.24 choisi sur la production rejouée (F1 maximal)

## Environnement

python 3.13.1, scikit-learn 1.9.1, pandas 3.1.2
