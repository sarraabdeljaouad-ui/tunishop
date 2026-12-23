# Fiche modèle · prevision_ventes_ridge_production

*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*

## Identité

| Champ | Valeur |
|---|---|
| Cas | ventes |
| Rôle | production |
| Version | 2026.12.24.0035 |
| Appris le | 2026-12-24 00:35:22 |
| Période d'apprentissage | mois de 01/2023 à 11/2026 |
| Lignes d'apprentissage | 423 |
| Taux de la cible | 59063,474 |
| Seuil | non renseigné |
| Empreinte des données | `749eb203f72a3daa` |
| Source | TuniShop_DWH |
| Fichier | `non renseigné` |

## Usage prévu

Prévoir le CA mensuel par catégorie (Dashboard : réel contre prévu).

## Mesures enregistrées

| Mesure | Valeur |
|---|---|
| MAPE_test | 0,111 |

## Variables (10)

`t`, `part_jours_soldes_hiver`, `part_jours_ramadan`, `part_jours_pre_aid_fitr`, `part_jours_pre_aid_idha`, `part_jours_soldes_ete`, `part_jours_rentree_scolaire`, `part_jours_black_friday`, `part_jours_fin_annee`, `categorie`

## Réglages

`{'modele': Ridge(alpha=np.float64(1.0)), 'version': 'mois', 'alpha': np.float64(1.0), 'categories': ['Beauté & Santé', 'Bébé & Enfants', 'Fournitures & Livres', 'Maison & Cuisine', 'Mode', 'Sport & Loisirs', 'Électroménager', 'Électronique & High-Tech', 'Épicerie fine'], 'appris_sur': 'mois de 01/20`

## Comparaison des modèles

Source : `exports/tables/ML_metriques_ventes.csv`.

| cas | modele | role | MAPE_total | WAPE_total | biais_total | MAPE_moyen_categories | gain_vs_reference | MAPE_validation | retenu |
|---|---|---|---|---|---|---|---|---|---|
| ventes | Ridge « calendrier » | candidat | 0,10622492993793498 | 0,10897229914266883 | 0,0013916829251492402 | 0,17148041334281577 | 0,24776214263087504 | 0,10224113115698491 | False |
| ventes | Naïf × croissance | référence | 0,10923431106104832 | 0,10672452261624786 | -0,011558811473851072 | 0,18285045041076234 | 0,22645103977224712 |  | False |
| ventes | Ridge « mois » | candidat | 0,11128334233832461 | 0,11080487504876922 | -0,027612458559534425 | 0,17243377857353862 | 0,211940708736009 | 0,08780725738656402 | True |
| ventes | Holt-Winters (référence) | référence | 0,1412118904909224 | 0,14295960372965724 | -0,11624693427916089 | 0,17531144933409573 | 0,0 |  | False |
| ventes | Naïf saisonnier | référence | 0,3176262425606659 | 0,3131114139387459 | -0,31311141393874586 | 0,3177111515875416 | -1,2492882253501456 |  | False |

## Limites connues

- Le modèle retenu ne lit pas le calendrier commercial : un décalage du Ramadan d'une année à l'autre n'est pas pris en compte.
- Décembre 2026 est partiel.

## Notes

Ridge « mois » (retenu sur la validation) réappris sur tous les mois complets par 02_Prevision_Ventes ; sert à la prévision 2027

## Environnement

python 3.13.1, scikit-learn 1.9.1, pandas 3.1.2
