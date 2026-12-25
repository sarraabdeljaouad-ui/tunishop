"""
Chaîne complète d'une action sans SQL Server : Streamlit → actions.py → Django
(backoffice.journal) sur une base SQLite. Sauté si la boutique Django ou Django manquent.
"""
import os
import subprocess
import sys

import pytest

from commun import config

DJANGO = config.DOSSIER_DJANGO
pytestmark = pytest.mark.skipif(not (DJANGO / "manage.py").exists(), reason="boutique Django absente")


@pytest.fixture(scope="module")
def django_sqlite(tmp_path_factory):
    pytest.importorskip("django")
    base = tmp_path_factory.mktemp("bo") / "actions.sqlite3"
    env = dict(os.environ, TUNISHOP_SQLITE=str(base), DJANGO_SETTINGS_MODULE="tunishop.settings_test")
    subprocess.run([sys.executable, "manage.py", "migrate", "--verbosity", "0"], cwd=DJANGO, env=env, check=True)
    subprocess.run([sys.executable, "manage.py", "creer_roles", "--verbosity", "0"], cwd=DJANGO, env=env,
                   check=True, capture_output=True)
    os.environ.pop("TUNISHOP_SANS_ACTIONS", None)
    os.environ["TUNISHOP_SQLITE"] = str(base)
    os.environ["DJANGO_SETTINGS_MODULE"] = "tunishop.settings_test"
    from commun import actions
    actions._demarrer.clear()
    assert actions.disponible(), actions.raison_indisponible()
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group
    u = get_user_model().objects.create_user("vendeuse", password="secret-de-test")
    u.groups.add(Group.objects.get(name="Ventes et marketing"))
    d = get_user_model().objects.create_user("directeur", password="secret-de-test")
    d.groups.add(Group.objects.get(name="Direction"))
    yield actions
    os.environ["TUNISHOP_SANS_ACTIONS"] = "1"
    actions._demarrer.clear()


def test_connexion_et_droits(django_sqlite):
    a = django_sqlite
    assert a.connecter("vendeuse", "mauvais") == "Nom d'utilisateur ou mot de passe incorrect."
    assert a.connecter("vendeuse", "secret-de-test") is None
    assert a.peut("agir_ventes") and not a.peut("agir_finance")
    assert "secret-de-test" not in str(dict(__import__("streamlit").session_state))
    a.deconnecter()
    assert a.agent() is None


def test_prevenir_client_ecrit_au_journal(django_sqlite):
    a = django_sqlite
    a.connecter("vendeuse", "secret-de-test")
    statut, _ = a.prevenir_client("CMD0066073", "Votre colis arrive.")
    assert statut == "reussie"
    j = a.journal(5)
    assert j.iloc[0]["action"] == "prevenir_client" and j.iloc[0]["statut"] == "reussie"
    a.connecter("directeur", "secret-de-test")
    statut, message = a.prevenir_client("CMD0066073", "Essai")
    assert statut == "refusee" and "agir_ventes" in message
    assert a.journal(5).iloc[0]["statut"] == "refusee"


def test_lot2_refus_propre_sur_base_vide(django_sqlite):
    """Commande absente de la base des actions : refus métier journalisé, pas d'erreur brute."""
    a = django_sqlite
    a.connecter("vendeuse", "secret-de-test")
    assert a.etat_commande("CMD9999999") is None
    statut, message = a.demander_retour("CMD9999999", "LIG1", 1, "changement_d_avis", "bon_achat")
    assert statut == "refusee" and "n'existe pas" in message
    statut, message = a.expedier("CMD9999999")                 # droit logistique absent : refus avant tout
    assert statut == "refusee" and "agir_logistique" in message
    ref = a.referentiel()
    assert {"transporteurs", "entrepots", "motifs", "roles"} <= set(ref) and len(ref["roles"]) == 8


def test_lot2_note_et_invitation(django_sqlite):
    a = django_sqlite
    a.connecter("vendeuse", "secret-de-test")
    statut, _ = a.note_au_journal("agir_marketing", "creer_segment", "segment", "nouveau", "Segment", {"contenu": "x"})
    assert statut == "reussie"
    statut, _, mot = a.inviter_utilisateur("stagiaire", "Finance")
    assert statut == "refusee" and mot is None                 # inviter : droit « administrer »
    from django.contrib.auth import get_user_model
    get_user_model().objects.create_superuser("admin_test", password="secret-de-test")
    a.connecter("admin_test", "secret-de-test")
    statut, _, mot = a.inviter_utilisateur("stagiaire", "Finance")
    assert statut == "reussie" and mot
    assert mot not in a.journal(1).to_string()


def test_bons_sans_donnees_personnelles():
    from commun import bons
    from datetime import datetime
    e = {"commande_id": "CMD1", "date_commande": datetime(2026, 12, 19), "client": "Nour Ben Ali", "client_id": "CLI1",
         "adresse": None, "ville": "Sousse", "gouvernorat": "Sousse", "mode_paiement": "paiement_a_la_livraison",
         "montant_total_ttc": 33.9, "livraison": None,
         "lignes": [{"produit_id": "PRD1", "nom_produit": "Dattes <b>", "quantite": 1, "taille": None}]}
    h = bons.html_bons([e, e])
    assert h.count('class="bon"') == 2 and "Dattes &lt;b&gt;" in h and "@" not in h
