"""
Tests : la campagne d'origine d'une visite (attribution au dernier clic).
Lancés avec : python manage.py test boutique
"""
from datetime import date, datetime
from decimal import Decimal

from django.urls import reverse

from clients.models import Client
from commandes.models import Commande
from evenements.models import Evenement
from marketing.models import Campagne
from tunishop.horloge import horloge_simulee

from .models import CompteurIdentifiant
from django.test import TestCase

from referentiel.models import Gouvernorat

from .tests_commande import MOMENT, BaseCommande
from .tests_comptes import MDP


def campagnes():
    Campagne.objects.create(campagne_id="CMP0153", nom_campagne="Soldes 2026 - Facebook Ads", canal="facebook_ads",
                            objectif="acquisition", theme="soldes", date_debut=date(2026, 12, 1),
                            date_fin=date(2026, 12, 20), budget_ht=Decimal("1000"))
    Campagne.objects.create(campagne_id="CMP0150", nom_campagne="Été 2025 - Google Ads", canal="google_ads",
                            objectif="conversion", theme="ete", date_debut=date(2025, 6, 20),
                            date_fin=date(2025, 7, 30), budget_ht=Decimal("1000"))


class AttributionCommandeTests(BaseCommande):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        campagnes()

    def test_commande_attribuee_a_la_campagne_cliquee(self):
        with horloge_simulee(MOMENT):
            self.client.get("/", {"campagne": "cmp0153"})            # la casse ne compte pas
        self.assertEqual(self.client.session["campagne"], "CMP0153")
        vue = Evenement.objects.filter(type_evenement="page_vue").latest("evenement_id")
        self.assertEqual(vue.details, {"page": "accueil", "campagne": "CMP0153"})
        self.remplir_panier(1)
        self.commander()
        self.assertEqual(Commande.objects.get().campagne_id, "CMP0153")

    def test_campagne_terminee_ou_inconnue_ignoree(self):
        with horloge_simulee(MOMENT):
            self.client.get("/", {"campagne": "CMP0150"})
            self.client.get("/", {"campagne": "CMP9999"})
        self.assertNotIn("campagne", self.client.session)
        self.remplir_panier(1)
        self.commander()
        self.assertIsNone(Commande.objects.get().campagne_id)

    def test_campagne_finie_avant_la_commande(self):
        with horloge_simulee(datetime(2026, 12, 20, 23, 50)):
            self.client.get("/", {"campagne": "CMP0153"})
        self.remplir_panier(1)
        with horloge_simulee(datetime(2026, 12, 21, 0, 10)):           # le lendemain, elle est terminée
            self.client.get(reverse("boutique:commande"))
            self.client.post(reverse("boutique:commande"), {
                "adresse": self.adresse.adresse_id, "transporteur": "TR02", "mode_paiement": "paiement_a_la_livraison"})
        self.assertIsNone(Commande.objects.get().campagne_id)


class AcquisitionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis", zone_livraison="Z1")
        CompteurIdentifiant.objects.create(prefixe="CLI", dernier_numero=16000, largeur=6, table_cible="client")
        campagnes()

    def inscrire(self):
        return self.client.post(reverse("boutique:inscription"), {
            "type_client": "particulier", "date_naissance": "1995-03-14", "prenom": "Nour", "nom": "Ben Ali",
            "genre": "F", "email": "nour.benali@gmail.com", "telephone": "22 123 456", "gouvernorat": "G01",
            "ville": "La Marsa", "mot_de_passe": MDP, "confirmation": MDP})

    def test_inscription_par_une_campagne(self):
        with horloge_simulee(datetime(2026, 12, 10, 10, 0)):
            self.client.get(reverse("boutique:inscription"), {"campagne": "CMP0153"})
            self.inscrire()
        c = Client.objects.get(client_id="CLI016001")
        self.assertEqual((c.campagne_acquisition_id, c.canal_inscription), ("CMP0153", "reseaux_sociaux"))

    def test_inscription_sans_campagne(self):
        with horloge_simulee(datetime(2026, 12, 10, 10, 0)):
            self.inscrire()
        c = Client.objects.get(client_id="CLI016001")
        self.assertEqual((c.campagne_acquisition_id, c.canal_inscription), (None, "acces_direct"))
