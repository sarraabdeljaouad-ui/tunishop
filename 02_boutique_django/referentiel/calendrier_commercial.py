"""
Calendrier commercial de TuniShop (2026) : jours fériés, fêtes, périodes commerciales et facteur de volume d'un jour.

La boutique (frais de livraison des
jours de Black Friday et d'avant l'Aïd) et la simulation lisent ce module, la seule source du calendrier.
Les facteurs sont ceux du générateur (gen_part1.py).
"""
from dataclasses import dataclass
from datetime import date, timedelta

# ----------------------------------------------------------- dates de 2026
RAMADAN = (date(2026, 2, 19), date(2026, 3, 19))
AID_FITR = date(2026, 3, 20)          # annoncé par le mufti le 19/03/2026
AID_IDHA = date(2026, 5, 27)          # annoncé par le mufti le 16/05/2026
HEGIRE = date(2026, 6, 16)            # calendrier prévisionnel
MOULED = date(2026, 8, 25)            # calendrier prévisionnel

FERIES_FIXES = ["01-01", "03-20", "04-09", "05-01", "07-25", "08-13", "10-15", "12-17"]

# Facteur de volume par jour de semaine (générateur), utilisé par jour_calendrier
FACTEUR_JOUR = [0.95, 0.95, 0.97, 1.0, 0.92, 1.08, 1.15]      # lundi à dimanche


def dernier_vendredi_novembre(annee):
    d = date(annee, 11, 30)
    while d.weekday() != 4:
        d -= timedelta(days=1)
    return d


def jours_feries(annee=2026):
    feries = {date(annee, int(m), int(j)) for m, j in (x.split("-") for x in FERIES_FIXES)}
    feries |= {AID_FITR + timedelta(days=k) for k in range(3)}
    feries |= {AID_IDHA + timedelta(days=k) for k in range(2)}
    feries |= {HEGIRE, MOULED}
    return feries


FERIES = jours_feries()


@dataclass(frozen=True)
class JourCalendrier:
    jour: date
    facteur: float
    periode: str
    tags: frozenset
    ramadan: bool


def jour_calendrier(d: date) -> JourCalendrier:
    """Facteur de volume, période et tags d'un jour, selon les règles du générateur."""
    y = d.year
    tags, periode, f = set(), "normale", FACTEUR_JOUR[d.weekday()]
    bf = dernier_vendredi_novembre(y)
    if date(y, 2, 1) <= d <= date(y, 3, 7):
        periode, f = "soldes_hiver", f * 1.25; tags.add("soldes")
    if date(y, 8, 1) <= d <= date(y, 9, 7):
        periode, f = "soldes_ete", f * 1.2; tags.add("soldes")
    if date(y, 6, 15) <= d <= date(y, 8, 31):
        tags.add("ete")
        if d.month == 7:
            f *= 0.9
    if date(y, 9, 1) <= d <= date(y, 9, 25):
        periode, f = "rentree_scolaire", f * 1.25; tags.add("rentree")
    ramadan = RAMADAN[0] <= d <= RAMADAN[1]
    if ramadan:
        periode, f = "ramadan", f * 1.2; tags.add("ramadan")
        if (AID_FITR - d).days <= 10:
            periode, f = "pre_aid_fitr", f * 1.25; tags.add("pre_fitr")
    if 0 < (AID_IDHA - d).days <= 8:
        periode, f = "pre_aid_idha", f * 1.15; tags.add("pre_adha")
    if bf - timedelta(days=6) <= d <= bf + timedelta(days=3):
        periode, f = "black_friday", f * 1.7; tags.add("bf")
        if d == bf:
            f *= 1.6
    if date(y, 12, 15) <= d <= date(y, 12, 31):
        periode = "fin_annee" if periode == "normale" else periode
        f *= 1.15; tags.add("fin_annee")
    if d in FERIES:
        f *= 0.75
    return JourCalendrier(d, f, periode, frozenset(tags), ramadan)
