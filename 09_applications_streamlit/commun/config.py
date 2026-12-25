"""
Réglages de l'application.

Les valeurs viennent des variables d'environnement, puis du fichier .env à la racine du dépôt (hors de Git), puis des
valeurs par défaut ci-dessous. Aucun secret n'est écrit ici.
"""
from __future__ import annotations

import os
from pathlib import Path

DOSSIER_APP = Path(__file__).resolve().parents[1]
RACINE = DOSSIER_APP.parent                       # racine du dépôt
FICHIER_ENV = RACINE / ".env"


def lire_env(chemin: Path = FICHIER_ENV) -> dict[str, str]:
    """Lit un .env simple (CLE=valeur, # pour les commentaires). Fichier absent : dictionnaire vide."""
    valeurs: dict[str, str] = {}
    if not chemin.exists():
        return valeurs
    for ligne in chemin.read_text(encoding="utf-8-sig").splitlines():
        ligne = ligne.strip()
        if not ligne or ligne.startswith("#") or "=" not in ligne:
            continue
        cle, _, valeur = ligne.partition("=")
        valeurs[cle.strip()] = valeur.strip().strip('"').strip("'")
    return valeurs


_ENV = lire_env()


def reglage(cle: str, defaut: str | None = None) -> str | None:
    """Ordre : variable d'environnement, puis .env, puis valeur par défaut."""
    return os.environ.get(cle) or _ENV.get(cle) or defaut


SERVEUR = reglage("TUNISHOP_SERVEUR", "localhost")
# démo en ligne : adresse de la copie PostgreSQL. Vide : l'application lit SQL Server
DEMO_URL = reglage("TUNISHOP_DEMO_URL")
DEMO = bool(DEMO_URL)
PILOTE_ODBC = reglage("TUNISHOP_PILOTE")          # vide : le plus récent « ODBC Driver xx for SQL Server »

# base où écrivent les actions du back-office (par les modèles Django de la boutique).
# Par défaut la base d'essai : la base livrée TuniShop_OLTP ne reçoit que des actions de démonstration,
# en mettant TUNISHOP_BASE_ACTIONS=TuniShop_OLTP dans le .env (choix volontaire).
BASE_ACTIONS = reglage("TUNISHOP_BASE_ACTIONS", "TuniShop_OLTP_TEST")

BASES = {
    "OLTP": "TuniShop_OLTP",                               # base principale de la boutique, lue seulement
    "DWH": "TuniShop_DWH",
    "ADMIN": "TuniShop_ADMIN",
    "ANALYTICS": "TuniShop_ANALYTICS",
    "MSDB": "msdb",                                        # historique de SQL Server Agent
    "REQUETEUR": "TuniShop_DWH",                           # vues du requêteur, avec un délai maximum
    "ACTIONS": BASE_ACTIONS,                               # rôles et journal du back-office
}

DOSSIER_DJANGO = RACINE / "02_boutique_django"
URL_BOUTIQUE = reglage("TUNISHOP_URL_BOUTIQUE", "http://127.0.0.1:8000/")   # boutique lancée par runserver

BOUTIQUE_ABSENTE = DEMO and not reglage("TUNISHOP_URL_BOUTIQUE")          # en ligne, sans boutique hébergée

JOB_NUIT = reglage("TUNISHOP_JOB_NUIT", "TuniShop - Nuit")                        # chaîne de nuit, 22 h
JOB_ANALYSES = reglage("TUNISHOP_JOB_ANALYSES", "TuniShop - Analyses hebdo")      # analyses, le dimanche
JOBS_ATTENDUS = (JOB_NUIT, JOB_ANALYSES)                  # tout autre job TuniShop actif est signalé

DUREE_CACHE_S = 3600          # les données changent une fois par nuit
DELAI_CONNEXION_S = 5
DELAIS_LECTURE_S = {"REQUETEUR": 30}      # au-delà, SQL Server arrête la requête. Autres bases : sans limite
