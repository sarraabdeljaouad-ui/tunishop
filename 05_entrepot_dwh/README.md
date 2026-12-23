# Entrepôt

`TuniShop_DWH` range les données pour l'analyse : 14 dimensions et 11 faits en étoile. Chaque nuit, SSIS le met à jour depuis le staging.

```
INTEGRATED  ->  DWH_01 : 13 dimensions  ->  DWH_02 : 11 faits, contrôles, fermeture du lot
```

## Contenu

| Élément | Rôle |
|---|---|
| `sql/01_creer_entrepot.sql` | Base, tables, clés, index columnstore, vues `bi` |
| `sql/02_procedures_entrepot.sql` | Une procédure par dimension et par fait, contrôles de chargement |
| `ssis/` | Projet Visual Studio 2017, 2 paquets, cible SQL Server 2019 |
| `charger_entrepot.py` | Installe, charge et contrôle depuis la ligne de commande |
| `tests/` | Boutique contre entrepôt, comparaison de deux entrepôts, tests sans SQL Server |

Le modèle est décrit dans le [dossier de conception](../docs/architecture/02_Dossier_conception_DWH.pdf).

## Règles principales

- **SSIS ordonne, le SQL calcule.** Les paquets appellent les procédures. Une règle n'existe donc qu'à un seul endroit.
- **Le client et le produit ont un historique.** Une vente garde la ville du client et le prix du jour de l'achat.
- **Rejouer un lot ne change rien.** Seules les lignes différentes sont réécrites.
- **Une clé absente reste visible** : -1 pour inconnu, -2 pour sans objet.
- **Un échec se voit.** Chaque paquet écrit l'erreur dans le journal et ferme le lot en `ECHEC`.
- **Un paquet ouvert dans Visual Studio vise les bases d'essai.** La variable `Cible` vaut `TEST`. Seule la valeur `REEL` vise les vraies bases.

## Installer et essayer

Le staging d'essai doit être chargé (voir [04_staging](../04_staging)). Depuis la racine du dépôt :

```powershell
python 05_entrepot_dwh\charger_entrepot.py deployer --suffixe _TEST
python 05_entrepot_dwh\charger_entrepot.py ssis --suffixe _TEST
python 05_entrepot_dwh\charger_entrepot.py controler --suffixe _TEST
```

`procedure` fait le même chargement sans SSIS. Lancée après `ssis`, elle ne doit rien écrire.

Sans `--suffixe`, ces commandes visent les vraies bases. Sauvegarder d'abord avec `installation/90_sauvegarder_bases.sql`.

## Vérifier

```powershell
python -m unittest discover -s 05_entrepot_dwh/tests                  # sans SQL Server
python 05_entrepot_dwh\charger_entrepot.py controler                  # 20 contrôles, boutique contre entrepôt
python 05_entrepot_dwh\tests\comparer_entrepots.py --suffixe _TEST   # entrepôt d'essai contre entrepôt réel
python 05_entrepot_dwh\tests\essai_echec.py --suffixe _TEST          # échec volontaire de SSIS
```
