# Analyses et modèles

21 notebooks lisent l'entrepôt, puis publient leurs résultats dans `TuniShop_ANALYTICS`.

```
TuniShop_DWH  ->  exploration, data mining, modèles  ->  schéma analyse  ->  vues courant  ->  Power BI, applications, boutique
```

## Contenu

| Élément | Rôle |
|---|---|
| `eda/` | 6 notebooks : qualité des données, ventes, clients, produits, stock et livraisons, marketing |
| `data_mining/` | 5 notebooks : segments RFM, groupes de clients, paniers, comportement, avis |
| `machine_learning/` | 10 notebooks : ventes, churn, demande, retard, scores, suivi, valeur client, recommandations |
| `commun/` | Bibliothèque Python, lanceurs, contrôle de la base |
| `sql/` | Base et journaux, puis 31 vues |
| `tests/` | 133 tests, sans SQL Server |
| `exports/` | Fichiers recalculés à chaque exécution |

Les choix de méthode sont dans le [cadrage data science](../00_cadrage).

## Règles principales

- **Une photo par date.** Chaque résultat porte la date des données. Une nouvelle photo s'ajoute, les anciennes restent.
- **Les écrans lisent la dernière photo**, par les vues `courant`.
- **On apprend sur le passé, on teste sur 2026.** Apprentissage de 2023 à 2025, test sur les mois complets de 2026.
- **Un modèle doit battre une référence simple.** Sinon, il n'est pas mis en production.
- **L'entrepôt n'est jamais modifié.**

« Version 2 » et « version 3 » désignent deux variantes du modèle de demande.

## Installer et essayer

Depuis la racine du dépôt :

```powershell
pip install -r 07_analyses_ml\requirements.txt
python 07_analyses_ml\commun\analytics.py deployer --suffixe _TEST
python 07_analyses_ml\commun\executer_analyse.py --suffixe _TEST
python 07_analyses_ml\commun\analytics.py vues --suffixe _TEST
python 07_analyses_ml\commun\analytics.py controler --suffixe _TEST
```

Sans `--suffixe`, ces commandes visent la vraie base. `--photo AAAA-MM-JJ` rejoue une photo passée.

## Vérifier

```powershell
python -m pytest -q 07_analyses_ml\tests                                 # sans SQL Server
python 07_analyses_ml\commun\analytics.py controler                      # clés, photos et vues
python 07_analyses_ml\commun\analytics.py comparer --suffixe _TEST       # base d'essai contre base réelle
```
