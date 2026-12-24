# Automatisation

Deux jobs SQL Server Agent. Chaque nuit, les données passent de la boutique aux cubes, sans aucune action.

```
22 h, chaque nuit      staging  ->  entrepôt (SSIS)  ->  contrôles  ->  cubes  ->  journal
22 h 30, le dimanche   analyses et modèles, si les données sont nouvelles
```

## Contenu

| Élément | Rôle |
|---|---|
| `automatiser.py` | Vérifie, installe, essaie, met en service et surveille les jobs |
| `airflow_docker/` | Airflow : copie contrôlée vers PostgreSQL, pour la démo en ligne |
| `tests/` | Tests sans SQL Server |

## Règles principales

- **Un échec arrête la suite.** L'entrepôt n'est jamais chargé depuis un staging raté. Les cubes ne sont jamais traités après un contrôle bloquant : ils gardent les données de la veille.
- **Un échec se voit.** Le job finit en échec, le lot aussi, et l'écran Chaîne de nuit le montre. Aucun secours automatique ne cache une panne.
- **Rien ne se met en service sans un passage réussi.** `activer` refuse sinon.
- **Le poste doit être allumé et réveillé à 22 h.** En veille, SQL Server Agent ne lance rien. Le passage suivant rattrape les changements, dans la limite de 7 jours.
- **Un seul job de nuit actif.** `activer` met en pause les autres jobs TuniShop.
- **Aucun mot de passe et aucun chemin dans le dépôt.** Les chemins sont ceux du poste où `installer` est lancé. Si le dossier change, relancer `installer`.

## Première installation

Les étapes Python et SSIS tournent avec un compte Windows, par un proxy de SQL Server Agent. Il se crée une fois, dans SSMS :

1. **Sécurité > Informations d'identification** : en créer une avec le compte Windows et son mot de passe.
2. **SQL Server Agent > Proxys > Système d'exploitation (CmdExec)** : créer `Proxy_TuniShop` à partir de ces informations.

Le compte doit pouvoir lire le dépôt et se connecter à SQL Server. Un autre nom de proxy s'indique par `TUNISHOP_PROXY` dans `.env`.

## Installer et essayer

Depuis la racine du dépôt, environnement `.venv` actif :

```powershell
python 10_automatisation\automatiser.py verifier
python 10_automatisation\automatiser.py installer       # deux jobs, inactifs
python 10_automatisation\automatiser.py essai_echec     # cinq passages d'un job factice, supprimé ensuite
python 10_automatisation\automatiser.py lancer          # la vraie chaîne, maintenant
python 10_automatisation\automatiser.py activer         # chaque nuit à 22 h
python 10_automatisation\automatiser.py essai_planifie  # un passage unique, démarré par SQL Server Agent seul
```

`etat` montre les jobs, `suspendre` met la nuit en pause. Ajouter `--job analyses` pour le job du dimanche.

## Si la nuit échoue

1. Lire l'étape en échec : écran Chaîne de nuit, ou `C:\TuniShop\Logs_Agent`, un journal par étape.
2. Corriger, puis relancer avec `lancer`. Un lot déjà chargé peut être rejoué sans créer de doublon.
3. Si SSIS seul est en cause, le même chargement existe en SQL :

```powershell
python 05_entrepot_dwh\charger_entrepot.py procedure
python 05_entrepot_dwh\charger_entrepot.py nuit
python 06_cubes_ssas\cubes.py traiter
```

Ne traiter les cubes que si `nuit` n'annonce aucun contrôle bloquant en échec.

Au-delà de 7 jours sans passage, les changements gardés par le CDC sont perdus. Le staging le dit et demande un chargement complet : `pipeline_nuit.py tout`.

## Vérifier

```powershell
python -m unittest discover -s 10_automatisation/tests
```
