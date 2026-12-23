# Staging

Chaque nuit, la chaîne lit seulement ce qui a changé dans la boutique, le nettoie et le range. L'entrepôt part de là.

```
TuniShop_OLTP  ->  RAW  ->  CLEAN  ->  INTEGRATED
   (CDC)          texte    types et     modèle commun,
                  brut     rejets       prêt pour l'entrepôt
```

`TuniShop_ADMIN` garde le journal : lots, tâches, contrôles, rejets et position de lecture du CDC.

## Contenu

| Dossier | Rôle |
|---|---|
| `sql/` | Journal d'audit, procédures de nettoyage et d'intégration, index, activation du CDC, règles de rejet |
| `python/pipeline_staging.py` | Installe les bases et prouve le nettoyage sur l'extrait sale |
| `python/pipeline_nuit.py` | Charge la boutique : en entier (`tout`) ou seulement les changements (`nuit`) |
| `python/prolonger_calendrier.py` | Prolonge le calendrier de référence jusqu'en 2027 et vérifie ses règles |
| `tests/` | Rapports de validation, contrôles SQL, comparaison de bases, tests Python |

## Règles principales

- **Rien n'est jeté en silence.** Une ligne refusée va dans une table de rejets, avec la règle qui l'a écartée.
- **Une ligne identique n'est pas réécrite.** Chaque ligne porte une empreinte SHA-256. Relancer un chargement ne crée pas de doublon.
- **Une suppression est marquée**, jamais effacée : `est_supprime = 1`.
- **Le CDC garde 7 jours.** Si la chaîne s'arrête plus longtemps, `nuit` refuse de démarrer et demande un chargement complet.
- **L'extrait sale n'entre jamais dans les vraies bases.** Les commandes `extrait` et `supprimer` exigent un suffixe.

## Installer et essayer

Prérequis : SQL Server, « ODBC Driver 17 for SQL Server », Python et le fichier `.env` à la racine. Depuis la racine du dépôt :

```powershell
pip install -r 04_staging\python\requirements.txt

# 1. Créer des bases d'essai, à côté des vraies
python 04_staging\python\pipeline_staging.py deployer --suffixe _TEST

# 2. Prouver le nettoyage sur l'extrait sale, puis repartir de zéro
python 04_staging\python\pipeline_staging.py extrait --suffixe _TEST
python 04_staging\python\pipeline_staging.py supprimer --suffixe _TEST
python 04_staging\python\pipeline_staging.py deployer --suffixe _TEST

# 3. Charger toute la boutique, lue sans être modifiée
python 04_staging\python\pipeline_nuit.py tout --suffixe _TEST
python 04_staging\python\pipeline_nuit.py controler --suffixe _TEST
```

Quand les essais sont finis, `supprimer --suffixe _TEST` retire les bases d'essai. Cette commande ne touche ni aux vraies bases, ni à la boutique d'essai.

Sans `--suffixe`, les commandes `deployer`, `tout` et `nuit` visent les vraies bases. Sauvegarder d'abord avec `installation/90_sauvegarder_bases.sql`.

La commande `nuit` a besoin du CDC sur `TuniShop_OLTP` : jouer `sql/06_activer_cdc.sql` une fois, SQL Server Agent démarré.

## Vérifier

```powershell
python -m unittest discover -s 04_staging/tests              # sans SQL Server
python 04_staging\python\pipeline_nuit.py controler           # 27 contrôles, boutique contre staging
python 04_staging\tests\comparer_bases.py --suffixe _TEST     # bases d'essai contre vraies bases
```

`tests/controle_calendrier.sql` et `tests/controle_cdc.sql` se lancent dans SSMS.
