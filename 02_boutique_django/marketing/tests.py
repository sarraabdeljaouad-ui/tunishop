"""
Tests : créer une campagne, son coupon, et enregistrer sa dépense du jour.
Lancés avec : python manage.py test marketing
"""
from datetime import date
from decimal import Decimal

from django.test import TestCase

from boutique.models import CompteurIdentifiant

from . import operations as OP
from .models import Coupon


class MarketingTests(TestCase):
    def setUp(self):
        for pref, n, larg, table in [("CMP", 152, 4, "campagne"), ("MKT", 3427, 6, "depense_marketing")]:
            CompteurIdentifiant.objects.create(prefixe=pref, dernier_numero=n, largeur=larg, table_cible=table)
        self.c = OP.creer_campagne("Soldes 2026 - Sms", "sms", "fidelisation", "soldes",
                                   date(2026, 2, 1), date(2026, 3, 6), 4515.2034)

    def test_campagne(self):
        self.assertEqual((self.c.campagne_id, self.c.budget_ht), ("CMP0153", Decimal("4515.203")))
        with self.assertRaises(OP.MarketingImpossible):
            OP.creer_campagne("x", "sms", "conversion", "soldes", date(2026, 3, 1), date(2026, 2, 1), 10)

    def test_coupon_aux_dates_de_la_campagne(self):
        cp = OP.creer_coupon(self.c, "SOLDES26SM", "pourcentage", 15, 80, 60)
        self.assertEqual((cp.date_debut, cp.date_fin, cp.campagne_id), (date(2026, 2, 1), date(2026, 3, 6), "CMP0153"))
        self.assertFalse(cp.reserve_premiere_commande)
        with self.assertRaises(OP.MarketingImpossible):
            OP.creer_coupon(self.c, "soldes26sm", "montant_fixe", 10, 80)      # code déjà pris, casse comprise
        self.assertEqual(Coupon.objects.count(), 1)

    def test_depense_du_jour(self):
        d = OP.enregistrer_depense(self.c, date(2026, 2, 3), 130.4567, 5000, 90)
        self.assertEqual((d.depense_id, d.canal, d.depense_ht), ("MKT003428", "sms", Decimal("130.457")))
        self.assertEqual((d.impressions, d.clics, d.commandes_attribuees, d.ca_attribue_ttc), (5000, 90, 0, Decimal("0")))
        with self.assertRaises(OP.MarketingImpossible):
            OP.enregistrer_depense(self.c, date(2026, 3, 7), 10, 100, 1)           # après la fin
        self.assertIsNone(OP.campagne_active("CMP0153", date(2026, 3, 7)))
        self.assertEqual(OP.campagne_active("CMP0153", date(2026, 3, 6)), self.c)


class PromotionTests(TestCase):
    """prix promotionnels."""

    def tearDown(self):
        # l'annulation de la transaction du test ne prévient pas le cache des promotions
        from boutique.indicateurs import promotions_changees
        promotions_changees()
        super().tearDown()

    def test_prix_au_900_inferieur_jamais_au_dessus(self):
        self.assertEqual(OP.prix_promo(Decimal("61.900"), Decimal("0.3")), Decimal("43.900"))     # 43,33 -> 43,900
        self.assertEqual(OP.prix_promo(Decimal("1299.000"), Decimal("0.15")), Decimal("1104.900"))
        self.assertEqual(OP.prix_promo(Decimal("10.500"), Decimal("0.05")), Decimal("9.900"))
        self.assertEqual(OP.prix_promo(Decimal("1.200"), Decimal("0.5")), Decimal("0.900"))
        self.assertEqual(OP.prix_promo(Decimal("0.800"), Decimal("0.1")), Decimal("0.800"))       # jamais au-dessus
        self.assertEqual(OP.prix_promo(Decimal("61.900"), None), Decimal("61.900"))

    def test_une_promotion_a_la_fois(self):
        from catalogue.models import Categorie, Produit
        cat = Categorie.objects.create(categorie_id="CAT11", categorie="Mode", sous_categorie="Chaussures", taux_tva=19,
                                       taux_retour_cible=Decimal("0.15"), marge_brute_cible=Decimal("0.5"))
        Produit.objects.create(produit_id="PRD0323", sku="S", nom_produit="Mocassins", categorie=cat, marque="Sabra",
                               prix_catalogue_ttc_actuel=Decimal("61.900"), cout_achat_unitaire_ht_actuel=Decimal("30"),
                               taux_tva=19, poids_kg=Decimal("1"), date_lancement=date(2023, 1, 1))
        CompteurIdentifiant.objects.create(prefixe="PRM", dernier_numero=0, largeur=6, table_cible="promotion")
        p = OP.creer_promotion("PRD0323", "soldes", date(2026, 2, 1), date(2026, 3, 7), 0.3)
        self.assertEqual((p.promotion_id, p.taux_remise), ("PRM000001", Decimal("0.300")))
        with self.assertRaises(OP.MarketingImpossible):
            OP.creer_promotion("PRD0323", "bf", date(2026, 3, 1), date(2026, 3, 10), 0.1)      # chevauche
        with self.assertRaises(OP.MarketingImpossible):
            OP.creer_promotion("PRD0323", "bf", date(2026, 11, 21), date(2026, 11, 30), 1.2)
        self.assertEqual(OP.taux_du_jour(["PRD0323"], date(2026, 3, 7)), {"PRD0323": Decimal("0.300")})
        self.assertEqual(OP.taux_du_jour(["PRD0323"], date(2026, 3, 8)), {})
