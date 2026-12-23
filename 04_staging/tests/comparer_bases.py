#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compare les bases de test et celles de la chaîne réelle, avant une bascule. Lecture seule des deux côtés.

    python comparer_bases.py --suffixe _TEST

1. Le code : procédures, vues et fonctions, sans tenir compte des commentaires ni des espaces.
2. Les données : les 23 tables d'INTEGRATED, colonne par colonne, sur les lignes actives.
Les colonnes techniques (lot, dates de traitement, empreinte) sont ignorées.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import pipeline_staging as ps   # noqa: E402

BASES = ("TuniShop_STG_RAW", "TuniShop_STG_CLEAN", "TuniShop_STG_INTEGRATED", "TuniShop_ADMIN")
TECHNIQUES = {"id_chargement", "date_integration", "date_creation", "hash_ligne", "est_supprime"}


def normaliser(texte: str, suffixe: str) -> str:
    texte = re.sub(r"/\*.*?\*/|--[^\n]*|'(?:[^']|'')*'", lambda m: m[0] if m[0][0] == "'" else " ", texte, flags=re.S)
    if suffixe:
        texte = re.sub(rf"(TuniShop_(?:STG_RAW|STG_CLEAN|STG_INTEGRATED|DWH|ADMIN)){re.escape(suffixe)}\b", r"\1", texte)
    texte = re.sub(r"\bCREATE\s+OR\s+ALTER\b", "CREATE", texte, flags=re.I)
    return re.sub(r"\s+", " ", texte).strip()


def modules(sql: ps.Sql, base: str) -> dict[str, str]:
    return {r[0]: r[1] or "" for r in sql.exec(
        f"SELECT s.name + '.' + o.name, m.definition FROM [{base}].sys.sql_modules m "
        f"JOIN [{base}].sys.objects o ON o.object_id = m.object_id JOIN [{base}].sys.schemas s ON s.schema_id = o.schema_id")}


def comparer_code(sql: ps.Sql, suffixe: str):
    total = ecarts = 0
    for base in BASES:
        reel, test = modules(sql, base), modules(sql, base + suffixe)
        for nom in sorted(test):
            total += 1
            if nom not in reel:
                ecarts += 1
                print(f"  {base}.{nom} : nouveau")
            elif normaliser(reel[nom], "") != normaliser(test[nom], suffixe):
                ecarts += 1
                print(f"  {base}.{nom} : différent")
        for nom in sorted(set(reel) - set(test)):
            print(f"  {base}.{nom} : seulement dans la chaîne réelle")
    print(f"Code : {total} objets comparés, {ecarts} différent(s)\n")


def comparer_donnees(sql: ps.Sql, suffixe: str):
    reel, test = "TuniShop_STG_INTEGRATED", "TuniShop_STG_INTEGRATED" + suffixe
    requete = ("SELECT t.name, c.name FROM [{0}].sys.tables t JOIN [{0}].sys.schemas s ON s.schema_id = t.schema_id "
               "JOIN [{0}].sys.columns c ON c.object_id = t.object_id WHERE s.name = 'integ' AND t.name <> 'rejets' ORDER BY t.name, c.column_id")
    colonnes: dict[str, list[str]] = {}
    for t, c in sql.exec(requete.format(test)):
        colonnes.setdefault(t, []).append(c)
    tables_en_ecart = 0
    print(f"  {'table':<30}{'réel':>10}{'test':>10}{'lignes différentes':>20}   colonnes")
    for t, cols in colonnes.items():
        cols = [c for c in cols if c not in TECHNIQUES]
        cle = sql.scalaire(f"SELECT c.name FROM [{test}].sys.indexes i JOIN [{test}].sys.index_columns k ON k.object_id = i.object_id AND k.index_id = i.index_id "
                           f"JOIN [{test}].sys.columns c ON c.object_id = k.object_id AND c.column_id = k.column_id "
                           f"WHERE i.is_primary_key = 1 AND i.object_id = OBJECT_ID('{test}.integ.{t}')")
        n1 = sql.scalaire(f"SELECT COUNT(*) FROM [{reel}].integ.v_{t}")
        n2 = sql.scalaire(f"SELECT COUNT(*) FROM [{test}].integ.v_{t}")
        autres = [c for c in cols if c != cle]
        diff = lambda c: f"EXISTS (SELECT a.[{c}] EXCEPT SELECT b.[{c}])"   # noqa: E731
        # une colonne 0/1 par comparaison, additionnée ensuite : SQL Server refuse une sous-requête dans SUM
        drapeaux = ", ".join(f"CASE WHEN {diff(c)} THEN 1 ELSE 0 END AS d{i}" for i, c in enumerate(autres))
        noms = [f"d{i}" for i in range(len(autres))]
        r = sql.exec(f"SELECT SUM(CASE WHEN {' + '.join(noms)} > 0 THEN 1 ELSE 0 END), {', '.join(f'SUM({d})' for d in noms)} "
                     f"FROM (SELECT {drapeaux} FROM [{reel}].integ.v_{t} a JOIN [{test}].integ.v_{t} b ON b.[{cle}] = a.[{cle}]) x")[0]
        detail = ", ".join(f"{c} ({n})" for c, n in zip(autres, r[1:]) if n)
        tables_en_ecart += bool(r[0]) or n1 != n2
        print(f"  {t:<30}{n1:>10}{n2:>10}{r[0] or 0:>20}   {detail}")
    print(f"Données : {len(colonnes)} tables comparées, {tables_en_ecart} en écart\n")
    n = sql.scalaire(f"SELECT COUNT(*) FROM [{reel}].integ.v_commande a JOIN [{test}].integ.v_commande b ON b.commande_id = a.commande_id "
                     "WHERE a.est_ca_reconnu <> b.est_ca_reconnu AND a.statut_commande <> 'expediee'")
    print(f"CA reconnu : {n} commande(s) différente(s) hors statut « expédiée » (attendu : 0)")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Compare les bases de test et la chaîne réelle")
    p.add_argument("--suffixe", default="_TEST")
    a = p.parse_args(argv)
    ps.configurer(a.suffixe)
    ps.exiger_suffixe("comparer_bases")
    sql = ps.Sql()
    print("=== Code")
    comparer_code(sql, a.suffixe)
    print("=== Données d'INTEGRATED, lignes actives")
    comparer_donnees(sql, a.suffixe)
    return 0


if __name__ == "__main__":
    sys.exit(main())
