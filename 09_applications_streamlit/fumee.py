"""
Test de fumée sur les vraies bases, en lecture seule.

Ouvre chaque écran et une fiche de chaque type, sans cliquer sur aucun bouton : rien n'est écrit. Pour chaque écran :
durée d'ouverture, erreur Python, zones illisibles, données personnelles en clair et formats anglais.

    python fumee.py
    python fumee.py --garder textes.json                  garde aussi tout ce que les écrans affichent
    python fumee.py --comparer textes_a.json textes_b.json    compare deux passages, texte par texte

Avec TUNISHOP_DEMO_URL, les écrans lisent la copie PostgreSQL de la démo.
Code de sortie 0 si tout s'ouvre sans erreur ni zone illisible, 1 sinon.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from pathlib import Path

os.environ.setdefault("STREAMLIT_LOGGER_LEVEL", "error")      # sans les avertissements du mode sans navigateur
os.environ["TUNISHOP_SANS_JOURNAL"] = "1"                     # le requêteur n'écrit pas dans son journal

import pandas as pd  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

from commun import config, donnees, navigation

ICI = Path(__file__).resolve().parent
APP = str(ICI / "app.py")
# Identifiants réels, présents dans l'entrepôt
FICHES = {"fiche_client": "CLI004761", "fiche_commande": "CMD0066269", "fiche_produit": "PRD0043",
          "fiche_fournisseur": "FRN025", "fiche_transporteur": "TR03"}
INTERDITS = {
    "adresse e-mail": re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", re.I),
    "téléphone tunisien": re.compile(r"\+216[ .]?\d|\b[2-9]\d[ .]?\d{3}[ .]?\d{3}\b(?![ \u202f\u00a0]?(?:DT|%|j\b))"),
    "numéro de carte": re.compile(r"\b\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{4}\b"),
    "date au format anglais": re.compile(r"\b(19|20)\d{2}-\d{2}-\d{2}\b"),
    "montant avec un point décimal": re.compile(r"\b\d+\.\d+ ?(DT|%)"),
    "valeur vide technique": re.compile(r"\b(nan|None|NaT)\b"),
}


def nettoyer(t: str) -> str:
    """Retire ce qui n'est pas une donnée affichée : styles et balises."""
    t = re.sub(r"<style.*?</style>", " ", t, flags=re.S)
    return re.sub(r"<[^>]+>", " ", t)


SIGNES = re.compile(r"Lecture impossible \(([^)]*)\)|illisible[s]? ?(?:\(([^)]*)\)|: ?(\w+))?|Aucune donnée : la base",
                    re.I)


def case(v) -> str:
    """Une case de tableau. Vide, Streamlit n'y écrit rien : ce n'est pas une anomalie."""
    return "" if v is None or v is pd.NaT or (isinstance(v, float) and v != v) else str(v)


# onglets calculés seulement à leur ouverture : (clé du composant, onglet)
ONGLETS = {"back_office/marketing.py": ("mkt_onglet", "Entonnoir")}


LIMITE_S = 5.0                 # exigence ENF-02 : un écran en moins de 5 secondes
LECTURES: list[tuple[float, str]] = []


def chronometrer() -> None:
    """Note la durée de chaque lecture, pour expliquer un écran trop lent."""
    lire = donnees.lire

    def mesurer(requete: str, *args, **kwargs):
        debut = time.perf_counter()
        try:
            return lire(requete, *args, **kwargs)
        finally:
            LECTURES.append((time.perf_counter() - debut, " ".join(requete.split())[:90]))

    donnees.lire = mesurer


def ouvrir(chemin: str, identifiant: str | None) -> dict:
    """Un écran. S'il a un onglet calculé à part, il est ouvert aussi : la durée retenue est la plus longue des deux."""
    r = _ouvrir(chemin, identifiant)
    if chemin in ONGLETS:
        o = _ouvrir(chemin, identifiant, ONGLETS[chemin])
        r["textes"] += o["textes"]
        r["duree_s"] = max(r["duree_s"], o["duree_s"])
        r["erreur"] = "; ".join(x for x in (r["erreur"], o["erreur"]) if x)
        for c in ("zones", "clair", "avertissements"):
            r[c] = r[c] + o[c]
    return r


def _ouvrir(chemin: str, identifiant: str | None, onglet: tuple[str, str] | None = None) -> dict:
    at = AppTest.from_file(APP, default_timeout=120)
    debut = time.perf_counter()
    at.run()                                               # l'application s'ouvre toujours sur le Dashboard
    if chemin != navigation.ECRANS[0].chemin:              # son temps n'est compté que pour lui
        debut = time.perf_counter()
    at.switch_page(chemin)
    if identifiant:
        at.query_params["id"] = identifiant
    if onglet:
        at.session_state[onglet[0]] = onglet[1]
    at.run()
    duree = time.perf_counter() - debut
    textes = [m.value for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info] \
        + [w.value for w in at.warning]
    zones = sorted({str(t)[:110] for t in textes if SIGNES.search(str(t))})      # la phrase entière, pour la cause
    erreur = "; ".join(str(e.value)[:120] for e in at.exception) if at.exception else ""
    morceaux = textes + [" | ".join(d.value.astype(object).map(case).agg(" | ".join, axis=1)) for d in at.dataframe
                         if hasattr(d.value, "astype")]
    clair = sorted({f"{nom} : « {x[max(0, m.start() - 25):m.end() + 25]} »" for x in map(nettoyer, map(str, morceaux))
                    for nom, motif in INTERDITS.items() for m in motif.finditer(x)})
    return {"ecran": chemin.split("/")[-1].removesuffix(".py") + (f" ({identifiant})" if identifiant else ""),
            "textes": [" ".join(nettoyer(str(x)).split()) for x in morceaux + [m.value for m in at.metric]],
            "duree_s": duree, "erreur": erreur, "zones": zones, "clair": clair[:5],
            "avertissements": [str(w.value)[:100] for w in at.warning]}


# textes qui parlent de la source elle-même : différents par nature entre SQL Server et la copie
PROPRES_A_LA_SOURCE = re.compile(r"démo\b|jour de la copie|Actions indisponibles|Les actions écrivent|Journal des actions|TuniShop_OLTP_TEST|"
                                 r"Connexion de l'application|Serveur |mois clos|sav\.demande_client|\| Réussie\b", re.I)
# la copie retire les dossiers du poste : seul le nom du fichier est comparé
DOSSIER = re.compile(r"(?:[A-Za-z]:|…)\\(?:[^|\"\\]*\\)*")


def comparer(chemin_a: str, chemin_b: str) -> int:
    """Les mêmes écrans doivent afficher les mêmes textes et les mêmes tableaux."""
    a, b = (json.loads(Path(c).read_text(encoding="utf-8")) for c in (chemin_a, chemin_b))
    differents, compares, ecartes = 0, 0, 0
    for ecran in sorted(set(a) | set(b)):
        x, y = ([DOSSIER.sub("", t) for t in d.get(ecran, []) if t and not PROPRES_A_LA_SOURCE.search(t)] for d in (a, b))
        compares, ecartes = compares + len(x), ecartes + len([t for t in a.get(ecran, []) if t]) - len(x)
        manquants, nouveaux = [t for t in x if t not in y], [t for t in y if t not in x]
        if manquants or nouveaux:
            differents += 1
            print(f"DIFFÉRENT  {ecran} : {len(manquants)} texte(s) changé(s) sur {len(x)}")
            for t, u in list(zip(manquants + [""] * len(nouveaux), nouveaux + [""] * len(manquants)))[:3]:
                i = next((i for i, (p, q) in enumerate(zip(t, u)) if p != q), min(len(t), len(u)))
                print(f"{'':11}avant : {t[max(0, i - 40):i + 60]}\n{'':11}après : {u[max(0, i - 40):i + 60]}")
        else:
            print(f"IDENTIQUE  {ecran}")
    print(f"\n{len(set(a) | set(b)) - differents} écrans identiques sur {len(set(a) | set(b))}, {compares} textes comparés, "
          f"{ecartes} écartés (ils décrivent la source ou les actions).")
    return 1 if differents else 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Test de fumée de l'application")
    ap.add_argument("--garder", metavar="FICHIER")
    ap.add_argument("--comparer", nargs=2, metavar=("A", "B"))
    args, _ = ap.parse_known_args()
    if args.comparer:
        return comparer(*args.comparer)
    a_ouvrir = [(e.chemin, FICHES.get(e.cle)) for e in navigation.ECRANS]
    print(f"Test de fumée sur {'la copie de démo' if config.DEMO else 'la vraie base'} : {len(a_ouvrir)} écrans, lecture seule.\n")
    resultats = []
    chronometrer()
    for chemin, ident in a_ouvrir:
        LECTURES.clear()
        r = ouvrir(chemin, ident)
        resultats.append(r)
        if len(resultats) == 1 and any("n'est pas joignable" in z for z in r["zones"]):
            print("La base ne répond pas : test arrêté au premier écran.")
            if config.DEMO:
                print("L'application vise la copie de démo, car TUNISHOP_DEMO_URL est définie.\n"
                      "  Pour tester la vraie base : Remove-Item Env:TUNISHOP_DEMO_URL (ou la retirer de .env)\n"
                      "  Pour tester la copie      : démarrer Docker, puis docker compose up -d")
            return 1
        etat = "ERREUR" if r["erreur"] else ("ZONE ILLISIBLE" if r["zones"] else ("EN CLAIR" if r["clair"] else "OK"))
        print(f"{etat:<15} {r['duree_s']:6.1f} s  {r['ecran']}")
        if r["duree_s"] > LIMITE_S:
            for duree, requete in sorted(LECTURES, reverse=True)[:4]:
                print(f"{'':24}{duree:.1f} s de lecture : {requete}")
        if r["erreur"]:
            print(f"{'':24}{r['erreur']}")
        for z in r["zones"] + r["clair"]:
            print(f"{'':24}{z}")
        for w in r["avertissements"]:
            print(f"{'':24}avertissement : {w}")
    ko = [r for r in resultats if r["erreur"] or r["zones"] or r["clair"]]
    total = sum(r["duree_s"] for r in resultats)
    print(f"\n{len(resultats) - len(ko)} écrans sur {len(resultats)} sans erreur, zone illisible ni donnée en clair ; "
          f"durée totale {total:.0f} s, écran le plus lent {max(resultats, key=lambda r: r['duree_s'])['ecran']} "
          f"({max(r['duree_s'] for r in resultats):.1f} s).")
    if args.garder:
        Path(args.garder).write_text(json.dumps({r["ecran"]: r["textes"] for r in resultats}, ensure_ascii=False),
                                     encoding="utf-8")
        print(f"Textes gardés dans {args.garder}.")
    return 1 if ko else 0


if __name__ == "__main__":
    sys.exit(main())
