"""Questions en français : taux de compréhension, refus nécessaires, écran. Sans base."""
import json
import re
from datetime import date
from pathlib import Path

import pytest

import faux_dwh  # noqa: F401
from commun import question as N
from commun import requeteur as Q
from commun import suivi_requeteur as S
from test_requeteur import base, bouton, ecran, titre  # noqa: F401

ICI = Path(__file__).resolve().parent
JOUR = date(2026, 12, 23)
VOCABULAIRE = N.vocabulaire(json.loads((ICI / "valeurs_question.json").read_text(encoding="utf-8")))


def lire(texte: str) -> N.Comprehension:
    return N.comprendre(texte, VOCABULAIRE, JOUR)


def juste(x: dict) -> bool:
    c = lire(x["question"]).choix
    if x["indicateurs"] is None or c is None:
        return c is None and x["indicateurs"] is None
    periode = [c.debut, c.fin] if c.periode == "perso" else c.periode
    attendue = "a-date" if x["periode"] == str(JOUR.year) else x["periode"]
    return ((c.indicateurs, c.axes, c.filtres, periode, c.comparer, c.annees)
             == (x["indicateurs"], x["axes"], x["filtres"], attendue, x["comparer"], x.get("annees", []))
            and x["visuel"] in (None, c.visuel))


@pytest.mark.parametrize("fichier, minimum", [("questions_reference.json", 1.0),       # a servi à régler le vocabulaire
                                              ("questions_parlees.json", 1.0),         # phrases de tous les jours, dont celles de l'essai du 25/12/2026
                                              ("questions_reserve.json", 0.95)])       # n'a jamais servi à le régler
def test_taux_de_comprehension(fichier, minimum):
    questions = json.loads((ICI / fichier).read_text(encoding="utf-8"))
    ratees = [x["question"] for x in questions if not juste(x)]
    assert 1 - len(ratees) / len(questions) >= minimum, ratees


@pytest.mark.parametrize("texte, raison", [
    ("commandes non livrées", "exclusion"), ("CA sauf Tunis", "exclusion"), ("CA par canal hors application mobile", "exclusion"),
    ("CA en janvier et mars 2026", "périodes séparées"), ("CA mars 2025 et 2024", "périodes séparées"), ("CA par semaine", "par mois"),
    ("CA hier", "par mois"), ("taux de retard inférieur à 10 %", "seuil"), ("ventes plus de 1000", "seuil"), ("retours à Tunis", "ne peut pas filtrer"),
    ("commandes payées par carte bancaire", "en partie"), ("marge des clients or", "ne peut pas filtrer"), ("CA du 31/02/2026", "n'existe pas"), ("marge 2022", "2023 à 2026"),
    ("couverture de stock", "KPI-23"), ("quantité vendue par produit", "aucun indicateur"), ("CA par ville en 2025", "par gouvernorat"), ("commandes par client", "Vue 360"),
    ("taux de retour et note moyenne par produit", "deux sujets"), ("taux de retour par motif", "n'est pas un axe"),
    ("pourquoi les clients partent", "causes"), ("les clients se plaignent", "en partie"), ("ventes 2021 et 2025", "2023 à 2026"), ("   ", "Écrire"), ("bonjour", "Aucun indicateur")])
def test_mieux_vaut_refuser_que_repondre_a_cote(texte, raison):
    r = lire(texte)
    assert r.choix is None and raison in r.refus


def test_ce_qui_manque_est_toujours_dit():
    r = lire("CA du black friday 2025")
    assert r.choix and r.inconnus == ["black", "friday"]
    assert "n'a pas servi" in lire("les clients sont contents ?").laisses[0]
    assert "impossible" in lire("panier moyen par canal en anneau").laisses[0]
    assert "Gouvernorat" in lire("CA par canal, par mois et par gouvernorat").laisses[0]
    assert ("Période", "2026 à date (non précisée)") in lire("panier moyen").compris


def test_fautes_corrigees_et_montrees():
    r = lire("panié moyen par cannal")
    assert r.corrections == [("panié", "panier"), ("cannal", "canal")] and r.choix.indicateurs == ["KPI-10"]


@pytest.mark.parametrize("texte, debut, fin", [
    ("CA en mars", "2026-03-01", "2026-03-31"), ("CA en janvier et février 2026", "2026-01-01", "2026-02-28"), ("CA de janvier à mars 2025", "2025-01-01", "2025-03-31"),
    ("CA T3 2025", "2025-07-01", "2025-09-30"), ("CA du dernier trimestre", "2026-07-01", "2026-09-30"), ("CA du mois dernier", "2026-11-01", "2026-11-30"),
    ("CA de décembre 2026", "2026-12-01", "2026-12-23"), ("CA des 30 derniers jours", "2026-11-24", "2026-12-23"), ("CA depuis mars 2025", "2025-03-01", "2026-12-23"),
    ("CA du 01/02/2026 au 15/02/2026", "2026-02-01", "2026-02-15")])
def test_periodes(texte, debut, fin):
    c = lire(texte).choix
    assert (c.debut, c.fin, c.axes) == (debut, fin, [])


def test_un_mot_francais_n_est_pas_une_faute():
    for texte in ("quel transporteur pose souci", "comment se porte Sfax", "ce produit revient", "les gens regardent"):
        assert lire(texte).corrections == [], texte


@pytest.mark.parametrize("texte, annees, axes, visuel", [
    ("chiffre d'affaires par année", ["2023", "2024", "2025", "2026"], [], "barres"), ("CA 2024, 2025 et 2026 par mois", ["2024", "2025", "2026"], ["mois"], "courbe"),
    ("CA 2025 vs 2023 par canal", ["2023", "2025"], ["canal"], "barres"), ("marge de 2023 à 2025", ["2023", "2024", "2025"], [], "barres"),
    ("CA par année et par mois", ["2023", "2024", "2025", "2026"], ["mois"], "courbe"), ("commandes par trimestre en 2024 et 2025", ["2024", "2025"], ["trimestre"], "courbe")])
def test_plusieurs_annees(texte, annees, axes, visuel):
    c = lire(texte).choix
    assert (c.periode, c.annees, c.axes, c.visuel, c.comparer) == ("annees", annees, axes, visuel, False)


def test_un_meme_mot_plusieurs_sens():
    assert lire("dépense par canal").choix.axes == ["canal_media"] and lire("commandes par canal").choix.axes == ["canal"]
    assert lire("CA par univers").choix.indicateurs == ["KPI-07"] and lire("CA par canal").choix.indicateurs == ["KPI-04"]
    assert lire("retard par fournisseur").choix.indicateurs == ["KPI-25"] and lire("retard par transporteur").choix.indicateurs == ["KPI-42"]
    assert lire("CA Sfax vs Tunis").choix.axes == ["gouvernorat"]


def test_le_nom_exact_de_chaque_indicateur_est_compris():
    for s in Q.SUJETS.values():
        for i in s.indicateurs:
            r = lire(i.fiche["nom"])
            assert r.choix and r.choix.indicateurs == [i.code], (i.code, i.fiche["nom"], r)


def test_meme_question_meme_reponse():
    assert len({lire("marge par univers en 2025").choix.en_json() for _ in range(5)}) == 1


def test_aucun_mot_de_l_utilisateur_dans_le_sql():
    r = lire("CA '; DROP TABLE dw.dim_client; --")
    assert "DROP" not in Q.construire(r.choix, *Q.bornes(r.choix, JOUR))[0]


def test_sources_du_vocabulaire():
    for axe, sujet in N.SOURCES.items():
        assert axe in Q.axes_permis(sujet, [])
    assert set(N.SOURCES) | set(N.VALEURS_FIXES) | set(Q.TEMPS) == set(Q.AXES)


# ---------------------------------------------------------------- écran
def test_onglet_question(ecran, base, monkeypatch):  # noqa: F811
    journal = []
    monkeypatch.setattr(S, "journaliser", lambda *a, **k: journal.append(a) or True)
    at = ecran
    at.session_state["rq_onglet"] = "Question"
    at.run()
    assert not at.exception, at.exception
    at.text_input(key="rq_question").set_value("chifre d'affaires par mois en 2025").run()
    assert not at.exception, at.exception
    assert titre(at) == "#### CA reconnu TTC par mois · 2025" and any("Fautes corrigées" in c.value for c in at.caption)
    assert journal[-1][-2] == "chifre d'affaires par mois en 2025"
    bouton(at, "Barres").click().run()
    assert bouton(at, "Barres").proto.type == "primary"
    at.text_input(key="rq_question").set_value("CA du black friday").run()
    assert any("friday" in w.value and "n'en tient pas compte" in w.value for w in at.warning)
    at.text_input(key="rq_question").set_value("commandes non livrées").run()
    assert not at.exception and journal[-1][1] == "refusee" and not any(m.value.startswith("####") for m in at.markdown)
    at.button(key="rq_ex_0").click().run()
    at.button(key="rq_ajuster").click().run()
    assert not at.exception and at.session_state["rq_onglet"] == "Guidé" and titre(at) == "#### CA reconnu TTC par canal · 2025"


def test_colonnes_du_journal():
    sql = (ICI.parent / "sql" / "04_suivi_requeteur.sql").read_text(encoding="utf-8")
    for c in re.search(r"journal_execution \(([^)]*)\)", (ICI.parent / "commun" / "suivi_requeteur.py").read_text(encoding="utf-8").replace('"\n                "', ""))[1].split(","):
        assert re.search(rf"\b{c.strip()}\b", sql), c
