# -*- coding: utf-8 -*-
"""Valeur client, prochain achat, recos par catégorie, test A/B (tunishop_analytics.valeur)."""
import numpy as np
import pandas as pd
import pytest

from tunishop_analytics import valeur

J = pd.Timestamp("2026-12-16")


def _cmd(lignes):
    """lignes : (client_sk, date, montant, aboutie)"""
    return pd.DataFrame(lignes, columns=["client_sk", "date", "montant_total_ttc", "est_aboutie"]).assign(
        date=lambda d: pd.to_datetime(d["date"]))


def test_valeur_formule_et_passe_seulement():
    c = _cmd([(1, "2026-03-01", 100, True), (1, "2026-09-01", 300, True), (1, "2026-12-20", 999, True),   # futur ignoré
              (2, "2025-06-01", 50, True), (2, "2026-11-01", 80, False)])                                 # annulée ignorée
    s = pd.DataFrame({"client_sk": [1, 2], "proba_churn": [0.25, 0.5]})
    v = valeur.valeur_clients(c, s, J).set_index("client_sk")
    assert v.loc[1, "commandes_12m"] == 2 and v.loc[1, "panier_moyen_ttc"] == 200
    assert v.loc[1, "valeur_12m_ttc"] == pytest.approx(2 * 200 * 0.75)
    # client 2 : aucune commande aboutie sur 12 mois -> 1 commande par an, panier de tout l'historique
    assert v.loc[2, "commandes_par_an"] == 1 and v.loc[2, "valeur_12m_ttc"] == pytest.approx(50 * 0.5)
    assert v.loc[1, "rang_valeur"] == 1


def test_prochain_achat_sources():
    c = _cmd([(1, "2026-01-01", 1, True), (1, "2026-02-01", 1, True), (1, "2026-03-03", 1, True),   # délais 31 et 30
              (2, "2026-10-01", 1, True), (2, "2026-11-01", 1, True),                                # 2 commandes : segment
              (3, "2026-12-01", 1, True)])                                                            # segment sans délai : global
    cl = pd.DataFrame({"client_sk": [1, 2, 3], "segment_rfm": ["Fidèles", "Fidèles", "Nouveaux"]})
    t = valeur.prochain_achat(c, cl, J).set_index("client_sk")
    assert t.loc[1, "source_delai"] == valeur.SOURCE_CLIENT and t.loc[1, "delai_retenu_j"] == 30.5
    assert t.loc[2, "source_delai"] == valeur.SOURCE_SEGMENT and t.loc[2, "delai_retenu_j"] == 30.5
    assert t.loc[3, "source_delai"] == valeur.SOURCE_GLOBAL
    assert t.loc[1, "statut"] == "date dépassée"          # 03/03 + 30 jours < 16/12
    assert t.loc[3, "date_prochain_achat"] == pd.Timestamp("2026-12-01") + pd.Timedelta(days=30)


def test_controle_prochain_achat():
    c = _cmd([(1, "2026-01-01", 1, True), (1, "2026-01-20", 1, True)])
    prev = pd.DataFrame({"client_sk": [1], "date_prochain_achat": [pd.Timestamp("2026-01-10")]})
    t = valeur.controle_prochain_achat(c, prev, pd.Timestamp("2026-01-05"), 60)
    assert t.loc[0, "ecart_j"] == 10 and bool(t.loc[0, "a_rachete"])


def _lignes():
    l = []
    for prod, q in (("P1", 10), ("P2", 8), ("P3", 6), ("P4", 1)):
        l.append(("C1", prod, "A", "2026-12-01", q, True))
    l.append(("C2", "P9", "B", "2026-12-01", 5, True))
    l.append(("C3", "P5", "A", "2026-01-01", 99, True))           # hors fenêtre de 90 jours
    return pd.DataFrame(l, columns=["commande_id", "produit_id", "categorie", "date", "quantite", "est_aboutie"]).assign(
        date=lambda d: pd.to_datetime(d["date"]))


def test_recos_categorie():
    r = valeur.recos_categorie(_lignes(), en_stock={"P1", "P2", "P3", "P5", "P9"}, date_calcul=J, n=2)
    p1 = r[r["produit_id"] == "P1"].sort_values("rang")
    assert list(p1["produit_reco_id"]) == ["P2", "P3"]                 # jamais lui-même, P4 hors stock
    assert list(r[r["produit_id"] == "P3"]["produit_reco_id"]) == ["P1", "P2"]
    assert "P5" not in set(r["produit_reco_id"])                       # vendu hors fenêtre
    assert r[r["produit_id"] == "P9"].empty                            # seul de sa catégorie


def test_controle_recos():
    l = _lignes()
    r = valeur.recos_categorie(l, None, J, n=2)
    m = valeur.controle_recos(l, r, "2026-11-01", "2026-12-16")
    assert m["paires"] == 12 and 0 < m["taux_reco"] <= 1 and m["taux_hasard"] == pytest.approx(2 / 3)


def test_taille_echantillon_et_test():
    n = valeur.taille_echantillon(0.30, 0.10)
    assert 3_500 < n < 4_000                         # ordre de grandeur classique pour 30 % -> 33 %
    r = valeur.test_deux_proportions(300, 1000, 360, 1000)
    assert r["significatif"] and r["ic_bas"] > 0 and r["effet_relatif"] == pytest.approx(0.2)
    assert not valeur.test_deux_proportions(300, 1000, 305, 1000)["significatif"]


def test_simulation_effet_declare():
    rng = np.random.default_rng(1)
    succes = pd.Series(rng.random(200_000) < 0.3)
    t = valeur.simuler_ab(pd.Series(range(200_000)), succes, 0.10, graine=7)
    taux = t.groupby("groupe")["succes"].mean()
    assert taux["B"] / taux["A"] - 1 == pytest.approx(0.10, abs=0.02)
    assert (t.loc[t["groupe"] == "A", "succes"] == t.loc[t["groupe"] == "A", "succes_reel"]).all()   # A non modifié
    t0 = valeur.simuler_ab(pd.Series(range(1000)), succes[:1000], 0.0, graine=7)
    assert (t0["succes"] == t0["succes_reel"]).all()


def test_puissance_empirique():
    n = valeur.taille_echantillon(0.30, 0.10)
    assert valeur.puissance_empirique(n, 0.30, 0.10, repetitions=400) == pytest.approx(0.8, abs=0.07)


def test_recos_sans_sous_categorie():
    l = _lignes().assign(sous_categorie=lambda d: d["produit_id"].map(
        {"P1": "chargeur", "P2": "chargeur", "P3": "coque", "P4": "coque", "P5": "coque", "P9": "x"}))
    r = valeur.recos_categorie(l, None, J, n=2, sans_sous_categorie=True)
    assert list(r[r["produit_id"] == "P1"].sort_values("rang")["produit_reco_id"]) == ["P3", "P4"]   # pas P2 (chargeur)
    assert list(r[r["produit_id"] == "P3"].sort_values("rang")["produit_reco_id"]) == ["P1", "P2"]   # pas P4 (coque)
    # la règle d'origine ne change pas
    assert list(valeur.recos_categorie(l, None, J, n=2).query("produit_id == 'P1'")["produit_reco_id"]) == ["P2", "P3"]
