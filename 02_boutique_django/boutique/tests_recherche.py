"""Tests : recherche. Lancés avec : python manage.py test boutique"""
from datetime import date
from decimal import Decimal

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from evenements.models import Evenement

from . import recherche as R


class NormalisationTests(TestCase):
    def test_accents_casse_ponctuation(self):
        self.assertEqual(R.normaliser("Écouteurs sans-fil, ÉDITION"), "ecouteurs sans fil edition")

    def test_correction_d_un_mot(self):
        vocab = ["bluetooth", "enceinte", "sonaro"]
        self.assertEqual(R.corriger("enceinte bleutooth", vocab), (["enceinte", "bluetooth"], True))
        self.assertEqual(R.corriger("ence", vocab), (["ence"], False))       # début de mot : pas de correction
        self.assertEqual(R.corriger("xyzw", vocab), (["xyzw"], False))       # trop loin : laissé tel quel


class RechercheTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        audio = Categorie.objects.create(categorie_id="CAT04", categorie="Électronique & High-Tech",
                                         sous_categorie="Audio & Casques", taux_tva=19,
                                         taux_retour_cible=Decimal("0.08"), marge_brute_cible=Decimal("0.35"))
        noms = [("Enceinte Bluetooth Sonaro Confort 56", "Sonaro", "115.900"),
                ("Enceinte Bluetooth BassLab Classic 23", "BassLab", "208.900"),
                ("Barre de son BassLab Pro 49", "BassLab", "79.900")]
        for i, (nom, marque, prix) in enumerate(noms):
            Produit.objects.create(
                produit_id=f"PRD000{i}", sku=f"TS-04-{i}", nom_produit=nom, categorie=audio, marque=marque,
                prix_catalogue_ttc_actuel=Decimal(prix), cout_achat_unitaire_ht_actuel=Decimal("40"),
                taux_tva=19, poids_kg=Decimal("1"), date_lancement=date(2024, 1, 1))

    def setUp(self):
        cache.clear()   # l'index de recherche est gardé en cache

    def test_faute_corrigee_et_evenement(self):
        r = self.client.get(reverse("boutique:recherche"), {"q": "enceintes bleutooth"})
        self.assertEqual(r.context["nb_resultats"], 2)
        self.assertEqual(r.context["correction"], "enceinte bluetooth")   # pluriel et faute corrigés
        self.assertContains(r, "Rechercher exactement")
        e = Evenement.objects.get(type_evenement="recherche")
        self.assertEqual((e.details["texte"], e.details["resultats"]), ("enceintes bleutooth", 2))

    def test_recherche_exacte_sans_correction(self):
        r = self.client.get(reverse("boutique:recherche"), {"q": "bleutooth", "exact": "1"})
        self.assertEqual(r.context["nb_total"], 0)
        self.assertContains(r, "Aucun résultat")

    def test_filtre_rapide_par_marque(self):
        r = self.client.get(reverse("boutique:recherche"), {"q": "basslab", "marque": "BassLab"})
        self.assertEqual(r.context["nb_resultats"], 2)

    def test_un_mot_absent_n_annule_pas_tout(self):
        # « sonaro barre » : aucun produit n'a les deux mots ; on garde ceux qui en ont un
        r = self.client.get(reverse("boutique:recherche"), {"q": "sonaro barre"})
        self.assertEqual(r.context["nb_total"], 2)

    def test_suggestions_json(self):
        d = self.client.get(reverse("boutique:suggestions"), {"q": "enceinte"}).json()
        self.assertEqual(d["suggestions"][0], {"texte": "enceinte", "nb": 2})
        self.assertEqual(len(d["produits"]), 2)
        self.assertTrue(d["produits"][0]["prix"].endswith(" DT"))

    def test_recherche_vide(self):
        r = self.client.get(reverse("boutique:recherche"))
        self.assertContains(r, "Que cherches-tu")
        self.assertFalse(Evenement.objects.exists())
