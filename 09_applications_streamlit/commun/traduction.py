"""
Traduction du SQL Server (T-SQL) vers PostgreSQL, pour la démo en ligne.

Le SQL n'est écrit qu'une fois, en T-SQL. La copie de démo traduit les vues et les fonctions ; l'application traduit ses
requêtes au moment de lire. La syntaxe est convertie par sqlglot. Ce module ajoute ce qui est propre à TuniShop :

- les trois bases deviennent une seule, avec les mêmes schémas ;
- le schéma analyse devient resultats : analyse est un mot réservé de PostgreSQL ;
- BIT et TINYINT deviennent SMALLINT : les requêtes les comparent à 0 et 1 ;
- FLOAT devient DOUBLE PRECISION ;
- DATEDIFF compte des jours et des mois de calendrier ;
- « + » entre deux textes devient « || » ;
- LIKE devient ILIKE : SQL Server ne distingue pas les majuscules ;
- chaque « ? » devient un paramètre nommé : TOP (?) change de place en devenant LIMIT.
"""
from __future__ import annotations

import logging
import re
from functools import lru_cache

import sqlglot
from sqlglot import exp

# sqlglot passe par TRY_CAST pour traduire CONVERT, et prévient à chaque fois. Les vrais TRY_CAST sont refusés plus bas.
logging.getLogger("sqlglot").addFilter(lambda m: "TRY_CAST is unsupported" not in m.getMessage())
SCHEMA_ANALYSE = "resultats"
_BASES = re.compile(r"\[?TuniShop_(?:DWH|ANALYTICS|ADMIN)\]?\.", re.I)
_ANALYSE = re.compile(r"(?<![\w'’])\[?analyse\]?\.(?=[\[\w])", re.I)
_EXISTE = re.compile(r"\bOBJECT_ID\s*\(([^()]*)\)", re.I)
_MARQUE = "__parametre_"


def _est_texte(n: exp.Expression) -> bool:
    """Vrai si l'expression rend du texte. Sert à distinguer l'addition de la concaténation."""
    n = n.unnest()
    if isinstance(n, exp.National) or (isinstance(n, exp.Literal) and n.is_string):
        return True
    if isinstance(n, (exp.DPipe, exp.Concat, exp.TimeToStr, exp.Substring, exp.Upper, exp.Lower, exp.Left, exp.Right,
                      exp.Trim)):
        return True
    if isinstance(n, (exp.Cast, exp.TryCast)):
        return n.to.is_type(*exp.DataType.TEXT_TYPES)
    if isinstance(n, exp.Add):
        return _est_texte(n.left) or _est_texte(n.right)
    if isinstance(n, exp.Coalesce):
        return any(_est_texte(x) for x in [n.this, *n.expressions])
    if isinstance(n, exp.Case):
        return any(_est_texte(i.args["true"]) for i in n.args["ifs"])
    return False


def _ecart_dates(n: exp.DateDiff) -> exp.Expression:
    """DATEDIFF compte les jours ou les mois du calendrier franchis, pas les durées de 24 heures."""
    unite = (n.text("unit") or "DAY").upper()
    fin, debut = (exp.cast(x.copy(), "DATE").sql(dialect="postgres") for x in (n.this, n.expression))
    if unite == "DAY":
        return sqlglot.parse_one(f"({fin} - {debut})", read="postgres")
    if unite == "MONTH":
        return sqlglot.parse_one(f"CAST((EXTRACT(YEAR FROM {fin}) - EXTRACT(YEAR FROM {debut})) * 12 "
                                 f"+ EXTRACT(MONTH FROM {fin}) - EXTRACT(MONTH FROM {debut}) AS INT)", read="postgres")
    raise ValueError(f"DATEDIFF({unite}) : traduction non prévue.")


def _regles(n: exp.Expression) -> exp.Expression:
    if isinstance(n, exp.National):
        return exp.Literal.string(n.name)
    if isinstance(n, exp.Add) and _est_texte(n):
        return exp.DPipe(this=n.left, expression=n.right, safe=False)
    if isinstance(n, exp.Like):
        return exp.ILike(**n.args)                         # tous les arguments : NOT LIKE garde son NOT
    if isinstance(n, exp.DataType) and n.this in (exp.DataType.Type.BIT, exp.DataType.Type.TINYINT,
                                                  exp.DataType.Type.UTINYINT):
        return exp.DataType.build("SMALLINT")
    if isinstance(n, exp.DataType) and n.this == exp.DataType.Type.FLOAT:
        return exp.DataType.build("DOUBLE")                # FLOAT de SQL Server : 8 octets, et non 4
    if isinstance(n, exp.DateDiff):
        return _ecart_dates(n)
    if isinstance(n, exp.DateFromParts):
        for partie in ("year", "month", "day"):
            n.set(partie, exp.cast(n.args[partie], "INT"))
    if isinstance(n, exp.Identifier) and n.args.get("quoted"):
        n.set("this", n.name.lower())                      # [Date] et date désignent la même colonne en T-SQL
    return n


def _preparer(requete: str) -> str:
    if re.search(r"\bTRY_(CAST|CONVERT|PARSE)\b", requete, re.I):
        raise ValueError("TRY_CAST et TRY_CONVERT n'ont pas d'équivalent dans PostgreSQL 16.")
    requete = _BASES.sub("", requete)
    requete = _ANALYSE.sub(SCHEMA_ANALYSE + ".", requete)
    return _EXISTE.sub(rf"to_regclass(REPLACE(\1, 'analyse.', '{SCHEMA_ANALYSE}.'))", requete)


@lru_cache(maxsize=512)
def traduire(requete: str) -> str:
    """Une requête T-SQL en PostgreSQL. Les « ? » deviennent %(p0)s, %(p1)s… dans l'ordre d'origine."""
    arbre = sqlglot.parse_one(_preparer(requete), read="tsql")
    marques = [n for n in arbre.find_all(exp.Placeholder)]
    if marques:
        # l'ordre de lecture du texte, et non celui de l'arbre
        ordre = iter(range(len(marques)))
        requete = re.sub(r"'[^']*'|\?", lambda m: f"{_MARQUE}{next(ordre)}" if m[0] == "?" else m[0], _preparer(requete))
        arbre = sqlglot.parse_one(requete, read="tsql")
    avant = None
    while arbre != avant:                                  # une règle peut en découvrir une autre, plus bas dans l'arbre
        arbre, avant = arbre.transform(_regles), arbre
    sql = arbre.sql(dialect="postgres")
    if marques:
        sql = re.sub(rf'"?{_MARQUE}(\d+)"?', r"%(p\1)s", sql.replace("%", "%%"))
    return sql


def parametres(valeurs: tuple) -> dict:
    return {f"p{i}": v for i, v in enumerate(valeurs)}


def noms_origine(requete: str, colonnes: list[str], connus: dict[str, list[str]]) -> list[str]:
    """
    Rend à chaque colonne son orthographe d'origine : PostgreSQL met les noms en minuscules. D'abord celle écrite dans la
    requête, sinon celle de la vue lue (connus : {objet: noms qui ont une majuscule}).
    """
    noms: dict[str, str] = {}
    for objet in re.findall(r"\b(?:app|courant)\.\w+", requete.lower()):
        noms.update({c.lower(): c for c in connus.get(objet, ())})
    requete = re.sub(r"'[^']*'", "", requete)
    noms.update({mot.lower(): mot for mot in re.findall(r"\w+", requete) if mot not in (mot.lower(), mot.upper())})
    noms.update({a.lower(): a for a in re.findall(r"\bAS\s+(\w+)\b(?!\s*[()])", requete)})     # alias, et non CAST(x AS DATE)
    return [noms.get(c, c) for c in colonnes]


def type_postgres(nom: str, precision: int | None = None, echelle: int | None = None) -> str:
    """Type d'une colonne SQL Server (sys.types) dans la copie."""
    nom = nom.lower()
    if nom in ("decimal", "numeric"):
        return f"numeric({precision},{echelle})"
    if nom in ("datetime2", "datetime", "smalldatetime"):
        return f"timestamp({min(echelle if echelle is not None else 3, 6)})"
    simples = {"bit": "smallint", "tinyint": "smallint", "smallint": "smallint", "int": "integer", "bigint": "bigint",
               "float": "double precision", "real": "real", "date": "date", "time": "time", "money": "numeric(19,4)",
               "smallmoney": "numeric(10,4)", "uniqueidentifier": "text", "binary": "bytea", "varbinary": "bytea",
               "char": "text", "varchar": "text", "nchar": "text", "nvarchar": "text", "sysname": "text", "text": "text",
               "ntext": "text"}
    if nom not in simples:
        raise ValueError(f"Type SQL Server sans équivalent prévu : {nom}")
    return simples[nom]


def _sans_commentaires(texte: str) -> str:
    return re.sub(r"/\*.*?\*/|--[^\n]*", "", texte, flags=re.S)


def objets(script: str, schema: str) -> dict[str, tuple[list[tuple[str, str]] | None, str]]:
    """
    Vues et fonctions d'un schéma dans un script T-SQL : {nom: (paramètres ou None, requête T-SQL)}, dans l'ordre.
    Un paramètre @debut devient p_debut.
    """
    trouves = {}
    for bloc in re.split(r"(?mi)^\s*GO\s*;?\s*$", script):
        bloc = _sans_commentaires(bloc)
        m = re.search(rf"CREATE OR ALTER VIEW \[?{schema}\]?\.\[?(\w+)\]?\s+AS\s+(.*)", bloc, re.S | re.I)
        if m:
            trouves[m[1]] = (None, m[2].strip().rstrip(";"))
            continue
        m = re.search(rf"CREATE OR ALTER FUNCTION \[?{schema}\]?\.\[?(\w+)\]?\s*\((.*?)\)\s*RETURNS TABLE\s*AS\s*RETURN\s*(.*)",
                      bloc, re.S | re.I)
        if m:
            noms = re.findall(r"@(\w+)\s+(\w+(?:\(\d+\))?)", m[2])
            corps = re.sub(r"@(\w+)", r"p_\1", m[3].strip().rstrip(";"))
            trouves[m[1]] = ([("p_" + n, t) for n, t in noms], corps)
    return trouves
