"""Tests : fiche produit. Lancés avec : python manage.py test boutique"""
from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from evenements.models import Evenement
from referentiel.models import Gouvernorat


class FicheProduitTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        chaussures = Categorie.objects.create(categorie_id="CAT11", categorie="Mode", sous_categorie="Chaussures",
                                              taux_tva=19, taux_retour_cible=Decimal("0.15"), marge_brute_cible=Decimal("0.5"))
        commun = dict(categorie=chaussures, marque="Sabra", cout_achat_unitaire_ht_actuel=Decimal("30"),
                      taux_tva=19, poids_kg=Decimal("0.8"), date_lancement=date(2024, 3, 1))
        Produit.objects.create(produit_id="PRD0323", sku="TS-11-00323", nom_produit="Mocassins Sabra Plus 42",
                               prix_catalogue_ttc_actuel=Decimal("61.900"), **commun)
        Produit.objects.create(produit_id="PRD0324", sku="TS-11-00324", nom_produit="Bottines Sabra Mini 19",
                               prix_catalogue_ttc_actuel=Decimal("131.900"), statut_produit="arrete",
                               date_arret=date(2025, 6, 30), **commun)

    def setUp(self):
        cache.clear()

    def test_fiche_affiche_prix_reference_et_pointures(self):
        r = self.client.get(reverse("boutique:produit", args=["PRD0323"]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "61,900 DT")
        self.assertContains(r, "Réf. TS-11-00323")
        self.assertContains(r, "Pointure")
        self.assertEqual(r.context["tailles"][0], "38")
        self.assertContains(r, "Rupture de stock")          # aucun mouvement de stock dans la base de test

    def test_fiche_laisse_un_evenement_vue_produit(self):
        self.client.get(reverse("boutique:produit", args=["PRD0323"]))
        e = Evenement.objects.get()
        self.assertEqual((e.type_evenement, e.produit_id, e.valeur), ("vue_produit", "PRD0323", Decimal("61.900")))

    def test_produit_arrete_sans_bouton(self):
        r = self.client.get(reverse("boutique:produit", args=["PRD0324"]))
        self.assertContains(r, "n'est plus vendu depuis le 30/06/2025")
        self.assertNotContains(r, "Ajouter au panier")

    def test_produit_inconnu(self):
        self.assertEqual(self.client.get(reverse("boutique:produit", args=["PRD9999"])).status_code, 404)

    def test_gouvernorat_choisi(self):
        Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis",
                                   zone_livraison="Z1")
        Gouvernorat.objects.create(gouvernorat_id="G23", gouvernorat="Tataouine", region="Sud-Est",
                                   zone_livraison="Z3")
        r = self.client.get(reverse("boutique:produit", args=["PRD0323"]), {"gouv": "G23"})
        self.assertEqual(r.context["gouv"]["gouvernorat"], "Tataouine")
        r = self.client.get(reverse("boutique:produit", args=["PRD0323"]), {"gouv": "inconnu"})
        self.assertEqual(r.context["gouv"]["gouvernorat_id"], "G01")
