# -*- coding: utf-8 -*-
"""Chaque publication porte sa photo ; une nouvelle photo s'ajoute, sans rien effacer."""
import pandas as pd
import pytest

from tunishop_analytics import config


def _photo(monkeypatch, jour):
    monkeypatch.setenv("TUNISHOP_DATE_PHOTO", jour)
    monkeypatch.setattr(config, "_date_photo", None)


def _compter(pub, sql):
    return pub.ouvrir_connexion().execute(sql).fetchall()


def test_colonnes_photo_en_tete(base_test):
    base_test.publier(pd.DataFrame({"annee": [2025, 2026], "ca": [1.0, 2.0]}), "Q01_ventes_annuelles", index=False)
    cn = base_test.ouvrir_connexion()
    colonnes = [r[1] for r in cn.execute("PRAGMA analyse.table_info([eda_q01_ventes_annuelles])").fetchall()]
    assert colonnes[:2] == ["date_photo", "version"]
    assert _compter(base_test, "SELECT DISTINCT date_photo, version FROM analyse.eda_q01_ventes_annuelles") == \
        [("2026-12-16", "2026.12.22.1200")]


def test_deux_photos_cohabitent(base_test, monkeypatch):
    df = pd.DataFrame({"annee": [2025], "ca": [1.0]})
    _photo(monkeypatch, "2025-12-31")
    base_test.publier(df, "Q01_ventes_annuelles", index=False)
    _photo(monkeypatch, "2026-12-16")
    base_test.publier(pd.concat([df, df.assign(annee=2026)]), "Q01_ventes_annuelles", index=False)
    assert _compter(base_test, "SELECT date_photo, COUNT(*) FROM analyse.eda_q01_ventes_annuelles "
                               "GROUP BY date_photo ORDER BY date_photo") == [("2025-12-31", 1), ("2026-12-16", 2)]


def test_relancer_une_photo_ne_remplace_qu_elle(base_test, monkeypatch):
    _photo(monkeypatch, "2025-12-31")
    base_test.publier(pd.DataFrame({"annee": [2025], "ca": [1.0]}), "Q01_ventes_annuelles", index=False)
    _photo(monkeypatch, "2026-12-16")
    base_test.publier(pd.DataFrame({"annee": [2026, 2026], "ca": [5.0, 6.0]}), "Q01_ventes_annuelles", index=False)
    base_test.publier(pd.DataFrame({"annee": [2026], "ca": [7.0]}), "Q01_ventes_annuelles", index=False)
    assert _compter(base_test, "SELECT date_photo, COUNT(*) FROM analyse.eda_q01_ventes_annuelles "
                               "GROUP BY date_photo ORDER BY date_photo") == [("2025-12-31", 1), ("2026-12-16", 1)]


def test_colonne_neuve_ajoutee_sans_toucher_aux_autres_photos(base_test, monkeypatch):
    _photo(monkeypatch, "2025-12-31")
    base_test.publier(pd.DataFrame({"annee": [2025], "ca": [1.0]}), "Q01_ventes_annuelles", index=False)
    _photo(monkeypatch, "2026-12-16")
    base_test.publier(pd.DataFrame({"annee": [2026], "12": [0.5]}), "Q01_ventes_annuelles", index=False)
    assert _compter(base_test, "SELECT date_photo, annee, ca, [12] FROM analyse.eda_q01_ventes_annuelles ORDER BY annee") == \
        [("2025-12-31", 2025, 1.0, None), ("2026-12-16", 2026, None, 0.5)]


def test_type_elargi_ou_refus(base_test, monkeypatch):
    _photo(monkeypatch, "2025-12-31")
    base_test.publier(pd.DataFrame({"annee": [2025], "x": [1]}), "Q01_ventes_annuelles", index=False)
    _photo(monkeypatch, "2026-12-16")
    base_test.publier(pd.DataFrame({"annee": [2026], "x": [1.5]}), "Q01_ventes_annuelles", index=False)
    with pytest.raises(RuntimeError, match="autres photos"):
        base_test.publier(pd.DataFrame({"annee": [2026], "x": ["texte"]}), "Q01_ventes_annuelles", index=False)
    assert _compter(base_test, "SELECT date_photo, x FROM analyse.eda_q01_ventes_annuelles ORDER BY 1") == \
        [("2025-12-31", 1), ("2026-12-16", 1.5)]


def test_cle_avec_photo(base_test, monkeypatch):
    df = pd.DataFrame({"client_sk": [1, 2], "date_observation": pd.to_datetime(["2025-09-30"] * 2)})
    _photo(monkeypatch, "2025-12-31")
    base_test.publier(df, "segments_rfm", index=False)
    _photo(monkeypatch, "2026-12-16")
    assert base_test.publier(df, "segments_rfm", index=False) == 2     # mêmes clients, autre photo : accepté


def test_colonne_reservee_refusee(base_test):
    with pytest.raises(ValueError, match="réservée"):
        base_test.publier(pd.DataFrame({"date_photo": ["x"]}), "Q01_ventes_annuelles", index=False)   # « version » est renommée


def test_journal_porte_la_photo(base_test):
    base_test.publier(pd.DataFrame({"annee": [2026]}), "Q01_ventes_annuelles", index=False)
    assert _compter(base_test, "SELECT table_sql, date_photo, version FROM analyse.journal_publication") == \
        [("analyse.eda_q01_ventes_annuelles", "2026-12-16", "2026.12.22.1200")]


def test_version_commune_a_l_execution(monkeypatch):
    monkeypatch.delenv("TUNISHOP_VERSION", raising=False)
    v = config.version_execution()
    assert v == config.version_execution() and len(v) == 15


def test_photo_du_jour_sans_cible(monkeypatch):
    """La photo du jour est prise à la date de photo, avec une cible churn vide."""
    import numpy as np
    from tunishop_analytics import features
    _photo(monkeypatch, "2026-12-16")
    vus = {}

    def faux(p, date_obs):
        vus["date"] = date_obs
        return pd.DataFrame({"client_sk": [1, 2], "date_observation": [date_obs] * 2, "churn": [0, 1]})

    monkeypatch.setattr(features, "features_clients", faux)
    t = features.photo_du_jour({})
    assert vus["date"] == config.date_photo() == pd.Timestamp("2026-12-16")
    assert t["churn"].isna().all() and (t["periode"] == "photo").all()
    assert np.array_equal(t["client_sk"], [1, 2])


def test_colonne_version_des_resultats_renommee(base_test):
    """La colonne « version » d'un résultat (ML02_choix_alpha, registre) devient version_modele."""
    base_test.publier(pd.DataFrame({"version": ["mois", "calendrier"], "alpha": [0.1, 0.3]}), "ML02_choix_alpha", index=False)
    cn = base_test.ouvrir_connexion()
    colonnes = [r[1] for r in cn.execute("PRAGMA analyse.table_info([ml02_choix_alpha])").fetchall()]
    assert colonnes[:2] == ["date_photo", "version"] and "version_modele" in colonnes
    assert _compter(base_test, "SELECT version_modele FROM analyse.ml02_choix_alpha ORDER BY alpha") == [("mois",), ("calendrier",)]
