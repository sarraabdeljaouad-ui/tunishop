#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Refait le calendrier de référence, 01_donnees_reference/referentiels/dim_calendrier.csv, de 2023 à la dernière année connue.

Les périodes commerciales suivent des règles fixes. Les fêtes lunaires sont saisies dans LUNAIRE.
Celles de 2027 sont des prévisions astronomiques : les corriger ici si les annonces officielles les décalent.

    python prolonger_calendrier.py            compare le fichier du dépôt aux règles ; n'écrit rien
    python prolonger_calendrier.py --ecrire   réécrit le fichier

Ajouter une année : compléter LUNAIRE, lancer avec --ecrire, puis « pipeline_nuit.py calendrier ».
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from datetime import date, timedelta
from pathlib import Path

FICHIER = Path(__file__).resolve().parents[2] / "01_donnees_reference" / "referentiels" / "dim_calendrier.csv"

# Dates lunaires de chaque année : début du Ramadan, Aïd el-Fitr, Aïd el-Idha, Nouvel An de l'Hégire, Mouled
LUNAIRE = {
    2023: dict(ramadan=date(2023, 3, 23), fitr=date(2023, 4, 21), idha=date(2023, 6, 28), hegire=date(2023, 7, 19), mouled=date(2023, 9, 27)),
    2024: dict(ramadan=date(2024, 3, 11), fitr=date(2024, 4, 10), idha=date(2024, 6, 16), hegire=date(2024, 7, 7), mouled=date(2024, 9, 15)),
    2025: dict(ramadan=date(2025, 3, 1), fitr=date(2025, 3, 30), idha=date(2025, 6, 6), hegire=date(2025, 6, 26), mouled=date(2025, 9, 4)),
    2026: dict(ramadan=date(2026, 2, 19), fitr=date(2026, 3, 20), idha=date(2026, 5, 27), hegire=date(2026, 6, 16), mouled=date(2026, 8, 25)),
    # 2027 : prévisions (Aïd el-Fitr au 10/03 si le Ramadan compte 30 jours ; Hégire et Mouled à confirmer)
    2027: dict(ramadan=date(2027, 2, 8), fitr=date(2027, 3, 10), idha=date(2027, 5, 16), hegire=date(2027, 6, 6), mouled=date(2027, 8, 14)),
}
FERIES_FIXES = {(1, 1): "Jour de l'An", (3, 20): "Fête de l'Indépendance", (4, 9): "Journée des Martyrs",
                (5, 1): "Fête du Travail", (7, 25): "Fête de la République", (8, 13): "Fête de la Femme",
                (10, 15): "Fête de l'Évacuation", (12, 17): "Fête de la Révolution"}
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
COLONNES = ["date", "annee", "trimestre", "mois", "nom_mois", "semaine_iso", "jour_semaine", "nom_jour", "est_weekend",
            "est_jour_ferie", "nom_jour_ferie", "est_ramadan", "periode_commerciale"]


def black_friday(annee: int) -> date:
    d = date(annee, 11, 30)
    while d.weekday() != 4:
        d -= timedelta(days=1)
    return d


def feries(annee: int) -> dict[date, str]:
    """{jour: nom}. Deux fêtes le même jour : noms joints par « / », la fête lunaire en premier (règle de 2026)."""
    lu = LUNAIRE[annee]
    mobiles = [(lu["fitr"] + timedelta(days=k), "Aïd el-Fitr") for k in range(3)]
    mobiles += [(lu["idha"] + timedelta(days=k), "Aïd el-Idha") for k in range(2)]
    mobiles += [(lu["hegire"], "Nouvel An de l'Hégire"), (lu["mouled"], "Mouled")]
    noms: dict[date, list[str]] = {}
    for d, n in mobiles:
        noms.setdefault(d, []).append(n)
    for (m, j), n in FERIES_FIXES.items():
        noms.setdefault(date(annee, m, j), []).append(n)
    return {d: " / ".join(n) for d, n in noms.items()}


def periode(d: date) -> str:
    """Période commerciale d'un jour. Le Ramadan et le pré-Aïd coupent les soldes d'hiver."""
    y, lu = d.year, LUNAIRE[d.year]
    bf = black_friday(y)
    p = "normale"
    if date(y, 2, 1) <= d <= date(y, 3, 7):
        p = "soldes_hiver"
    if lu["ramadan"] <= d < lu["fitr"]:
        p = "pre_aid_fitr" if (lu["fitr"] - d).days <= 10 else "ramadan"
    if 0 < (lu["idha"] - d).days <= 8:
        p = "pre_aid_idha"
    if date(y, 8, 1) <= d <= date(y, 8, 31):
        p = "soldes_ete"
    if date(y, 9, 1) <= d <= date(y, 9, 25):
        p = "rentree_scolaire"
    if bf - timedelta(days=6) <= d <= bf + timedelta(days=3):
        p = "black_friday"
    if date(y, 12, 15) <= d <= date(y, 12, 31):
        p = "fin_annee"
    return p


def ligne(d: date) -> list[str]:
    lu, fe = LUNAIRE[d.year], feries(d.year)
    b = lambda v: "True" if v else "False"   # noqa: E731
    return [d.isoformat(), str(d.year), str((d.month - 1) // 3 + 1), str(d.month), MOIS[d.month - 1],
            str(d.isocalendar()[1]), str(d.isoweekday()), JOURS[d.weekday()], b(d.weekday() >= 5),
            b(d in fe), fe.get(d, ""), b(lu["ramadan"] <= d < lu["fitr"]), periode(d)]


def annee(y: int) -> list[list[str]]:
    d, lignes = date(y, 1, 1), []
    while d.year == y:
        lignes.append(ligne(d))
        d += timedelta(days=1)
    return lignes


def en_csv(lignes: list[list[str]]) -> str:
    f = io.StringIO()
    csv.writer(f, lineterminator="\n").writerows(lignes)
    return f.getvalue()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Calendrier de référence de TuniShop")
    p.add_argument("--ecrire", action="store_true", help="réécrire le fichier du dépôt")
    a = p.parse_args(argv)
    lignes = [l for y in sorted(LUNAIRE) for l in annee(y)]
    texte = ",".join(COLONNES) + "\n" + en_csv(lignes)
    if a.ecrire:
        FICHIER.write_bytes(texte.encode("utf-8"))
        print(f"Écrit : {FICHIER.name}, {len(lignes)} jours, de {lignes[0][0]} à {lignes[-1][0]}")
        return 0
    actuel = FICHIER.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    if actuel == texte:
        print(f"Calendrier conforme aux règles : {len(lignes)} jours, de {lignes[0][0]} à {lignes[-1][0]}")
        return 0
    ecarts = [x for x, y in zip(actuel.splitlines(), texte.splitlines()) if x != y]
    print(f"{len(ecarts)} jour(s) différent(s), premier : {ecarts[:1]}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
