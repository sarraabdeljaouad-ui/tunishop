"""
SEULE porte vers les données. Les écrans n'ouvrent jamais de connexion eux-mêmes.

- source : SQL Server, ou la copie PostgreSQL de la démo si TUNISHOP_DEMO_URL est renseigné (requêtes traduites) ;
- lecture seule : seules les requêtes SELECT ou WITH passent (les actions passent par les modèles Django, actions.py) ;
- les calculs métier sont dans des vues SQL (schéma app), pas dans les écrans ;
- cache d'une heure : les données ne changent qu'une fois par nuit.
"""
from __future__ import annotations

import re
import threading
from datetime import date, datetime
from decimal import Decimal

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
    if config.DEMO:
        return ordonner(requete, _lire_demo(requete, params))
    import pyodbc
    with pyodbc.connect(chaine_connexion(base), timeout=config.DELAI_CONNEXION_S, readonly=True) as cnx:
        cur = cnx.cursor()
        cur.execute(requete, *params)
        colonnes = [c[0] for c in cur.description]
        lignes = [tuple(l) for l in cur.fetchall()]
    return ordonner(requete, pd.DataFrame.from_records(lignes, columns=colonnes))


def ordonner(requete: str, df: pd.DataFrame) -> pd.DataFrame:
    """
    Sans ORDER BY final, une base rend ses lignes dans l'ordre qu'elle veut. Elles sont alors rangées selon leurs colonnes,
    de gauche à droite : deux lignes ex æquo dans un écran gardent toujours la même place.
    """
    texte, avant = re.sub(r"'[^']*'", "", requete), None
    while texte != avant:                                  # un ORDER BY entre parenthèses ne trie pas le résultat
        texte, avant = re.sub(r"\([^()]*\)", "", texte), texte
    if len(df) < 2 or re.search(r"\bORDER\s+BY\b", texte, re.I):
        return df

    def cle(s: pd.Series) -> pd.Series:
        valeurs = s.dropna()
        if len(valeurs) and all(isinstance(v, (int, float, Decimal)) for v in valeurs):
            return s.astype(float).round(6)
        return pd.Series(["" if pd.isna(v) else str(v) for v in s], index=s.index, dtype=object)

    cles = pd.DataFrame({i: cle(df.iloc[:, i]) for i in range(df.shape[1])})
    return df.loc[cles.sort_values(list(cles.columns), kind="stable").index].reset_index(drop=True)


# ---------------------------------------------------------------- copie PostgreSQL de la démo
_VERROU = threading.Lock()
_DEMO: dict = {}


def _connexion_demo():
    """Une connexion gardée ouverte : la base hébergée s'endort et met du temps à répondre à chaque ouverture."""
    import psycopg
    cnx = _DEMO.get("cnx")
    if cnx is None or cnx.closed:
        cnx = psycopg.connect(config.DEMO_URL, autocommit=True, connect_timeout=30, cursor_factory=psycopg.ClientCursor,
                              options="-c default_transaction_read_only=on")
        _DEMO["cnx"] = cnx
    return cnx


def _lire_demo(requete: str, params: tuple) -> pd.DataFrame:
    import psycopg

    from commun import traduction
    sql = traduction.traduire(requete)
    with _VERROU:
        for essai in (1, 2):
            try:
                cur = _connexion_demo().execute(sql, traduction.parametres(tuple(params)) or None)
                break
            except (psycopg.OperationalError, psycopg.InterfaceError):     # base endormie, connexion coupée
                _DEMO.pop("cnx", None)
                if essai == 2:
                    raise
        colonnes, lignes = [c.name for c in cur.description], cur.fetchall()
        if "noms" not in _DEMO:
            _DEMO["noms"] = dict(_DEMO["cnx"].execute(
                "SELECT objet, array_agg(origine) FROM demo.colonnes GROUP BY objet").fetchall())
    colonnes = traduction.noms_origine(requete, colonnes, _DEMO["noms"])
    return pd.DataFrame.from_records(lignes, columns=colonnes)


def date_publication() -> datetime | None:
    """Démo : date de la copie lue par l'application."""
    df = lire("SELECT MAX(publiee_le) AS publiee_le FROM demo.publication")
    return None if df.empty or pd.isna(df.iloc[0]["publiee_le"]) else df.iloc[0]["publiee_le"]


_NOM_FONCTION = re.compile(r"^fn_[a-z0-9_]+$")


def fonction_app(nom: str, debut, fin) -> pd.DataFrame:
    """Lit une fonction table du schéma app du DWH sur une période : app.<nom>(@debut, @fin)."""
    if not _NOM_FONCTION.match(nom):
        raise ValueError(f"Nom de fonction refusé : {nom}")
    return lire(f"SELECT * FROM app.{nom}(?, ?)", (debut, fin))


def precharger(fonctions: list[str], debut, fin) -> None:
    """
    Lit plusieurs fonctions en même temps, pour remplir le cache avant l'affichage d'un écran lent.
    Une erreur est ignorée ici : l'écran relit la fonction et affiche son message habituel.
    """
    if config.DEMO:                                        # la copie n'a qu'une connexion : rien à gagner
        return
    from streamlit.runtime.scriptrunner import add_script_run_ctx

    def lire_une(nom: str) -> None:
        try:
            fonction_app(nom, debut, fin)
        except Exception:  # noqa: BLE001
            pass

    fils = [add_script_run_ctx(threading.Thread(target=lire_une, args=(nom,), daemon=True)) for nom in fonctions]
    for f in fils:
        f.start()
    for f in fils:
        f.join()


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
