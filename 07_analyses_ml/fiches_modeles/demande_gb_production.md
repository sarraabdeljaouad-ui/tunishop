# Fiche modèle · demande_gb_production

*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*

## Identité

| Champ | Valeur |
|---|---|
| Cas | demande |
| Rôle | production |
| Version | 2026.12.24.0035 |
| Appris le | 2026-12-24 00:35:21 |
| Période d'apprentissage | mois de 01/2024 à 11/2026 |
| Lignes d'apprentissage | 19 760 |
| Taux de la cible | 10,706 |
| Seuil | non renseigné |
| Empreinte des données | `0cb8b2f5aca4f705` |
| Source | TuniShop_DWH |
| Fichier | `exports/modeles/demande_gb_production.joblib` |

## Usage prévu

Prévoir la demande mensuelle par produit pour l'année suivante et repérer les ruptures sans réapprovisionnement (Dashboard, fiche produit). Modèle retenu : Gradient boosting Poisson.

## Mesures enregistrées

| Mesure | Valeur |
|---|---|
| WAPE_test | 0,394 |

## Variables (19)

`moy_annee_prec`, `moy_3_derniers_mois`, `mois_vendus_annee_prec`, `meme_mois_annee_prec`, `moy_categorie_annee_prec`, `part_rupture_annee_prec`, `nouveau_produit`, `prix_catalogue_ttc`, `mois_num`, `part_jours_soldes_hiver`, `part_jours_ramadan`, `part_jours_pre_aid_fitr`, `part_jours_pre_aid_idha`, `part_jours_soldes_ete`, `part_jours_rentree_scolaire`, `part_jours_black_friday`, `part_jours_fin_annee`, `categorie`, `gamme_prix`

## Réglages

`HistGradientBoostingRegressor(categorical_features=from_dtype, early_stopping=auto, l2_regularization=0.0, learning_rate=0.05, loss=poisson, max_bins=255, max_features=1.0, max_iter=400, max_leaf_nodes=31, min_samples_leaf=20, n_iter_no_change=10, random_state=0, scoring=loss, tol=1e-07, validation_fraction=0.1, verbose=0, warm_start=False)`

## Comparaison des modèles

Source : `exports/tables/ML_metriques_demande.csv`.

| cas | modele | role | WAPE_validation | WAPE_produit_mois | MAE_produit_mois | biais | WAPE_categorie_mois | gain_vs_reference | retenu |
|---|---|---|---|---|---|---|---|---|---|
| demande | Naïf saisonnier | référence | 0,5010943426920258 | 0,44195239764569877 | 6,274778693846685 | -0,2913817198853519 | 0,2981366041366041 | -0,11238894179395298 | False |
| demande | Moyenne de l'année précédente (référence) | référence | 0,4915229235087868 | 0,3973002436836174 | 5,640813620213926 | -0,29137396603336874 | 0,2921113758748948 | 0,0 | False |
| demande | Gradient boosting (Poisson) | candidat | 0,41213685709405845 | 0,3940433112640428 | 5,594572146556329 | -0,09514563652855779 | 0,18936145352888953 | 0,008197660261613615 | True |
| demande | Gradient boosting (quadratique) | candidat | 0,4631766687771464 | 0,40915037515316854 | 5,809060139206751 | -0,08307988656744059 | 0,17700561320635538 | -0,029826640325415488 | False |
| demande | Catégorie × part produit (v2) | candidat | 0,45554795453023217 | 0,37376242812502086 | 5,3066269875504295 | -0,24089915706718767 | 0,26698863573766124 | 0,059244402521284156 | False |
| demande | v2 corrigée du biais (v3) | candidat |  | 0,3439529812319193 | 4,883396605191154 | -0,010217930060682945 | 0,19360168455556734 | 0,13427442670833134 | False |

## Limites connues

- Décembre 2026 est partiel : l'année de test va de janvier à novembre.
- Les ruptures prévues supposent l'absence de réapprovisionnement : c'est un signal, pas un plan d'achat.

## Notes

Gradient boosting (Poisson) retenu sur la validation 2025 ; réappris sur tous les mois complets ; prévision 2027 ; la v2 reste dans quantite_plancher

## Environnement

python 3.13.1, scikit-learn 1.9.1, pandas 3.1.2
