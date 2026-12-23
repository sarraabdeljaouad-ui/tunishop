"""
Tests : le réapprovisionnement et l'inventaire simulés.
Lancés avec : python manage.py test simulation
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest import mock

from django.test import TestCase

from achats import operations as ACH
from achats.models import CommandeFournisseur
from achats.tests import monde_achats
from catalogue.models import Produit
from stocks.models import InventaireMensuel, MouvementStock

from . import approvisionnement as A


class RegleTests(TestCase):
    def test_point_de_commande_et_quantite(self):
        # 1 article par jour, délai 14 : point de commande 20, cible 50
        self.assertIsNone(A.quantite_a_commander(1.0, 14, 21, 0))
        self.assertEqual(A.quantite_a_commander(1.0, 14, 10, 0), 40)
        self.assertEqual(A.quantite_a_commander(1.0, 14, 12, 8), 30)     # le déjà commandé compte
        self.assertIsNone(A.quantite_a_commander(0, 14, 0, 0))            # pas de demande, pas d'achat
        self.assertEqual(A.quantite_a_commander(0.05, 10, 0, 0), 3)       # au moins 3
        self.assertEqual(A.quantite_a_commander(0.25, 10, 0, 0), 15)      # 11,5 -> 12 -> arrondi à 15

    def test_jours_ouvres_et_fin_de_mois(self):
        self.assertFalse(A.jour_ouvre(date(2026, 1, 1)))      # jour de l'An
        self.assertTrue(A.jour_ouvre(date(2026, 1, 2)))
        self.assertFalse(A.jour_ouvre(date(2026, 1, 3)))      # samedi
        self.assertTrue(A.fin_de_mois(date(2026, 2, 28)))
        self.assertFalse(A.fin_de_mois(date(2026, 1, 30)))


class MondeAchats(TestCase):
    def setUp(self):
        self.g, self.e, self.f = monde_achats()
        MouvementStock.objects.create(mouvement_id="MVT0000001", date_mouvement=datetime(2025, 1, 1), produit_id="PRD0001",
                                      entrepot=self.e, type_mouvement="stock_initial", quantite=4,
                                      reference_id="INIT-2023", cout_unitaire_ht=Decimal("10"))


class ReceptionTests(MondeAchats):
    def test_plan_stable_et_apres_l_historique(self):
        cf = ACH.passer_commande("FRN001", "ENT01", [("PRD0001", 40, 10)], datetime(2025, 11, 17, 10), date(2025, 11, 27))
        lignes = [(l.ligne_cf_id, l.quantite_commandee) for l in cf.lignes.all()]
        p1 = A.planifier_reception(cf, 10, 0.9, lignes, 7)
        p2 = A.planifier_reception(cf, 10, 0.9, lignes, 7)
        self.assertEqual(p1, p2)
        # un bon de l'historique encore en cours au 31/12/2025 n'arrive qu'après
        self.assertGreater(p1.jour, A.FIN_HISTORIQUE)
        self.assertNotEqual(p1.jour.weekday(), 6)
        for graine in range(30):
            q = A.planifier_reception(cf, 10, 0.9, lignes, graine).recues[lignes[0][0]]
            self.assertTrue(20 <= q <= 40)

    def test_reception_au_jour_prevu(self):
        cf = ACH.passer_commande("FRN001", "ENT01", [("PRD0001", 40, 10)], datetime(2026, 1, 5, 10), date(2026, 1, 15))
        lignes = [(l.ligne_cf_id, l.quantite_commandee) for l in cf.lignes.all()]
        plan = A.planifier_reception(cf, 10, 0.9, lignes, 7)
        gardes = []
        self.assertEqual(A.receptions_du_jour(plan.jour - timedelta(days=1), 7, gardes.append)["receptions"], 0)
        self.assertEqual(A.receptions_du_jour(plan.jour, 7, gardes.append)["receptions"], 1)
        cf.refresh_from_db()
        self.assertEqual(cf.date_reception, datetime.combine(plan.jour, datetime.min.time()).replace(hour=8))
        self.assertEqual(len(gardes), 2)          # le bon et sa ligne, gardés avant d'être modifiés


class ReapprovisionnementTests(MondeAchats):
    def demande(self, valeurs):
        return mock.patch.object(A, "demande_par_produit_entrepot", return_value=valeurs)

    def test_un_bon_par_fournisseur_et_entrepot(self):
        # PRD0001 : 4 en stock pour 1 par jour (point 16) ; PRD0002 : rien en stock
        with self.demande({("PRD0001", "ENT01"): 1.0, ("PRD0002", "ENT01"): 0.5}):
            n = A.reapprovisionner(date(2026, 1, 5), 7)
        self.assertEqual((n["commandes_fournisseurs"], n["lignes_achat"]), (1, 2))
        cf = CommandeFournisseur.objects.get()
        self.assertEqual((cf.fournisseur_id, cf.entrepot_id, cf.date_livraison_prevue), ("FRN001", "ENT01", date(2026, 1, 15)))
        self.assertTrue(9 <= cf.date_commande.hour <= 16)
        self.assertEqual(dict(cf.lignes.values_list("produit_id", "quantite_commandee")), {"PRD0001": 45, "PRD0002": 25})
        for l in cf.lignes.all():
            self.assertTrue(Decimal("9.7") <= l.cout_unitaire_ht <= Decimal("10.3"))
        # le lendemain, le déjà commandé suffit
        with self.demande({("PRD0001", "ENT01"): 1.0, ("PRD0002", "ENT01"): 0.5}):
            self.assertEqual(A.reapprovisionner(date(2026, 1, 6), 7)["commandes_fournisseurs"], 0)

    def test_ni_week_end_ni_produit_bientot_arrete(self):
        with self.demande({("PRD0001", "ENT01"): 1.0}):
            self.assertEqual(A.reapprovisionner(date(2026, 1, 3), 7)["commandes_fournisseurs"], 0)
        Produit.objects.filter(produit_id="PRD0001").update(date_arret=date(2026, 1, 20))   # avant J + 10 + 10
        with self.demande({("PRD0001", "ENT01"): 1.0}):
            self.assertEqual(A.reapprovisionner(date(2026, 1, 5), 7)["commandes_fournisseurs"], 0)


class InventaireTests(MondeAchats):
    def test_fin_de_mois_seulement(self):
        self.assertEqual(A.inventaire(date(2026, 1, 30), 7), {"ajustements": 0, "inventaire_lignes": 0})
        self.assertFalse(InventaireMensuel.objects.exists())
        n = A.inventaire(date(2026, 1, 31), 7)
        self.assertEqual(n["inventaire_lignes"], 2)
        self.assertEqual(InventaireMensuel.objects.get(produit_id="PRD0001").stock_fin_mois,
                         4 + sum(MouvementStock.objects.filter(type_mouvement="ajustement_inventaire")
                                 .values_list("quantite", flat=True)))

    def test_demarque_sur_les_stocks_de_plus_de_5(self):
        MouvementStock.objects.create(mouvement_id="MVT0000002", date_mouvement=datetime(2025, 1, 1), produit_id="PRD0002",
                                      entrepot=self.e, type_mouvement="stock_initial", quantite=500,
                                      reference_id="INIT-2023", cout_unitaire_ht=Decimal("10"))
        touches = set()
        for k, fin in enumerate([date(2026, m, 1) - timedelta(days=1) for m in range(2, 13)]):
            A.inventaire(fin, k)
            touches |= set(MouvementStock.objects.filter(type_mouvement="ajustement_inventaire")
                           .values_list("produit_id", flat=True))
        self.assertNotIn("PRD0001", touches)     # 4 articles : jamais ajusté
        for m in MouvementStock.objects.filter(type_mouvement="ajustement_inventaire"):
            self.assertTrue(-3 <= m.quantite <= 2 and m.quantite != 0)
            self.assertEqual(m.date_mouvement.hour, 20)
            self.assertTrue(m.reference_id.startswith("INV-2026"))
