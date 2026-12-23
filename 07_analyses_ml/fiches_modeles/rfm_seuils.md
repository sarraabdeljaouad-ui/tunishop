# Fiche modèle · rfm_seuils

*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*

## Identité

| Champ | Valeur |
|---|---|
| Cas | segmentation |
| Rôle | production |
| Version | 2026.12.24.0035 |
| Appris le | 2026-12-24 00:35:22 |
| Période d'apprentissage | photos d'apprentissage 2023-2025 |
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

## Variables (3)

`recence_j`, `frequence`, `montant_reconnu_ttc`

## Réglages

`{"recence_j": [19.0, 49.0, 112.0, 211.0], "montant_reconnu_ttc": [101.23800000000001, 271.5, 622.0, 1677.0520000000004], "frequence": [1.0, 2.0, 3.0, 6.0]}`

## Limites connues

- Les seuils sont fixés sur les photos d'apprentissage : à revoir si le comportement change.

## Notes

seuils des scores R, F, M

## Environnement

python 3.13.1, scikit-learn 1.9.1, pandas 3.1.2
