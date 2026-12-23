# -*- coding: utf-8 -*-
"""Contrôles C02 à C07 sur la photo 2026 (sans SQL Server)."""
import pandas as pd

from tunishop_analytics import validation


def test_inventaire_dimension_fixe_et_vue_qui_grandit():
    inv = pd.DataFrame({"vue": ["bi.v_dim_produit", "bi.v_dim_produit", "bi.v_fact_commandes", "bi.v_fact_commandes"],
                        "lignes": [1603, 1604, 106180, 60000]})
    t = validation.controle_inventaire(inv)
    assert list(t["statut"]) == ["OK", "ÉCART", "OK", "ÉCART"]
    assert t.loc[2, "lignes_ajoutees"] == 106180 - 66268


def test_coherence_coupee_au_31_12_2025(monkeypatch):
    monkeypatch.setattr(validation, "VALEURS_VALIDEES", {"Commandes": 2, "CA reconnu TTC (DT)": 30.0})
    cmd = pd.DataFrame({"commande_id": ["A", "B", "C"], "date_commande_sk": [20250101, 20251231, 20260105],
                        "est_aboutie": [True, True, True], "montant_total_ttc": [10.0, 20.0, 5.0],
                        "client_sk": [1, 2, 3]})
    p = {"cmd": cmd, "lig": pd.DataFrame({"date_commande_sk": []}), "liv": pd.DataFrame({"commande_id": []})}
    t = validation.verifier_coherence(p, avec_sql=False).set_index("indicateur")
    assert t.loc["Commandes", "python_historique"] == 2 and t.loc["Commandes", "python_annee_photo"] == 1
    assert t.loc["CA reconnu TTC (DT)", "ecart_historique"] == 0
    assert set(t["statut"]) == {"OK"}


def test_ecart_ca_explique_par_les_commandes_livrees_en_2026():
    coherence = pd.DataFrame([{"controle": "C06", "indicateur": "CA reconnu TTC (DT)", "ecart_historique": 20.0,
                               "statut": "ÉCART"},
                              {"controle": "C07", "indicateur": "Clients", "ecart_historique": 1.0, "statut": "ÉCART"}])
    cmd = pd.DataFrame({"date_commande_sk": [20251230, 20251231, 20250101], "est_aboutie": [True, True, True],
                        "date_livraison_sk": [20260102, 20251231, 20250103], "montant_total_ttc": [20.0, 5.0, 7.0],
                        "client_sk": [1, 2, 3]})
    t = validation.expliquer_ecarts(coherence, {"cmd": cmd}, avec_sql=False)
    assert list(t["statut"]) == ["ÉCART EXPLIQUÉ", "ÉCART EXPLIQUÉ"]
    assert t.loc[0, "explication"].startswith("1 commandes")


def test_ecart_ca_non_explique_reste_en_ecart():
    coherence = pd.DataFrame([{"controle": "C06", "indicateur": "CA", "ecart_historique": 99.0, "statut": "ÉCART"}])
    cmd = pd.DataFrame({"date_commande_sk": [20251230], "est_aboutie": [True], "date_livraison_sk": [20260102],
                        "montant_total_ttc": [20.0], "client_sk": [1]})
    t = validation.expliquer_ecarts(coherence, {"cmd": cmd}, avec_sql=False)
    assert t.loc[0, "statut"] == "ÉCART" and t.loc[0, "explication"].startswith("non expliqué")
