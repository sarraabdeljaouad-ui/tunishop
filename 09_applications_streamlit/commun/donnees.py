"""
SEULE porte vers SQL Server. Les écrans n'ouvrent jamais de connexion eux-mêmes.

- lecture seule : seules les requêtes SELECT ou WITH passent (les actions passent par les modèles Django, actions.py) ;
- les calculs métier sont dans des vues SQL (schéma app), pas dans les écrans ;
- cache d'une heure : les données ne changent qu'une fois par nuit.
"""
from __future__ import annotations

import re
from datetime import date, datetime

import pandas as pd
import streamlit as st

from commun import config

_LECTURE = re.compile(r"^\s*(--[^\n]*\n\s*)*(SELECT|WITH)\b", re.IGNORECASE)
_INTERDIT = re.compile(r"\b(INSERT|UPDATE|DELETE|MERGE|DROP|ALTER|CREATE|TRUNCATE|EXEC|EXECUTE|GRANT|DENY)\b",
                       re.IGNORECASE)


class LectureSeuleErreur(ValueError):
    """Requête refusée : ce fichier ne fait que lire."""


def verifier_lecture(requete: str) -> None:
    sans_textes = re.sub(r"'[^']*'", "''", requete)          # un mot dans une chaîne ne compte pas
    if not _LECTURE.match(sans_textes) or _INTERDIT.search(sans_textes):
        raise LectureSeuleErreur("donnees.py ne fait que lire : SELECT ou WITH uniquement.")


def pilote_odbc() -> str:
    if config.PILOTE_ODBC:
        return config.PILOTE_ODBC
    import pyodbc
    candidats = sorted(p for p in pyodbc.drivers() if re.fullmatch(r"ODBC Driver \d+ for SQL Server", p))
    if not candidats:
        raise RuntimeError("Aucun pilote « ODBC Driver xx for SQL Server » installé.")
    return max(candidats, key=lambda p: int(re.search(r"\d+", p).group()))


def chaine_connexion(base: str) -> str:
    return (f"DRIVER={{{pilote_odbc()}}};SERVER={config.SERVEUR};DATABASE={config.BASES[base]};"
            "Trusted_Connection=yes;TrustServerCertificate=yes;ApplicationIntent=ReadOnly;")


@st.cache_data(ttl=config.DUREE_CACHE_S, show_spinner=False)
def lire(requete: str, params: tuple = (), base: str = "DWH") -> pd.DataFrame:
    """Exécute une requête de lecture et rend un DataFrame (colonnes dans l'ordre du SELECT)."""
    verifier_lecture(requete)
    import pyodbc
    with pyodbc.connect(chaine_connexion(base), timeout=config.DELAI_CONNEXION_S, readonly=True) as cnx:
        cur = cnx.cursor()
        cur.execute(requete, *params)
        colonnes = [c[0] for c in cur.description]
        lignes = [tuple(l) for l in cur.fetchall()]
    return pd.DataFrame.from_records(lignes, columns=colonnes)


_NOM_FONCTION = re.compile(r"^fn_[a-z0-9_]+$")


def fonction_app(nom: str, debut, fin) -> pd.DataFrame:
    """Lit une fonction table du schéma app du DWH sur une période : app.<nom>(@debut, @fin)."""
    if not _NOM_FONCTION.match(nom):
        raise ValueError(f"Nom de fonction refusé : {nom}")
    return lire(f"SELECT * FROM app.{nom}(?, ?)", (debut, fin))


_IDENT = re.compile(r"^[a-z][a-z0-9_]*$")


def _ident(nom: str) -> str:
    if not _IDENT.match(nom):
        raise ValueError(f"Identifiant SQL refusé : {nom}")
    return nom


def fonction_id(nom: str, identifiant: str) -> pd.DataFrame:
    """Lit une fonction table du schéma app pour un identifiant : app.<nom>(@id) (fiches)."""
    if not _NOM_FONCTION.match(nom):
        raise ValueError(f"Nom de fonction refusé : {nom}")
    return lire(f"SELECT * FROM app.{nom}(?)", (identifiant,))


def liste(vue: str, *, egal: dict | None = None, entre: tuple | None = None, recherche: str | None = None,
          colonnes_recherche: tuple = (), ordre: str = "1", page: int = 1, par_page: int = 50,
          ) -> tuple[pd.DataFrame, int]:
    """
    Page d'une vue app.<vue>, filtrée côté SQL. Valeurs toujours passées en paramètres ;
    noms de colonnes contrôlés. egal : {colonne: valeur ou liste de valeurs} ; entre : (colonne, début, fin).
    Rend (lignes de la page, nombre total de lignes filtrées).
    """
    clauses, params = [], []
    for col, val in (egal or {}).items():
        if val in (None, "", []):
            continue
        if isinstance(val, (list, tuple)):
            clauses.append(f"{_ident(col)} IN ({', '.join('?' * len(val))})")
            params.extend(val)
        else:
            clauses.append(f"{_ident(col)} = ?")
            params.append(val)
    if entre:
        clauses.append(f"{_ident(entre[0])} BETWEEN ? AND ?")
        params.extend([entre[1], entre[2]])
    if recherche and colonnes_recherche:
        motif = f"%{recherche.strip()}%"
        clauses.append("(" + " OR ".join(f"{_ident(c)} LIKE ?" for c in colonnes_recherche) + ")")
        params.extend([motif] * len(colonnes_recherche))
    where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
    for morceau in ordre.replace(",", " ").split():
        if morceau.upper() not in ("ASC", "DESC") and not morceau.isdigit():
            _ident(morceau)
    total = int(lire(f"SELECT COUNT(*) AS n FROM app.{_ident(vue)}{where}", tuple(params)).iloc[0]["n"])
    debut = max(0, (page - 1) * par_page)
    lignes = lire(f"SELECT * FROM app.{_ident(vue)}{where} ORDER BY {ordre} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY",
                  tuple(params) + (debut, par_page))
    return lignes, total


def tout(vue: str, **filtres) -> pd.DataFrame:
    """Toutes les lignes filtrées (export CSV)."""
    lignes, total = liste(vue, page=1, par_page=10**6, **filtres)
    return lignes


def valeurs(vue: str, colonne: str) -> list:
    """Valeurs distinctes d'une colonne (listes des filtres)."""
    df = lire(f"SELECT DISTINCT {_ident(colonne)} AS v FROM app.{_ident(vue)} WHERE {colonne} IS NOT NULL ORDER BY 1")
    return list(df["v"])


def vider_cache() -> None:
    getattr(lire, "clear", lambda: None)()          # lire peut être remplacé dans les tests


# ---------------------------------------------------------------- état des données (en-tête de chaque écran)

def etat_donnees() -> dict | None:
    """
    Date de la dernière commande dans le DWH et derniers lots de la chaîne de nuit (vue app.v_etat_donnees).
    None si la base n'est pas joignable : l'application s'ouvre quand même et le dit.
    """
    try:
        df = lire("SELECT * FROM app.v_etat_donnees")
    except Exception as exc:                       # base arrêtée, pilote absent, vue pas encore créée
        st.session_state["erreur_base"] = f"{type(exc).__name__} : {exc}"
        return None
    st.session_state.pop("erreur_base", None)
    if df.empty:
        return None
    ligne = df.iloc[0].to_dict()
    for cle in ("date_derniere_commande",):
        v = ligne.get(cle)
        if isinstance(v, datetime):
            ligne[cle] = v.date()
        elif isinstance(v, str):
            ligne[cle] = date.fromisoformat(v[:10])
    return ligne
