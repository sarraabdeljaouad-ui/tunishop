#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Compare l'entrepôt d'essai et l'entrepôt réel. Lecture seule des deux côtés.

    python comparer_entrepots.py --suffixe _TEST

Les clés de substitution (*_sk) diffèrent d'une base à l'autre : chacune est remplacée par la clé métier de sa dimension.
Les clients sont comparés sur leur version courante, car l'historique des versions n'existe que dans la chaîne réelle.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RACINE / "04_staging" / "python"))
sys.path.insert(0, str(RACINE / "04_staging" / "tests"))
import comparer_bases as cb     # noqa: E402
import pipeline_staging as ps   # noqa: E402

TECHNIQUES = {"id_chargement", "date_maj", "est_supprime", "hash_scd2"}
CLES = {"dim_date": ["date_sk"], "dim_client": ["client_id"], "dim_produit": ["produit_id", "date_debut_validite"], "dim_fournisseur": ["fournisseur_id"],
        "dim_geographie": ["gouvernorat_id"], "dim_entrepot": ["entrepot_id"], "dim_transporteur": ["transporteur_id"], "dim_campagne": ["campagne_id"],
        "dim_coupon": ["code_coupon"], "dim_canal": ["canal", "appareil"], "dim_mode_paiement": ["mode_paiement"],
        "dim_statut_commande": ["statut_commande"], "dim_motif_retour": ["type_remboursement", "motif"], "dim_type_evenement": ["type_evenement"]}


def cle_metier(alias: str, colonnes: list[str]) -> str:
    morceaux = [f"CONVERT(NVARCHAR(60), {alias}.[{c}])" for c in colonnes]
    return morceaux[0] if len(morceaux) == 1 else f"CONCAT_WS(N'|', {', '.join(morceaux)})"


def lecture(base: str, table: str, colonnes: list[str], cles: list[str], liens: dict[str, tuple[str, str]]) -> str:
    """SELECT d'une table, où chaque clé de substitution est remplacée par la clé métier."""
    champs, jointures = [], []
    for i, c in enumerate(colonnes):
        if c in liens:
            dim, sk = liens[c]
            champs.append(f"{cle_metier(f'd{i}', CLES[dim])} AS [{c}]")
            jointures.append(f"LEFT JOIN [{base}].dw.[{dim}] d{i} ON d{i}.[{sk}] = t.[{c}]")
        else:
            champs.append(f"t.[{c}]")
    filtre = "1 = 1" if table == "dim_date" else "t.est_supprime = 0"      # le calendrier n'a pas de lignes supprimées
    filtre += " AND t.est_courant = 1" if table == "dim_client" else ""
    return f"SELECT {cle_metier('t', cles)} AS cle_, {', '.join(champs)} FROM [{base}].dw.[{table}] t {' '.join(jointures)} WHERE {filtre}"


def comparer_code(sql: ps.Sql, suffixe: str):
    reel, test = cb.modules(sql, "TuniShop_DWH"), cb.modules(sql, "TuniShop_DWH" + suffixe)
    differents = [n for n in sorted(test) if n in reel and cb.normaliser(reel[n], "") != cb.normaliser(test[n], suffixe)]
    nouveaux = sorted(set(test) - set(reel))
    for n in differents:
        print(f"  {n} : différent")
    for n in nouveaux:
        print(f"  {n} : nouveau")
    autres = [n for n in set(reel) - set(test)]
    schemas = {s: sum(n.startswith(s + ".") for n in autres) for s in sorted({n.split(".")[0] for n in autres})}
    print(f"Code : {len(test)} objets comparés, {len(differents)} différent(s), {len(nouveaux)} nouveau(x)")
    print("Seulement dans la chaîne réelle :", ", ".join(f"{n} dans {s}" for s, n in schemas.items()) or "rien", "\n")


def comparer_donnees(sql: ps.Sql, suffixe: str) -> int:
    reel, test = "TuniShop_DWH", "TuniShop_DWH" + suffixe
    colonnes: dict[str, dict[str, list[str]]] = {}
    for base in (reel, test):
        colonnes[base] = {}
        for t, c in sql.exec(f"SELECT t.name, c.name FROM [{base}].sys.tables t JOIN [{base}].sys.schemas s ON s.schema_id = t.schema_id "
                             f"JOIN [{base}].sys.columns c ON c.object_id = t.object_id WHERE s.name = 'dw' AND (t.name LIKE 'dim[_]%' OR t.name LIKE 'fact[_]%') "
                             "ORDER BY t.name, c.column_id"):
            colonnes[base].setdefault(t, []).append(c)
    liens: dict[str, dict[str, tuple[str, str]]] = {}
    for t, c, dim, sk in sql.exec(f"SELECT t.name, c.name, d.name, k.name FROM [{test}].sys.foreign_key_columns f JOIN [{test}].sys.tables t ON t.object_id = f.parent_object_id "
                                  f"JOIN [{test}].sys.columns c ON c.object_id = f.parent_object_id AND c.column_id = f.parent_column_id "
                                  f"JOIN [{test}].sys.tables d ON d.object_id = f.referenced_object_id "
                                  f"JOIN [{test}].sys.columns k ON k.object_id = f.referenced_object_id AND k.column_id = f.referenced_column_id"):
        liens.setdefault(t, {})[c] = (dim, sk)
    ecarts = 0
    print(f"  {'table':<28}{'réel':>9}{'test':>9}{'absentes du réel':>18}{'absentes du test':>18}{'différentes':>13}   colonnes")
    for t, cols in colonnes[test].items():
        cles = CLES.get(t) or [r[0] for r in sql.exec(
            f"SELECT c.name FROM [{test}].sys.indexes i JOIN [{test}].sys.index_columns k ON k.object_id = i.object_id AND k.index_id = i.index_id "
            f"JOIN [{test}].sys.columns c ON c.object_id = k.object_id AND c.column_id = k.column_id "
            f"WHERE i.is_primary_key = 1 AND i.object_id = OBJECT_ID(N'[{test}].dw.[{t}]') ORDER BY k.key_ordinal")]
        sk_propre = {c for c in cols if t.startswith("dim_") and c.endswith("_sk")}
        ignorees = TECHNIQUES | sk_propre | (set(cles) if t.startswith("dim_") else set())
        if t == "dim_client":
            ignorees |= {"date_debut_validite", "date_fin_validite"}
        communes = [c for c in cols if c not in ignorees and c in colonnes[reel].get(t, [])]
        neuves = [c for c in cols if c not in colonnes[reel].get(t, [])]
        l_t = liens.get(t, {}) if t.startswith("fact_") else {}
        cles_l = cles if t.startswith("dim_") or not any(c in l_t for c in cles) else None
        a, b = lecture(reel, t, communes, cles_l or cles, l_t), lecture(test, t, communes, cles_l or cles, l_t)
        if cles_l is None:                          # clé faite de clés de substitution : la composer après traduction
            compose = "CONCAT_WS(N'|', " + ", ".join(f"CONVERT(NVARCHAR(80), x.[{c}])" for c in cles) + ")"
            liste = ", ".join(f"x.[{c}]" for c in communes)
            a, b = (f"SELECT {compose} AS cle_, {liste} FROM ({q}) x" for q in (a, b))
        sql.exec("IF OBJECT_ID('tempdb..#a') IS NOT NULL DROP TABLE #a; IF OBJECT_ID('tempdb..#b') IS NOT NULL DROP TABLE #b;")
        sql.exec(f"SELECT * INTO #a FROM ({a}) q; SELECT * INTO #b FROM ({b}) q; CREATE CLUSTERED INDEX i ON #a (cle_); CREATE CLUSTERED INDEX i ON #b (cle_);")
        n1, n2, pas_reel, pas_test = sql.exec(
            "SELECT (SELECT COUNT(*) FROM #a), (SELECT COUNT(*) FROM #b), (SELECT COUNT(*) FROM #b b WHERE NOT EXISTS (SELECT 1 FROM #a a WHERE a.cle_ = b.cle_)), "
            "(SELECT COUNT(*) FROM #a a WHERE NOT EXISTS (SELECT 1 FROM #b b WHERE a.cle_ = b.cle_))")[0]
        drapeaux = ", ".join(f"CASE WHEN EXISTS (SELECT a.[{c}] EXCEPT SELECT b.[{c}]) THEN 1 ELSE 0 END AS f{i}" for i, c in enumerate(communes))
        noms = [f"f{i}" for i in range(len(communes))]
        r = sql.exec(f"SELECT SUM(CASE WHEN {' + '.join(noms)} > 0 THEN 1 ELSE 0 END), {', '.join(f'SUM({f})' for f in noms)} "
                     f"FROM (SELECT {drapeaux} FROM #a a JOIN #b b ON a.cle_ = b.cle_) x")[0]
        detail = ", ".join(f"{c} ({n})" for c, n in zip(communes, r[1:]) if n)
        if neuves:
            detail += ("; " if detail else "") + "colonne neuve : " + ", ".join(neuves)
        ecart = bool(pas_reel or pas_test or r[0])
        ecarts += ecart
        print(f"  {t:<28}{n1:>9}{n2:>9}{pas_reel:>18}{pas_test:>18}{r[0] or 0:>13}   {detail}")
    print(f"Données : {len(colonnes[test])} tables comparées, {ecarts} en écart")
    return ecarts


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Compare l'entrepôt d'essai et l'entrepôt réel")
    p.add_argument("--suffixe", default="_TEST")
    a = p.parse_args(argv)
    ps.configurer(a.suffixe)
    ps.exiger_suffixe("comparer_entrepots")
    sql = ps.Sql()
    print("=== Code")
    comparer_code(sql, a.suffixe)
    print("=== Données, lignes actives")
    comparer_donnees(sql, a.suffixe)
    return 0


if __name__ == "__main__":
    sys.exit(main())
