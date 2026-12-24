"""
Test de fumée sur les vraies bases, en lecture seule.

Ouvre chaque écran et une fiche de chaque type, sans cliquer sur aucun bouton : rien n'est écrit. Pour chaque écran :
durée d'ouverture, erreur Python, zones illisibles, données personnelles en clair et formats anglais.

    python fumee.py

Code de sortie 0 si tout s'ouvre sans erreur ni zone illisible, 1 sinon.
"""
from __future__ import annotations

import os
import re
import sys
import time
from pathlib import Path

os.environ.setdefault("STREAMLIT_LOGGER_LEVEL", "error")      # sans les avertissements du mode sans navigateur

from streamlit.testing.v1 import AppTest  # noqa: E402

from commun import navigation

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


def ouvrir(chemin: str, identifiant: str | None) -> dict:
    at = AppTest.from_file(APP, default_timeout=120)
    debut = time.perf_counter()
    at.run()
    at.switch_page(chemin)
    if identifiant:
        at.query_params["id"] = identifiant
    at.run()
    duree = time.perf_counter() - debut
    textes = [m.value for m in at.markdown] + [c.value for c in at.caption] + [i.value for i in at.info] \
        + [w.value for w in at.warning]
    zones = sorted({str(t)[:110] for t in textes if SIGNES.search(str(t))})      # la phrase entière, pour la cause
    erreur = "; ".join(str(e.value)[:120] for e in at.exception) if at.exception else ""
    morceaux = textes + [" | ".join(d.value.astype(str).agg(" | ".join, axis=1)) for d in at.dataframe
                         if hasattr(d.value, "astype")]
    clair = sorted({f"{nom} : « {x[max(0, m.start() - 25):m.end() + 25]} »" for x in map(nettoyer, map(str, morceaux))
                    for nom, motif in INTERDITS.items() for m in motif.finditer(x)})
    return {"ecran": chemin.split("/")[-1].removesuffix(".py") + (f" ({identifiant})" if identifiant else ""),
            "duree_s": duree, "erreur": erreur, "zones": zones, "clair": clair[:5],
            "avertissements": [str(w.value)[:100] for w in at.warning]}


def main() -> int:
    a_ouvrir = [(e.chemin, FICHES.get(e.cle)) for e in navigation.ECRANS]
    print(f"Test de fumée sur la vraie base : {len(a_ouvrir)} écrans, lecture seule.\n")
    resultats = []
    for chemin, ident in a_ouvrir:
        r = ouvrir(chemin, ident)
        resultats.append(r)
        etat = "ERREUR" if r["erreur"] else ("ZONE ILLISIBLE" if r["zones"] else ("EN CLAIR" if r["clair"] else "OK"))
        print(f"{etat:<15} {r['duree_s']:6.1f} s  {r['ecran']}")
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
    return 1 if ko else 0


if __name__ == "__main__":
    sys.exit(main())
