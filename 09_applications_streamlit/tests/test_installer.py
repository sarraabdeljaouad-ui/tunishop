"""Tests de l'installation des vues, sans SQL Server."""
import re
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("dotenv")
import installer as I  # noqa: E402

APP = Path(__file__).resolve().parents[1]
CODE = {f: f.read_text(encoding="utf-8") for d in ("commun", "back_office", "vue_360") for f in (APP / d).glob("*.py")}


def test_les_objets_des_scripts():
    assert len(I.objets("TuniShop_DWH")) == 58 and len(I.objets("TuniShop_ANALYTICS")) == 6
    assert I.objets("TuniShop_DWH")["fn_dashboard_kpi"] == ["debut", "fin"]
    assert I.objets("TuniShop_DWH")["v_commande_liste"] == []


def test_chaque_objet_lu_par_un_ecran_est_installe():
    connus = set(I.objets("TuniShop_DWH")) | set(I.objets("TuniShop_ANALYTICS"))
    for f, texte in CODE.items():
        for nom in re.findall(r"\bapp\.((?:v|fn)_[a-z0-9_]*[a-z0-9])\b(?!_?\*)", texte) + re.findall(r'["\'](fn_[a-z0-9_]+)["\']', texte):
            assert nom in connus, f"{f.name} lit app.{nom}"


def test_chaque_vue_courant_existe():
    script = (APP.parent / "07_analyses_ml" / "sql" / "02_vues_courant.sql").read_text(encoding="utf-8-sig")
    vues = set(re.findall(r"CREATE OR ALTER VIEW courant\.(\w+)", script))
    lus = set()
    for texte in [*CODE.values(), I.script("TuniShop_DWH"), I.script("TuniShop_ANALYTICS")]:
        lus |= set(re.findall(r"\bcourant\.(v_[a-z0-9_]*[a-z0-9])\b", texte))
    assert len(lus) > 15 and lus <= vues, lus - vues


def test_le_code_ne_lit_plus_les_anciens_schemas():
    for texte in [*CODE.values(), I.script("TuniShop_DWH"), I.script("TuniShop_ANALYTICS")]:
        assert not re.search(r"\b(pbi|ana|ctl)\.\w", texte)


def test_schema_d_essai():
    t = I.adapter(I.script("TuniShop_DWH"), "_TEST")
    assert not re.search(r"\bapp\.(v|fn)_", t) and "app_TEST.fn_dashboard_kpi" in t and "CREATE SCHEMA app_TEST " in t
    assert t.count("app_TEST.") == len(re.findall(r"\bapp\.(?:v|fn)_", I.script("TuniShop_DWH")))


def test_chaque_objet_a_des_valeurs_d_exemple():
    for base in I.SCRIPTS:
        for nom, params in I.objets(base).items():
            for v in I.appels(nom, params):
                assert len(v) == len(params), nom


def test_ecarts_sans_tenir_compte_de_l_ordre():
    a = pd.DataFrame({"id": ["a", "b"], "segment_rfm_v1": ["x", None], "ca": [1.0, 2.0]})
    b = pd.DataFrame({"id": ["b", "a"], "segment_rfm": [None, "x"], "ca": [2.0, 1.0 + 1e-12]})
    assert I.ecarts(a, b) is None
    assert "ca : 1 valeur" in I.ecarts(a, b.assign(ca=[2.0, 1.5]))
    assert "lignes" in I.ecarts(a, b.head(1))


def test_deux_valeurs_absentes_sont_egales():
    from datetime import date
    from decimal import Decimal

    def t(v):
        return pd.DataFrame.from_records(list(enumerate(v)), columns=["id", "v"])

    for valeurs in ([None] * 3, ["a", None], [date(2025, 1, 1), None], [Decimal("1.5"), None], [1, None]):
        assert I.ecarts(t(valeurs), t(valeurs)) is None, valeurs
    assert I.ecarts(t(["a", None]), t(["a", "b"])) and I.ecarts(t([None, None]), t([None, 0]))
    assert I.ecarts(t([Decimal("1.5"), None]), t([Decimal("1.5"), Decimal("0")]))
    assert I.ecarts(t([date(2025, 1, 1), None]), t([date(2025, 1, 2), None]))


class FauxSql:
    def __init__(self, lignes):
        self.lignes = lignes

    def exec(self, requete, *params):
        return self.lignes


def test_a_retirer_garde_ce_qui_sert():
    sql = FauxSql([("analyse", "ml_suivi", "U"), ("ana", "ml_suivi", "U"), ("pbi", "v_x", "V"), ("courant", "v_photo", "V"),
                   ("app", "v_client_kpi", "V"), ("app", "v_client_rfm", "V")])
    assert I.a_retirer(sql, "TuniShop_ANALYTICS") == [("ana", "ml_suivi", "U"), ("pbi", "v_x", "V"), ("app", "v_client_rfm", "V")]
    entrepot = FauxSql([("ana", "x", "U"), ("dw", "dim_client", "U"), ("app", "v_client_segment_v1", "V")])
    assert I.a_retirer(entrepot, "TuniShop_DWH") == [("app", "v_client_segment_v1", "V")]


def test_lecteurs_restants_dans_toutes_les_bases():
    class Bases:
        def exec(self, requete, *params):
            if "sys.databases" in requete:
                return [("TuniShop_ANALYTICS",), ("TuniShop_DWH",)]
            assert "'TR'" in requete and "'C'" not in requete                      # les contraintes ne comptent pas
            if "[TuniShop_DWH]" in requete:
                assert params == ("TuniShop_ANALYTICS",)
                return [("app", "fn_x", "pbi", "v_x"), ("app", "fn_y", "courant", "v_photo")]
            return [("pbi", "v_x", "ana", "t"), ("app", "v_garde", "ana", "T")]

    listes = {"TuniShop_ANALYTICS": [("ana", "t", "U"), ("pbi", "v_x", "V")]}
    r = I.lecteurs_restants(Bases(), "TuniShop_ANALYTICS", listes)
    assert r == [("TuniShop_ANALYTICS.app", "v_garde", "ana", "T"), ("TuniShop_DWH.app", "fn_x", "pbi", "v_x")]
    listes["TuniShop_DWH"] = [("app", "fn_x", "IF")]                                 # retiré aussi : ne bloque plus
    assert I.lecteurs_restants(Bases(), "TuniShop_ANALYTICS", listes) == [("TuniShop_ANALYTICS.app", "v_garde", "ana", "T")]


def test_les_deux_vues_de_l_ancien_journal():
    sql = FauxSql([("audit", "v_publication_analytics", "V"), ("audit", "v_supervision_lots", "V"), ("audit", "execution_lot", "U")])
    assert I.a_retirer(sql, "TuniShop_ADMIN") == [("audit", "v_publication_analytics", "V")]


def test_commandes_dangereuses_exigent_un_suffixe():
    for c in ("comparer", "supprimer"):
        with pytest.raises(SystemExit):
            I.main([c])


def test_schemas_d_essai_du_requeteur():
    for base, fichier, sch in I.REQUETEUR:
        t = I.adapter_requeteur((APP / "sql" / fichier).read_text(encoding="utf-8-sig"), "_TEST")
        sans_commentaires = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
        assert f"CREATE SCHEMA {sch}_TEST " in t and not re.search(rf"\b{sch}\.", sans_commentaires), fichier
    assert set(I.vues_requeteur()) == set(I.FAITS_REQUETEUR)


def test_supprimer_l_essai_ne_touche_pas_au_vrai_requeteur():
    sql = FauxSql([("requeteur", "v_ventes", "V"), ("requeteur_TEST", "v_ventes", "V"), ("suivi_requeteur", "requete", "U"),
                   ("suivi_requeteur_TEST", "requete", "U"), ("app_TEST", "v_canal", "V")])
    assert {s for s, _, _ in I.a_retirer(sql, "TuniShop_DWH", "_TEST")} == {"app_TEST", "requeteur_TEST", "suivi_requeteur_TEST"}
    assert I.a_retirer(sql, "TuniShop_ADMIN") == []                 # « nettoyer » ne voit pas le requêteur
