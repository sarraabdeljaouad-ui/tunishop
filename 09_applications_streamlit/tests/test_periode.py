from datetime import date

from commun import periode as P


def test_defaut_annee_a_date():
    liste = P.periodes(date(2026, 12, 17))
    p = liste[0]
    assert p.libelle == "2026 à date vs 2025" and p.a_date
    assert p.parametres() == (date(2026, 1, 1), date(2026, 12, 17), date(2025, 1, 1), date(2025, 12, 17))
    assert [x.libelle for x in liste[1:]] == ["Année 2025 vs 2024", "Année 2024 vs 2023"]


def test_annee_complete_sans_doublon():
    liste = P.periodes(date(2026, 12, 31))
    assert liste[0].libelle == "Année 2026 vs 2025" and not liste[0].a_date


def test_29_fevrier():
    assert P.meme_jour_annee_precedente(date(2028, 2, 29)) == date(2027, 2, 28)


def test_sous_titre():
    assert P.periodes(date(2026, 12, 17))[0].sous_titre() == \
        "Du 01/01/2026 au 17/12/2026, comparé à la même période de 2025"
