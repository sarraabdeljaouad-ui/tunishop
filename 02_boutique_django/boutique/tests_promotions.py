"""
Tests : la boutique affiche et applique les prix promotionnels.
Lancés avec : python manage.py test boutique
"""
from datetime import date, datetime
from decimal import Decimal

from django.urls import reverse

from commandes.models import LigneCommande
from marketing.models import Promotion
from tunishop.horloge import horloge_simulee

from . import panier as P
from .tests_commande import MOMENT, BaseCommande


class PromotionBoutiqueTests(BaseCommande):

    def tearDown(self):
        # l'annulation de la transaction du test ne prévient pas le cache des promotions
        from boutique.indicateurs import promotions_changees
        promotions_changees()
        super().tearDown()
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # 61,900 DT -30 % = 43,33 -> 43,900 DT, du 1er au 20 décembre 2026 (MOMENT : 10/12/2026)
        Promotion.objects.create(promotion_id="PRM000001", produit_id="PRD0323", theme="soldes",
                                 date_debut=date(2026, 12, 1), date_fin=date(2026, 12, 20), taux_remise=Decimal("0.3"))

    def test_prix_barre_sur_la_fiche(self):
        with horloge_simulee(MOMENT):
            r = self.client.get(reverse("boutique:produit", args=["PRD0323"]))
        self.assertContains(r, "43,900")
        self.assertContains(r, '<s class="prix-barre">61,900')
        self.assertContains(r, "-30 %")

    def test_pas_de_promotion_hors_des_dates(self):
        with horloge_simulee(datetime(2026, 12, 21, 10, 0)):
            r = self.client.get(reverse("boutique:produit", args=["PRD0323"]))
        self.assertNotContains(r, "prix-barre")
        self.assertContains(r, "61,900")

    def test_panier_et_commande_au_prix_promo(self):
        with horloge_simulee(MOMENT):
            self.remplir_panier(2)
            d = P.detail(self.cliente.paniers.get(statut="actif"), self.cliente)
            self.assertEqual(d["sous_total"], Decimal("87.800"))
        self.commander()
        l = LigneCommande.objects.get()
        self.assertEqual((l.prix_catalogue_ttc, l.remise_promo_unitaire_ttc, l.prix_unitaire_ttc),
                         (Decimal("61.900"), Decimal("18.000"), Decimal("43.900")))
        self.assertEqual(l.montant_ligne_ttc, Decimal("87.800"))
        self.assertEqual(l.commande.sous_total_ttc, Decimal("87.800"))
