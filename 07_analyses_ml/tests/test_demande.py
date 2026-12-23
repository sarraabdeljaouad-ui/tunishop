# -*- coding: utf-8 -*-
"""Mois partiel de la photo écarté, demande « version 2 » avec une année précédente partielle."""
import numpy as np
import pandas as pd
import pytest

from tunishop_analytics import config, features, temporal_split


def _photo(monkeypatch, jour):
    monkeypatch.setenv("TUNISHOP_DATE_PHOTO", jour)
    monkeypatch.setattr(config, "_date_photo", None)


@pytest.mark.parametrize("jour,attendu", [("2026-12-16", "2026-11-01"), ("2026-11-30", "2026-11-01"),
                                          ("2026-12-31", "2026-12-01"), ("2027-01-03", "2026-12-01")])
def test_dernier_mois_complet(monkeypatch, jour, attendu):
    _photo(monkeypatch, jour)
    assert temporal_split.dernier_mois_complet() == pd.Timestamp(attendu)
    assert temporal_split.fin_mois_complets() == pd.Timestamp(attendu) + pd.offsets.MonthEnd(0)


def _produits_mois():
    """2 catégories x 2 produits, janvier 2024 à décembre 2026 ; quantité = 10 x catégorie + mois (+ 5 par an)."""
    lignes = []
    for (pid, cat, poids) in [("P1", "A", 1.0), ("P2", "A", 3.0), ("P3", "B", 2.0), ("P4", "B", 2.0)]:
        for m in pd.date_range("2024-01-01", "2026-12-01", freq="MS"):
            q = poids * (10 + m.month + 5 * (m.year - 2024))
            lignes.append({"produit_id": pid, "categorie": cat, "mois": m, "quantite": q, "en_rupture": 0})
    return pd.DataFrame(lignes)


def test_mois_partiel_ecarte(monkeypatch):
    _photo(monkeypatch, "2026-12-16")
    pm = _produits_mois()
    assert features.mois_complets(pm)["mois"].max() == pd.Timestamp("2026-11-01")
    d = features.dataset_demande(pm)
    assert d["mois"].max() == pd.Timestamp("2026-11-01")
    assert sorted(d["mois"].dt.year.unique()) == [2025, 2026]


def test_demande_annee_complete(monkeypatch):
    """Année précédente complète : calcul refait à la main (somme T4 / 3, total / 12)."""
    _photo(monkeypatch, "2026-12-16")
    pm = _produits_mois()
    d = features.dataset_demande(pm)
    lignes = d[d["mois"].dt.year == 2026]
    prevu = features.prevision_demande_v2(lignes, pm)
    prec = pm[pm["mois"].dt.year == 2025].assign(mois_num=lambda t: t["mois"].dt.month)
    cat_an = prec.groupby("categorie")["quantite"].sum()
    croissance = (prec[prec["mois_num"] >= 10].groupby("categorie")["quantite"].sum() / 3 / (cat_an / 12)).clip(0.8, 1.6)
    part = prec.groupby("produit_id")["quantite"].sum() / prec.groupby("produit_id")["categorie"].first().map(cat_an)
    cat_mois = prec.groupby(["categorie", "mois_num"])["quantite"].sum()
    attendu = [cat_mois[(c, m.month)] * croissance[c] * part[p] for c, m, p in zip(lignes["categorie"], lignes["mois"], lignes["produit_id"])]
    assert np.allclose(prevu.values, attendu)


def test_demande_v2_annee_partielle_complete_decembre(monkeypatch):
    """Prévoir 2027 avec 2026 arrêté en novembre : décembre vient de décembre 2025 x rapport 2026 / 2025."""
    _photo(monkeypatch, "2026-12-16")
    pm = _produits_mois()
    futur = pd.DataFrame([(p, c, m) for p, c in [("P1", "A"), ("P3", "B")] for m in pd.date_range("2027-01-01", periods=12, freq="MS")],
                         columns=["produit_id", "categorie", "mois"])
    futur["moy_categorie_annee_prec"] = 1.0
    prevu = features.prevision_demande_v2(futur, pm)
    assert prevu.notna().all() and (prevu > 0).all()
    p26 = pm[(pm["mois"].dt.year == 2026) & (pm["mois"].dt.month <= 11)]
    p25 = pm[pm["mois"].dt.year == 2025]
    for cat, pid in [("A", "P1"), ("B", "P3")]:
        rapport = p26[p26["categorie"] == cat]["quantite"].sum() / p25[(p25["categorie"] == cat) & (p25["mois"].dt.month <= 11)]["quantite"].sum()
        dec = p25[(p25["categorie"] == cat) & (p25["mois"].dt.month == 12)]["quantite"].sum() * rapport
        nov = p26[(p26["categorie"] == cat) & (p26["mois"].dt.month == 11)]["quantite"].sum()
        f = futur.index[(futur["produit_id"] == pid)]
        # même croissance et même part pour les deux mois : le rapport décembre / novembre est celui des bases
        assert prevu[f[11]] / prevu[f[10]] == pytest.approx(dec / nov)


def test_lignes_demande_futures(monkeypatch):
    """Lignes 2027 avec les variables du jeu de la demande ; décembre 2026 absent repris de 2025."""
    _photo(monkeypatch, "2026-12-16")
    pm = _produits_mois().assign(gamme_prix="moyenne", prix_catalogue_ttc=50.0)
    cal = pd.DataFrame({"mois": pd.date_range("2027-01-01", periods=12, freq="MS")})
    for c in features.CALENDRIER:
        cal[c] = 0.0
    f = features.lignes_demande_futures(pm, 2027, cal)
    assert len(f) == 4 * 12 and set(features.colonnes_ml("demande")) <= set(f.columns)
    assert f["meme_mois_annee_prec"].notna().all()
    p1 = f[f["produit_id"] == "P1"].set_index("mois_num")
    assert p1.loc[11, "meme_mois_annee_prec"] == pytest.approx(1.0 * (10 + 11 + 10))          # novembre 2026
    assert p1.loc[1, "mois_vendus_annee_prec"] == pytest.approx(12)                            # 11 mois ramenés à 12
    assert p1.loc[1, "moy_annee_prec"] == pytest.approx(np.mean([10 + m + 10 for m in range(1, 12)]))
