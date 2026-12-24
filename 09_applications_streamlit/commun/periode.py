"""
Choix de période commun à tous les écrans.

Par défaut : l'année en cours jusqu'à la date des données, comparée à la même période de l'année précédente.
Les années complètes restent au choix.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date

from commun import format_fr as F

PREMIERE_ANNEE = 2023          # début de l'historique du dataset


@dataclass(frozen=True)
class Periode:
    cle: str
    libelle: str
    debut: date
    fin: date
    debut_n1: date
    fin_n1: date
    a_date: bool

    @property
    def annee(self) -> int:
        return self.fin.year

    @property
    def annee_n1(self) -> int:
        return self.fin_n1.year

    def sous_titre(self) -> str:
        if self.a_date:
            return (f"Du {F.date_fr(self.debut)} au {F.date_fr(self.fin)}, comparé à la même période "
                    f"de {self.annee_n1}")
        return f"Année {self.annee} comparée à {self.annee_n1}"

    def parametres(self) -> tuple[date, date, date, date]:
        """Ordre attendu par les requêtes : début, fin, début N-1, fin N-1."""
        return self.debut, self.fin, self.debut_n1, self.fin_n1


def meme_jour_annee_precedente(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:            # 29 février → 28 février
        return d.replace(year=d.year - 1, day=28)


def periodes(date_donnees: date) -> list[Periode]:
    """Période à date de l'année des données, puis chaque année complète, de la plus récente à 2024."""
    a = date_donnees.year
    liste = [Periode(cle=f"{a}-a-date", libelle=f"{a} à date vs {a - 1}",
                     debut=date(a, 1, 1), fin=date_donnees,
                     debut_n1=date(a - 1, 1, 1), fin_n1=meme_jour_annee_precedente(date_donnees),
                     a_date=True)]
    if date_donnees == date(a, 12, 31):          # année complète : pas de doublon « à date »
        liste = []
    for annee in range(a if date_donnees == date(a, 12, 31) else a - 1, PREMIERE_ANNEE, -1):
        liste.append(Periode(cle=str(annee), libelle=f"Année {annee} vs {annee - 1}",
                             debut=date(annee, 1, 1), fin=date(annee, 12, 31),
                             debut_n1=date(annee - 1, 1, 1), fin_n1=date(annee - 1, 12, 31),
                             a_date=False))
    return liste
