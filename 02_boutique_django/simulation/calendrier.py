"""
La cible de commandes de chaque jour de 2026 (le calendrier commercial est dans referentiel/calendrier_commercial.py).

Les facteurs sont ceux du générateur (01_donnees_reference/generateur) ; les
dates de 2026 sont dans referentiel/calendrier_commercial.py.
"""
from datetime import date, timedelta

import numpy as np

# ----------------------------------------------------------- calendrier commercial (module de référence)
from referentiel.calendrier_commercial import (  # noqa: E402,F401  (réexportés : K.RAMADAN, K.FERIES, K.jour_calendrier…)
    AID_FITR, AID_IDHA, FACTEUR_JOUR, FERIES, FERIES_FIXES, HEGIRE, MOULED, RAMADAN, JourCalendrier,
    dernier_vendredi_novembre, jour_calendrier, jours_feries)

# ----------------------------------------------------------- facteurs de l'historique
CROISSANCE_ANNUELLE = 1.412            # √(30 035 / 15 063)
DEBUT, FIN = date(2026, 1, 1), date(2026, 12, 10)
TOTAL_CIBLE = 40_000                   # commandes du 01/01 au 10/12/2026
TOTAL_INSCRIPTIONS = 7_275             # 5 152 inscriptions du 01/01 au 10/12/2025 × 1,412

# Variation d'un jour à l'autre. Mesurée sur 2025 : l'écart type du
# logarithme des commandes d'un jour, rapportées à la médiane des 14 jours voisins (jour de semaine
# corrigé), vaut 0,173 (estimation robuste) ; σ = 0,15 redonne 0,172 sur les cibles de 2026. Tirée une fois pour toute l'année, avec sa propre
# graine : la cible d'un jour ne dépend ni de la graine d'exécution ni du découpage en blocs.
BRUIT_SIGMA = 0.15
BRUIT_GRAINE = 20261215


def jours(du=DEBUT, au=FIN):
    d = du
    while d <= au:
        yield d
        d += timedelta(days=1)


def cibles(total=TOTAL_CIBLE, du=DEBUT, au=FIN):
    """
    {jour: commandes visées}. Le poids d'un jour est son facteur de calendrier
    multiplié par la croissance continue de l'année et par sa variation tirée (BRUIT_SIGMA) ; le total vaut exactement
    `total` sur la période du 01/01 au 10/12 (méthode du plus fort reste).
    """
    tous = list(jours(DEBUT, FIN))
    bruit = np.exp(np.random.default_rng(BRUIT_GRAINE).normal(0, BRUIT_SIGMA, len(tous)) - BRUIT_SIGMA ** 2 / 2)
    poids = {}
    for d, b in zip(tous, bruit):
        t = (d - DEBUT).days / 365
        if d == dernier_vendredi_novembre(d.year):
            b = 1.0                    # le Black Friday garde son pic, comme en 2025 (343 commandes, le maximum de l'année)
        poids[d] = jour_calendrier(d).facteur * CROISSANCE_ANNUELLE ** t * float(b)
    somme = sum(poids.values())
    exact = {d: total * p / somme for d, p in poids.items()}
    entiers = {d: int(x) for d, x in exact.items()}
    reste = total - sum(entiers.values())
    for d in sorted(exact, key=lambda k: exact[k] - entiers[k], reverse=True)[:reste]:
        entiers[d] += 1
    return {d: n for d, n in entiers.items() if du <= d <= au}
