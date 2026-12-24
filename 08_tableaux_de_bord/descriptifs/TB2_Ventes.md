# TB-2 Ventes

Public : Commerce.

Question : Qu'est-ce qui fait le chiffre d'affaires, et où perd-on des commandes ?

Source : cube Ventes de TuniShop_OLAP, en connexion directe.

## Page « Chiffre d'affaires »

Filtres : Année, Période, Canal, Région.

| Carte | Mesure |
|---|---|
| CA commandé TTC | `CA Commande TTC` |
| CA reconnu TTC | `CA Reconnu TTC` |
| CA net TTC | `CA Net TTC` |
| Commandes reconnues | `Commandes Reconnues` |
| Panier moyen TTC | `Panier Moyen TTC` |
| Articles par commande | `Articles Par Commande` |

| Visuel | Type |
|---|---|
| CA reconnu et année précédente, par mois | courbe |
| CA reconnu cumulé depuis le début de l'année | courbe |
| CA reconnu par canal et appareil | barres |
| CA reconnu par région (descendre au gouvernorat) | barres |

## Page « Produits et marge »

Filtres : Année, Catégorie, Marque.

| Carte | Mesure |
|---|---|
| CA HT reconnu | `CA HT Reconnu` |
| Marge brute HT | `Marge Brute Reconnue HT` |
| Taux de marge brute | `Taux Marge Brute` |
| Taux de remise produit | `Taux Remise Produit` |

| Visuel | Type |
|---|---|
| Catégorie → sous-catégorie → produit | matrice |
| Marge brute par sous-catégorie | barres |
| CA HT reconnu par type de remise | barres |

## Page « Commandes et paiements »

Filtres : Année, Mode de paiement, Canal.

| Carte | Mesure |
|---|---|
| Taux d'annulation | `Taux Annulation` |
| Annulation pour rupture | `Taux Annulation Rupture` |
| Refus, tous modes | `Taux Refus Tous Modes` |
| En ligne, jamais payées | `Taux Echec Paiement En Ligne` |
| Tentatives en échec | `Taux Echec Par Tentative` |
| Part payée à la livraison | `Part Paiement A La Livraison` |
| Part application mobile | `Part Application Mobile` |

| Visuel | Type |
|---|---|
| Commandes passées par mode de paiement et famille de statut | colonnes empilées |
| Échec de paiement par mois : par tentative, et en ligne | courbe |
| Taux de refus par mode de paiement | barres |

## À savoir

- « Annulation pour rupture » vaut 0 en 2026. Ce n'est pas un progrès de la logistique : la boutique bloque maintenant l'achat d'un produit épuisé. La baisse du taux d'annulation vient presque entièrement de là.
- « En ligne, jamais payées » : part des commandes en ligne dont le paiement n'a jamais réussi. « Tentatives en échec » : part des essais de paiement ratés. Un client qui réussit au deuxième essai compte dans le second taux, pas dans le premier.
- « Refus, tous modes » : commandes refusées parmi les commandes abouties ou refusées, quel que soit le paiement. Le refus des seuls colis payables à la livraison est dans TB-5.
