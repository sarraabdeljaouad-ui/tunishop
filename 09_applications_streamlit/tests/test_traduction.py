"""Traduction du T-SQL vers PostgreSQL et mode démo, sans base de données."""
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

from commun import actions, config, donnees
from commun import traduction as T

RACINE = Path(__file__).resolve().parents[2]
SCRIPTS = [("bi", "05_entrepot_dwh/sql/01_creer_entrepot.sql", 25), ("courant", "07_analyses_ml/sql/02_vues_courant.sql", 31),
           ("app", "09_applications_streamlit/sql/01_vues_entrepot.sql", 58),
           ("app", "09_applications_streamlit/sql/02_vues_360.sql", 6)]


@pytest.mark.parametrize("schema, fichier, attendus", SCRIPTS)
def test_chaque_objet_se_traduit(schema, fichier, attendus):
    objets = T.objets((RACINE / fichier).read_text(encoding="utf-8-sig"), schema)
    assert len(objets) == attendus
    for nom, (_, corps) in objets.items():
        sql = T.traduire(corps)
        assert "TuniShop_" not in sql and " analyse." not in sql and "@" not in sql, nom


def test_parametres_gardent_leur_place():
    """TOP (?) passe à la fin de la requête : sans nom, les paramètres seraient inversés."""
    sql = T.traduire("SELECT TOP (?) a FROM dbo.t WHERE b = ? ORDER BY a DESC")
    assert "b = %(p1)s" in sql and "LIMIT %(p0)s" in sql
    assert T.parametres((5, "x")) == {"p0": 5, "p1": "x"}


def test_point_d_interrogation_et_pourcentage_dans_un_texte():
    assert "'100 %% ?'" in T.traduire("SELECT N'100 % ?' AS z FROM t WHERE a = ?")


@pytest.mark.parametrize("tsql, attendu", [
    ("SELECT N'a' + b + N'c' FROM t", "'a' || b || 'c'"),
    ("SELECT a + 1 FROM t", "a + 1"),
    ("SELECT a FROM t WHERE b LIKE N'n%'", "ILIKE"),
    ("SELECT a FROM t WHERE b NOT LIKE N'n%'", "b NOT ILIKE"),
    ("SELECT CAST(a AS FLOAT) FROM t", "DOUBLE PRECISION"),
    ("SELECT CAST(a AS BIT) FROM t", "SMALLINT"),
    ("SELECT a FROM TuniShop_ANALYTICS.analyse.t", "resultats.t"),
    ("SELECT DATEDIFF(DAY, a, b) FROM t", "CAST(b AS TIMESTAMP) AS DATE) - "),
])
def test_regles(tsql, attendu):
    assert attendu in T.traduire(tsql)


def test_datediff_non_prevu_refuse():
    with pytest.raises(ValueError):
        T.traduire("SELECT DATEDIFF(MINUTE, a, b) FROM t")


def test_noms_de_colonnes_d_origine():
    connus = {"courant.v_x": ["perte_AUC", "Mode"]}
    assert T.noms_origine("SELECT * FROM courant.v_x", ["cle", "perte_auc", "mode"], connus) == ["cle", "perte_AUC", "Mode"]
    assert T.noms_origine("SELECT v AS AUC, CAST(d AS DATE) AS date FROM t", ["auc", "date"], {}) == ["AUC", "date"]
    assert T.noms_origine("SELECT mode FROM t", ["mode"], connus) == ["mode"]


def test_type_inconnu_refuse():
    assert T.type_postgres("decimal", 18, 3) == "numeric(18,3)"
    with pytest.raises(ValueError):
        T.type_postgres("geography")


def test_demo_sans_action_et_en_lecture(monkeypatch):
    monkeypatch.setattr(config, "DEMO", True)
    monkeypatch.delenv("TUNISHOP_SANS_ACTIONS", raising=False)
    assert actions._demarrer.__wrapped__() == (False, "démo en lecture seule")
    with pytest.raises(donnees.LectureSeuleErreur):
        donnees.lire.__wrapped__("DELETE FROM dw.fact_ventes")


def test_ordre_fixe_sans_tri_final():
    df = pd.DataFrame({"id": ["b", "a", None], "v": [Decimal("10"), Decimal("9"), None]})
    assert list(donnees.ordonner("SELECT id, v FROM t", df)["id"][1:]) == ["a", "b"]
    # un tri entre parenthèses ne trie pas le résultat, un tri final est respecté
    assert list(donnees.ordonner("SELECT ROW_NUMBER() OVER (ORDER BY v) FROM t", df)["id"][1:]) == ["a", "b"]
    assert list(donnees.ordonner("SELECT id, v FROM t ORDER BY v DESC", df)["id"][:2]) == ["b", "a"]
    nombres = pd.DataFrame({"n": [Decimal("10"), 9, None]})
    assert list(donnees.ordonner("SELECT n FROM t", nombres)["n"][:2]) == [9, 10]


def test_dossiers_ignores_dans_la_comparaison():
    import fumee
    assert fumee.DOSSIER.sub("", r"60 % | D:\Journaux\nuit.log | 2 | …\x.log") == "60 % | nuit.log | 2 | x.log"
