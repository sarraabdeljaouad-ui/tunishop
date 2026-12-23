"""
L'horloge de TuniShop : la seule façon de lire « maintenant ».

Toute la boutique appelle maintenant() au lieu de datetime.now().
En temps normal, c'est l'heure réelle de Tunis (heure locale, sans fuseau,
comme l'historique : USE_TZ = False).

La simulation de l'année 2026 fait tourner le même code à une
date choisie :

    with horloge_simulee(datetime(2026, 1, 1, 9, 30)):
        passer_commande(...)   # datée du 01/01/2026 à 9 h 30
"""
from contextlib import contextmanager
from datetime import date, datetime
from threading import local

_etat = local()


def maintenant() -> datetime:
    """Date et heure courantes de TuniShop (réelles ou simulées)."""
    simulee = getattr(_etat, "date_simulee", None)
    return simulee if simulee is not None else datetime.now().replace(microsecond=0)


def aujourd_hui() -> date:
    return maintenant().date()


@contextmanager
def horloge_simulee(moment: datetime):
    """Pendant le bloc `with`, maintenant() renvoie `moment`."""
    precedente = getattr(_etat, "date_simulee", None)
    _etat.date_simulee = moment.replace(microsecond=0)
    try:
        yield
    finally:
        _etat.date_simulee = precedente
