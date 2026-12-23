#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Base des résultats d'analyse : installation, vues et contrôles.

    python analytics.py deployer   [--suffixe _TEST]     crée la base, ses schémas et ses journaux
    python analytics.py vues       [--suffixe _TEST]     crée les vues courant (après la première publication)
    python analytics.py controler  [--suffixe _TEST]     clés, photos et vues ; n'écrit rien
    python analytics.py comparer    --suffixe _TEST      compare une photo à celle de la base réelle (--detail) ; n'écrit rien
    python analytics.py supprimer   --suffixe _TEST      supprime la base d'essai

--suffixe _TEST vise TuniShop_ANALYTICS_TEST. L'entrepôt lu est toujours TuniShop_DWH, sans jamais y écrire.
--photo AAAA-MM-JJ choisit la photo comparée (par défaut : la plus récente de la base visée).
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parents[1] / "04_staging" / "python"))
import pipeline_staging as ps   # noqa: E402

log = logging.getLogger("tunishop")
BASE = "TuniShop_ANALYTICS"
SQL = ICI.parent / "sql"
# table -> (colonne, requête qui donne les clés connues de l'entrepôt)
LIENS = {
    "dm_segments_rfm": ("client_sk", "SELECT client_sk FROM bi.v_dim_client"),
    "dm_clusters_clients": ("client_sk", "SELECT client_sk FROM bi.v_dim_client"),
    "ml_pred_churn_test": ("client_sk", "SELECT client_sk FROM bi.v_dim_client"),
    "ml_scores_churn_actuels": ("client_sk", "SELECT client_sk FROM bi.v_dim_client"),
    "ml_valeur_clients": ("client_sk", "SELECT client_sk FROM bi.v_dim_client"),
    "ml_pred_demande_test": ("produit_id", "SELECT produit_id FROM bi.v_dim_produit"),
    "dm_recos_achetent_aussi": ("produit_id", "SELECT produit_id FROM bi.v_dim_produit"),
    "ml_pred_retard_test": ("livraison_id", "SELECT livraison_id FROM bi.v_fact_livraisons"),
    "ml_scores_retard_en_cours": ("livraison_id", "SELECT livraison_id FROM bi.v_fact_livraisons"),
}
JOURNAUX = {"journal_publication", "journal_execution"}
# Changent à chaque exécution, même quand les résultats sont identiques
VOLATILES = {"version", "version_modele", "appris_le", "calcule_le", "fichier"}


def jouer(base: str, script: str):
    """Joue un script SQL lot par lot, dans la base visée."""
    texte = re.sub(rf"\b{BASE}\b", base, (SQL / script).read_text(encoding="utf-8-sig"))
    sql = ps.Sql(base="master", autocommit=True)
    lots = [b for b in re.split(r"^\s*GO\s*$", texte, flags=re.M | re.I) if b.strip()]
    for i, lot in enumerate(lots, 1):
        try:
            cur = sql.cnx.cursor()
            cur.execute(lot)
            while cur.nextset():
                pass
        except Exception as e:
            raise SystemExit(f"{script}, bloc {i} sur {len(lots)} :\n{lot.strip()[:300]}\n--> {e}")
    log.info("  %-28s %3d blocs joués dans %s", script, len(lots), base)


def lire(sql, requete: str) -> pd.DataFrame:
    cur = sql.cnx.cursor()
    cur.execute(requete)
    return pd.DataFrame.from_records([tuple(r) for r in cur.fetchall()], columns=[d[0] for d in cur.description])


def tables(sql) -> dict[str, list[str]]:
    r: dict[str, list[str]] = {}
    for t, c in sql.exec("SELECT t.name, c.name FROM sys.tables t JOIN sys.columns c ON c.object_id = t.object_id "
                         "WHERE t.schema_id = SCHEMA_ID('analyse') ORDER BY t.name, c.column_id"):
        if t not in JOURNAUX:
            r.setdefault(t, []).append(c)
    return r


def controler(a) -> int:
    sql, dwh = ps.Sql(base=a.base), ps.Sql(base="TuniShop_DWH")
    ecarts, connus = 0, {}
    t = tables(sql)
    photos = pd.Series([str(r[0]) for x in t for r in sql.exec(f"SELECT DISTINCT date_photo FROM analyse.[{x}]")])
    log.info("=== %d tables de résultats", len(t))
    for photo, n in photos.value_counts().sort_index().items():
        log.info("  photo du %s : %d tables", photo, n)
    log.info("=== Clés de la dernière photo, retrouvées dans l'entrepôt")
    for table, (colonne, requete) in LIENS.items():
        if table not in t:
            log.info("  %-28s ABSENTE", table)
            ecarts += 1
            continue
        if requete not in connus:
            connus[requete] = {r[0] for r in dwh.exec(requete)}
        cles = {r[0] for r in sql.exec(f"SELECT DISTINCT [{colonne}] FROM analyse.[{table}] "
                                       f"WHERE date_photo = (SELECT MAX(date_photo) FROM analyse.[{table}])")}
        inconnues = len(cles - connus[requete])
        ecarts += bool(inconnues)
        log.info("  %-28s %8d clés  %4d inconnue(s)  %s", table, len(cles), inconnues, "OK" if not inconnues else "ECART")
    log.info("=== Vues courant")
    vues = [r[0] for r in sql.exec("SELECT name FROM sys.views WHERE schema_id = SCHEMA_ID('courant') ORDER BY name")]
    vides = []
    for v in vues:
        if not sql.scalaire(f"SELECT COUNT(*) FROM courant.[{v}]"):
            vides.append(v)
    ecarts += len(vides) + (not vues)
    log.info("  %d vues lues, %d vide(s) %s", len(vues), len(vides), vides or "")
    log.info("=== %s", "ANALYSES CONFORMES" if not ecarts else f"{ecarts} ECART(S)")
    return 1 if ecarts else 0


def comparer_tables(a: pd.DataFrame, b: pd.DataFrame, tolerance: float) -> tuple[int, list[str]]:
    """(lignes différentes, colonnes différentes) entre deux versions d'une même table, quel que soit l'ordre."""
    if len(a) != len(b):
        return abs(len(a) - len(b)), ["nombre de lignes"]
    nombres = [c for c in a if pd.api.types.is_numeric_dtype(pd.to_numeric(a[c], errors="coerce")) and
               pd.to_numeric(a[c], errors="coerce").notna().sum() == a[c].notna().sum() and
               pd.to_numeric(b[c], errors="coerce").notna().sum() == b[c].notna().sum()]
    textes = [c for c in a if c not in nombres]

    def ranger(d):
        d = pd.DataFrame({**{c: d[c].fillna("").astype(str) for c in textes},
                          **{c: pd.to_numeric(d[c], errors="coerce").astype(float) for c in nombres}})
        # l'ordre dépend d'abord des textes, puis des entiers, puis des autres nombres arrondis
        entiers = [c for c in nombres if (d[c].dropna() % 1 == 0).all()]
        cle = pd.DataFrame({**{c: d[c] for c in textes + entiers}, **{c: d[c].round(4) for c in nombres if c not in entiers}})
        return d.loc[cle.sort_values(list(cle.columns), kind="stable").index].reset_index(drop=True)
    x, y = ranger(a), ranger(b)
    faux = pd.DataFrame({c: x[c] != y[c] for c in textes} |
                        {c: ~np.isclose(x[c], y[c], rtol=tolerance, atol=tolerance, equal_nan=True) for c in nombres})
    return int(faux.any(axis=1).sum()), [c for c in faux if faux[c].any()]


def montrer_ecarts(x: pd.DataFrame, y: pd.DataFrame, colonnes: list[str]):
    """Valeurs différentes d'une petite table, si une colonne identifie chaque ligne des deux côtés."""
    cle = next((c for c in x if x[c].nunique() == len(x) and set(x[c]) == set(y[c])), None)
    if len(x) > 1 and not cle:
        return
    u, v = (x, y) if len(x) == 1 else (x.set_index(cle), y.set_index(cle).reindex(x[cle]))
    for k in u.index:
        for c in colonnes:
            if c in u and str(u.at[k, c]) != str(v.at[k, c]):
                log.info("        %s | %s : %s contre %s", str(k)[:34], c, str(u.at[k, c])[:60], str(v.at[k, c])[:60])


def comparer(a) -> int:
    if not a.suffixe:
        raise SystemExit("« comparer » demande --suffixe _TEST.")
    essai, reel = ps.Sql(base=a.base), ps.Sql(base=BASE)
    te, tr = tables(essai), tables(reel)
    photo = a.photo or str(essai.scalaire("SELECT MAX(date_photo) FROM analyse.journal_publication"))
    log.info("=== Photo du %s : %s contre %s", photo, a.base, BASE)
    pareilles, differentes, absentes = 0, 0, []
    for t in te:
        if t not in tr:
            absentes.append(t)
            continue
        communes = [c for c in te[t] if c in tr[t] and c not in VOLATILES and not c.startswith("version_")]
        liste = ", ".join(f"[{c}]" for c in communes)
        x, y = (lire(s, f"SELECT {liste} FROM analyse.[{t}] WHERE date_photo = '{photo}'") for s in (essai, reel))
        lignes, colonnes = comparer_tables(x, y, a.tolerance)
        if lignes:
            differentes += 1
            log.info("  %-36s %7d contre %7d lignes, %6d différente(s) : %s", t, len(x), len(y), lignes, ", ".join(colonnes[:5]))
            if a.detail and len(x) <= 30 and len(x) == len(y):
                montrer_ecarts(x, y, colonnes)
        else:
            pareilles += 1
    manquantes = [t for t in tr if t not in te and reel.scalaire(f"SELECT COUNT(*) FROM analyse.[{t}] WHERE date_photo = '{photo}'")]
    log.info("=== %d tables identiques, %d différentes, %d neuves %s, %d non recalculées %s",
             pareilles, differentes, len(absentes), absentes or "", len(manquantes), manquantes or "")
    return 1 if differentes or manquantes else 0


def supprimer(a) -> int:
    if not a.suffixe:
        raise SystemExit("« supprimer » refusé sur la base réelle. Ajouter --suffixe _TEST.")
    sql = ps.Sql(base="master", autocommit=True)
    if sql.scalaire("SELECT DB_ID(?)", a.base):
        sql.exec(f"ALTER DATABASE [{a.base}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE")
        sql.exec(f"DROP DATABASE [{a.base}]")
        log.info("  %s supprimée", a.base)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="TuniShop : base des résultats d'analyse")
    p.add_argument("commande", choices=["deployer", "vues", "controler", "comparer", "supprimer"])
    p.add_argument("--suffixe", default="")
    p.add_argument("--photo", default="")
    p.add_argument("--tolerance", type=float, default=1e-6)
    p.add_argument("--detail", action="store_true", help="comparer : montre les valeurs différentes des petites tables")
    a = p.parse_args(argv)
    if not re.fullmatch(r"(_[A-Za-z0-9]+)?", a.suffixe):
        raise SystemExit("--suffixe : un tiret bas puis des lettres ou des chiffres, par exemple _TEST")
    if a.photo and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", a.photo):
        raise SystemExit("--photo : AAAA-MM-JJ")
    a.base = BASE + a.suffixe
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    ps.configurer("")
    log.info("Base visée : %s", a.base)
    if a.commande == "deployer":
        jouer(a.base, "01_creer_analytics.sql")
        return 0
    if a.commande == "vues":
        jouer(a.base, "02_vues_courant.sql")
        return 0
    return {"controler": controler, "comparer": comparer, "supprimer": supprimer}[a.commande](a)


if __name__ == "__main__":
    sys.exit(main())
