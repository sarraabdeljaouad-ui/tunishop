# Back-office et vue 360

Une seule application Streamlit pour les équipes internes. 21 écrans : 13 de back-office, 3 de vue 360 et 5 fiches.

```
TuniShop_DWH, TuniShop_ANALYTICS  ->  vues app et courant  ->  écrans, en lecture seule
écrans  ->  règles de Django  ->  base des actions, avec droit, confirmation et journal
```

## Contenu

| Élément | Rôle |
|---|---|
| `app.py` | Point d'entrée : barre latérale, recherche, période, connexion |
| `back_office/` | 13 écrans : Dashboard, Commandes, Clients, Marketing, Produits, Stocks, Fournisseurs, Achats, Livraisons, Finance, Administration, Chaîne de nuit, Suivi des modèles |
| `vue_360/` | Recherche, Alertes 360, Voix du client, et les fiches client, commande, produit, fournisseur et transporteur |
| `commun/` | Accès aux données, actions, calculs d'affichage, formats, recherche floue |
| `sql/` | 58 objets dans TuniShop_DWH et 6 vues dans TuniShop_ANALYTICS, schéma app |
| `installer.py` | Installe, contrôle et compare ces vues |
| `fumee.py` | Ouvre les 21 écrans sur les vraies bases, sans rien écrire |
| `assets/powerbi/` | Pages des 7 rapports Power BI, ouvertes depuis les écrans |
| `tests/` | Tests sans SQL Server |

## Règles principales

- **Les calculs sont dans SQL**, pas dans les écrans.
- **Une seule porte pour lire** (`commun/donnees.py`), en lecture seule.
- **Une seule porte pour agir** (`commun/actions.py`). Chaque action passe par les règles de la boutique, le droit du rôle, une fenêtre de confirmation et le journal.
- **Les actions vont dans la base d'essai par défaut**, `TuniShop_OLTP_TEST`. Pour agir sur la base principale : `TUNISHOP_BASE_ACTIONS=TuniShop_OLTP` dans le `.env`.
- **Les résultats des modèles portent la date de leur photo** et s'affichent à côté du comportement réel.
- **Masquage** : ni e-mail, ni téléphone, ni adresse, ni donnée bancaire.

## Installer

Depuis la racine du dépôt :

```powershell
pip install -r 09_applications_streamlit\requirements.txt
python 09_applications_streamlit\installer.py deployer
python 09_applications_streamlit\installer.py controler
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

`fumee.py --garder` puis `fumee.py --comparer` vérifient que les 21 écrans affichent les mêmes textes sur les deux bases.

## Tester

```powershell
cd 09_applications_streamlit
python -m pytest -q tests
python fumee.py
```
