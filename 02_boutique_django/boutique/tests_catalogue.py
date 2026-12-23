"""Tests : accueil et catalogue. Lancés avec : python manage.py test boutique"""
from datetime import date
from decimal import Decimal

from django.http import QueryDict
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from evenements.models import Evenement

from . import filtres as F


def carte(cid, marque, prix, note=None, stock=5, ventes=0):
    return {"id": f"P-{marque}-{prix}", "categorie_id": cid, "sous_categorie": cid, "marque": marque,
            "prix": Decimal(prix), "note": note, "nb_avis": 3 if note else 0, "en_stock": stock > 0,
            "livraison_offerte": Decimal(prix) >= 150, "ventes": ventes, "date_lancement": date(2024, 1, 1)}


class FiltresTests(TestCase):
    cartes = [
        carte("CAT04", "Sonaro", "115.9", note=3.3, ventes=10),
        carte("CAT04", "BassLab", "65.9", note=4.5, ventes=50),
        carte("CAT01", "Sonaro", "440.9", note=3.0, stock=0, ventes=5),
        carte("CAT01", "Kiwa", "39.9", note=None, ventes=1),
    ]

    def test_lecture_des_filtres_tolerante(self):
        f = F.lire_filtres(QueryDict("prix_min=50&prix_max=abc&note=9&tri=inconnu"))
        self.assertEqual(f["prix_min"], Decimal("50"))
        self.assertIsNone(f["prix_max"])        # valeur illisible ignorée
        self.assertIsNone(f["note"])            # seules 3 et 4 sont admises
        self.assertEqual(f["tri"], "ventes")

    def test_filtres_cumules(self):
        f = F.lire_filtres(QueryDict("marque=Sonaro&en_stock=1"))
        self.assertEqual([c["prix"] for c in F.appliquer(self.cartes, f)], [Decimal("115.9")])

    def test_compteurs_des_cases_tiennent_compte_des_autres_filtres(self):
        f = F.lire_filtres(QueryDict("sc=CAT04"))
        fac = F.facettes(self.cartes, f)
        self.assertEqual(dict((m, n) for m, n in fac["marques"]), {"Sonaro": 1, "BassLab": 1, "Kiwa": 0})
        # la case « type » ignore son propre filtre : CAT01 garde ses 2 produits
        self.assertEqual({cid: n for cid, _, n in fac["sous_categories"]}, {"CAT01": 2, "CAT04": 2})

    def test_tris(self):
        self.assertEqual(F.trier(self.cartes, "ventes")[0]["marque"], "BassLab")
        self.assertEqual(F.trier(self.cartes, "prix_croissant")[0]["prix"], Decimal("39.9"))
        self.assertEqual(F.trier(self.cartes, "note")[0]["note"], 4.5)

    def test_croix_d_une_pastille(self):
        url = F.url_sans(QueryDict("marque=Sonaro&marque=Kiwa&page=2"), "marque", "Kiwa")
        self.assertEqual(url, "?marque=Sonaro")


class PagesCatalogueTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        audio = Categorie.objects.create(categorie_id="CAT04", categorie="Électronique & High-Tech",
                                         sous_categorie="Audio & Casques", taux_tva=19,
                                         taux_retour_cible=Decimal("0.08"), marge_brute_cible=Decimal("0.35"))
        for i, (marque, prix) in enumerate([("Sonaro", "115.900"), ("BassLab", "208.900"), ("BassLab", "60.900")]):
            Produit.objects.create(
                produit_id=f"PRD000{i}", sku=f"TS-04-{i}", nom_produit=f"Enceinte {marque} {i}", categorie=audio,
                marque=marque, prix_catalogue_ttc_actuel=Decimal(prix), cout_achat_unitaire_ht_actuel=Decimal("40"),
                taux_tva=19, poids_kg=Decimal("1"), date_lancement=date(2024, 1, 1))

    def setUp(self):
        cache.clear()      # le stock est gardé en cache : chaque test repart de la base

    def test_rayon_liste_et_filtre(self):
        url = reverse("boutique:rayon", args=["electronique-high-tech"])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context["nb_resultats"], 3)
        r = self.client.get(url + "?marque=BassLab&prix_max=100")
        self.assertEqual(r.context["nb_resultats"], 1)
        self.assertContains(r, "60,900 DT")
        self.assertContains(r, "BassLab ×")

    def test_produit_sans_stock_affiche_rupture(self):
        r = self.client.get(reverse("boutique:rayon", args=["electronique-high-tech"]))
        self.assertContains(r, "Rupture", count=3)

    def test_les_pages_laissent_un_evenement(self):
        self.client.get(reverse("boutique:accueil"))
        self.client.get(reverse("boutique:rayon", args=["mode"]))
        types = [e.details["page"] for e in Evenement.objects.order_by("evenement_id")]
        self.assertEqual(types, ["accueil", "rayon"])
