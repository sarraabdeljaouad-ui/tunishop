# TB-4 Achats

Public : Achats.

Question : Quels fournisseurs livrent ce qui est commandé, et à l'heure ?

Source : cube Achats de TuniShop_OLAP, en connexion directe.

## Page « Vue des achats »

Filtres : Année, Origine, Fournisseur, Catégorie.

| Carte | Mesure |
|---|---|
| Achats HT | `Montant Achat HT` |
| Service fournisseur | `Taux Service Fournisseur` |
| Délai moyen d'appro. (j) | `Delai Moyen Appro J` |
| Retard par ligne reçue (j) | `Retard Appro Par Ligne J` |

| Visuel | Type |
|---|---|
| Achats HT par mois | colonnes |
| Achats HT par catégorie | barres |
| Achats HT par origine puis pays | barres |

## Page « Performance fournisseurs »

Filtres : Année, Fournisseur.

| Carte | Mesure |
|---|---|
| Rupture fournisseur | `Taux Rupture Fournisseur` |
| Quantité commandée | `Quantite Commandee` |

| Visuel | Type |
|---|---|
| Fournisseurs : montant, service, rupture, délai, retard | matrice |
| Délai d'approvisionnement × taux de service, par fournisseur | nuage de points |
| Retard par ligne reçue, par trimestre | courbe |

## À savoir

- « Retard par ligne reçue » est une moyenne par ligne d'achat, en jours.
