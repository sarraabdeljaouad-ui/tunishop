"""Tests des 16 règles : conformes sur une petite année simulée, et chaque erreur injectée est trouvée par sa règle."""
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from catalogue.models import PrixHistorique
from clients.models import Client
from commandes.models import Commande, LigneCommande, Paiement
from logistique.models import Livraison
from marketing.models import Coupon
from sav.models import Remboursement
from stocks.models import MouvementStock

from .management.commands.verifier_regles import Verification, feries_autour, jour_ouvrable
from .tests import MondeSimule


class JoursOuvrablesTests(TestCase):
    def test_dix_jours_ouvrables(self):
        feries = feries_autour(2026)
        self.assertEqual(jour_ouvrable(date(2026, 6, 1), 10, feries), date(2026, 6, 15))
        self.assertEqual(jour_ouvrable(date(2026, 6, 6), 1, feries), date(2026, 6, 9))       # samedi : compté depuis lundi
        self.assertEqual(jour_ouvrable(date(2026, 12, 31), 1, feries), date(2027, 1, 4))     # le 1er janvier est férié

    def test_les_feries_de_l_historique_viennent_du_calendrier(self):
        self.assertIn(date(2025, 3, 20), feries_autour(2025))
        self.assertGreater(len(feries_autour(2025)), 12)


class ReglesTests(MondeSimule):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        PrixHistorique.objects.create(prix_id="PRX00001", produit_id="PRD0001", date_debut=date(2025, 1, 1),
                                      date_fin=date(2025, 12, 31), prix_catalogue_ttc=Decimal("18.000"),
                                      cout_achat_unitaire_ht=Decimal("9.000"), est_prix_actuel=False)
        cls.lancer(cls, au=date(2026, 1, 9))

    def setUp(self):
        super().setUp()
        p = patch("simulation.management.commands.verifier_regles.segments_de_reference", return_value={})
        p.start()
        self.addCleanup(p.stop)

    def en_ecart(self):
        return {code: e for code, (_, _, e) in Verification(2026).resultats.items() if e}

    def test_seize_regles_conformes(self):
        v = Verification(2026)
        self.assertEqual(len(v.resultats), 16)
        self.assertEqual({k: e for k, (_, _, e) in v.resultats.items() if e}, {})
        sortie = StringIO()
        call_command("verifier_regles", stdout=sortie)
        self.assertIn("16 règles conformes sur 16", sortie.getvalue())

    def test_un_ecart_fait_echouer_la_commande(self):
        Commande.objects.filter(pk=Commande.objects.first().pk).update(frais_livraison_ttc=3)
        with self.assertRaises(CommandError):
            call_command("verifier_regles", stdout=StringIO())

    def test_chaque_erreur_injectee_est_trouvee(self):
        livree = Commande.objects.filter(statut_commande="livree", mode_paiement="paiement_a_la_livraison").first()
        normale = Commande.objects.exclude(statut_commande__in=("paiement_echoue", "annulee")).first()
        ligne = LigneCommande.objects.first()
        client = Commande.objects.last().client_id
        self.assertIsNotNone(livree)
        cas = {
            "DQ-07": lambda: Commande.objects.filter(pk=normale.pk).update(frais_livraison_ttc=Decimal("3")),
            "DQ-08": lambda: Commande.objects.filter(pk=normale.pk).update(remise_coupon_ttc=Decimal("1"), coupon=None),
            "DQ-09": lambda: LigneCommande.objects.filter(pk=ligne.pk).update(taux_tva=19),
            "DQ-10": lambda: LigneCommande.objects.filter(pk=ligne.pk).update(cout_achat_unitaire_ht=Decimal("9")),
            "DQ-11": lambda: Client.objects.filter(pk=client).update(date_inscription=datetime(2026, 6, 1)),
            "DQ-13": lambda: Livraison.objects.filter(commande=livree).update(statut_livraison="en_transit"),
            "DQ-14": lambda: Paiement.objects.filter(commande=livree).update(montant_ttc=Decimal("1")),
            "DQ-15": lambda: Paiement.objects.filter(commande=livree).delete(),
            "DQ-17": lambda: Livraison.objects.filter(commande=livree).update(
                date_livraison_reelle=livree.livraison.date_livraison_reelle + timedelta(days=2)),
            "DQ-23": lambda: MouvementStock.objects.filter(reference_id=normale.pk, type_mouvement="vente").delete(),
            "DQ-31": lambda: Client.objects.filter(pk=client).update(segment_fidelite="or"),
            "DQ-32": lambda: Commande.objects.filter(pk=normale.pk).update(est_premiere_commande=False)
            if normale.est_premiere_commande else Commande.objects.filter(pk=normale.pk).update(est_premiere_commande=True),
        }
        from django.db import transaction
        for code, casser in cas.items():
            with self.subTest(code):
                try:
                    with transaction.atomic():
                        casser()
                        self.assertIn(code, self.en_ecart())
                        raise ZeroDivisionError           # remet la base en état
                except ZeroDivisionError:
                    pass
        self.assertEqual(self.en_ecart(), {})

    def test_paiement_echoue_retour_tardif_campagne_et_coupon(self):
        livree = Commande.objects.filter(statut_commande="livree").select_related("livraison").first()
        ligne = livree.lignes.first()
        Remboursement.objects.create(
            remboursement_id="RMB999999", commande=livree, ligne=ligne, type_remboursement="retour",
            motif="changement_d_avis", quantite=1, montant_rembourse_ttc=0, montant_demande_ttc=1,
            date_demande=livree.livraison.date_livraison_reelle + timedelta(days=30), mode_remboursement="virement",
            statut="en_cours")
        self.assertEqual(self.en_ecart(), {"DQ-18": ["RMB999999"]})
        Remboursement.objects.filter(pk="RMB999999").update(statut="refuse")                  # refusé : hors règle
        self.assertEqual(self.en_ecart(), {})

        from marketing.models import Campagne
        c = Campagne.objects.create(campagne_id="CMP9999", nom_campagne="Finie", canal="sms", objectif="conversion",
                                    theme="permanent", date_debut=date(2025, 1, 1), date_fin=date(2025, 1, 31), budget_ht=1)
        Coupon.objects.create(code_coupon="PERIME", type_remise="montant_fixe", valeur=1, montant_min_ttc=0,
                              date_debut=date(2025, 1, 1), date_fin=date(2025, 1, 31))
        Commande.objects.filter(pk=livree.pk).update(campagne=c, coupon="PERIME")
        self.assertEqual(self.en_ecart(), {"DQ-27": [livree.pk], "DQ-28": [livree.pk]})
        Commande.objects.filter(pk=livree.pk).update(campagne=None, coupon=None, statut_commande="paiement_echoue")
        self.assertIn("DQ-16", self.en_ecart())
