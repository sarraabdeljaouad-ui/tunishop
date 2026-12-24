"""
Formats à la française : espace fine insécable pour les milliers, virgule décimale,
vrai signe moins, « DT » pour le dinar. Arrondi commercial (0,5 → au-dessus), pas l'arrondi
bancaire de Python.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

ESPACE = "\u202f"      # espace fine insécable (milliers, avant % et DT)
MOINS = "\u2212"       # signe moins typographique
VIDE = "–"

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
MOIS_COURT = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."]


def _vide(x) -> bool:
    if x is None:
        return True
    try:
        return x != x            # NaN
    except Exception:
        return False


def arrondi(x, dec: int = 0) -> Decimal:
    return Decimal(str(x)).quantize(Decimal(1).scaleb(-dec), rounding=ROUND_HALF_UP)


def nombre(x, dec: int = 0) -> str:
    if _vide(x):
        return VIDE
    d = arrondi(x, dec)
    signe = MOINS if d < 0 else ""
    entier, _, decimales = f"{abs(d):.{dec}f}".partition(".")
    groupes = []
    while len(entier) > 3:
        groupes.insert(0, entier[-3:])
        entier = entier[:-3]
    groupes.insert(0, entier)
    texte = ESPACE.join(groupes)
    if dec:
        texte += "," + decimales
    if signe and set(texte) <= set("0," + ESPACE):   # −0,0 s'écrit 0,0
        signe = ""
    return signe + texte


def montant(x, dec: int = 0) -> str:
    return VIDE if _vide(x) else f"{nombre(x, dec)}{ESPACE}DT"


def pct(x, dec: int = 1) -> str:
    """x est une fraction : 0.173 → « 17,3 % »."""
    return VIDE if _vide(x) else f"{nombre(float(x) * 100, dec)}{ESPACE}%"


def variation(x, dec: int = 1) -> str:
    """Évolution en fraction, toujours signée : 0.421 → « +42,1 % »."""
    if _vide(x):
        return VIDE
    texte = pct(x, dec)
    return texte if texte.startswith(MOINS) or arrondi(float(x) * 100, dec) == 0 else "+" + texte


def ecart_points(x, dec: int = 1) -> str:
    """Écart entre deux taux, en points : 0.032 → « +3,2 pts »."""
    if _vide(x):
        return VIDE
    texte = nombre(float(x) * 100, dec)
    if not texte.startswith(MOINS) and arrondi(float(x) * 100, dec) != 0:
        texte = "+" + texte
    return f"{texte}{ESPACE}pts"


def date_fr(d) -> str:
    if _vide(d):
        return VIDE
    if isinstance(d, str):
        d = datetime.fromisoformat(d)
    return d.strftime("%d/%m/%Y")


def date_heure_fr(d) -> str:
    if _vide(d):
        return VIDE
    if isinstance(d, str):
        d = datetime.fromisoformat(d)
    if not isinstance(d, datetime):
        return date_fr(d)
    return f"{d:%d/%m/%Y} à {d.hour} h {d.minute:02d}" if d.minute else f"{d:%d/%m/%Y} à {d.hour} h"


def mois_annee(d: date) -> str:
    return f"{MOIS[d.month - 1]} {d.year}"


def duree(secondes) -> str:
    """112 → « 1 min 52 s » ; 3773 → « 1 h 02 min 53 s »."""
    if _vide(secondes):
        return VIDE
    s = int(round(float(secondes)))
    h, reste = divmod(s, 3600)
    m, s = divmod(reste, 60)
    if h:
        return f"{h} h {m:02d} min {s:02d} s"
    if m:
        return f"{m} min {s:02d} s"
    return f"{s} s"
