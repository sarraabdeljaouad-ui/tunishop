"""Rejouer une photo : rien de ce qui est venu après elle n'est lu."""
from tunishop_analytics import chargement


def test_photo_rejouee(monkeypatch):
    monkeypatch.setenv("TUNISHOP_DATE_PHOTO", "2026-12-16")
    avec_alias = chargement.a_la_photo("SELECT COUNT(*) FROM bi.v_fact_commandes c JOIN bi.v_dim_date d ON d.date_sk = c.date_commande_sk")
    assert "(SELECT * FROM bi.v_fact_commandes WHERE date_commande_sk <= 20261216) c JOIN bi.v_dim_date d" in avec_alias
    sans_alias = chargement.a_la_photo("SELECT * FROM bi.[v_dim_client] WHERE client_sk > 0")
    assert sans_alias == "SELECT * FROM (SELECT * FROM bi.v_dim_client WHERE date_inscription <= '2026-12-16') AS vue_1 WHERE client_sk > 0"
    assert chargement.a_la_photo("SELECT 1 FROM bi.v_fact_avis").endswith("AS vue_1")


def test_sans_photo_imposee_rien_ne_change(monkeypatch):
    monkeypatch.delenv("TUNISHOP_DATE_PHOTO", raising=False)
    assert chargement.a_la_photo("SELECT 1 FROM bi.v_fact_avis") == "SELECT 1 FROM bi.v_fact_avis"


def test_ordre_des_lignes_garanti():
    import pandas as pd
    cle = pd.DataFrame({"id": ["b", "a"], "x": [1, 2]})
    assert chargement.ranger(cle)["id"].tolist() == ["a", "b"]
    sans_cle = pd.DataFrame({"jour": [1, 1], "x": [2, 1]})
    assert chargement.ranger(sans_cle)["x"].tolist() == [1, 2]
