# TB-5 Livraisons

Public : Logistique et SAV.

Question : Les colis arrivent-ils à temps, et pourquoi reviennent-ils ?

Source : cube Livraisons de TuniShop_OLAP, en connexion directe.

## Page « Ponctualité »

Filtres : Année, Transporteur, Région, Zone de livraison.

| Carte | Mesure |
|---|---|
| Livrées à temps (OTD) | `OTD` |
| Taux de retard | `Taux Retard` |
| Délai commande à livraison (j) | `Delai Commande Livraison J` |
| Retard moyen (j) | `Retard Moyen J` |
| Livrées au 1er passage | `Taux Livraison 1er Passage` |
| Coût de transport moyen HT | `Cout Transport Moyen HT` |

| Visuel | Type |
|---|---|
| Taux de retard par transporteur et par semestre, toutes années | matrice |
| OTD par région (descendre au gouvernorat) | barres |
| Coût de transport moyen par zone de livraison | barres |

## Page « Retours et satisfaction »

Filtres : Année, Catégorie, Responsabilité.

| Carte | Mesure |
|---|---|
| Retours par colis livré | `Retours Par Colis Livre` |
| Délai de remboursement (j) | `Delai Moyen Remboursement J` |
| Montant remboursé TTC | `Montant Rembourse TTC` |
| Note moyenne | `Note Moyenne` |
| Part d'avis négatifs | `Part Avis Negatifs` |

| Visuel | Type |
|---|---|
| Retours par type de remboursement puis motif | barres |
| Retours par responsabilité | barres |
| Note moyenne par mois | courbe |
| Note moyenne par catégorie | barres |

## Page « Refus et cible de retour »

Filtres : Année, Catégorie, Région.

| Carte | Mesure |
|---|---|
| Refus à la livraison | `Taux Refus A La Livraison` |
| Taux de retour | `Taux Retour Lignes` |
| Cible de retour | `Taux Retour Cible` |
| Écart à la cible (pts) | `Ecart Retour Cible` |
| Sous-catégories au-dessus | `Sous Categories Au Dessus Cible` |
| Colis refusés | `Nb Colis COD Refuses` |
| Lignes retournées | `Nb Lignes Retournees` |
| Lignes livrées | `Nb Lignes Livrees` |

| Visuel | Type |
|---|---|
| Refus des colis payables à la livraison : tranche de panier et première commande | matrice |
| Lignes livrées, taux de retour, cible et écart en points | matrice |
| Taux de retour et cible, par mois de commande | courbe |

## À savoir

- « Retours par colis livré » et « Taux de retour » sont deux mesures différentes. La première compte les demandes de retour par colis. La seconde compte les lignes retournées parmi les lignes livrées. Seule la seconde se compare à la cible.
- Un retour est rattaché au mois de la commande. Le dernier mois paraît donc toujours bas : ses retours ne sont pas tous arrivés.
- L'écart à la cible est en points. Rouge : la cible est dépassée.
- Sur la page des refus, le filtre Catégorie n'agit que sur les retours : un colis contient plusieurs catégories.
