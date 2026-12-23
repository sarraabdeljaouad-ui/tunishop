"""Tests du garde-fou des imports. Lancés avec : python manage.py test tunishop --settings=tunishop.settings_test"""
from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from referentiel.models import Gouvernorat

FILTRE = "commandes.models.Commande.objects.filter"


class GardeFouImportTests(TestCase):
    def test_import_refuse_sur_une_base_active(self):
        with mock.patch(FILTRE) as filtre:
            filtre.return_value.exists.return_value = True
            for commande in ("importer_historique", "importer_referentiel", "importer_catalogue", "importer_marketing"):
                with self.assertRaisesMessage(CommandError, "Import refusé"):
                    call_command(commande, stdout=StringIO())
        self.assertEqual(Gouvernorat.objects.count(), 0)

    def test_import_accepte_sur_une_base_vide(self):
        sortie = StringIO()
        call_command("importer_referentiel", stdout=sortie)
        self.assertIn("Base : ", sortie.getvalue())
        self.assertEqual(Gouvernorat.objects.count(), 24)
