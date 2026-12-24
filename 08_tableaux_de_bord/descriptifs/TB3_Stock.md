# TB-3 Stock

Public : Logistique et stock.

Question : Combien vaut le stock, et où manque-t-il ?

Source : cube Stock de TuniShop_OLAP, en connexion directe.

## Page « Niveau de stock »

Filtres : Année, Entrepôt, Catégorie, Gamme de prix.

| Carte | Mesure |
|---|---|
| Valeur du stock HT | `Valeur Stock HT` |
| Taux de rupture | `Taux Rupture Stock` |
| Entrées de stock | `Entrees Stock` |
| Sorties de stock | `Sorties Stock` |

| Visuel | Type |
|---|---|
| Valeur du stock HT par mois | courbe |
| Valeur du stock HT par entrepôt | barres |
| Valeur du stock et taux de rupture par catégorie et entrepôt | matrice |

## Page « Ruptures et mouvements »

Filtres : Année, Entrepôt, Mouvement.

| Carte | Mesure |
|---|---|
| Stock de fin de mois | `Stock Fin Mois` |
| Quantité en commande | `Quantite En Commande` |
| Ruptures | `Nb Ruptures` |
| Coût des ventes HT | `Cout Des Ventes HT` |

| Visuel | Type |
|---|---|
| Taux de rupture par mois et par entrepôt | courbe |
| Entrées et sorties de stock par mois | colonnes |
| Quantités par type de mouvement | barres |
| Ruptures par sous-catégorie | barres |
