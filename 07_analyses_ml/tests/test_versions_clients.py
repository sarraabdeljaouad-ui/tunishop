# -*- coding: utf-8 -*-
"""Un client à deux versions ne compte qu'une fois (sans base)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commun"))
from tunishop_analytics.chargement import unifier_versions_clients  # noqa: E402


def _vues():
    dim = pd.DataFrame({"client_sk": [-1, 10, 11, 20], "client_id": ["?", "CLI016001", "CLI016001", "CLI000002"],
                        "est_courant": [True, False, True, True]})
    cmd = pd.DataFrame({"commande_id": ["C1", "C2", "C3", "C4"], "client_sk": [10, 11, 20, -1]})
    avis = pd.DataFrame({"avis_id": ["A1"], "client_sk": [10]})
    return {"dim_client": dim, "fact_commandes": cmd, "fact_avis": avis, "dim_date": pd.DataFrame({"date_sk": [1]})}


def test_anciennes_versions_rattachees_a_la_courante():
    v = unifier_versions_clients(_vues())
    assert v["fact_commandes"]["client_sk"].tolist() == [11, 11, 20, -1]
    assert v["fact_avis"]["client_sk"].tolist() == [11]
    assert v["fact_commandes"].groupby("client_sk").ngroups == 3          # CLI016001 une seule fois (+ CLI000002, -1)


def test_dim_client_inchangee_et_membre_inconnu_garde():
    v = unifier_versions_clients(_vues())
    assert v["dim_client"]["client_sk"].tolist() == [-1, 10, 11, 20]
    assert -1 in v["fact_commandes"]["client_sk"].tolist()


def test_sans_version_courante_rien_ne_change():
    vues = _vues()
    vues["dim_client"]["est_courant"] = [True, False, False, True]
    assert unifier_versions_clients(vues)["fact_commandes"]["client_sk"].tolist() == [10, 11, 20, -1]
