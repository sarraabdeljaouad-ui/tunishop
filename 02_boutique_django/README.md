# Boutique Django

La boutique en ligne de TuniShop et sa base vivante, `TuniShop_OLTP`. Une commande passée ici fait baisser le stock et laisse ses événements. C'est le point de départ de toute la chaîne de données.

## Contenu

| Dossier | Rôle |
|---|---|
| `tunishop/` | Réglages, horloge unique, outils d'import, commande `importer_historique` |
| `referentiel/` | Gouvernorats, entrepôts, transporteurs, fournisseurs, calendrier commercial |
| `catalogue/`, `clients/`, `commandes/`, `logistique/`, `sav/`, `stocks/`, `achats/`, `marketing/` | Un domaine métier par application : tables, import et opérations |
| `evenements/` | Journal du parcours : pages vues, recherches, paniers, commandes |
| `boutique/` | Pages du site : catalogue, recherche, panier, paiement simulé, espace client. Les animations sont à part, dans `animations.css` |
| `backoffice/` | Journal des actions, 8 rôles, opérations appelées par le back-office Streamlit |
| `simulation/` | Moteur de l'activité 2026 (voir [03_simulation](../03_simulation)) |
| `controles/` | Contrôles SQL de l'import et du parcours d'achat |

## Règles principales

- **Tout ou rien.** Commande, lignes, paiement, livraison et mouvements de stock sont écrits dans une seule transaction.
- **Entrepôt.** Celui du gouvernorat du client. Sinon, le premier qui a tout le panier.
- **Livraison.** 7 DT, offerte dès 150 DT après remise.
- **Paiement simulé.** Aucun paiement réel, aucun numéro de carte. Trois essais au plus.
- **Compte historique.** Il se réactive par un lien envoyé à l'e-mail du client. En démonstration, le message s'affiche dans la console : aucun e-mail ne part.
- **Une seule horloge.** Le code lit la date par `maintenant()`, ce qui permet à la simulation de rejouer une année.

## Installer

Prérequis : SQL Server, « ODBC Driver 17 for SQL Server » et Python. Depuis la racine du dépôt :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r 02_boutique_django\requirements.txt
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Colle la clé affichée après `DJANGO_SECRET_KEY=` dans `.env`. Le modèle vise la base d'essai, `TuniShop_OLTP_TEST`.

## Remplir la base d'essai

1. Lancer `installation/03_creer_base_test.sql` dans SSMS.
2. Vérifier que `.env` contient `TUNISHOP_BASE=TuniShop_OLTP_TEST`, puis :

```powershell
cd 02_boutique_django
python manage.py migrate
python manage.py importer_historique
python manage.py initialiser_compteurs
python manage.py creer_roles
```

3. Lancer `controles/controle_import.sql`. Attendu : `IMPORT CONFORME`, 66 contrôles sur 66.

L'import lit `01_donnees_reference/reference` : 567 429 lignes, 21 tables. Il peut être relancé sans doublon. Il affiche la base visée et refuse une base qui a déjà reçu des commandes.

## Ouvrir la boutique

```powershell
python manage.py runserver
```

Adresse : http://127.0.0.1:8000/. Après une commande, `controles/controle_parcours.sql` doit répondre `PARCOURS CONFORME`, 14 contrôles sur 14.

Les recommandations et le niveau de fidélité viennent de [07_analyses_ml](../07_analyses_ml). Sans ces analyses, ces zones n'affichent pas de données inventées.

## Tester

```powershell
python manage.py test --settings=tunishop.settings_test
```

248 tests, sur SQLite en mémoire : ni SQL Server ni `.env` ne sont nécessaires.
