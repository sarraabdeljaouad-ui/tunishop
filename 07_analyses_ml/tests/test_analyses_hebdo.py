# -*- coding: utf-8 -*-
"""Règle du recalcul hebdomadaire (sans base)."""
import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commun"))
from analyses_hebdo import decision  # noqa: E402

D16, D23 = dt.date(2026, 12, 16), dt.date(2026, 12, 23)


def test_photo_a_jour_rien_a_faire():
    lancer, raison = decision(D16, D16)
    assert not lancer and raison.startswith("Rien à faire")


def test_donnees_nouvelles_recalcul():
    lancer, raison = decision(D23, D16)
    assert lancer and "7 jours" in raison


def test_sans_photo_premiere_photo():
    assert decision(D16, None)[0]


def test_forcer_et_dwh_illisible():
    assert decision(D16, D16, forcer=True)[0]
    assert not decision(None, D16, forcer=True)[0]


def test_chaine_de_nuit_en_cours_rien_lance():
    lancer, raison = decision(D23, D16, forcer=True, lot_en_cours=1071)
    assert not lancer and "1071" in raison
