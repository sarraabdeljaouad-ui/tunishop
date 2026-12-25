"""
Compare les vues et les fonctions de l'application, valeur par valeur, entre SQL Server et PostgreSQL.

Les décimaux sont comparés à 2 pour 100 000 près : SQL Server coupe les divisions à 6 décimales, PostgreSQL en garde
davantage. Exemple : 5 ventes / 90 jours donne 0,055555 dans SQL Server, d'où une couverture de 540,0054 jours au lieu de
540. Les textes, les dates et les nombres entiers doivent être identiques. L'ordre des lignes ne compte pas : les
écrans trient eux-mêmes.
"""
from __future__ import annotations

import logging
import math
from datetime import date, datetime
from decimal import Decimal

from demo.source import SourceSqlServer

log = logging.getLogger("copie_demo")
PERIODES = ((date(2025, 1, 1), date(2025, 12, 31)), (date(2026, 1, 1), date(2026, 12, 16)), (date(2024, 3, 1), date(2024, 5, 31)))
IDENTIFIANTS = {"client_id": ("CLI004761", "CLI000123", "CLI010000"),
                "commande_id": ("CMD0066269", "CMD0100000", "CMD0180000"),
                "produit_id": ("PRD0043", "PRD0001", "PRD0100")}
TOLERANCE = 2e-5


def cas(params: list[tuple[str, str]] | None, regions: tuple[str, ...] = ()) -> list[tuple]:
    if params is None:
        return [()]
    noms = [p.removeprefix("p_") for p, _ in params]
    if noms == ["debut", "fin"]:
        return list(PERIODES)
    if noms == ["fin"]:
        return [(f,) for _, f in PERIODES]
    if noms == ["region", "annee"]:
        return [(r, a) for r in regions for a in (2025, 2026)]
    if len(noms) == 1 and noms[0] in IDENTIFIANTS:
        return [(i,) for i in IDENTIFIANTS[noms[0]]]
    raise ValueError(f"Paramètres sans cas de comparaison : {noms}")


def _litteral(v) -> str:
    return f"'{v:%Y%m%d}'" if isinstance(v, date) else str(v) if isinstance(v, int) else "N'" + str(v).replace("'", "''") + "'"


def _valeur(v):
    """Forme commune : nombre, texte ou date."""
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, float) and math.isnan(v):
        return None
    if isinstance(v, datetime):
        return v.replace(microsecond=0) if (v.hour, v.minute, v.second) != (0, 0, 0) else v.date()
    if isinstance(v, str):
        return v.rstrip()                                      # SQL Server ignore les espaces de fin
    return v


def _cle(ligne: tuple) -> tuple:
    """Tri commun. Les décimaux sont arrondis, pour que deux lignes égales aient la même place."""
    return tuple((v is None, type(v).__name__ if not isinstance(v, (int, float)) else "nombre",
                  float(f"{v:.4g}") if isinstance(v, (int, float)) else str(v)) for v in ligne)


def _proches(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) <= TOLERANCE * max(1.0, abs(a), abs(b))
    return a == b


def ecart(colonnes_a: list[str], lignes_a: list[tuple], colonnes_b: list[str], lignes_b: list[tuple]) -> str | None:
    """Colonnes différentes entre deux résultats, avec le nombre de lignes et un exemple. None si tout est égal."""
    if [c.lower() for c in colonnes_a] != [c.lower() for c in colonnes_b]:
        return f"colonnes différentes : {colonnes_a} et {colonnes_b}"
    if len(lignes_a) != len(lignes_b):
        return f"{len(lignes_a)} ligne(s) dans SQL Server, {len(lignes_b)} dans la copie"
    # les colonnes sans décimales d'abord : elles identifient la ligne
    a, b = ([tuple(map(_valeur, l)) for l in x] for x in (lignes_a, lignes_b))
    decimales = {i for x in (a, b) for l in x for i, v in enumerate(l) if isinstance(v, float)}
    ordre = sorted(range(len(colonnes_a)), key=lambda i: (i in decimales, i))
    a, b = (sorted((tuple(l[i] for i in ordre) for l in x), key=_cle) for x in (a, b))
    trouves: dict[int, list] = {}
    for la, lb in zip(a, b):
        for i, x, y in zip(ordre, la, lb):
            if not _proches(x, y):
                trouves.setdefault(i, []).append((x, y, la[:2]))
    if not trouves:
        return None
    return " ; ".join(f"colonne {colonnes_a[i]}, {len(v)} ligne(s) sur {len(a)}, ex. {v[0][0]!r} dans SQL Server, "
                      f"{v[0][1]!r} dans la copie, ligne {v[0][2]!r}" for i, v in trouves.items())


def comparer(source: SourceSqlServer, cnx, application: dict) -> dict:
    ecarts, nb_cas, valeurs, vides = [], 0, 0, []
    regions = tuple(r for (r,) in source.tout("SELECT DISTINCT region FROM TuniShop_DWH.bi.v_dim_client "
                                              "WHERE client_sk > 0 AND region IS NOT NULL ORDER BY region"))[:3]
    for nom, params in application.items():
        base = "TuniShop_ANALYTICS" if nom in OBJETS_360 else "TuniShop_DWH"
        lignes_objet = 0
        for arguments in cas(params, regions):
            appel = "" if params is None else "(" + ", ".join(map(_litteral, arguments)) + ")"
            colonnes_a, lignes_a = source.resultat(f"SELECT * FROM {base}.app.{nom}{appel}")
            cur = cnx.execute(f"SELECT * FROM app.{nom}" + ("" if params is None else
                              "(" + ", ".join(["%s"] * len(arguments)) + ")"), arguments or None)
            lignes_b = cur.fetchall()
            nb_cas += 1
            lignes_objet += len(lignes_a)
            valeurs += len(lignes_a) * len(colonnes_a)
            e = ecart(colonnes_a, lignes_a, [c.name for c in cur.description], lignes_b)
            if e:
                ecarts.append(f"app.{nom}{appel} : {e}")
                log.error("ÉCART  %s", ecarts[-1])
        if not lignes_objet:
            vides.append(nom)
    if vides:
        log.warning("Aucune ligne dans SQL Server pour : %s. Ces objets ne sont pas prouvés.", ", ".join(vides))
    log.info("%d objets, %d cas, %d valeurs comparées, %d écart(s).", len(application), nb_cas, valeurs, len(ecarts))
    return {"objets": len(application), "cas": nb_cas, "valeurs": valeurs, "ecarts": ecarts, "vides": vides}


def requetes_requeteur() -> list[tuple[str, str]]:
    """Chaque indicateur du requêteur, seul puis par axe, sur les deux premières périodes : (nom, requête T-SQL)."""
    from commun import requeteur as Q
    r = []
    for s in Q.SUJETS.values():
        for axe in (None, *Q.axes_permis(s.cle, [])):
            codes = [i.code for i in s.indicateurs if axe is None or axe in Q.axes_permis(s.cle, [i.code])]
            for n in range(0, len(codes), Q.INDICATEURS_MAX):
                choix = Q.Choix(s.cle, codes[n:n + Q.INDICATEURS_MAX], [axe] if axe else [])
                for debut, fin in PERIODES[:2]:
                    r.append((f"{s.cle}, {axe or 'total'}, {debut.year}", Q.litterale(*Q.construire(choix, debut, fin))))
    return r


def comparer_requeteur(source: SourceSqlServer, cnx) -> list[str]:
    """Le requêteur doit donner la même réponse sur les deux bases."""
    from commun import traduction
    ecarts, valeurs, requetes = [], 0, requetes_requeteur()
    for nom, requete in requetes:
        colonnes, lignes = source.resultat(requete.replace("FROM requeteur.", "FROM TuniShop_DWH.requeteur."))
        cur = cnx.execute(traduction.traduire(requete))
        valeurs += len(lignes) * len(colonnes)
        if e := ecart(colonnes, lignes, [c.name for c in cur.description], cur.fetchall()):
            ecarts.append(f"requêteur, {nom} : {e}")
            log.error("ÉCART  %s", ecarts[-1])
    log.info("Requêteur : %d requêtes, %d valeurs comparées, %d écart(s).", len(requetes), valeurs, len(ecarts))
    return ecarts


OBJETS_360 = ("v_index_recherche", "v_client_kpi", "v_client_annee", "v_client_habitudes", "v_client_remboursements",
              "v_fournisseur_annee")
