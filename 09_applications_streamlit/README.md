# Back-office et vue 360

Une seule application Streamlit pour les équipes internes. 22 écrans : 14 de back-office, 3 de vue 360 et 5 fiches.

```
TuniShop_DWH, TuniShop_ANALYTICS  ->  vues app et courant  ->  écrans, en lecture seule
écrans  ->  règles de Django  ->  base des actions, avec droit, confirmation et journal
```

## Contenu

| Élément | Rôle |
|---|---|
| `app.py` | Point d'entrée : barre latérale, recherche, période, connexion |
| `back_office/` | 14 écrans : Dashboard, Requêteur, Commandes, Clients, Marketing, Produits, Stocks, Fournisseurs, Achats, Livraisons, Finance, Administration, Chaîne de nuit, Suivi des modèles |
| `vue_360/` | Recherche, Alertes 360, Voix du client, et les fiches client, commande, produit, fournisseur et transporteur |
| `commun/` | Accès aux données, actions, calculs d'affichage, formats, recherche floue |
| `sql/` | 58 objets dans TuniShop_DWH et 6 vues dans TuniShop_ANALYTICS, schéma app. Requêteur : 9 vues (schéma requeteur) et 2 tables dans TuniShop_ADMIN (schéma suivi_requeteur), et l'utilisateur limité de l'éditeur SQL |
| `installer.py` | Installe, contrôle et compare ces vues |
| `controler_requeteur.py` | Compare chaque indicateur du requêteur aux cubes |
| `fumee.py` | Ouvre les 22 écrans sur les vraies bases, sans rien écrire |
| `assets/powerbi/` | Pages des 7 rapports Power BI, ouvertes depuis les écrans |
| `tests/` | Tests sans SQL Server |

## Règles principales

- **Les calculs sont dans SQL**, pas dans les écrans.
- **Une seule porte pour lire** (`commun/donnees.py`), en lecture seule.
- **Une seule porte pour enregistrer une requête** (`commun/suivi_requeteur.py`), dans TuniShop_ADMIN seulement.
- **Une seule porte pour agir** (`commun/actions.py`). Chaque action passe par les règles de la boutique, le droit du rôle, une fenêtre de confirmation et le journal.
- **Les actions vont dans la base d'essai par défaut**, `TuniShop_OLTP_TEST`. Pour agir sur la base principale : `TUNISHOP_BASE_ACTIONS=TuniShop_OLTP` dans le `.env`.
- **Les résultats des modèles portent la date de leur photo** et s'affichent à côté du comportement réel.
- **Masquage** : ni e-mail, ni téléphone, ni adresse, ni donnée bancaire.

## Requêteur

Une personne choisit un sujet, des indicateurs, deux axes au plus et un visuel. Ou elle pose sa question en français, même avec des fautes. La requête est écrite pour elle. Un Analyste peut aussi écrire son SQL.

- **51 des 57 indicateurs du catalogue**, avec leur définition. Les 6 autres sont listés avec la raison.
- **Une vue par sujet, un seul grain par vue.** Un montant de commande n'est jamais additionné par article.
- **Les visuels suivent des règles.** Un taux ne se dessine pas en anneau. Un visuel grisé dit pourquoi.
- **Pas d'intelligence artificielle.** Un vocabulaire et des règles : la même question donne toujours la même réponse. L'écran montre ce qu'il a compris, et refuse ce qu'il traduirait de travers (« hors », « plus de »). Mesure du 25/12/2026, à la première lecture : 19 questions sur 20 écrites avec les mots du catalogue, 14 sur 25 écrites comme on parle. Sur les 11 autres : 8 refusées, 1 fausse avec un avertissement, 2 fausses sans avertissement. Ces phrases ont ensuite servi à compléter les tournures (`tests/questions_*.json`).
- **Plusieurs années** sur un même visuel, une couleur par année. Si l'année en cours est cochée, toutes s'arrêtent au même jour.
- **Aucune donnée personnelle** dans les vues. Les valeurs choisies passent en paramètres, 10 000 lignes et 30 secondes au plus.
- **Éditeur SQL, réservé au rôle Analyste.** SQL Server exécute chaque requête sous `requeteur_sql`, un utilisateur sans connexion ni mot de passe qui ne lit que les 9 vues. Une relecture refuse avant cela tout ce qui n'est pas un seul SELECT sur ces vues, et dit pourquoi. `installer.py controler` rejoue 9 tentatives interdites. L'éditeur est fermé dans la démo.
- **Lire est libre, enregistrer demande un compte.** Une requête s'archive, elle ne s'efface pas. Chaque exécution laisse une ligne au journal.

Règles et SQL dans `commun/requeteur.py`, lecture des questions dans `commun/question.py`, éditeur SQL dans `commun/editeur_sql.py`, affichage dans `commun/visuels.py`, enregistrement dans `commun/suivi_requeteur.py`.

## Installer

Depuis la racine du dépôt :

```powershell
pip install -r 09_applications_streamlit\requirements.txt
python 09_applications_streamlit\installer.py deployer
python 09_applications_streamlit\installer.py controler
python 09_applications_streamlit\controler_requeteur.py
python 02_boutique_django\manage.py creer_roles
```

## Lancer

```powershell
cd 09_applications_streamlit
streamlit run app.py
```

La lecture est libre. Pour agir : « Agir », dans la barre latérale, avec un compte de la boutique qui a un rôle.

## Réglages

Dans le `.env` à la racine : `TUNISHOP_SERVEUR`, `TUNISHOP_PILOTE`, `TUNISHOP_BASE_ACTIONS`, `TUNISHOP_URL_BOUTIQUE`, `TUNISHOP_JOB_NUIT`, `TUNISHOP_JOB_ANALYSES`. Tous ont une valeur par défaut.

## Mode démo

Avec `TUNISHOP_DEMO_URL`, l'application lit la copie PostgreSQL au lieu de SQL Server, et les actions sont désactivées. Ses requêtes sont traduites par `commun/traduction.py`. La copie se fait avec `10_automatisation/airflow_docker`.

`fumee.py --garder` puis `fumee.py --comparer` vérifient que les 22 écrans affichent les mêmes textes sur les deux bases.

## Tester

```powershell
cd 09_applications_streamlit
python -m pytest -q tests
python fumee.py
```
