# Cubes

6 cubes multidimensionnels sur l'entrepôt : Ventes, Stock, Achats, Livraisons, Marketing Clients et Direction. Ils partagent 15 dimensions.

```
TuniShop_DWH  ->  vues olap  ->  TuniShop_OLAP (6 cubes)  ->  Power BI, Excel
```

## Contenu

| Élément | Rôle |
|---|---|
| `sql/01_vues_olap.sql` | Vues lues par les cubes, et droit de lecture du service SSAS |
| `projet_vs/` | Projet Visual Studio : dimensions, cubes, partitions |
| `mdx/` | Calculs de chaque cube, en copie lisible |
| `cubes.py` | Déploie, traite et contrôle depuis la ligne de commande |
| `tests/` | Valeurs attendues en SQL, tests sans serveur |

## Règles principales

- **Une seule source.** `cubes.py` assemble les fichiers du projet Visual Studio et envoie le résultat au serveur.
- **L'année précédente se compare à période égale.** Une année entamée est comparée aux mêmes jours de l'année d'avant.
- **Un client compte une fois**, même s'il a plusieurs fiches dans l'historique : `Clients Actifs` et `Clients Fideles`.
- **Une division par zéro donne une cellule vide**, jamais zéro.
- **Ventes et Commandes ont une partition par année**, de 2023 à 2027. Une partition de plus garde les autres dates.

## Indicateurs qui se ressemblent

| Mesure | Ce qu'elle compte |
|---|---|
| `Taux Refus A La Livraison` | Colis payables à la livraison, revenus à l'expéditeur |
| `Taux Refus Tous Modes` | Commandes non livrées, tous modes de paiement |
| `Taux Echec Paiement En Ligne` | Commandes en ligne jamais payées |
| `Taux Echec Par Tentative` | Tentatives de paiement refusées, même si la suivante réussit |
| `Taux Retour Lignes` | Lignes retournées sur lignes livrées, à la date de commande |
| `Retours Par Colis Livre` | Retours demandés sur colis livrés, à la date de la demande |

Le refus à la livraison se lit aussi par première commande et par tranche de panier : dimension `Profil commande`.

## Installer et essayer

Il faut une instance SSAS multidimensionnelle, `localhost\DEV` par défaut. Une autre instance s'indique par `TUNISHOP_SSAS` dans `.env`. Depuis la racine du dépôt :

```powershell
pip install -r 06_cubes_ssas\requirements.txt
python 06_cubes_ssas\cubes.py source
python 06_cubes_ssas\cubes.py deployer --suffixe _TEST
python 06_cubes_ssas\cubes.py traiter --suffixe _TEST
python 06_cubes_ssas\cubes.py controler --suffixe _TEST
```

Sans `--suffixe`, `deployer` remplace `TuniShop_OLAP`, après l'avoir sauvegardée.

## Vérifier

```powershell
python -m unittest discover -s 06_cubes_ssas/tests          # sans serveur
python 06_cubes_ssas\cubes.py controler                     # cubes contre SQL
python 06_cubes_ssas\cubes.py comparer --avec AUTRE_BASE    # toutes les mesures, face à une autre base de cubes
```
