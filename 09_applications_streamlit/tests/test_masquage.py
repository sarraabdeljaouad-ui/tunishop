"""
Masquage et formats à la française, sur tous les écrans et toutes les fiches.

Chaque écran est ouvert avec le faux entrepôt ; tout ce qui s'affiche est relu. Le test échoue s'il trouve une donnée
personnelle en clair ou un format anglais.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import faux_dwh
from commun import navigation

APP = str(Path(__file__).resolve().parents[1] / "app.py")

from fumee import INTERDITS, nettoyer  # noqa: E402  (mêmes règles sur la vraie base)

FICHES = [("fiche_client", "CLI007402"), ("fiche_commande", "CMD0066073"), ("fiche_produit", "PRD0100"),
          ("fiche_fournisseur", "FRN026"), ("fiche_transporteur", "SahelLog")]
ECRANS = [(e.chemin, None) for e in navigation.ECRANS if not e.cle.startswith("fiche_")] + \
         [(navigation.par_cle(c).chemin, i) for c, i in FICHES]


@pytest.fixture(autouse=True)
def lecture_seule():
    """Module actions d'origine : test_fenetres.py en remplace des fonctions pour toute la session de tests."""
    import importlib

    from commun import actions
    importlib.reload(actions)


def textes(at: AppTest) -> list[str]:
    morceaux = [m.value for m in at.markdown] + [c.value for c in at.caption]
    morceaux += [str(getattr(m, "value", "")) + " " + str(getattr(m, "label", "")) for m in at.metric]
    for d in at.dataframe:
        v = d.value
        if isinstance(v, pd.DataFrame):
            morceaux.append(" | ".join(v.astype(str).agg(" | ".join, axis=1)))
            morceaux.append(" | ".join(map(str, v.columns)))
    return morceaux


@pytest.mark.parametrize("chemin, identifiant", ECRANS, ids=[c for c, _ in ECRANS])
def test_rien_en_clair_et_formats_francais(monkeypatch, chemin, identifiant):
    from commun import donnees
    monkeypatch.setattr(donnees, "lire", lambda requete, params=(), base="DWH": faux_dwh.reponse(requete, params, base))
    at = AppTest.from_file(APP, default_timeout=30)
    at.run()
    at.switch_page(chemin)
    if identifiant:
        at.query_params["id"] = identifiant
    at.run()
    assert not at.exception, at.exception
    trouve = []
    for t in map(nettoyer, textes(at)):
        for nom, motif in INTERDITS.items():
            for m in motif.finditer(t):
                trouve.append(f"{nom} : « {t[max(0, m.start() - 30):m.end() + 30]} »")
    assert not trouve, "\n".join(trouve[:15])


@pytest.mark.parametrize("nom, exemple", [("adresse e-mail", "écrire à recette62@test.tn"),
                                          ("téléphone tunisien", "tél. +216 98 123 456"),
                                          ("téléphone tunisien", "appeler le 98 123 456"),
                                          ("numéro de carte", "carte 4111 1111 1111 1111"),
                                          ("date au format anglais", "le 2026-01-02"),
                                          ("montant avec un point décimal", "12.500 DT"),
                                          ("valeur vide technique", "Motif : nan")])
def test_les_motifs_detectent_bien(nom, exemple):
    assert INTERDITS[nom].search(exemple)


@pytest.mark.parametrize("exemple", ["22 912,600 DT", "+216XXXXXXXX", "1 329 clients", "CMD0195473", "45,6 %", "16/12/2026",
                                     "version 2026.12.15.2337", "TR03"])
def test_pas_de_fausse_alerte(exemple):
    assert not any(m.search(exemple) for m in INTERDITS.values()), exemple


def test_script_de_fumee_avec_le_faux_dwh(monkeypatch, capsys):
    """fumee.py se lance sur la vraie base ; ici, sa mécanique est vérifiée avec le faux DWH."""
    from commun import donnees
    import fumee
    monkeypatch.setattr(donnees, "lire", lambda requete, params=(), base="DWH": faux_dwh.reponse(requete, params, base))
    monkeypatch.setattr(fumee, "FICHES", {"fiche_client": "CLI007402", "fiche_commande": "CMD0066073",
                                          "fiche_produit": "PRD0100", "fiche_fournisseur": "FRN026",
                                          "fiche_transporteur": "SahelLog"})
    code = fumee.main()
    sortie = capsys.readouterr().out
    assert "écrans sur" in sortie and "ERREUR" not in sortie, sortie
    # Seules zones attendues ici : Django n'est pas chargé pendant les tests (TUNISHOP_SANS_ACTIONS)
    illisibles = [r for r in sortie.splitlines() if r.startswith("ZONE ILLISIBLE")]
    assert {r.split()[-1] for r in illisibles} <= {"finance", "administration"}, sortie
    assert code == (1 if illisibles else 0)
