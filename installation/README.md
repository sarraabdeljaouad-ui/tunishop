# Installation

| Script | Rôle | État |
|---|---|---|
| `01_creer_bases.sql` | Crée les 3 bases de staging et la base d'administration. Ne supprime rien | Fait, joué par `pipeline_staging.py deployer` |
| `03_creer_base_test.sql` | Crée `TuniShop_OLTP_TEST`, la base d'essai de la boutique | Fait |
| `90_sauvegarder_bases.sql` | Sauvegarde et vérifie les bases avant une modification | Fait |
| `91_restaurer_boutique.sql` | Restaure la boutique sans perdre le suivi des changements (CDC). Essai à côté par défaut | Fait |

Les autres scripts (droits, suppression) arrivent avec leurs étapes. La base de la boutique est créée par Django.
