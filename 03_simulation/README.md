# Simulation 2026

Des clients virtuels passent par les pages de la boutique et produisent l'activité de 2026. Le moteur est dans [02_boutique_django/simulation](../02_boutique_django/simulation) ; ce dossier garde la méthode, les mesures et l'analyse.

## État

| Période | État |
|---|---|
| Du 01/01 au 10/12/2026 | Simulée |
| Du 11/12 au 31/12/2026 | Moteur prêt. À lancer à partir du 01/01/2027 (DEC-33) |

## Comment les cibles sont fixées

- 2025 compte 30 035 commandes et 2023 en compte 15 063. La croissance retenue est leur moyenne annuelle, soit 41,2 %.
- La cible de l'année est de **42 989 commandes** et 7 819 inscriptions.
- Chaque jour reçoit sa part selon le calendrier commercial : jour de semaine, fériés, Ramadan, soldes, Black Friday, fin d'année.
- L'année est simulée en deux fois. La seconde partie ne change aucune cible de la première : un test le vérifie.

## Garde-fous

- Aucun jour futur. Les jours après le 10/12 sont refusés avant le 01/01/2027.
- Pas de trou ni de doublon : une exécution reprend le lendemain du dernier jour simulé.
- Chaque journée est écrite en entier, ou pas du tout. Après une coupure, on relance au jour suivant.
- Une exécution s'annule sur une base d'essai, jamais sur la base principale.

## Commandes

Depuis `02_boutique_django`. La variable `TUNISHOP_BASE` choisit la base, et son nom s'affiche au démarrage.

| Commande | Rôle |
|---|---|
| `python manage.py simuler --du 2026-12-11 --a-blanc` | Affiche les cibles du 11 au 31/12, sans rien écrire |
| `python manage.py simuler --du 2026-12-11` | Simule du 11 au 31/12 |
| `python manage.py verifier_regles` | Vérifie sur 2026 les 16 règles métier que la nuit ne contrôle pas (DEC-40). Lecture seule |
| `python manage.py verifier_regles --annee 2025` | La même vérification sur l'historique |
| `python manage.py analyser_annee` | Compare 2026 à 2025 et écrit les tableaux dans `analyse_2026/`. Lecture seule |

## Terminer l'année

1. Sauvegarder les bases : `installation/90_sauvegarder_bases.sql`.
2. Copier la boutique dans `TuniShop_OLTP_ESSAI` : `installation/91_restaurer_boutique.sql`, sans rien y changer.
3. Simuler sur la copie, puis lancer `verifier_regles` et `analyser_annee`.
4. Simuler sur `TuniShop_OLTP`, en dehors du passage de nuit.
5. Comparer les deux : `03_simulation/comparer_essai.sql`. Puis supprimer la copie avec `@supprimer_essai = 1` dans le script 91.
6. Lancer la chaîne de nuit, puis recalculer les analyses.
7. Remettre la base des actions à niveau, sinon le back-office agit sur une boutique arrêtée au 10/12 alors que ses écrans montrent décembre complet : sauvegarder `TuniShop_OLTP_TEST` à la main (`BACKUP DATABASE`, le script 90 ne la prend pas), rejouer le script 90 pour avoir la boutique complète, puis script 91 avec `@base_test = 1`. Cela efface les actions, le journal et les comptes de recette de `TuniShop_OLTP_TEST` : garder les captures avant. Ensuite, `manage.py creer_roles`, les comptes de recette, et `01_droits_airflow.sql`.

## Critères de réussite

- Volume à 5 % près de la cible.
- Chaque répartition à moins de 3 points de 2025 : paiement, canal, appareil, transporteur, rayon, heure, statut final.
- 16 règles métier conformes.
