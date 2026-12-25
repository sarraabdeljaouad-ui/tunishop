"""
Copie de TuniShop vers PostgreSQL, pour la démo en ligne.

1. copier     : les tables sont chargées à part, dans des schémas prep_* ;
2. controler  : lignes et totaux égaux à SQL Server, aucun chemin ni nom de compte ;
3. publier    : dans une seule transaction, les nouvelles tables remplacent les anciennes, les vues et les fonctions sont
                créées, puis comparées à SQL Server. Au premier écart, tout est annulé : la démo garde la version d'avant.
"""
from __future__ import annotations

import logging
import os
import re
import time
from decimal import Decimal
from pathlib import Path

import psycopg
from psycopg import sql as S

from commun import traduction as T
from demo import comparaison
from demo.source import SourceSqlServer, Table

log = logging.getLogger("copie_demo")
DEPOT = Path(os.environ.get("TUNISHOP_DEPOT", Path(__file__).resolve().parents[3]))
GROUPES = ("entrepot", "analyses", "suivi")
SCHEMAS = ("dw", "resultats", "audit", "dbo", "sys")                    # tables copiées
SCHEMAS_VUES = ("bi", "courant", "app", "requeteur")
TRI = '"fr-x-icu"'                                                       # ordre alphabétique français, comme la source
CHEMIN = re.compile(r"[A-Za-z]:\\(?:[^\"'\n]*\\)?")
VUES = (("bi", "05_entrepot_dwh/sql/01_creer_entrepot.sql", None),
        ("audit", "04_staging/sql/02_creer_audit.sql", ("v_supervision_lots",)),
        ("courant", "07_analyses_ml/sql/02_vues_courant.sql", None),
        ("app", "09_applications_streamlit/sql/01_vues_entrepot.sql", None),
        ("app", "09_applications_streamlit/sql/02_vues_360.sql", None),
        ("requeteur", "09_applications_streamlit/sql/03_vues_requeteur.sql", None))
INDEX = ("client_sk", "produit_sk", "commande_id", "client_id", "date_commande_sk", "date_sk", "livraison_id")


class CopieRefusee(RuntimeError):
    """La copie ne correspond pas à la source : rien n'est publié."""


def connexion_demo() -> psycopg.Connection:
    """
    Base hébergée si DEMO_ADMIN_URL est renseignée, sinon la base locale. Pour la base locale, le mot de passe est passé à
    part : dans une adresse, un symbole comme @ ou # serait pris pour un séparateur.
    """
    if adresse := os.environ.get("DEMO_ADMIN_URL"):
        return psycopg.connect(adresse, connect_timeout=30, application_name="tunishop_copie")
    return psycopg.connect(host=os.environ.get("DEMO_HOTE", "base_demo"), port=os.environ.get("DEMO_PORT_INTERNE", "5432"),
                           user="tunishop", dbname="tunishop_demo", password=os.environ["DEMO_ADMIN_MDP"],
                           connect_timeout=30, application_name="tunishop_copie")


# ---------------------------------------------------------------- 1. copie
def masqueur(noms: list[str]):
    """Retire les dossiers du poste et les noms de comptes. Le nom du fichier reste."""
    motif = re.compile("|".join(rf"\b{re.escape(n)}\b" for n in noms), re.I) if noms else None

    def masquer(v):
        if not isinstance(v, str):
            return v
        if motif:
            v = motif.sub("poste", v)
        return CHEMIN.sub("", v)
    return masquer


def _valeur(v):
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, str):
        return v.replace("\x00", "")
    return v


def copier(groupe: str, source: SourceSqlServer, cnx: psycopg.Connection) -> dict[str, int]:
    masquer = masqueur(source.noms_a_masquer())
    volumes = {}
    tables = source.tables(groupe)
    with cnx.cursor() as cur:
        for schema in sorted({t.cible.split(".")[0] for t in tables}):
            cur.execute(S.SQL("DROP SCHEMA IF EXISTS {0} CASCADE").format(S.Identifier("prep_" + schema)))
            cur.execute(S.SQL("CREATE SCHEMA {0}").format(S.Identifier("prep_" + schema)))
        for t in tables:
            debut = time.perf_counter()
            schema, nom = t.cible.split(".")
            ident = S.Identifier("prep_" + schema, nom.lower())
            colonnes = S.SQL(", ").join(
                S.SQL("{0} " + ty + (f" COLLATE {TRI}" if ty == "text" else "")).format(S.Identifier(c.lower()))
                for c, ty in t.colonnes)
            cur.execute(S.SQL("CREATE TABLE {0} ({1})").format(ident, colonnes))
            n = 0
            with cur.copy(S.SQL("COPY {0} FROM STDIN").format(ident)) as flux:
                for paquet in source.lignes(t.requete):
                    for ligne in paquet:
                        ligne = [_valeur(v) for v in ligne]
                        flux.write_row([masquer(v) for v in ligne] if t.masquer else ligne)
                    n += len(paquet)
            volumes[t.cible] = n
            log.info("%-42s %9d lignes en %5.1f s", t.cible, n, time.perf_counter() - debut)
    cnx.commit()
    log.info("%s : %d tables, %d lignes.", groupe, len(volumes), sum(volumes.values()))
    return volumes


# ---------------------------------------------------------------- 2. contrôle
def _egal(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) or isinstance(b, float):
        a, b = float(a), float(b)
        return abs(a - b) <= 1e-9 * max(1.0, abs(a), abs(b))
    return Decimal(a) == Decimal(b)


def _requetes_totaux(t: Table) -> tuple[str, str]:
    """La même question aux deux bases : nombre de lignes, puis somme de chaque colonne numérique."""
    source, copie = ["COUNT_BIG(*)"], ["COUNT(*)"]
    types = dict(t.colonnes)
    for c in t.sommes:
        if types[c].startswith(("double", "real")):
            source.append(f"SUM(CAST(q.[{c}] AS FLOAT))")
            copie.append(f'SUM("{c.lower()}"::double precision)')
        else:
            source.append(f"SUM(CAST(q.[{c}] AS DECIMAL(38,6)))")
            copie.append(f'SUM("{c.lower()}"::numeric)')
    schema, nom = t.cible.split(".")
    return (f"SELECT {', '.join(source)} FROM ({t.requete}) AS q",
            f'SELECT {", ".join(copie)} FROM "prep_{schema}"."{nom.lower()}"')


def controler(source: SourceSqlServer, cnx: psycopg.Connection) -> list[str]:
    """Écarts entre SQL Server et la copie. Liste vide : tout est égal."""
    ecarts, tables, totaux, lignes = [], 0, 0, 0
    for groupe in GROUPES:
        for t in source.tables(groupe):
            q_source, q_copie = _requetes_totaux(t)
            a, b = source.tout(q_source)[0], cnx.execute(q_copie).fetchone()
            for nom, x, y in zip(["lignes", *t.sommes], a, b):
                totaux += 1
                if not _egal(x, y):
                    ecarts.append(f"{t.cible}, {nom} : {x} dans SQL Server, {y} dans la copie")
            tables, lignes = tables + 1, lignes + int(b[0])
    ecarts += traces_du_poste(source.noms_a_masquer(), cnx)
    taille = cnx.execute("SELECT pg_database_size(current_database()) / 1048576.0").fetchone()[0]
    log.info("%d tables, %d lignes, %d totaux comparés, %d écart(s). Base de démo : %.0f Mo.",
             tables, lignes, totaux, len(ecarts), taille)
    for e in ecarts[:40]:
        log.error("ÉCART  %s", e)
    return ecarts


def traces_du_poste(noms: list[str], cnx: psycopg.Connection) -> list[str]:
    """
    Aucun texte technique publié ne doit contenir un dossier Windows, un nom de compte ou de machine. Les données métier
    sont exclues : un client peut porter le même nom de famille qu'un compte.
    """
    motif = r"[A-Za-z]:\\" + "".join(rf"|\y{re.escape(n)}\y" for n in noms)
    trouves = []
    for schema, table, colonne in cnx.execute(
            "SELECT table_schema, table_name, column_name FROM information_schema.columns "
            "WHERE table_schema LIKE 'prep\\_%' AND data_type = 'text' ORDER BY 1, 2, 3").fetchall():
        if schema == "prep_dw" or (schema == "prep_resultats" and not table.startswith("journal_")):
            continue
        n = cnx.execute(S.SQL("SELECT COUNT(*) FROM {0} WHERE {1} ~* %s").format(
            S.Identifier(schema, table), S.Identifier(colonne)), (motif,)).fetchone()[0]
        if n:
            trouves.append(f"{schema[5:]}.{table}.{colonne} : {n} texte(s) avec un dossier ou un nom de compte")
    return trouves


# ---------------------------------------------------------------- 3. publication
def _installer_objets(cnx: psycopg.Connection) -> dict[str, list[tuple[str, str]] | None]:
    """Crée les vues et fonctions traduites. Rend celles de l'application, avec leurs paramètres."""
    application = {}
    for schema in SCHEMAS_VUES:
        cnx.execute(S.SQL("DROP SCHEMA IF EXISTS {0} CASCADE").format(S.Identifier(schema)))
        cnx.execute(S.SQL("CREATE SCHEMA {0}").format(S.Identifier(schema)))
    for schema, fichier, seulement in VUES:
        script = (DEPOT / fichier).read_text(encoding="utf-8-sig")
        for nom, (params, corps) in T.objets(script, schema).items():
            if seulement and nom not in seulement:
                continue
            try:
                creer_objet(cnx, schema, nom, params, corps)
            except psycopg.Error as exc:
                raise CopieRefusee(f"{schema}.{nom} : {str(exc).splitlines()[0]}") from exc
            if schema == "app":
                application[nom] = params
    return application


def creer_objet(cnx: psycopg.Connection, schema: str, nom: str, params, corps: str) -> None:
    requete = T.traduire(corps)
    if params is None:
        cnx.execute(f"CREATE VIEW {schema}.{nom} AS {requete}")
        return
    types = {p: _type_parametre(t) for p, t in params}
    essai = requete
    for p, t in types.items():
        essai = re.sub(rf"\b{p}\b", f"CAST(NULL AS {t})", essai)
    decrites = cnx.execute(f"SELECT * FROM ({essai}) AS q LIMIT 0").description
    colonnes = ", ".join(f'"{c.name}" ' + cnx.execute("SELECT format_type(%s, NULL)", (c.type_code,)).fetchone()[0]
                         for c in decrites)
    cnx.execute(f"CREATE FUNCTION {schema}.{nom}({', '.join(f'{p} {t}' for p, t in types.items())}) "
                f"RETURNS TABLE({colonnes}) LANGUAGE sql STABLE AS $corps$ {requete} $corps$")


def _type_parametre(t: str) -> str:
    return "text" if "CHAR" in t.upper() else {"INT": "integer", "DATE": "date"}[t.upper()]


def _indexer(cnx: psycopg.Connection) -> None:
    for schema, table, colonne in cnx.execute(
            "SELECT table_schema, table_name, column_name FROM information_schema.columns "
            "WHERE table_schema IN ('dw', 'resultats', 'audit') AND column_name = ANY(%s) AND table_name !~ '^journal_'",
            (list(INDEX) + ["id_chargement"],)).fetchall():
        if colonne == "id_chargement" and schema != "audit":
            continue
        cnx.execute(S.SQL("CREATE INDEX ON {0} ({1})").format(S.Identifier(schema, table), S.Identifier(colonne)))


def _droits_lecture(cnx: psycopg.Connection) -> None:
    """Compte de l'application en ligne : il lit, et rien d'autre."""
    role, mdp = "demo_lecture", os.environ.get("DEMO_LECTURE_MDP")
    if not mdp:
        log.warning("DEMO_LECTURE_MDP est vide : le compte demo_lecture n'est pas créé.")
        return
    if not cnx.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone():
        cnx.execute(S.SQL("CREATE ROLE {0} LOGIN").format(S.Identifier(role)))
    cnx.execute(S.SQL("ALTER ROLE {0} PASSWORD {1}").format(S.Identifier(role), S.Literal(mdp)))
    cnx.execute(S.SQL("ALTER ROLE {0} SET default_transaction_read_only = on").format(S.Identifier(role)))
    for schema in (*SCHEMAS, *SCHEMAS_VUES, "demo"):
        cnx.execute(S.SQL("GRANT USAGE ON SCHEMA {0} TO {1}").format(S.Identifier(schema), S.Identifier(role)))
        cnx.execute(S.SQL("GRANT SELECT ON ALL TABLES IN SCHEMA {0} TO {1}").format(S.Identifier(schema), S.Identifier(role)))


def _garder_noms(source: SourceSqlServer, cnx: psycopg.Connection) -> None:
    """
    PostgreSQL met les noms de colonnes en minuscules, et les écrans lisent « perte_AUC ». La copie garde l'orthographe
    d'origine de chaque colonne qui a une majuscule.
    """
    cnx.execute("CREATE TABLE IF NOT EXISTS demo.colonnes (objet text, origine text)")
    cnx.execute("TRUNCATE demo.colonnes")
    n = 0
    for schema, base in (("app", None), ("courant", "TuniShop_ANALYTICS")):
        for (vue,) in cnx.execute("SELECT table_name FROM information_schema.views WHERE table_schema = %s", (schema,)).fetchall():
            origine = base or ("TuniShop_ANALYTICS" if vue in comparaison.OBJETS_360 else "TuniShop_DWH")
            for c in source.resultat(f"SELECT TOP (0) * FROM {origine}.{schema}.{vue}")[0]:
                if c != c.lower():
                    cnx.execute("INSERT INTO demo.colonnes VALUES (%s, %s)", (f"{schema}.{vue}", c))
                    n += 1
    log.info("%d colonnes gardent leurs majuscules.", n)


def publier(source: SourceSqlServer, cnx: psycopg.Connection) -> dict:
    """Tout ou rien : la transaction n'est validée que si chaque vue et fonction rend les mêmes valeurs que SQL Server."""
    try:
        for schema in SCHEMAS_VUES:                                      # avant les tables qu'elles lisent
            cnx.execute(S.SQL("DROP SCHEMA IF EXISTS {0} CASCADE").format(S.Identifier(schema)))
        for schema in SCHEMAS:
            cnx.execute(S.SQL("DROP SCHEMA IF EXISTS {0} CASCADE").format(S.Identifier(schema)))
            cnx.execute(S.SQL("ALTER SCHEMA {0} RENAME TO {1}").format(S.Identifier("prep_" + schema), S.Identifier(schema)))
        _indexer(cnx)
        cnx.execute("ANALYZE")
        application = _installer_objets(cnx)
        bilan = comparaison.comparer(source, cnx, application)
        bilan["ecarts"] += comparaison.comparer_requeteur(source, cnx)
        if bilan["ecarts"]:
            raise CopieRefusee(f"{len(bilan['ecarts'])} objet(s) différent(s) de SQL Server. La démo garde sa version d'avant.")
        cnx.execute("CREATE SCHEMA IF NOT EXISTS demo")
        cnx.execute("CREATE TABLE IF NOT EXISTS demo.publication (id integer GENERATED ALWAYS AS IDENTITY, "
                    "publiee_le timestamptz NOT NULL DEFAULT now(), dernier_lot integer, objets integer, cas integer, "
                    "valeurs bigint)")
        cnx.execute("INSERT INTO demo.publication (dernier_lot, objets, cas, valeurs) VALUES (%s, %s, %s, %s)",
                    (source.dernier_lot(), bilan["objets"], bilan["cas"], bilan["valeurs"]))
        _garder_noms(source, cnx)
        _droits_lecture(cnx)
        cnx.commit()
    except BaseException:
        cnx.rollback()
        raise
    bilan["taille_mo"] = round(float(cnx.execute("SELECT pg_database_size(current_database()) / 1048576.0").fetchone()[0]), 1)
    log.info("PUBLICATION CONFORME : %(objets)d objets, %(cas)d cas, %(valeurs)d valeurs égales. Base : %(taille_mo).0f Mo.", bilan)
    return bilan
