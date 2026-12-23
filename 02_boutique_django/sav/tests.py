"""
Tests : lot back-office : réponse et clôture d'une demande, par le journal du back-office.
Lancés avec : python manage.py test sav --settings=tunishop.settings_test
"""
from datetime import datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase

from backoffice import services
from backoffice.journal import executer
from backoffice.models import JournalAction
from boutique.models import CompteurIdentifiant
from clients.models import Client
from commandes.models import Commande
from referentiel.models import Gouvernorat

from . import operations as SAV
from .models import DemandeClient

D = Decimal


class DemandesBackOfficeTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        tunis = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis",
                                           zone_livraison="Z1")
        cls.nour = Client.objects.create(
            client_id="CLI007402", type_client="particulier", prenom="Nour", nom="Test", genre="F",
            email="nour@test.tn", telephone="+21625089224", gouvernorat=tunis, ville="Tunis",
            date_inscription=datetime(2024, 4, 2), canal_inscription="acces_direct")
        Commande.objects.create(
            commande_id="CMD0000010", client=cls.nour, date_commande=datetime(2026, 12, 3), canal="site_web",
            appareil="ordinateur", gouvernorat_livraison=tunis, ville_livraison="Tunis", mode_paiement="carte_bancaire",
            nb_lignes=1, nb_articles=1, sous_total_ttc=D("40"), remise_coupon_ttc=0, frais_livraison_ttc=D("7"),
            montant_total_ttc=D("47"), statut_commande="expediee")
        CompteurIdentifiant.objects.create(prefixe="DEM", dernier_numero=0, largeur=6, table_cible="demande_client")
        U = get_user_model()
        cls.ventes = U.objects.create_user("ventes_test", password="x")
        g = Group.objects.create(name="Ventes et marketing")
        g.permissions.add(Permission.objects.get(codename="agir_ventes"))
        cls.ventes.groups.add(g)
        cls.finance = U.objects.create_user("finance_test", password="x")

    def setUp(self):
        self.d = SAV.creer_demande(self.nour, "CMD0000010", "retard_livraison", "Où est mon colis ?",
                                   datetime(2026, 12, 21, 21, 8))

    def repondre(self, utilisateur, texte="Votre colis arrive demain."):
        return executer(utilisateur, "agir_ventes", "repondre_demande", "demande", self.d.demande_id,
                        f"Réponse à {self.d.demande_id} (commande CMD0000010)",
                        lambda: {"demande": SAV.repondre_demande(self.d.demande_id, texte, utilisateur.username,
                                                                 datetime(2026, 12, 21, 22)).demande_id})

    def test_reponse_enregistree_et_journal_sans_texte(self):
        statut, _, _ = self.repondre(self.ventes)
        self.assertEqual(statut, "reussie")
        self.d.refresh_from_db()
        self.assertEqual((self.d.statut, self.d.reponse, self.d.nom_repondant),
                         ("repondue", "Votre colis arrive demain.", "ventes_test"))
        j = JournalAction.objects.get(action="repondre_demande")
        self.assertNotIn("Votre colis arrive demain.", str(j.__dict__))        # le texte ne va pas au journal

    def test_hors_role_refuse_sans_ecriture(self):
        statut, _, _ = self.repondre(self.finance)
        self.assertEqual(statut, "refusee")
        self.d.refresh_from_db()
        self.assertEqual(self.d.statut, "ouverte")

    def test_reponse_vide_refusee(self):
        statut, _, _ = self.repondre(self.ventes, texte="  ")
        self.assertEqual(statut, "refusee")

    def test_cloture_puis_plus_de_reponse(self):
        SAV.clore_demande(self.d.demande_id)
        self.d.refresh_from_db()
        self.assertEqual(self.d.statut, "close")
        statut, message, _ = self.repondre(self.ventes)
        self.assertEqual(statut, "refusee")
        with self.assertRaises(SAV.DemandeImpossible):
            SAV.clore_demande(self.d.demande_id)

    def test_lecture_par_commande_et_par_client(self):
        par_commande = services.demandes(commande_id="CMD0000010")
        self.assertEqual([x["demande_id"] for x in par_commande], ["DEM000001"])
        self.assertEqual(par_commande[0]["motif"], "Retard de livraison")
        self.assertEqual(len(services.demandes(client_id="CLI007402")), 1)
        self.assertEqual(services.demandes(commande_id="CMD9999999"), [])

    def test_nouvelle_demande_possible_apres_cloture(self):
        SAV.clore_demande(self.d.demande_id)
        d2 = SAV.creer_demande(self.nour, "CMD0000010", "autre", "Autre question", datetime(2026, 12, 22))
        self.assertEqual(d2.demande_id, "DEM000002")
        self.assertEqual(DemandeClient.objects.count(), 2)
