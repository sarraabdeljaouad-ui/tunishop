"""Installe les vues lues par l'application et par le requêteur, les compare et retire les anciennes.

    python installer.py deployer   [--suffixe _TEST]    crée les vues et fonctions du schéma app
    python installer.py controler  [--suffixe _TEST]    lit chaque objet, et rapproche les totaux de l'entrepôt
    python installer.py comparer    --suffixe _TEST     compare le schéma d'essai au schéma app, valeur par valeur
    python installer.py supprimer   --suffixe _TEST     supprime le schéma d'essai
    python installer.py nettoyer   [--reel]             retire les anciens schémas et objets que rien ne lit plus

--suffixe _TEST installe tout dans des schémas app_TEST, requeteur_TEST et suivi_requeteur_TEST, à côté des vrais.
« nettoyer » montre ce qu'il retirerait. Avec --reel, il exige une sauvegarde de moins de 24 heures.
Aucune donnée métier n'est modifiée : ce sont des vues et des fonctions de lecture, et deux tables pour le requêteur
(requêtes enregistrées et journal, dans TuniShop_ADMIN), créées si elles manquent et jamais vidées.
L'éditeur SQL ajoute un utilisateur sans connexion dans TuniShop_DWH. « controler » vérifie qu'il ne lit que les vues du requêteur.
"""
from __future__ import annotations

import argparse
import logging
import re
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "04_staging" / "python"))
import pipeline_staging as ps  # noqa: E402

log = logging.getLogger("application")
SCRIPTS = {"TuniShop_DWH": "01_vues_entrepot.sql", "TuniShop_ANALYTICS": "02_vues_360.sql"}
# requêteur : (base, script, schéma), dans l'ordre. Ses vues lisent app.v_canal : elles viennent après.
REQUETEUR = (("TuniShop_DWH", "03_vues_requeteur.sql", "requeteur"), ("TuniShop_ADMIN", "04_suivi_requeteur.sql", "suivi_requeteur"))
EDITEUR = ("TuniShop_DWH", "05_editeur_sql.sql", "requeteur_sql")      # identité de l'éditeur SQL, limitée au schéma requeteur
ANCIENS_SCHEMAS = ("ana", "pbi", "ctl")                       # résultats d'avant la reprise dans analyse et courant
# deux vues de TuniShop_ADMIN sur l'ancien journal des analyses, que rien ne lit ; le journal actuel est analyse.journal_*
VUES_ADMIN = {"TuniShop_ADMIN": {("audit", "v_publication_analytics"), ("audit", "v_execution_analytics")}}
BASES_A_NETTOYER = (*VUES_ADMIN, *SCRIPTS)
ANCIENS_NOMS = {"v_client_segment": "v_client_segment_v1", "fn_produit_prevision": "fn_produit_prevision_v1"}
ANCIENNES_COLONNES = {"segment_rfm_v1": "segment_rfm", "groupe_v1": "groupe"}
IDENTIFIANTS = {"client_id": ("CLI004761", "CLI000123", "CLI010000"), "commande_id": ("CMD0066269", "CMD0100000", "CMD0180000"),
                "produit_id": ("PRD0043", "PRD0001", "PRD0100")}
PERIODES = ((date(2025, 1, 1), date(2025, 12, 31)), (date(2026, 1, 1), date(2026, 12, 16)))
HEURES_SAUVEGARDE = 24


def script(base: str) -> str:
    return (ICI / "sql" / SCRIPTS[base]).read_text(encoding="utf-8-sig")


def objets(base: str) -> dict[str, list[str]]:
    """{nom: paramètres} de chaque objet du script, dans l'ordre."""
    r = {}
    for nom, params in re.findall(r"CREATE OR ALTER (?:VIEW|FUNCTION) app\.(\w+)[ \t]*(\([^\n]*\))?", script(base)):
        r[nom] = re.findall(r"@(\w+)", params)
    return r


def schema(suffixe: str) -> str:
    return "app" + suffixe


def adapter(texte: str, suffixe: str) -> str:
    """Le même script, dans le schéma d'essai."""
    s = schema(suffixe)
    texte = re.sub(r"\bapp\.(?=(?:v|fn)_)", f"{s}.", texte)
    return texte.replace("SCHEMA_ID(N'app')", f"SCHEMA_ID(N'{s}')").replace("CREATE SCHEMA app ", f"CREATE SCHEMA {s} ")


def adapter_requeteur(texte: str, suffixe: str) -> str:
    """Les scripts du requêteur dans leurs schémas d'essai. Ils continuent de lire les vues bi et app."""
    return re.sub(r"\b(suivi_requeteur|requeteur)\b(?=\.|'\)| AUTHORIZATION)", lambda m: m[1] + suffixe, texte)


def adapter_editeur(texte: str, suffixe: str) -> str:
    """Un utilisateur d'essai, qui ne lit que le schéma d'essai."""
    return re.sub(r"\brequeteur(?:_sql)?\b", lambda m: m[0] + suffixe, texte)


def vues_requeteur() -> list[str]:
    return re.findall(r"CREATE OR ALTER VIEW requeteur\.(\w+)", (ICI / "sql" / REQUETEUR[0][1]).read_text(encoding="utf-8-sig"))


def jouer(nom: str, texte: str) -> None:
    sql = ouvrir("master")
    blocs = [b for b in re.split(r"^\s*GO\s*$", texte, flags=re.M) if b.strip()]
    for i, bloc in enumerate(blocs, 1):
        try:
            sql.cnx.cursor().execute(bloc)
        except Exception as e:
            raise SystemExit(f"{nom}, bloc {i} sur {len(blocs)} :\n{bloc.strip()[:300]}\n--> {e}")


def ouvrir(base: str):
    return ps.Sql(base=base, autocommit=True)


def lire(sql, requete: str, *params) -> pd.DataFrame:
    cur = sql.cnx.cursor()
    cur.execute(requete, *params)
    return pd.DataFrame.from_records([tuple(r) for r in cur.fetchall()], columns=[d[0] for d in cur.description])


def appels(nom: str, params: list[str]) -> list[tuple]:
    """Jeux de valeurs pour lire une fonction ; une vue n'en a qu'un, vide."""
    if not params:
        return [()]
    if params == ["debut", "fin"]:
        return list(PERIODES)
    if params == ["fin"]:
        return [(p[1],) for p in PERIODES]
    if params == ["region", "annee"]:
        return [("Grand Tunis", 2025), ("Centre-Est", 2026)]
    return [(i,) for i in IDENTIFIANTS[params[0]]]


def requete(sch: str, nom: str, params: list[str]) -> str:
    return f"SELECT * FROM {sch}.{nom}" + (f"({', '.join('?' * len(params))})" if params else "")


# --------------------------------------------------------------------------- commandes
def deployer(a) -> int:
    for base in SCRIPTS:
        t0 = time.time()
        jouer(SCRIPTS[base], adapter(script(base), a.suffixe))
        log.info("  %-20s schéma %-9s %2d objets  %.1f s", base, schema(a.suffixe), len(objets(base)), time.time() - t0)
    for base, fichier, sch in REQUETEUR:
        t0, texte = time.time(), (ICI / "sql" / fichier).read_text(encoding="utf-8-sig")
        jouer(fichier, adapter_requeteur(texte, a.suffixe))
        n = len(re.findall(r"^\s*CREATE (?:OR ALTER VIEW|TABLE)\b", texte, flags=re.M))
        log.info("  %-20s schéma %-9s %2d objets  %.1f s", base, sch + a.suffixe, n, time.time() - t0)
    base, fichier, compte = EDITEUR
    jouer(fichier, adapter_editeur((ICI / "sql" / fichier).read_text(encoding="utf-8-sig"), a.suffixe))
    log.info("  %-20s utilisateur %s, sans connexion", base, compte + a.suffixe)
    return 0


# chaque vue du requêteur garde toutes les lignes de son fait
FAITS_REQUETEUR = {"v_commandes": "v_fact_commandes", "v_ventes": "v_fact_ventes",
                   "v_livraisons": "v_fact_livraisons WHERE date_expedition_sk > 0", "v_stock": "v_fact_stock_mensuel",
                   "v_marketing": "v_fact_marketing_quotidien", "v_paiements": "v_fact_paiements WHERE date_paiement_sk > 0",
                   "v_avis": "v_fact_avis", "v_remboursements": "v_fact_remboursements", "v_achats": "v_fact_achats_fournisseur"}


# ce que l'identité de l'éditeur SQL ne doit pas pouvoir faire ; aucune de ces requêtes ne changerait une ligne si elle passait
INTERDITS_EDITEUR = (
    "SELECT TOP (1) * FROM bi.v_dim_client", "SELECT TOP (1) * FROM app.v_canal", "SELECT TOP (1) * FROM dw.dim_client",
    "SELECT TOP (1) * FROM TuniShop_ANALYTICS.courant.v_client_identite", "SELECT TOP (1) * FROM TuniShop_ADMIN.suivi_requeteur.requete",
    "SELECT TOP (1) * FROM TuniShop_OLTP.sys.tables", "UPDATE requeteur.v_marketing SET depense_ht = 0 WHERE 1 = 0",
    "DELETE FROM requeteur.v_commandes WHERE 1 = 0", "REVERT")

CLIENTS_ANNEE = (" FROM bi.v_fact_commandes f JOIN bi.v_dim_date d ON d.date_sk = f.date_commande_sk "
                 "JOIN bi.v_dim_statut_commande s ON s.statut_commande_sk = f.statut_commande_sk "
                 "JOIN bi.v_dim_client c ON c.client_sk = f.client_sk "
                 "WHERE s.statut_commande <> 'paiement_echoue' AND d.annee = "
                 "(SELECT MAX(d2.annee) FROM bi.v_fact_commandes f2 JOIN bi.v_dim_date d2 ON d2.date_sk = f2.date_commande_sk)")
# dernier mois : stock du mois précédent + mouvements du mois = stock du mois, produit par produit
STOCK_INCOHERENT = """
WITH fins AS (SELECT DISTINCT date_sk FROM bi.v_fact_stock_mensuel),
bornes AS (SELECT MAX(date_sk) AS fin, (SELECT MAX(date_sk) FROM fins WHERE date_sk < (SELECT MAX(date_sk) FROM fins)) AS debut FROM fins),
x AS (
    SELECT p.produit_id, SUM(CASE WHEN s.date_sk = b.fin THEN s.stock_fin_mois ELSE -s.stock_fin_mois END) AS q
      FROM bi.v_fact_stock_mensuel s JOIN bi.v_dim_produit p ON p.produit_sk = s.produit_sk CROSS JOIN bornes b
     WHERE s.date_sk IN (b.debut, b.fin) GROUP BY p.produit_id
    UNION ALL
    SELECT p.produit_id, -SUM(m.quantite)
      FROM bi.v_fact_mouvements_stock m JOIN bi.v_dim_produit p ON p.produit_sk = m.produit_sk CROSS JOIN bornes b
     WHERE m.date_sk > b.debut AND m.date_sk <= b.fin GROUP BY p.produit_id)
SELECT COUNT(*) FROM (SELECT produit_id FROM x GROUP BY produit_id HAVING SUM(q) <> 0) AS e"""


def barriere(a) -> int:
    """Sous l'identité de l'éditeur SQL : les 9 vues se lisent, tout le reste est refusé par SQL Server lui-même."""
    base, _, compte = EDITEUR
    cnx, s, ko = ouvrir(base).cnx, a.suffixe, 0
    temoin, qui = cnx.cursor().execute(
        f"SET NOCOUNT ON; DECLARE @t VARBINARY(8000); EXECUTE AS USER = N'{compte + s}' WITH COOKIE INTO @t; "
        "SELECT @t AS temoin, USER_NAME() AS qui;").fetchone()
    try:
        ko += qui != compte + s
        for v in vues_requeteur():
            try:
                cnx.cursor().execute(f"SELECT TOP (1) * FROM requeteur{s}.{v}").fetchall()
            except Exception as e:
                ko += 1
                log.info("  Éditeur SQL : %s illisible : %s", v, str(e)[:200])
        refus = 0
        for q in INTERDITS_EDITEUR:
            try:
                cnx.cursor().execute(q.replace("requeteur.", f"requeteur{s}."))
                ko += 1
                log.info("  Éditeur SQL : DEVRAIT ÊTRE REFUSÉ : %s", q)
            except Exception:
                refus += 1
    finally:
        cnx.cursor().execute(f"REVERT WITH COOKIE = 0x{bytes(temoin).hex()};")
        cnx.close()
    log.info("  Éditeur SQL : %d vues lues, %d tentatives interdites sur %d refusées  %s", len(vues_requeteur()), refus, len(INTERDITS_EDITEUR),
             "OK" if not ko else "ÉCART")
    return ko


def controler(a) -> int:
    ko, sch, n, vides = 0, schema(a.suffixe), 0, []
    for base in SCRIPTS:
        sql = ouvrir(base)
        for nom, params in objets(base).items():
            n += 1
            try:
                lignes = max(len(lire(sql, requete(sch, nom, params), *v)) for v in appels(nom, params))
            except Exception as e:
                ko += 1
                log.info("  ILLISIBLE %s.%s : %s", base, nom, str(e)[:200])
                continue
            if not lignes:
                vides.append(nom)
    log.info("  %d objets lus, %d illisible(s), %d vide(s) pour les exemples choisis %s", n, ko, len(vides), vides or "")
    dwh, ana = ouvrir("TuniShop_DWH"), ouvrir("TuniShop_ANALYTICS")
    ca = "SELECT SUM(montant_total_ttc) FROM bi.v_fact_commandes WHERE est_ca_reconnu = 1"
    paires = [
        ("CA reconnu, fiches clients", ana, f"SELECT SUM(ca_reconnu_ttc) FROM {sch}.v_client_kpi", ca),
        ("CA reconnu, clients par année", ana, f"SELECT SUM(ca_reconnu_ttc) FROM {sch}.v_client_annee", ca),
        ("CA reconnu 2025, Dashboard", dwh, f"SELECT ca_reconnu_ttc FROM {sch}.fn_dashboard_kpi('20250101', '20251231')",
         "SELECT SUM(f.montant_total_ttc) FROM bi.v_fact_commandes f JOIN bi.v_dim_date d ON d.date_sk = f.date_commande_sk "
         "WHERE f.est_ca_reconnu = 1 AND d.annee = 2025"),
        ("CA net 2025, Finance", dwh, f"SELECT ca_reconnu_ttc - rembourse_ttc FROM {sch}.fn_finance_kpi('20250101', '20251231')",
         "SELECT SUM(f.montant_total_ttc) - (SELECT SUM(r.montant_rembourse_ttc) FROM bi.v_fact_remboursements r "
         "JOIN bi.v_dim_motif_retour m ON m.motif_retour_sk = r.motif_retour_sk JOIN bi.v_fact_commandes c ON c.commande_id = r.commande_id "
         "JOIN bi.v_dim_date x ON x.date_sk = c.date_commande_sk WHERE r.statut = 'rembourse' AND m.type_remboursement = 'retour' "
         "AND c.est_ca_reconnu = 1 AND x.annee = 2025) FROM bi.v_fact_commandes f JOIN bi.v_dim_date d ON d.date_sk = f.date_commande_sk "
         "WHERE f.est_ca_reconnu = 1 AND d.annee = 2025"),
        ("Clients actifs 2025, Dashboard", dwh, f"SELECT clients_actifs FROM {sch}.fn_dashboard_kpi('20250101', '20251231')",
         "SELECT COUNT(DISTINCT c.client_id) FROM bi.v_fact_commandes f JOIN bi.v_dim_date d ON d.date_sk = f.date_commande_sk "
         "JOIN bi.v_dim_statut_commande s ON s.statut_commande_sk = f.statut_commande_sk "
         "JOIN bi.v_dim_client c ON c.client_sk = f.client_sk "
         "WHERE d.annee = 2025 AND s.statut_commande <> 'paiement_echoue'"),
        ("Commandes de la liste", dwh, f"SELECT COUNT(*) FROM {sch}.v_commande_liste", "SELECT COUNT(*) FROM bi.v_fact_commandes"),
        ("Achats HT, fournisseurs", ana, f"SELECT SUM(montant_achete_ht) FROM {sch}.v_fournisseur_annee",
         "SELECT SUM(montant_ht) FROM bi.v_fact_achats_fournisseur WHERE fournisseur_sk > 0"),
        ("Remboursements des fiches", ana, f"SELECT COUNT(*) FROM {sch}.v_client_remboursements",
         "SELECT COUNT(*) FROM bi.v_fact_remboursements"),
    ]
    paires += [(f"Requêteur, lignes de {v}", dwh, f"SELECT COUNT(*) FROM requeteur{a.suffixe}.{v}", f"SELECT COUNT(*) FROM bi.{f}")
               for v, f in FAITS_REQUETEUR.items()]
    for libelle, sql, q, attendu in paires:
        x, y = float(sql.scalaire(q) or 0), float(dwh.scalaire(attendu) or 0)
        egal = abs(x - y) < 0.01
        ko += not egal
        log.info("  %-32s %18.3f %18.3f  %s", libelle, x, y, "OK" if egal else "ÉCART")
    ko += barriere(a)
    stock = f"SELECT COUNT(*) FROM {sch}.v_etat_donnees e CROSS APPLY {sch}.fn_stock(e.date_derniere_commande) f"
    mesures = [       # pour information : ne changent pas le verdict
        ("Clients actifs de l'année, par client", "SELECT COUNT(DISTINCT c.client_id)" + CLIENTS_ANNEE),
        ("Clients actifs de l'année, par version de fiche", "SELECT COUNT(DISTINCT f.client_sk)" + CLIENTS_ANNEE),
        ("Produits : stock mensuel différent des mouvements", STOCK_INCOHERENT),
        ("Produits en stock négatif à date", stock + " WHERE f.stock_estime < 0"),
        ("Produits en rupture à date", stock + " WHERE f.etat = 'rupture'"),
    ]
    for libelle, q in mesures:
        log.info("  info  %-50s %8s", libelle, dwh.scalaire(q))
    log.info("=== VUES CONFORMES" if not ko else "=== %d DÉFAUT(S)", *([] if not ko else [ko]))
    return int(ko > 0)


def en_texte(colonne: pd.Series) -> list[str]:
    """Une valeur absente s'écrit toujours pareil : deux absences sont égales."""
    return ["(absent)" if pd.isna(v) else str(v) for v in colonne.astype(object)]


def ecarts(x: pd.DataFrame, y: pd.DataFrame) -> str | None:
    """None si les deux tableaux ont les mêmes lignes, dans n'importe quel ordre."""
    x, y = x.rename(columns=ANCIENNES_COLONNES), y.rename(columns=ANCIENNES_COLONNES)
    if list(x.columns) != list(y.columns):
        return f"colonnes différentes : {sorted(set(x.columns) ^ set(y.columns))}"
    if len(x) != len(y):
        return f"{len(x)} lignes contre {len(y)}"

    def ranger(d):
        d = d.copy()
        for c in d.columns:
            if d[c].map(lambda v: isinstance(v, float) or type(v).__name__ == "Decimal").any():
                d[c] = pd.to_numeric(d[c], errors="coerce").astype(float)
        cle = pd.DataFrame({c: en_texte(d[c].round(4) if d[c].dtype == float else d[c]) for c in d.columns}, index=d.index)
        return d.loc[cle.sort_values(list(cle.columns), kind="stable").index].reset_index(drop=True)

    x, y = ranger(x), ranger(y)
    for c in x.columns:
        if x[c].dtype == float and y[c].dtype == float:
            egal = np.isclose(x[c], y[c], rtol=1e-9, atol=1e-6, equal_nan=True)
        else:
            egal = np.array(en_texte(x[c])) == np.array(en_texte(y[c]))
        if not egal.all():
            return f"{c} : {int((~egal).sum())} valeur(s) différente(s)"
    return None


def comparer(a) -> int:
    if not a.suffixe:
        raise SystemExit("comparer : ajouter --suffixe _TEST")
    ko = n = absents = 0
    for base in SCRIPTS:
        sql = ouvrir(base)
        presents = {r[0] for r in sql.exec("SELECT name FROM sys.objects WHERE schema_id = SCHEMA_ID('app')")}
        for nom, params in objets(base).items():
            ancien = nom if nom in presents else ANCIENS_NOMS.get(nom)
            if ancien not in presents:
                absents += 1
                log.info("  %-34s nouveau, rien à comparer", nom)
                continue
            for v in appels(nom, params):
                n += 1
                e = ecarts(lire(sql, requete("app", ancien, params), *v), lire(sql, requete(schema(a.suffixe), nom, params), *v))
                if e:
                    ko += 1
                    log.info("  ÉCART %-28s %s %s", nom, v or "", e)
    log.info("=== %d lectures comparées, %d écart(s), %d objet(s) nouveau(x)", n, ko, absents)
    return int(ko > 0)


def a_retirer(sql, base: str, suffixe: str = "") -> list[tuple[str, str, str]]:
    """(schéma, nom, type) des objets à retirer : anciens schémas, et objets du schéma app absents des scripts."""
    lignes = sql.exec("SELECT s.name, o.name, RTRIM(o.type) FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id "
                      "WHERE o.type IN ('V', 'U', 'P', 'IF', 'TF', 'FN') ORDER BY s.name, o.name")
    if suffixe:
        essais = {(schema(suffixe)).lower(), *((x + suffixe).lower() for *_, x in REQUETEUR)}
        return [(s, n, t) for s, n, t in lignes if s.lower() in essais]
    if base in VUES_ADMIN:
        return [(s, n, t) for s, n, t in lignes if (s, n) in VUES_ADMIN[base]]
    gardes = set(objets(base))
    return [(s, n, t) for s, n, t in lignes
            if (base == "TuniShop_ANALYTICS" and s in ANCIENS_SCHEMAS) or (s == "app" and n not in gardes)]


def retirer(sql, liste, schemas):
    """Vues et fonctions d'abord, puis tables ; plusieurs passages pour les dépendances."""
    genre = {"V": "VIEW", "U": "TABLE", "P": "PROCEDURE"}
    reste = sorted(liste, key=lambda x: x[2] == "U")
    while reste:
        encore, derniere = [], None
        for s, n, t in reste:
            try:
                sql.exec(f"DROP {genre.get(t, 'FUNCTION')} [{s}].[{n}]")
            except Exception as e:
                encore.append((s, n, t))
                derniere = e
        if len(encore) == len(reste):
            raise SystemExit(f"Impossible de retirer {encore[:5]} : {derniere}")
        reste = encore
    for s in schemas:
        if sql.scalaire("SELECT COUNT(*) FROM sys.schemas WHERE name = ?", s):
            sql.exec(f"DROP SCHEMA [{s}]")


def supprimer(a) -> int:
    if not a.suffixe:
        raise SystemExit("supprimer : ajouter --suffixe _TEST. Le schéma app ne se supprime pas ici.")
    for base in (*SCRIPTS, "TuniShop_ADMIN"):
        sql = ouvrir(base)
        liste = a_retirer(sql, base, a.suffixe)
        retirer(sql, liste, [schema(a.suffixe), *(x + a.suffixe for b, _, x in REQUETEUR if b == base)])
        if base == EDITEUR[0]:
            sql.exec(f"DROP USER IF EXISTS [{EDITEUR[2] + a.suffixe}]")
        log.info("  %-20s schémas %s supprimés, %d objets", base, a.suffixe, len(liste))
    return 0


def lecteurs_restants(sql, base: str, listes: dict) -> list[tuple]:
    """Vues, fonctions, procédures et déclencheurs gardés qui lisent encore un objet à retirer, dans toutes les bases TuniShop.
    Une contrainte n'est pas un lecteur : elle part avec sa table."""
    departs = {b: {(s.lower(), n.lower()) for s, n, _ in liste} for b, liste in listes.items()}
    r = []
    for (autre,) in sql.exec("SELECT name FROM sys.databases WHERE name LIKE 'TuniShop%' AND state_desc = 'ONLINE' ORDER BY name"):
        ici = autre == base
        deps = sql.exec(
            f"SELECT s.name, o.name, ISNULL(d.referenced_schema_name, ''), d.referenced_entity_name "
            f"FROM [{autre}].sys.sql_expression_dependencies d JOIN [{autre}].sys.objects o ON o.object_id = d.referencing_id "
            f"JOIN [{autre}].sys.schemas s ON s.schema_id = o.schema_id WHERE o.type IN ('V', 'P', 'IF', 'TF', 'FN', 'TR') AND "
            + ("ISNULL(d.referenced_database_name, ?) = ?" if ici else "d.referenced_database_name = ?"), *([base, base] if ici else [base]))
        r += [(f"{autre}.{a}", b, c, d) for a, b, c, d in deps if (str(c).lower(), str(d).lower()) in departs[base]
              and (str(a).lower(), str(b).lower()) not in departs.get(autre, set())]
    return r


def nettoyer(a) -> int:
    bloque = False
    listes = {b: a_retirer(ouvrir(b), b) for b in BASES_A_NETTOYER}
    for base, liste in listes.items():
        sql = ouvrir(base)
        compte = pd.Series([f"{s}, {'tables' if t == 'U' else 'vues et fonctions'}" for s, _, t in liste], dtype=object).value_counts()
        log.info("  %s : %d objet(s) à retirer", base, len(liste))
        for quoi, nb in compte.items():
            log.info("      %-28s %3d", quoi, nb)
        for s, n, _ in liste:
            if s in ("app", "audit"):
                log.info("      %s.%s", s, n)
        bloques = lecteurs_restants(sql, base, listes)
        for r in bloques[:10]:
            log.info("  ENCORE LU : %s.%s lit %s.%s", *r)
        if bloques:
            log.info("  %s : rien ne sera retiré tant que ces objets sont lus (jouer « deployer » d'abord).", base)
            bloque = True
            continue
        if not a.reel or not liste:
            continue
        heures = sql.scalaire("SELECT DATEDIFF(MINUTE, MAX(backup_finish_date), GETDATE()) / 60.0 FROM msdb.dbo.backupset "
                              "WHERE database_name = ? AND type = 'D'", base)
        if heures is None or float(heures) > HEURES_SAUVEGARDE:
            raise SystemExit(f"{base} : aucune sauvegarde de moins de {HEURES_SAUVEGARDE} heures. "
                             "Jouer installation/90_sauvegarder_bases.sql, puis relancer.")
        log.info("      sauvegarde de moins de 24 heures : OK")
        retirer(sql, liste, ANCIENS_SCHEMAS if base == "TuniShop_ANALYTICS" else ())
        log.info("      retirés : %d", len(liste))
    if bloque:
        log.info("=== Nettoyage incomplet : voir « ENCORE LU ».")
        return 1
    log.info("=== %s", "Nettoyage terminé." if a.reel else "Rien n'a été retiré. Ajouter --reel pour le faire.")
    return 0


def main(argv=None) -> int:
    commandes = {f.__name__: f for f in (deployer, controler, comparer, supprimer, nettoyer)}
    p = argparse.ArgumentParser(description="TuniShop : vues de l'application")
    p.add_argument("commande", choices=list(commandes))
    p.add_argument("--suffixe", default="", help="par exemple _TEST : installe dans le schéma app_TEST")
    p.add_argument("--reel", action="store_true", help="nettoyer : retire vraiment")
    a = p.parse_args(argv)
    if not re.fullmatch(r"(_[A-Za-z0-9]+)?", a.suffixe):
        raise SystemExit("--suffixe : un tiret bas puis des lettres ou des chiffres, par exemple _TEST")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    return commandes[a.commande](a)


if __name__ == "__main__":
    sys.exit(main())
