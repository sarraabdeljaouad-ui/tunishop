# Fiche modèle · clustering_kmeans

*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*

## Identité

| Champ | Valeur |
|---|---|
| Cas | segmentation |
| Rôle | production |
| Version | 2026.12.24.0035 |
| Appris le | 2026-12-24 00:35:22 |
| Période d'apprentissage | photo du 2025-09-30 |
| Lignes d'apprentissage | non renseigné |
| Taux de la cible | non renseigné |
| Seuil | non renseigné |
| Empreinte des données | `non renseigné` |
| Source | TuniShop_DWH |
| Fichier | `non renseigné` |

## Usage prévu

Segmenter les clients (RFM, groupes K-means) pour les campagnes et la fidélité de la boutique.

## Mesures enregistrées

Aucune mesure dans la fiche (modèle sans évaluation chiffrée, par exemple une segmentation).

## Variables (8)

`log_recence`, `log_frequence`, `log_montant`, `log_panier`, `part_mobile`, `part_coupon`, `nb_categories`, `part_retard`

## Réglages

`KMeans(n_clusters=4)`

## Limites connues

- Les seuils sont fixés sur les photos d'apprentissage : à revoir si le comportement change.

## Notes

groupes : Grands clients, Chasseurs de coupons, Réguliers, Acheteurs uniques

## Environnement

python 3.13.1, scikit-learn 1.9.1, pandas 3.1.2
