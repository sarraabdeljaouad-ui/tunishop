"""Tests du socle des actions : python manage.py test backoffice --settings=tunishop.settings_test"""
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.management import call_command
from django.test import TestCase

from referentiel.models import Entrepot

from .journal import executer
from .models import JournalAction
from .roles import ROLES


class OperationImpossible(Exception):
    pass


class SocleActions(TestCase):

    def setUp(self):
        call_command("creer_roles", verbosity=0)
        U = get_user_model()
        self.logisticien = U.objects.create_user("logisticien", password="x")
        self.logisticien.groups.add(Group.objects.get(name="Logistique"))
        self.direction = U.objects.create_user("direction", password="x")
        self.direction.groups.add(Group.objects.get(name="Direction"))

    def test_les_sept_roles(self):
        self.assertEqual(set(Group.objects.values_list("name", flat=True)), set(ROLES))
        self.assertTrue(self.logisticien.has_perm("backoffice.agir_logistique"))
        self.assertFalse(self.direction.has_perm("backoffice.agir_logistique"))
        self.assertTrue(self.direction.has_perm("backoffice.view_journalaction"))

    def test_creer_roles_est_rejouable(self):
        call_command("creer_roles", verbosity=0)
        self.assertEqual(Group.objects.count(), 7)

    def test_action_reussie_journalisee(self):
        statut, _, res = executer(self.logisticien, "agir_logistique", "test", "commande", "CMD1", "Essai",
                                  lambda: {"ok": 1})
        self.assertEqual((statut, res), ("reussie", {"ok": 1}))
        j = JournalAction.objects.get()
        self.assertEqual((j.statut, j.nom_utilisateur, j.objet_id), ("reussie", "logisticien", "CMD1"))
        self.assertIn('"ok": 1', j.apres)

    def test_droit_absent_refuse_sans_ecrire(self):
        appels = []
        statut, _, _ = executer(self.direction, "agir_logistique", "test", "commande", "CMD1", "Essai",
                                lambda: appels.append(1))
        self.assertEqual(statut, "refusee")
        self.assertEqual(appels, [])
        self.assertEqual(JournalAction.objects.get().statut, "refusee")

    def test_refus_metier_annule_l_operation(self):
        def operation():
            Entrepot.objects.all().delete()          # écrit puis échoue : doit être annulé
            raise OperationImpossible("colis déjà livré")
        n = Entrepot.objects.count()
        statut, message, _ = executer(self.logisticien, "agir_logistique", "livrer", "commande", "CMD1", "Livrer",
                                      operation)
        self.assertEqual((statut, message), ("refusee", "colis déjà livré"))
        self.assertEqual(Entrepot.objects.count(), n)
        self.assertEqual(JournalAction.objects.get().statut, "refusee")

    def test_erreur_technique_journalisee(self):
        statut, _, _ = executer(self.logisticien, "agir_logistique", "x", "commande", "CMD1", "x", lambda: 1 / 0)
        self.assertEqual(statut, "erreur")
        self.assertIn("ZeroDivisionError", JournalAction.objects.get().message)
