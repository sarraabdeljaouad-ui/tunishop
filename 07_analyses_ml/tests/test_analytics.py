"""Comparaison de deux versions d'une même table."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commun"))
import analytics  # noqa: E402

A = pd.DataFrame({"cle": ["b", "a", "c"], "x": [1.0, 2.0, None], "texte": ["u", None, "w"]})


def test_ordre_des_lignes_sans_effet():
    assert analytics.comparer_tables(A, A.iloc[::-1], 1e-6) == (0, [])


def test_ecart_vu_et_tolerance():
    b = A.assign(x=[1.0, 2.1, None])
    assert analytics.comparer_tables(A, b, 1e-6) == (1, ["x"])
    assert analytics.comparer_tables(A, A.assign(x=[1.0 + 1e-9, 2.0, None]), 1e-6)[0] == 0


def test_nombre_de_lignes():
    assert analytics.comparer_tables(A, A.head(1), 1e-6) == (2, ["nombre de lignes"])


def test_supprimer_refuse_la_base_reelle():
    import pytest
    with pytest.raises(SystemExit):
        analytics.main(["supprimer"])
