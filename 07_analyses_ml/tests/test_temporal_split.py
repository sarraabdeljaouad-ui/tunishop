# -*- coding: utf-8 -*-
"""Découpage dans le temps : aucune information de 2026 ne doit servir à l'apprentissage."""
import pandas as pd

from tunishop_analytics import config
from tunishop_analytics import temporal_split as ts


def _photo(monkeypatch, jour="2026-12-16"):
    monkeypatch.setenv("TUNISHOP_DATE_PHOTO", jour)
    monkeypatch.setattr(config, "_date_photo", None)


def test_fenetres_avenir_ne_debordent_pas(monkeypatch):
    # la cible churn (90 jours après la photo) d'une photo d'apprentissage reste en 2023-2025,
    # celle d'une photo de test reste avant la date de photo (16/12/2026)
    _photo(monkeypatch)
    assert (ts.verifier_dates_obs()["statut"] == "OK").all()


def test_dates_apprentissage_avant_test():
    assert ts.DATES_OBS_APPRENTISSAGE.max() < ts.DEBUT_TEST <= ts.DATES_OBS_TEST.min()


def test_periode_et_separer(monkeypatch):
    _photo(monkeypatch)
    df = pd.DataFrame({"d": pd.to_datetime(["2025-12-31", "2026-01-01", "2023-05-01", "2026-12-20"])})
    assert list(ts.periode(df["d"])) == ["apprentissage", "test", "apprentissage", "test"]
    app, test = ts.separer(df, "d")
    assert len(app) == 2 and len(test) == 1          # le 20/12/2026 est après la photo : ni l'un ni l'autre


def test_fin_des_donnees_est_la_photo(monkeypatch):
    _photo(monkeypatch)
    assert ts.FIN_DONNEES == pd.Timestamp("2026-12-16")
    assert ts.ANNEES_COMPLETES == [2023, 2024, 2025] and ts.ANNEE_TEST == 2026


def test_dates_test_2026():
    assert list(ts.DATES_OBS_TEST.strftime("%Y-%m-%d")) == ["2026-03-31", "2026-06-30"]
    assert len(ts.DATES_OBS_APPRENTISSAGE) == 10
