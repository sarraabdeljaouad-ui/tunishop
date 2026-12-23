"""
Tests : résultats des analyses dans la boutique.
Lancés avec : python manage.py test boutique.tests_intelligence --settings=tunishop.settings_test

TuniShop_ANALYTICS n'est jamais lu ici : les fonctions de lecture sont remplacées (mock). On vérifie
la lecture seule, le repli quand la base manque, et l'affichage des trois zones.
"""
from datetime import date, datetime
from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from evenements.models import Evenement
from marketing.models import Coupon
from tunishop.horloge import horloge_simulee

from . import fiche
from . import intelligence as I
from . import panier as P
from . import recherche as R
from . import tests_espace as TE

D = __import__("decimal").Decimal
JOUR = datetime(2026, 12, 16, 10, 0)


class IntelligenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        TE.EspaceTests.setUpTestData.__func__(cls)          # mêmes produits, stocks, client et commandes que l'espace client

    def setUp(self):
        cache.clear()

    # ------------------------------------------------------------ lecture
    def test_lecture_seule(self):
        with self.assertRaises(ValueError):
            I.lire("DELETE FROM courant.v_boutique_recos")
        with self.assertRaises(ValueError):
            I.lire("UPDATE analyse.x SET a = 1")

    def test_base_absente_zone_masquee(self):
        # settings_test n'a pas de connexion analytics ; avec SQL Server, la base de test n'a pas les vues
        self.assertEqual(I.lire("SELECT produit_id FROM courant.v_boutique_recos"), [])
        self.assertEqual(I.recos_pour("PRD0001"), [])
        self.assertEqual(I.niveau_fidelite("CLI007402")["niveau"], "aucun")

    # ------------------------------------------------------------ « Les clients achètent aussi »
    def test_achetent_aussi_ordre_stock_et_exclusions(self):
        # PRD0004 sans stock, PRD0005 arrêté, PRD0001 = le produit lui-même, PRD0003 déjà montré
        with mock.patch.object(I, "recos_pour", return_value=["PRD0004", "PRD0002", "PRD0005", "PRD0001", "PRD0003"]):
            ids = [c["id"] for c in fiche.achetent_aussi(self.kaftan, exclure=["PRD0003"])]
        self.assertEqual(ids, ["PRD0002"])

    def test_fiche_produit_affiche_la_zone(self):
        with mock.patch.object(I, "recos_pour", return_value=["PRD0003", "PRD0002"]):
            r = self.client.get(reverse("boutique:produit", args=["PRD0001"]))
        self.assertContains(r, "Les clients achètent aussi")
        self.assertEqual([c["id"] for c in r.context["achetent_aussi"]], ["PRD0003", "PRD0002"])

    def test_fiche_produit_sans_reco_sans_zone(self):
        r = self.client.get(reverse("boutique:produit", args=["PRD0001"]))
        self.assertNotContains(r, "Les clients achètent aussi")

    # ------------------------------------------------------------ recherches populaires
    def _recherche(self, texte, resultats=3, corrige=None, quand=JOUR):
        Evenement.objects.create(horodatage=quand, session_cle="S1", type_evenement="recherche",
                                 details={"texte": texte, "texte_corrige": corrige, "exact": False, "resultats": resultats})

    def test_recherches_populaires(self):
        for _ in range(3):
            self._recherche("Kaftan")
        self._recherche("bleutooth", corrige="bluetooth")
        self._recherche("bluetooth")
        self._recherche("zzz", resultats=0)                               # sans résultat : écartée
        self._recherche("ancien", quand=datetime(2026, 10, 1))            # plus de 30 jours : écartée
        with horloge_simulee(JOUR):
            self.assertEqual(R.populaires(), [("kaftan", 3), ("bluetooth", 2)])

    def test_page_recherche_vide_montre_les_populaires(self):
        self._recherche("kaftan")
        with horloge_simulee(JOUR):
            r = self.client.get(reverse("boutique:recherche"))
        self.assertContains(r, "Les plus recherchés en ce moment")
        self.assertContains(r, "?q=kaftan")

    # ------------------------------------------------------------ Mes avantages
    def _coupons(self):
        commun = dict(type_remise="pourcentage", valeur=D("10"), montant_min_ttc=D("50"), plafond_remise_ttc=D("20"))
        Coupon.objects.create(code_coupon="HIVER10", date_debut=date(2026, 12, 1), date_fin=date(2026, 12, 31), **commun)
        Coupon.objects.create(code_coupon="VIEUX", date_debut=date(2025, 1, 1), date_fin=date(2025, 2, 1), **commun)
        Coupon.objects.create(code_coupon="BIENVENUE", date_debut=date(2024, 1, 1), date_fin=None,
                              reserve_premiere_commande=True, **commun)

    def test_coupons_utilisables(self):
        self._coupons()
        with horloge_simulee(JOUR):
            self.assertEqual([k.code_coupon for k in P.coupons_utilisables(self.khadija)], ["HIVER10"])  # a déjà commandé
            self.assertEqual(sorted(k.code_coupon for k in P.coupons_utilisables(None)), ["BIENVENUE", "HIVER10"])

    def test_niveaux(self):
        self.assertEqual({I.NIVEAUX[s] for s in ("Champions", "Fidèles")}, {"or"})
        self.assertEqual(I.NIVEAUX["Perdus"], "bronze")
        with mock.patch.object(I, "lire", return_value=[("Fidèles potentiels", date(2026, 12, 16))]):
            n = I.niveau_fidelite("CLI007402")
        self.assertEqual((n["niveau"], n["libelle"]), ("argent", "Argent"))

    def test_page_mes_avantages(self):
        self._coupons()
        self.client.login(username="khadija@test.tn", password=TE.MDP)
        with mock.patch.object(I, "lire", return_value=[("Champions", date(2026, 12, 16))]), horloge_simulee(JOUR):
            r = self.client.get(reverse("boutique:mes_avantages"))
        self.assertContains(r, "Mon niveau de fidélité")
        self.assertContains(r, ">Or<")
        self.assertContains(r, "au 16/12/2026")
        self.assertContains(r, "HIVER10")
        self.assertNotContains(r, "Champions")              # le client ne voit jamais le nom du segment
        self.assertNotContains(r, "BIENVENUE")

    def test_page_mes_avantages_sans_niveau(self):
        self.client.login(username="khadija@test.tn", password=TE.MDP)
        with horloge_simulee(JOUR):
            r = self.client.get(reverse("boutique:mes_avantages"))
        self.assertContains(r, "Pas encore de niveau")
        self.assertContains(r, "Aucun code promo valable aujourd'hui")
