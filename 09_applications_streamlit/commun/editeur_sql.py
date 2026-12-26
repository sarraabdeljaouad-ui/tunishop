"""
Éditeur SQL du requêteur, réservé au rôle Analyste. Deux barrières indépendantes :

1. SQL Server : la requête s'exécute sous l'identité requeteur_sql (sql/05_editeur_sql.sql), un utilisateur sans connexion
   ni mot de passe qui ne peut que lire le schéma requeteur. C'est elle qui protège les données ;
2. la relecture (verifier) : un seul SELECT, sur les vues du requêteur seulement. Elle explique le refus en français,
   et évite d'envoyer au serveur ce qu'il refuserait.

10 000 lignes et 30 secondes au plus. Chaque exécution, refus compris, laisse une ligne au journal : sans journal, pas d'exécution.
"""
from __future__ import annotations

import io
import re
import threading
import time
from dataclasses import dataclass

import pandas as pd
import streamlit as st
from rapidfuzz import fuzz, process

from commun import actions, config, donnees
from commun import requeteur as Q
from commun import suivi_requeteur as S

ROLE = "Analyste"
COMPTE = "requeteur_sql"
LONGUEUR_MAX = 8_000
DELAI_S = config.DELAIS_LECTURE_S["REQUETEUR"]
SOURCES_EXTERNES = {"openrowset", "openquery", "opendatasource", "openxml"}


class RequeteRefusee(ValueError):
    """La requête ne part pas au serveur. Le message est écrit pour la personne qui l'a tapée."""


@dataclass
class Resultat:
    df: pd.DataFrame
    tronque: bool
    duree_ms: int


# ---------------------------------------------------------------- qui peut s'en servir
def raison() -> str | None:
    """Pourquoi l'éditeur est fermé. None : il est ouvert."""
    if config.DEMO:
        return "L'éditeur SQL est fermé dans la démo. Les onglets Guidé et Question sont ouverts."
    a = actions.agent()
    if not a:
        return f"Se connecter (« Agir », barre latérale) avec un compte {ROLE} pour ouvrir l'éditeur SQL."
    if ROLE not in a["roles"] and not a["superutilisateur"]:
        return f"L'éditeur SQL est réservé au rôle {ROLE}. Les onglets Guidé et Question lisent les mêmes données."
    if r := S.indisponible():
        return f"L'éditeur SQL a besoin du journal des exécutions, indisponible : {r}."
    return None


# ---------------------------------------------------------------- relecture
def _vues() -> list[str]:
    return [s.vue for s in Q.SUJETS.values()]


def _proche(mot: str, choix) -> str | None:
    r = process.extractOne(mot.lower(), list(choix), scorer=fuzz.ratio, score_cutoff=70)
    return r[0] if r else None


def verifier(sql: str) -> str:
    """Rend la requête, sans point-virgule final, ou lève RequeteRefusee."""
    import sqlglot
    from sqlglot import exp
    texte = sql.strip().rstrip(";").rstrip()
    if not texte:
        raise RequeteRefusee("Écrire une requête.")
    if len(texte) > LONGUEUR_MAX:
        raise RequeteRefusee(f"Requête trop longue : {LONGUEUR_MAX} caractères au plus.")
    try:
        ordres = [o for o in sqlglot.parse(texte, read="tsql") if o is not None and not isinstance(o, exp.Semicolon)]
    except sqlglot.errors.SqlglotError as exc:
        e = (getattr(exc, "errors", None) or [{}])[0]
        ou = f" Ligne {e['line']}, près de « {e['highlight']} »." if e.get("line") and e.get("highlight") else ""
        raise RequeteRefusee(f"Requête mal écrite.{ou}") from None
    if len(ordres) != 1:
        raise RequeteRefusee("Une seule requête à la fois." if ordres else "Écrire une requête.")
    arbre = ordres[0]
    if not isinstance(arbre, exp.Query):
        raise RequeteRefusee("L'éditeur ne fait que lire : une requête commence par SELECT ou WITH.")
    if arbre.find(exp.Into, exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop, exp.Command):
        raise RequeteRefusee("L'éditeur ne fait que lire : ni INTO, ni écriture.")
    if arbre.find(exp.Parameter, exp.SessionParameter, exp.Placeholder):
        raise RequeteRefusee("Pas de variable (@) ni de paramètre (?) : écrire les valeurs dans la requête.")
    if arbre.find(exp.WithTableHint, exp.QueryOption):
        raise RequeteRefusee("Pas d'option WITH (...) après une vue, ni OPTION (...) : elles changent la façon dont le serveur travaille.")
    locales = {c.alias.lower() for c in arbre.find_all(exp.CTE)}
    vues = _vues()
    for t in arbre.find_all(exp.Table):
        nom, schema = t.name, t.db.lower()
        if not isinstance(t.this, exp.Identifier):
            raise RequeteRefusee(f"« {t.this.sql(dialect='tsql')[:60]} » : seules les vues du requêteur se lisent ici.")
        if not schema and not t.catalog and nom.lower() in locales:
            continue
        if t.catalog or schema not in ("", "requeteur") or nom.lower() not in vues:
            vise = ".".join(x for x in (t.catalog, t.db, nom) if x)
            proche = _proche(nom if nom.lower().startswith("v_") else f"v_{nom}", vues) if schema in ("", "requeteur") and not t.catalog else None
            raise RequeteRefusee(f"« {vise} » n'est pas une vue du requêteur." + (f" Essayer « requeteur.{proche} »." if proche else "")
                                 + " Les vues sont listées sous l'éditeur.")
    for f in arbre.find_all(exp.Anonymous):
        if f.name.lower() in SOURCES_EXTERNES:
            raise RequeteRefusee(f"« {f.name} » lit hors de l'entrepôt : interdit ici.")
    return texte


# ---------------------------------------------------------------- exécution
def _connexion():
    """Le nom d'application sépare ces connexions des autres : une connexion qui a changé d'identité n'est jamais rendue à l'application."""
    import pyodbc
    cnx = pyodbc.connect(donnees.chaine_connexion("REQUETEUR") + "APP=TuniShop editeur SQL;", timeout=config.DELAI_CONNEXION_S, autocommit=True)
    cnx.timeout = DELAI_S
    return cnx


def _prendre_identite(cnx) -> bytes:
    """Passe sous requeteur_sql. Seul le témoin rendu ici permet d'en sortir : un REVERT écrit dans une requête échoue."""
    temoin, qui = cnx.cursor().execute(
        f"SET NOCOUNT ON; DECLARE @t VARBINARY(8000); EXECUTE AS USER = N'{COMPTE}' WITH COOKIE INTO @t; "
        "SELECT @t AS temoin, USER_NAME() AS qui;").fetchone()
    if qui != COMPTE:
        raise PermissionError(f"Identité {COMPTE} non prise : rien n'est exécuté.")
    return bytes(temoin)


def _lire(sql: str, limite: int) -> tuple[list[str], list[tuple]]:
    """Exécute sous l'identité limitée. Rend (colonnes, lignes)."""
    cnx, temoin, arrete = _connexion(), None, threading.Event()
    try:
        temoin = _prendre_identite(cnx)
        cur = cnx.cursor()

        def arreter():
            arrete.set()
            cur.cancel()
        minuteur = threading.Timer(DELAI_S, arreter)           # le délai du pilote ne couvre pas la lecture des lignes
        minuteur.start()
        try:
            cur.execute(sql)
            colonnes = [c[0] for c in cur.description]
            lignes = [tuple(l) for l in cur.fetchmany(limite)]
        except Exception as exc:
            if arrete.is_set():
                raise TimeoutError("HYT00") from exc
            raise
        finally:
            minuteur.cancel()
        cur.close()
        return colonnes, lignes
    finally:
        try:
            if temoin:
                cnx.cursor().execute(f"REVERT WITH COOKIE = 0x{temoin.hex()};")
        except Exception:
            pass                                               # connexion coupée : elle part avec son identité
        cnx.close()


def _colonnes_uniques(noms: list[str]) -> list[str]:
    """Une colonne calculée sans nom, ou deux colonnes du même nom, restent lisibles."""
    vus, r = {}, []
    for i, n in enumerate(noms, 1):
        n = n or f"colonne {i}"
        vus[n.lower()] = vus.get(n.lower(), 0) + 1
        r.append(n if vus[n.lower()] == 1 else f"{n} ({vus[n.lower()]})")
    return r


def executer(sql: str, requete_id: int | None = None) -> Resultat:
    """Contrôle le rôle, relit, exécute et journalise. Lève RequeteRefusee ou l'erreur de lecture."""
    if r := raison():
        raise RequeteRefusee(r)
    try:
        propre = verifier(sql)
    except RequeteRefusee as exc:
        S.journaliser(None, "refusee", None, 0, str(exc), requete_id, sql=sql.strip()[:LONGUEUR_MAX])
        raise
    t0 = time.perf_counter()
    try:
        colonnes, lignes = _lire(propre, Q.LIGNES_MAX + 1)
    except Exception as exc:
        S.journaliser(None, "erreur", None, int((time.perf_counter() - t0) * 1000), expliquer(exc), requete_id, sql=propre)
        raise
    duree = int((time.perf_counter() - t0) * 1000)
    df = pd.DataFrame.from_records(lignes[:Q.LIGNES_MAX], columns=_colonnes_uniques(colonnes))
    st.session_state["rq_journal_ok"] = S.journaliser(None, "reussie", len(df), duree, None, requete_id, sql=propre)
    return Resultat(df, len(lignes) > Q.LIGNES_MAX, duree)


@st.cache_data(ttl=config.DUREE_CACHE_S, show_spinner=False)
def _garde(sql: str, jour) -> Resultat:
    return executer(sql)


def relire(sql: str, jour) -> Resultat:
    """Requête épinglée : lue une fois par heure, pas à chaque affichage. Le rôle est contrôlé à chaque fois."""
    if r := raison():
        raise RequeteRefusee(r)
    return _garde(sql, jour)


# ---------------------------------------------------------------- vues, colonnes et messages
@st.cache_data(ttl=config.DUREE_CACHE_S, show_spinner=False)
def colonnes_des_vues() -> dict[str, dict[str, str]]:
    """{vue: {colonne: type}}, dans l'ordre des vues."""
    df = donnees.lire("SELECT TABLE_NAME AS vue, COLUMN_NAME AS colonne, DATA_TYPE AS genre FROM INFORMATION_SCHEMA.COLUMNS "
                      "WHERE TABLE_SCHEMA = 'requeteur' ORDER BY TABLE_NAME, ORDINAL_POSITION", (), "REQUETEUR")
    r: dict[str, dict[str, str]] = {}
    for l in df.itertuples():
        r.setdefault(l.vue, {})[l.colonne] = l.genre
    return r


def suggestions(vues: dict[str, dict[str, str]]) -> list[dict]:
    """Ce que l'éditeur propose pendant la frappe : les vues, puis les colonnes avec les vues qui les ont."""
    r = [{"caption": f"requeteur.{v}", "value": f"requeteur.{v}", "name": v, "meta": "vue", "score": 1000} for v in vues]
    ou: dict[str, list[str]] = {}
    for v, cols in vues.items():
        for c in cols:
            ou.setdefault(c, []).append(v.removeprefix("v_"))
    return r + [{"caption": c, "value": c, "name": c, "score": 900, "meta": ", ".join(l) if len(l) < 3 else f"{len(l)} vues"} for c, l in ou.items()]


def expliquer(exc: Exception, sql: str = "") -> str:
    """L'erreur de SQL Server, en clair, avec une correction quand un nom est mal écrit."""
    if isinstance(exc, RequeteRefusee):
        return str(exc)
    texte = str(exc)
    if isinstance(exc, TimeoutError) or "HYT00" in texte or "HYT01" in texte:
        return f"Requête arrêtée : plus de {DELAI_S} secondes. Réduire la période, ou vérifier la condition des jointures."
    code = next((int(n) for n in re.findall(r"\((\d{3,5})\)", texte)), 0)
    cite = re.findall(r"['\"«]\s?([^'\"«»]{1,128}?)\s?['\"»]", texte.split("[SQL Server]")[-1]) if "[SQL Server]" in texte else []
    nom = cite[0] if cite else ""
    if code in (207, 4104) and nom:
        try:
            vues = colonnes_des_vues()
        except Exception:
            vues = {}
        lues = [v for v in vues if re.search(rf"\b{v}\b", sql, re.I)] or list(vues)
        proche = _proche(nom.split(".")[-1], dict.fromkeys([*re.findall(r"\bAS\s+\[?([a-z_]\w*)", sql, re.I), *(c for v in lues for c in vues[v])]))
        return f"La colonne « {nom} » n'existe pas." + (f" Essayer « {proche} »." if proche else "")
    messages = {229: "Lecture interdite : l'éditeur ne lit que les vues du requêteur.", 916: "Lecture interdite : l'éditeur ne sort pas de l'entrepôt.",
                208: f"« {nom} » n'existe pas." if nom else "Cette vue n'existe pas.", 8134: "Division par zéro : écrire NULLIF(diviseur, 0).",
                8120: f"« {nom} » doit être dans GROUP BY, ou dans une fonction comme SUM." if nom else "Une colonne manque dans GROUP BY.",
                209: f"« {nom} » est dans plusieurs vues : écrire vue.colonne." if nom else "Une colonne est dans plusieurs vues.",
                15517: f"Compte {COMPTE} absent, ou droit de le prendre manquant : python installer.py deployer."}
    if code in messages:
        return messages[code]
    if isinstance(exc, PermissionError):
        return str(exc)
    if "[SQL Server]" in texte:
        return "SQL Server refuse la requête : " + re.sub(r"\s*\(\d+\).*$", "", texte.split("[SQL Server]")[-1], flags=re.S)[:300]
    return f"Lecture impossible ({type(exc).__name__})."


def csv(sql: str, df: pd.DataFrame, nuit) -> bytes:
    a, f = actions.agent(), io.StringIO()
    for cle, v in (("Source", "éditeur SQL du requêteur, base TuniShop_DWH"), ("Données au", f"{nuit:%d/%m/%Y %H:%M}" if nuit else "inconnu"),
                   ("Auteur", a["nom"] if a else ""), ("Requête", " ".join(sql.split()))):
        f.write(f"# {cle} : {v}\n")
    df.to_csv(f, index=False, sep=";", decimal=",", lineterminator="\n")
    return f.getvalue().encode("utf-8-sig")
