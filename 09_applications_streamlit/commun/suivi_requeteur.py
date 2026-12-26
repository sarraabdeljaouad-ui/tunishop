"""
Requêtes enregistrées et journal du requêteur : schéma suivi_requeteur de TuniShop_ADMIN.

Seul fichier qui écrit dans ce schéma. Chaque ordre SQL est écrit ici en entier, les valeurs passent en paramètres.
Une requête ne se supprime pas, elle s'archive. Une personne ne modifie que ses requêtes.
"""
from __future__ import annotations

import json
import os

import pandas as pd
import streamlit as st

from commun import actions, config, donnees
from commun.requeteur import Choix, valider

ABSENT = "tables du requêteur absentes : python installer.py deployer"


def _connexion():
    import pyodbc
    chaine = donnees.chaine_connexion("ADMIN").replace("ApplicationIntent=ReadOnly;", "")
    return pyodbc.connect(chaine, timeout=config.DELAI_CONNEXION_S, autocommit=True)


def _lire(requete: str, *params) -> pd.DataFrame:
    """Sans cache : une requête enregistrée se voit tout de suite."""
    with _connexion() as cnx:
        cur = cnx.cursor()
        cur.execute(requete, *params)
        return pd.DataFrame.from_records([tuple(l) for l in cur.fetchall()], columns=[c[0] for c in cur.description])


def _ecrire(ordre: str, *params) -> int:
    with _connexion() as cnx:
        return cnx.cursor().execute(ordre, *params).rowcount


@st.cache_data(ttl=60, show_spinner=False)
def indisponible() -> str | None:
    """None si l'enregistrement marche, sinon la raison."""
    if config.DEMO:
        return "démo en lecture seule"
    if os.environ.get("TUNISHOP_SANS_ACTIONS"):                # tests sans base
        return "désactivé pour les tests"
    try:
        n = _lire("SELECT COUNT(*) AS n FROM sys.tables WHERE schema_id = SCHEMA_ID(N'suivi_requeteur') "
                  "AND name IN (N'requete', N'journal_execution')").iloc[0]["n"]
    except Exception as exc:                       # base arrêtée, pilote absent, droit manquant
        return type(exc).__name__
    return None if n == 2 else ABSENT


def raison() -> str | None:
    """Pourquoi la personne ne peut pas enregistrer. None : elle peut."""
    if r := indisponible():
        return f"Enregistrement indisponible : {r}."
    return None if actions.agent() else "Se connecter (« Agir », barre latérale) pour enregistrer."


def _moi() -> str:
    a = actions.agent()
    if not a:
        raise PermissionError("Se connecter pour enregistrer.")
    return a["nom"]


# ---------------------------------------------------------------- requêtes enregistrées
COLONNES = "requete_id, proprietaire, nom, mode, configuration, est_epinglee, est_partagee, est_archivee, cree_le, modifiee_le"


def enregistrer(nom: str, choix: Choix, epingler: bool = False, partager: bool = False, mode: str = "guide") -> None:
    valider(choix)
    nom = " ".join(nom.split())[:120]
    if not nom:
        raise ValueError("Donner un nom à la requête.")
    _ecrire("INSERT INTO suivi_requeteur.requete (proprietaire, nom, mode, configuration, est_epinglee, est_partagee) "
            "VALUES (?, ?, ?, ?, ?, ?)", _moi(), nom, mode, choix.en_json(), int(epingler), int(partager))


def enregistrer_sql(nom: str, sql: str, epingler: bool = False, partager: bool = False) -> None:
    """Le texte est relu avant d'être gardé, et encore avant chaque exécution."""
    from commun import editeur_sql
    if r := editeur_sql.raison():
        raise PermissionError(r)
    propre, nom = editeur_sql.verifier(sql), " ".join(nom.split())[:120]
    if not nom:
        raise ValueError("Donner un nom à la requête.")
    _ecrire("INSERT INTO suivi_requeteur.requete (proprietaire, nom, mode, configuration, est_epinglee, est_partagee) "
            "VALUES (?, ?, ?, ?, ?, ?)", _moi(), nom, "sql", json.dumps({"sql": propre}, ensure_ascii=False), int(epingler), int(partager))


def texte_sql(configuration: str) -> str:
    """Le SQL d'une requête enregistrée en mode sql."""
    try:
        return str(json.loads(configuration)["sql"])
    except (ValueError, KeyError, TypeError):
        raise ValueError("texte illisible") from None


def miennes(archivees: bool = False) -> pd.DataFrame:
    return _lire(f"SELECT {COLONNES} FROM suivi_requeteur.requete WHERE proprietaire = ? AND est_archivee = ? "
                 "ORDER BY nom, requete_id", _moi(), int(archivees))


def partagees() -> pd.DataFrame:
    """Requêtes que les autres ont partagées : elles s'ouvrent, elles ne se modifient pas."""
    return _lire(f"SELECT {COLONNES} FROM suivi_requeteur.requete WHERE est_partagee = 1 AND est_archivee = 0 "
                 "AND proprietaire <> ? ORDER BY nom, requete_id", _moi())


def _modifier(affectation: str, requete_id: int, *valeurs) -> None:
    n = _ecrire(f"UPDATE suivi_requeteur.requete SET {affectation}, modifiee_le = SYSDATETIME() "
                "WHERE requete_id = ? AND proprietaire = ?", *valeurs, int(requete_id), _moi())
    if n != 1:
        raise PermissionError("Cette requête n'est pas à vous, ou n'existe plus.")


def renommer(requete_id: int, nom: str) -> None:
    nom = " ".join(nom.split())[:120]
    if not nom:
        raise ValueError("Donner un nom à la requête.")
    _modifier("nom = ?", requete_id, nom)


def epingler(requete_id: int, oui: bool) -> None:
    _modifier("est_epinglee = ?", requete_id, int(oui))


def partager(requete_id: int, oui: bool) -> None:
    _modifier("est_partagee = ?", requete_id, int(oui))


def archiver(requete_id: int, oui: bool) -> None:
    _modifier("est_archivee = ?", requete_id, int(oui))


# ---------------------------------------------------------------- journal
def journaliser(choix: Choix | None, statut: str, lignes: int | None, duree_ms: int, message: str | None = None,
                requete_id: int | None = None, question: str | None = None, inconnus: list[str] | None = None,
                sql: str | None = None) -> bool:
    """Une ligne par exécution. Un journal en panne ne bloque pas la lecture : la fonction rend alors False."""
    if os.environ.get("TUNISHOP_SANS_JOURNAL"):                 # test de fumée : rien n'est écrit
        return True
    if indisponible():
        return False
    a = actions.agent()
    try:
        _ecrire("INSERT INTO suivi_requeteur.journal_execution (utilisateur, mode, requete_id, configuration, statut, nb_lignes, "
                "duree_ms, message, question, mots_inconnus) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", a["nom"] if a else None,
                "sql" if sql is not None else "question" if question else "guide", requete_id,
                json.dumps({"sql": sql}, ensure_ascii=False) if sql is not None else choix.en_json() if choix else "{}", statut, lignes, duree_ms,
                (message or None) and message[:400], (question or None) and question[:300],
                (" ".join(inconnus or []) or None) and " ".join(inconnus)[:200])
        return True
    except Exception:
        return False
