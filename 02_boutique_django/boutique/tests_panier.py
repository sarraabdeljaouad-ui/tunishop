"""Tests : panier, coupons, favoris. Lancés avec : python manage.py test boutique"""
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from clients.models import Client
from evenements.models import Evenement
from marketing.models import Coupon
from referentiel.models import Entrepot, Gouvernorat
from stocks.models import MouvementStock

from .models import Favori, Panier

MDP = "Jasmin-2026!"


class PanierTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        g = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis", zone_livraison="Z1")
        ent = Entrepot.objects.create(entrepot_id="ENT01", nom_entrepot="Tunis", ville="Tunis", gouvernorat=g,
                                      date_ouverture=date(2020, 1, 1), surface_m2=1000)
        cuisine = Categorie.objects.create(categorie_id="CAT14", categorie="Maison & Cuisine",
                                           sous_categorie="Cuisine & Arts de la table", taux_tva=19,
                                           taux_retour_cible=Decimal("0.05"), marge_brute_cible=Decimal("0.45"))
        chaussures = Categorie.objects.create(categorie_id="CAT11", categorie="Mode", sous_categorie="Chaussures",
                                              taux_tva=19, taux_retour_cible=Decimal("0.15"), marge_brute_cible=Decimal("0.5"))
        for pid, cat, prix, stock in [("PRD0001", cuisine, "105.900", 9), ("PRD0002", cuisine, "40.900", 2),
                                      ("PRD0323", chaussures, "61.900", 20)]:
            Produit.objects.create(produit_id=pid, sku=f"SKU-{pid}", nom_produit=f"Produit {pid}", categorie=cat,
                                   marque="Test", prix_catalogue_ttc_actuel=Decimal(prix),
                                   cout_achat_unitaire_ht_actuel=Decimal("20"), taux_tva=19, poids_kg=Decimal("1"),
                                   date_lancement=date(2024, 1, 1))
            MouvementStock.objects.create(mouvement_id=f"MVT{pid}", date_mouvement=datetime(2025, 1, 1),
                                          produit_id=pid, entrepot=ent, type_mouvement="reception_fournisseur",
                                          quantite=stock, reference_id="CF0001", cout_unitaire_ht=Decimal("20"))
        Coupon.objects.create(code_coupon="BIENVENUE10", type_remise="pourcentage", valeur=Decimal("10"),
                              montant_min_ttc=Decimal("50"), plafond_remise_ttc=Decimal("30"),
                              date_debut=date(2022, 1, 1), reserve_premiere_commande=True)
        Coupon.objects.create(code_coupon="RAMADAN23TI", type_remise="montant_fixe", valeur=Decimal("15"),
                              montant_min_ttc=Decimal("60"), date_debut=date(2023, 3, 25), date_fin=date(2023, 4, 23))
        u = get_user_model().objects.create_user("khadija@test.tn", "khadija@test.tn", MDP)
        cls.cliente = Client.objects.create(client_id="CLI000101", type_client="particulier", prenom="Khadija",
                                            nom="Saidi", genre="F", email="khadija@test.tn", telephone="+21691778955",
                                            gouvernorat=g, ville="Tunis", date_inscription=datetime(2024, 4, 2),
                                            canal_inscription="acces_direct", compte=u)

    def setUp(self):
        cache.clear()

    def ajouter(self, pid, quantite=1, **autres):
        return self.client.post(reverse("boutique:panier_ajouter", args=[pid]), {"quantite": quantite, **autres})

    def test_ajout_totaux_et_evenement(self):
        self.ajouter("PRD0001")
        self.ajouter("PRD0002", 2)
        r = self.client.get(reverse("boutique:panier"))
        d = r.context["d"]
        self.assertEqual((d["nb_articles"], d["sous_total"]), (3, Decimal("187.700")))
        self.assertEqual((d["frais"], d["total"]), (Decimal("0"), Decimal("187.700")))   # 150 DT et plus
        self.assertContains(r, "La livraison t'est offerte")
        self.assertEqual(Evenement.objects.filter(type_evenement="ajout_panier").count(), 2)

    def test_messages_reperes_par_les_animations(self):
        r = self.client.post(reverse("boutique:panier_ajouter", args=["PRD0001"]), {"quantite": 1}, follow=True)
        self.assertContains(r, "message--success message--panier")              # le compteur du panier rebondit
        self.client.force_login(self.cliente.compte)
        r = self.client.post(reverse("boutique:favori_basculer", args=["PRD0002"]), follow=True)
        self.assertContains(r, "message--success message--favori")
        r = self.client.post(reverse("boutique:favori_basculer", args=["PRD0002"]), follow=True)
        self.assertNotContains(r, "message--favori")                            # rien au retrait
        self.assertNotContains(r, "message--panier")

    def test_frais_de_livraison_sous_150(self):
        self.ajouter("PRD0002")
        d = self.client.get(reverse("boutique:panier")).context["d"]
        self.assertEqual((d["frais"], d["total"]), (Decimal("7.000"), Decimal("47.900")))

    def test_stock_insuffisant_refuse(self):
        r = self.ajouter("PRD0002", 3)
        self.assertRedirects(r, reverse("boutique:produit", args=["PRD0002"]), fetch_redirect_response=False)
        self.assertFalse(Panier.objects.filter(lignes__isnull=False).exists())

    def test_pointure_obligatoire_pour_les_chaussures(self):
        self.ajouter("PRD0323")
        self.assertFalse(Panier.objects.filter(lignes__isnull=False).exists())
        self.ajouter("PRD0323", taille="42")
        self.ajouter("PRD0323", taille="43")
        p = Panier.objects.get()
        self.assertEqual(sorted(p.lignes.values_list("taille", flat=True)), ["42", "43"])

    def test_modifier_puis_supprimer(self):
        self.ajouter("PRD0001")
        ligne = Panier.objects.get().lignes.get()
        self.client.post(reverse("boutique:panier_modifier", args=[ligne.pk]), {"quantite": 50})
        ligne.refresh_from_db()
        self.assertEqual(ligne.quantite, 9)                                   # limité au stock
        self.client.post(reverse("boutique:panier_supprimer", args=[ligne.pk]))
        self.assertEqual(Panier.objects.get().lignes.count(), 0)
        self.assertTrue(Evenement.objects.filter(type_evenement="retrait_panier").exists())

    def test_coupon_valable_et_coupon_expire(self):
        self.ajouter("PRD0001")
        self.client.post(reverse("boutique:panier_coupon"), {"code": "ramadan23ti"})
        self.assertIsNone(Panier.objects.get().code_coupon)
        self.client.post(reverse("boutique:panier_coupon"), {"code": "bienvenue10"})
        d = self.client.get(reverse("boutique:panier")).context["d"]
        self.assertEqual(d["remise"], Decimal("10.590"))                       # 10 % de 105,900
        self.assertEqual((d["frais"], d["total"]), (Decimal("7.000"), Decimal("102.310")))  # 95,31 < 150 : livraison payante

    def test_le_panier_anonyme_rejoint_le_client_a_la_connexion(self):
        self.ajouter("PRD0002")
        self.client.post(reverse("boutique:connexion"), {"username": "khadija@test.tn", "password": MDP})
        p = Panier.objects.get(client=self.cliente, statut="actif")
        self.assertEqual(list(p.lignes.values_list("produit_id", flat=True)), ["PRD0002"])
        self.assertEqual(self.client.get(reverse("boutique:panier")).context["d"]["nb_articles"], 1)

    def test_favoris_et_mettre_de_cote(self):
        self.client.login(username="khadija@test.tn", password=MDP)
        self.client.post(reverse("boutique:favori_basculer", args=["PRD0001"]))
        self.assertTrue(Favori.objects.filter(client=self.cliente, produit_id="PRD0001").exists())
        self.ajouter("PRD0002")
        ligne = Panier.objects.get(client=self.cliente).lignes.get()
        self.client.post(reverse("boutique:panier_de_cote", args=[ligne.pk]))
        self.assertEqual(Favori.objects.filter(client=self.cliente).count(), 2)
        self.assertEqual(Panier.objects.get(client=self.cliente).lignes.count(), 0)
        self.assertContains(self.client.get(reverse("boutique:favoris")), "Produit PRD0002")

    def test_on_ne_touche_pas_au_panier_d_un_autre(self):
        self.ajouter("PRD0001")
        ligne = Panier.objects.get().lignes.get()
        self.client.logout()
        autre = self.client_class()
        autre.post(reverse("boutique:panier_supprimer", args=[ligne.pk]))
        self.assertTrue(Panier.objects.get().lignes.exists())

    def test_compteur_de_l_en_tete(self):
        self.ajouter("PRD0001", 2)
        self.assertEqual(self.client.get(reverse("boutique:accueil")).context["panier_nb_articles"], 2)
