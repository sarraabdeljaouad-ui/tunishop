# Copie vers la démo

SQL Server ne se publie pas gratuitement. Airflow copie donc l'entrepôt, les résultats d'analyse et le suivi vers PostgreSQL. L'application lit cette copie quand elle est en mode démo.

```
SQL Server  ->  verifier  ->  copier (entrepôt, analyses, suivi)  ->  controler  ->  publier  ->  PostgreSQL  ->  application
```

| Étape | Ce qu'elle prouve |
|---|---|
| `verifier` | Les deux bases répondent, la chaîne de nuit ne tourne pas |
| `copier` | Les tables sont chargées à part : la démo en ligne ne bouge pas |
| `controler` | Mêmes lignes et mêmes totaux que SQL Server, aucun dossier ni nom de compte |
| `publier` | Les 64 vues et fonctions de l'application rendent les mêmes valeurs que SQL Server |

`publier` tient dans une seule transaction. Au premier écart, tout est annulé et la démo garde sa version d'avant.

## Contenu

| Élément | Rôle |
|---|---|
| `dags/copie_demo.py` | Le DAG, lancé à la main |
| `demo/` | Lecture de SQL Server, copie, contrôles, comparaison |
| `sql/01_droits_airflow.sql` | Compte SQL `airflow_tunishop`, en lecture seule |
| `docker-compose.yml`, `Dockerfile` | Airflow 3.3.2 et la base de démo locale |

La traduction du SQL est dans `09_applications_streamlit/commun/traduction.py`. La copie et l'application utilisent la même : le SQL n'est écrit qu'une fois.

## Première fois

Il faut Docker Desktop, et SQL Server joignable en TCP sur le port 1433, avec l'authentification mixte.

1. Dans SSMS, jouer `sql/01_droits_airflow.sql` après avoir remplacé le mot de passe. Ne pas enregistrer le fichier.
2. Copier `.env.example` sous le nom `.env`, dans ce dossier, et remplir les trois mots de passe.
3. Construire et démarrer :

```powershell
cd 10_automatisation\airflow_docker
docker compose up -d --build
```

## Copier

Ouvrir http://127.0.0.1:8080, puis lancer `copie_demo`. Ou :

```powershell
docker compose exec airflow airflow dags trigger copie_demo
```

Ne pas lancer pendant la chaîne de nuit : `verifier` refuse.

## Voir l'application sur la copie

```powershell
cd 09_applications_streamlit
$env:TUNISHOP_DEMO_URL = "postgresql://demo_lecture:MOT_DE_PASSE@localhost:15432/tunishop_demo"
streamlit run app.py
```

Les actions sont désactivées. Pour revenir à SQL Server : `Remove-Item Env:TUNISHOP_DEMO_URL`.

## Si un port est refusé

« ports are not available » : Windows réserve ce port, ou un autre programme l'utilise. Changer `DEMO_PORT` dans `.env`, puis relancer `docker compose up -d`.

## Arrêter

`docker compose stop`. Les données restent. `docker compose down -v` efface tout.
