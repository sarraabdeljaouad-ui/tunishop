"""photo.py donne la photo des vues courant, et la photo de référence si la vue manque ou ne répond pas."""
from datetime import date

import pandas as pd

from commun import donnees
from commun import photo


def test_photo_des_vues_courant(monkeypatch):
    monkeypatch.setattr(donnees, "lire", lambda *a, **k: pd.DataFrame([{
        "date_photo": date(2026, 12, 16), "source": "photo du 16/12/2026", "date_rfm": date(2026, 9, 30),
        "derniere_annee_tm": 2026}]))
    p = photo.lire()
    assert p["date"] == date(2026, 12, 16) and not p["est_repli"]
    assert photo.libelle() == "photo du 16/12/2026"
    assert photo.date_sql() == "'20261216'"
    assert photo.date_rfm_fr() == "30/09/2026" and p["annee_tm"] == 2026


def test_repli_si_la_vue_manque(monkeypatch):
    def erreur(*a, **k):
        raise RuntimeError("courant.v_photo absente")
    monkeypatch.setattr(donnees, "lire", erreur)
    p = photo.lire()
    assert p["est_repli"] and p["date"] == date(2025, 12, 31) and p["annee_tm"] == 2025
    assert photo.libelle() == "photo de référence du 31/12/2025"


def test_repli_si_analyse_vide(monkeypatch):
    monkeypatch.setattr(donnees, "lire", lambda *a, **k: pd.DataFrame([{
        "date_photo": None, "source": "photo de référence du 31/12/2025", "date_rfm": None, "derniere_annee_tm": None}]))
    assert photo.lire()["est_repli"]
