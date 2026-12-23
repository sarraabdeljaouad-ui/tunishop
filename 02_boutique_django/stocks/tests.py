"""
Tests : ajustements d'inventaire et photo du stock en fin de mois.
Lancés avec : python manage.py test stocks
"""
from datetime import date, datetime
from decimal import Decimal

from django.test import TestCase

from achats import operations as ACH
from achats.tests import monde_achats
from referentiel.models import Entrepot

from . import operations as OP
from .models import InventaireMensuel, MouvementStock


class StocksTests(TestCase):
    def setUp(self):
        self.g, self.e, self.f = monde_achats()
        Entrepot.objects.create(entrepot_id="ENT02", nom_entrepot="Sfax", ville="Sfax", gouvernorat=self.g,
                                date_ouverture=date(2020, 1, 1), surface_m2=1000)
        MouvementStock.objects.create(mouvement_id="MVT0000001", date_mouvement=datetime(2025, 1, 1), produit_id="PRD0001",
                                      entrepot=self.e, type_mouvement="stock_initial", quantite=8,
                                      reference_id="INIT-2023", cout_unitaire_ht=Decimal("10"))

    def test_ajustement(self):
        OP.ajuster("PRD0001", "ENT01", -3, datetime(2026, 1, 31, 20), "INV-202601", Decimal("10"))
        self.assertEqual(OP.stock_par_produit_entrepot()[("PRD0001", "ENT01")], 5)
        with self.assertRaises(OP.StockImpossible):
            OP.ajuster("PRD0001", "ENT01", -6, datetime(2026, 1, 31, 20), "INV-202601", Decimal("10"))
        with self.assertRaises(OP.StockImpossible):
            OP.ajuster("PRD0001", "ENT01", 0, datetime(2026, 1, 31, 20), "INV-202601", Decimal("10"))

    def test_photo_de_fin_de_mois(self):
        # un bon passé en janvier et reçu en février compte « en commande » fin janvier
        cf = ACH.passer_commande("FRN001", "ENT01", [("PRD0001", 30, 10)], datetime(2026, 1, 20, 10), date(2026, 1, 30))
        ACH.receptionner(cf.commande_fournisseur_id, datetime(2026, 2, 2, 8))
        n = OP.photographier(date(2026, 1, 31))
        self.assertEqual(n, 4)                                    # 2 produits × 2 entrepôts
        ligne = InventaireMensuel.objects.get(produit_id="PRD0001", entrepot_id="ENT01")
        self.assertEqual((ligne.stock_fin_mois, ligne.quantite_en_commande), (8, 30))
        self.assertEqual(ligne.valeur_stock_ht, Decimal("80.000"))
        self.assertEqual(ligne.inventaire_id, "INV0056563")
        vide = InventaireMensuel.objects.get(produit_id="PRD0002", entrepot_id="ENT02")
        self.assertEqual((vide.stock_fin_mois, vide.quantite_en_commande), (0, 0))
        with self.assertRaises(OP.StockImpossible):
            OP.photographier(date(2026, 1, 31))                   # une seule photo par mois
