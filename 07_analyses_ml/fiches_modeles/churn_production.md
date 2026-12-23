# Fiche modèle · churn_production

*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*

## Identité

| Champ | Valeur |
|---|---|
| Cas | churn |
| Rôle | production |
| Version | 2026.12.24.0034 |
| Appris le | 2026-12-24 00:34:55 |
| Période d'apprentissage | photos du 2023-06-30 au 2026-06-30 |
| Lignes d'apprentissage | 65 783 |
| Taux de la cible | 0,623 |
| Seuil | 0,460 |
| Empreinte des données | `98e0fd3b082696c2` |
| Source | TuniShop_DWH |
| Fichier | `exports/modeles/churn_production.joblib` |

## Usage prévu

Classer les clients actifs par risque de départ (déciles). Lu avec le comportement réel depuis la photo : un client qui a commandé après la photo n'est pas à relancer (voir l'écran Alertes).

## Mesures enregistrées

| Mesure | Valeur |
|---|---|
| AUC_test | 0,798 |
| rappel_test | 0,846 |
| precision_test | 0,741 |

## Variables (28)

`recence_j`, `anciennete_j`, `frequence`, `montant_reconnu_ttc`, `panier_moyen_ttc`, `nb_articles_moyen`, `part_mobile`, `part_paiement_livraison`, `part_coupon`, `taux_annulation`, `taux_aboutie`, `nb_commandes_90j`, `nb_categories`, `nb_livraisons`, `part_livraisons_retard`, `retard_max_j`, `nb_demandes_remboursement`, `note_moyenne`, `a_donne_avis`, `nb_avis`, `score_r`, `score_f`, `score_m`, `region`, `type_client`, `canal_inscription`, `segment_rfm`, `cluster`

## Réglages

`HistGradientBoostingClassifier(categorical_features=from_dtype, early_stopping=auto, l2_regularization=0.0, learning_rate=0.03, loss=log_loss, max_bins=255, max_features=1.0, max_iter=400, max_leaf_nodes=15, min_samples_leaf=20, n_iter_no_change=10, random_state=0, scoring=loss, tol=1e-07, validation_fraction=0.1, verbose=0, warm_start=False)`

## Comparaison des modèles

Source : `exports/tables/ML_metriques_churn.csv`.

| cas | modele | role | AUC_validation | AUC | precision_moyenne | precision | rappel | F1 | seuil | taux_reel | taux_prevu | capture_top_20 | taux_positifs_top_20 | AUC_apprentissage | retenu |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| churn | Règle « récence » (référence) | référence | 0,7997557819892744 | 0,7857320707692268 | 0,8588561093328618 | 0,715008025682183 | 0,8646996020576531 | 0,782761498923692 | 0,07 | 0,614444179389313 | 0,2955770286520966 | 0,3035038338348054 | 0,9325976737250223 |  | False |
| churn | Gradient boosting (lent) | candidat | 0,8201816413098428 | 0,7978293514702504 | 0,8615746480088897 | 0,7405488063885821 | 0,8460642531301563 | 0,7897979523421219 | 0,4599999999999999 | 0,614444179389313 | 0,6125447529412931 | 0,3039891293797923 | 0,9340888756337609 | 0,8242136729272725 | True |
| churn | Forêt aléatoire | candidat | 0,8176633880369333 | 0,7967846486569098 | 0,8586153881348715 | 0,7296987557301899 | 0,8651848976026401 | 0,7916870198499045 | 0,42999999999999994 | 0,614444179389313 | 0,61296076841682 | 0,30369795205280015 | 0,9331941544885177 | 0,8581204738419674 | False |
| churn | Régression logistique (C=1) | candidat | 0,8162105387753658 | 0,7987924585747894 | 0,862635771986229 | 0,7472992826894823 | 0,8392701155003397 | 0,7906189997257017 | 0,4599999999999999 | 0,614444179389313 | 0,6173648033944922 | 0,3042803067067844 | 0,9349835967790039 | 0,8123461440037837 | False |

## Limites connues

- Le score vieillit : il doit être relu avec la dernière commande réelle.
- La valeur client qui en découle classe bien les clients mais sous-estime le montant : elle est montrée en décile, le montant est un plancher.

## Notes

modèle évalué : Gradient boosting (lent) (test 2026) ; réappris sur toutes les photos jusqu'au 2026-06-30 ; sans genre ni tranche d'âge

## Environnement

python 3.13.1, scikit-learn 1.9.1, pandas 3.1.2
