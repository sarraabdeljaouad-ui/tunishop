"""Tests des fondations. Lancement : python manage.py test boutique evenements"""
from datetime import datetime

from django.db import transaction
from django.test import TestCase

from tunishop.horloge import horloge_simulee, maintenant

from .identifiants import prochain_identifiant
from .models import CompteurIdentifiant


class HorlogeTests(TestCase):
    def test_horloge_reelle_sans_microsecondes(self):
        self.assertEqual(maintenant().microsecond, 0)

    def test_horloge_simulee_puis_retour_au_reel(self):
        with horloge_simulee(datetime(2026, 1, 1, 9, 30)):
            self.assertEqual(maintenant(), datetime(2026, 1, 1, 9, 30))
        self.assertGreater(maintenant().year, 2025)


class CompteurTests(TestCase):
    def setUp(self):
        CompteurIdentifiant.objects.create(prefixe="CMD", dernier_numero=66268, largeur=7,
                                           table_cible="commande")

    def test_identifiants_successifs_au_format_du_dataset(self):
        self.assertEqual(prochain_identifiant("CMD"), "CMD0066269")
        self.assertEqual(prochain_identifiant("CMD"), "CMD0066270")

    def test_numero_non_consomme_si_la_transaction_echoue(self):
        try:
            with transaction.atomic():
                prochain_identifiant("CMD")
                raise RuntimeError("échec simulé de la commande")
        except RuntimeError:
            pass
        self.assertEqual(prochain_identifiant("CMD"), "CMD0066269")
