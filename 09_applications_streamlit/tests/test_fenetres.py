"""
Chaque fenêtre de confirmation s'affiche sans erreur (actions remplacées par des faux : aucune base, aucun Django).
Vérifie les widgets, pas les règles métier, testées côté Django.
"""
from streamlit.testing.v1 import AppTest

SCRIPT = '''
import datetime as dt
from decimal import Decimal
import pandas as pd
import streamlit as st
from commun import actions, fenetres as W

REF = {"transporteurs": {"TR01": "Aramex", "TR02": "TunExpress"}, "entrepots": {"ENT01": "Tunis"},
       "categories": {"CAT01": "Mode · Chaussures"}, "fournisseurs": {"FRN001": "Huilerie"},
       "motifs": {"changement_d_avis": "Changement d'avis", "colis_endommage": "Colis endommagé"},
       "modes": {"bon_achat": "Bon d'achat"}, "canaux": {"sms": "SMS"}, "objectifs": {"conversion": "Conversion"},
       "themes": {"permanent": "Permanent"}, "types_coupon": {"pourcentage": "Pourcentage"}, "roles": ["Finance"]}
ETAT = {"commande_id": "CMD1", "statut": "livree", "date_commande": dt.datetime(2026, 12, 1), "client": "Nour Ben Ali",
        "client_id": "CLI1", "ville": "Sousse", "gouvernorat": "Sousse", "adresse": None,
        "mode_paiement": "virement", "montant_total_ttc": Decimal("33.900"),
        "livraison": {"livraison_id": "LIV1", "statut": "livree", "transporteur_id": "TR02", "transporteur": "TunExpress",
                      "entrepot": "Tunis", "date_prevue": dt.date(2026, 12, 4), "date_expedition": None,
                      "date_livraison": None, "tentatives": 1, "poids_kg": 1, "cout_transport_ht": 7},
        "lignes": [{"ligne_id": "LIG1", "produit_id": "PRD1", "nom_produit": "Dattes", "quantite": 2,
                    "prix_unitaire_ttc": Decimal("13"), "taille": None, "retournable": 2}],
        "remboursements": [{"remboursement_id": "RMB1", "type": "retour", "motif": "colis_endommage", "ligne_id": "LIG1",
                            "quantite": 1, "montant_ttc": Decimal("13"), "statut": "en_cours", "recu": False},
                           {"remboursement_id": "RMB2", "type": "annulation", "motif": "echec_livraison", "ligne_id": None,
                            "quantite": None, "montant_ttc": Decimal("33.9"), "statut": "en_cours", "recu": False}],
        "actions": list(W.ACTIONS_COMMANDE)}
actions.referentiel = lambda: REF
actions.etat_commande = lambda c: dict(ETAT, commande_id=c)
actions.peut = lambda d: True
actions.produits_du_fournisseur = lambda f: [{"produit_id": "PRD1", "nom_produit": "Huile", "cout_achat_unitaire_ht_actuel": Decimal("10")}]
actions.produit = lambda p: {"produit_id": p, "nom_produit": "Huile", "prix_catalogue_ttc_actuel": Decimal("20.000"),
                             "cout_achat_unitaire_ht_actuel": Decimal("10.000"), "taux_tva": 7, "statut_produit": "actif",
                             "fournisseur_id": "FRN001"}
actions.lire = lambda f, *a: ([{"commande_fournisseur_id": "CF1", "fournisseur": "Huilerie", "entrepot": "Tunis",
                                "date_commande": dt.datetime(2026, 12, 1), "livraison_prevue": dt.date(2026, 12, 20),
                                "montant_ht": 100, "lignes": [{"ligne_cf_id": "LCF1", "produit_id": "PRD1",
                                "nom_produit": "Huile", "quantite": 10}]}] if f == "commandes_achat_en_cours" else 5)
R = {"commandes": 3, "commandes_reconnues": 2, "ca_reconnu_ttc": "100.000", "rembourse_ttc": "0.000",
     "achats_ht": "50.000", "depenses_marketing_ht": "0.000", "valeur_stock_fin_ht": "900.000"}
actions.etat_clotures = lambda: {"prochain": dt.date(2026, 2, 1), "mois": [
    {"mois": dt.date(2026, 1, 1), "statut": "clos", "releve": R, "actuel": R, "ecarts": {}},
    {"mois": dt.date(2026, 2, 1), "statut": "ouvert", "releve": None, "actuel": R, "ecarts": {}}]}
DEM = {"demande_id": "DEM000001", "commande_id": "CMD1", "client_id": "CLI1", "motif": "Retard de livraison",
       "message": "Où est mon colis ?", "statut": "ouverte", "libelle_statut": "Ouverte",
       "date_demande": dt.datetime(2026, 12, 21, 21, 8), "reponse": None, "date_reponse": None, "nom_repondant": None}
actions.disponible = lambda: True
actions.agent = lambda: {"id": 1, "nom": "TuniShopV2", "superutilisateur": True, "droits": []}
actions.demandes = lambda commande_id=None, client_id=None: [DEM, dict(DEM, demande_id="DEM000002", statut="close",
                                                                        libelle_statut="Close")]
quelle = st.session_state.get("quelle", "commande")
prop = pd.DataFrame({"fournisseur_id": ["FRN001"], "produit_id": ["PRD1"], "nom_produit": ["Huile"], "quantite_proposee": [4]})
{"commande": lambda: W.fenetre_commande("CMD1"), "transporteur": lambda: W.fenetre_transporteur(["CMD1"]),
 "bons": lambda: W.fenetre_bons(["CMD1"]), "prevenir": lambda: W.fenetre_prevenir(["CMD1"], "Bonjour {commande}"),
 "achat": lambda: W.fenetre_achat("FRN001", {"PRD1": 3}), "propositions": lambda: W.fenetre_propositions(prop),
 "reception": W.fenetre_reception, "inventaire": lambda: W.fenetre_inventaire("PRD1"),
 "produit": W.fenetre_nouveau_produit, "modifier": lambda: W.fenetre_modifier_produit("PRD1"),
 "fournisseur": W.fenetre_nouveau_fournisseur, "campagne": W.fenetre_campagne,
 "note": lambda: W.fenetre_note("Segment", "agir_marketing", "creer_segment", "segment", "x", "Nom"),
 "inviter": W.fenetre_inviter, "cloture": W.fenetre_cloture,
 "demande": lambda: W.fenetre_demande(DEM), "demande_close": lambda: W.fenetre_demande(dict(DEM, statut="close")),
 "bloc_demandes": lambda: W.bloc_demandes("t", commande_id="CMD1", client_fiche="CLI9")}[quelle]()
'''

import pytest

FENETRES = ["commande", "transporteur", "bons", "prevenir", "achat", "propositions", "reception", "inventaire",
            "produit", "modifier", "fournisseur", "campagne", "note", "inviter", "cloture",
            "demande", "demande_close", "bloc_demandes"]


@pytest.mark.parametrize("quelle", FENETRES)
def test_fenetre_s_affiche(quelle):
    at = AppTest.from_string(SCRIPT, default_timeout=30)
    at.session_state["quelle"] = quelle
    at.run()
    assert not at.exception, at.exception


def test_chaque_action_de_commande_s_affiche():
    at = AppTest.from_string(SCRIPT, default_timeout=30)
    at.session_state["quelle"] = "commande"
    at.run()
    radio = at.radio[0]
    for option in radio.options:
        radio.set_value(option).run()
        assert not at.exception, (option, at.exception)
        radio = at.radio[0]
