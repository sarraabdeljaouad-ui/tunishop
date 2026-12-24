# Installation

| Script | Rôle |
|---|---|
| `01_creer_bases.sql` | Crée les 3 bases de staging et la base d'administration. Ne supprime rien. Joué par `pipeline_staging.py deployer` |
| `02_droits.sql` | Crée un rôle de lecture, limité aux vues des écrans et des rapports |
| `03_creer_base_test.sql` | Crée `TuniShop_OLTP_TEST`, la base d'essai de la boutique |
| `90_sauvegarder_bases.sql` | Sauvegarde et vérifie les bases avant une modification |
| `91_restaurer_boutique.sql` | Restaure la boutique sans perdre le suivi des changements (CDC). Essai à côté par défaut |
| `99_supprimer_bases.sql` | Supprime les bases. Par défaut, montre seulement ce qui serait supprimé |

## Tout recréer, dans l'ordre

Il faut SQL Server 2019 avec SQL Server Agent, SSIS et une instance SSAS multidimensionnelle, « ODBC Driver 17 for SQL Server » et Python. Chaque étape a son README, avec les détails et les contrôles. Les commandes se lancent depuis la racine du dépôt.

| N° | Étape | Commande ou script |
|---|---|---|
| 1 | Environnement Python et `.env` | [02_boutique_django](../02_boutique_django), « Installer » |
| 2 | Base de la boutique | Dans SSMS : `CREATE DATABASE TuniShop_OLTP;`, puis `TUNISHOP_BASE=TuniShop_OLTP` dans `.env` |
| 3 | Tables, historique 2023 à 2025, rôles | `manage.py migrate`, `importer_historique`, `initialiser_compteurs`, `creer_roles` |
| 4 | Suivi des changements | `04_staging/sql/06_activer_cdc.sql` |
| 5 | Staging | `pipeline_staging.py deployer`, puis `pipeline_nuit.py tout` |
| 6 | Entrepôt | `charger_entrepot.py deployer`, puis `ssis`, `exceptions` et `nuit` |
| 7 | Cubes | `cubes.py source`, puis `deployer` et `traiter` |
| 8 | Analyses | `analytics.py deployer`, `executer_analyse.py`, puis `analytics.py vues` |
| 9 | Écrans | `installer.py deployer` |
| 10 | Droits | `02_droits.sql` |
| 11 | Automatisation | `automatiser.py verifier`, `installer`, `lancer`, puis `activer` |
| 12 | Démo, facultatif | [airflow_docker](../10_automatisation/airflow_docker) |

Pour un essai sans toucher aux vraies bases, ajouter `--suffixe _TEST` aux étapes 5 à 9, et utiliser `03_creer_base_test.sql` à l'étape 2.
