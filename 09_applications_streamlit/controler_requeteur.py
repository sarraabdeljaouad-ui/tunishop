"""
Compare chaque indicateur du requêteur à la même mesure des cubes, donc à Power BI. Lecture seule.

    python controler_requeteur.py                     schéma requeteur, cubes TuniShop_OLAP
    python controler_requeteur.py --suffixe _TEST     schéma requeteur_TEST

Pour chaque indicateur et chaque année : la valeur du requêteur, celle du cube, et l'écart. Un indicateur sans mesure dans
les cubes est affiché à part. Vérifie aussi que les parts d'un indicateur qui se cumule redonnent son total.
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path[:0] = [str(ICI), str(ICI.parent / "06_cubes_ssas"), str(ICI.parent / "04_staging" / "python")]

from commun import requeteur as Q  # noqa: E402

ANNEES = (2023, 2024, 2025, 2026)


def ecart(a, b) -> bool:
    a, b = float(a or 0), float(b or 0)
    return abs(a - b) > max(1e-5, 1e-7 * max(abs(a), abs(b)))


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Requêteur face aux cubes")
    p.add_argument("--suffixe", default="")
    p.add_argument("--base", default="TuniShop_OLAP")
    a = p.parse_args(argv)
    if not re.fullmatch(r"(_[A-Za-z0-9]+)?", a.suffixe):
        raise SystemExit("--suffixe : un tiret bas puis des lettres ou des chiffres, par exemple _TEST")
    import cubes
    import pipeline_staging as ps
    sql, serveur = ps.Sql(base="TuniShop_DWH"), cubes.Cubes(a.base)

    def lire(choix: Q.Choix, annee: int) -> list[tuple]:
        requete, params = Q.construire(choix, date(annee, 1, 1), date(annee, 12, 31), "requeteur" + a.suffixe)
        cur = sql.cnx.cursor()
        cur.execute(requete, *params)
        return [tuple(l) for l in cur.fetchall()]

    par_cube: dict[str, list[str]] = {}
    for s in Q.SUJETS.values():
        for i in s.indicateurs:
            if i.cube:
                par_cube.setdefault(i.cube[0], []).append(i.cube[1])
    mesures = {c: serveur.par_annee(c, sorted(set(m))) for c, m in par_cube.items()}
    n = ko = 0
    print(f"{'':7}{'Indicateur':<48}{'Requêteur 2025':>18}{'Cube 2025':>18}")
    for s in Q.SUJETS.values():
        print(f"\n{s.libelle}")
        for i in s.indicateurs:
            choix = Q.Choix(s.cle, [i.code])
            valeurs = {an: lire(choix, an)[0][0] for an in ANNEES}
            faux = []
            if i.cube:
                attendu = {an: mesures[i.cube[0]][an][i.cube[1]] for an in ANNEES}
                faux = [an for an in ANNEES if ecart(float(valeurs[an] or 0) * i.facteur_cube, attendu[an])]
                n += len(ANNEES)
            parts = []
            if i.cumul.startswith("Oui"):
                for axe in (*(Q.TEMPS if i.cumul == "Oui" else ()), *i.axes):
                    total = sum(float(l[1] or 0) for l in lire(Q.Choix(s.cle, [i.code], [axe]), 2025))
                    n += 1
                    if abs(total - float(valeurs[2025] or 0)) > 0.01:
                        parts.append(axe)
            ko += len(faux) + len(parts)
            cube = f"{float(attendu[2025] or 0) / i.facteur_cube:18.4f}" if i.cube else f"{'pas de mesure':>18}"
            etat = "OK" if not faux and not parts else "ÉCART " + ", ".join(map(str, faux + parts))
            print(f"{i.code} {i.nom[:46]:<48}{float(valeurs[2025] or 0):18.4f}{cube}  {etat}")
    print(f"\n=== {n} comparaisons, " + ("REQUÊTEUR CONFORME AUX CUBES" if not ko else f"{ko} ÉCART(S)"))
    return int(ko > 0)


if __name__ == "__main__":
    sys.exit(main())
