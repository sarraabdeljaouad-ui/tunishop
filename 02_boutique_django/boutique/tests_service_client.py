"""
Tests : Service client et Paramètres de l'espace client.
Lancés avec : python manage.py test boutique.tests_service_client --settings=tunishop.settings_test
"""
from datetime import datetime
from decimal import Decimal

import re

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from clients.models import Client
from commandes.models import Commande
from evenements.models import Evenement
from referentiel.models import Gouvernorat
from sav import operations as SAV
from sav.models import DemandeClient

from .models import CompteurIdentifiant

MDP = "Jasmin-2026!"
D = Decimal


class ServiceClientTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        tunis = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis",
                                           zone_livraison="Z1")
        U = get_user_model()

        def client(cid, email, prenom):
            return Client.objects.create(
                client_id=cid, type_client="particulier", prenom=prenom, nom="Test", genre="F",
                email=email, telephone="+21625089224", gouvernorat=tunis, ville="Tunis",
                date_inscription=datetime(2024, 4, 2), canal_inscription="acces_direct",
                compte=U.objects.create_user(email, email, MDP))
        cls.nour = client("CLI007402", "nour@test.tn", "Nour")
        cls.omar = client("CLI000001", "omar@test.tn", "Omar")

        def commande(cid, cl, quand):
            return Commande.objects.create(
                commande_id=cid, client=cl, date_commande=quand, canal="site_web", appareil="ordinateur",
                gouvernorat_livraison=tunis, ville_livraison="Tunis", mode_paiement="carte_bancaire", nb_lignes=1,
                nb_articles=1, sous_total_ttc=D("40.000"), remise_coupon_ttc=0, frais_livraison_ttc=D("7.000"),
                montant_total_ttc=D("47.000"), statut_commande="expediee")
        cls.c1 = commande("CMD0000010", cls.nour, datetime(2026, 12, 3, 10, 0))
        cls.c2 = commande("CMD0000020", cls.nour, datetime(2026, 12, 8, 10, 0))
        cls.c_omar = commande("CMD0000030", cls.omar, datetime(2026, 12, 5, 10, 0))
        CompteurIdentifiant.objects.create(prefixe="DEM", dernier_numero=0, largeur=6, table_cible="demande_client")

    def setUp(self):
        self.client.login(username="nour@test.tn", password=MDP)

    def envoyer(self, commande="CMD0000010", motif="retard_livraison", message="Mon colis n'est pas arrivé."):
        return self.client.post(reverse("boutique:nouvelle_demande"),
                                {"commande": commande, "motif": motif, "message": message})

    # ---------------------------------------------------------------- page publique
    def test_visiteur_invite_a_se_connecter(self):
        self.client.logout()
        r = self.client.get(reverse("boutique:service_client"))
        self.assertContains(r, "Se connecter")
        self.assertContains(r, "Aucun e-mail n'est envoyé")

    def test_client_connecte_va_a_ses_demandes(self):
        self.assertRedirects(self.client.get(reverse("boutique:service_client")), reverse("boutique:mes_demandes"))

    # ---------------------------------------------------------------- demandes
    def test_demande_creee_avec_son_evenement(self):
        r = self.envoyer()
        self.assertRedirects(r, reverse("boutique:mes_demandes"))
        d = DemandeClient.objects.get()
        self.assertEqual((d.demande_id, d.commande_id, d.client_id, d.statut), ("DEM000001", "CMD0000010", "CLI007402", "ouverte"))
        e = Evenement.objects.get(type_evenement="demande_client")
        self.assertEqual((e.commande_id, e.client_id), ("CMD0000010", "CLI007402"))
        self.assertEqual(e.details, {"motif_demande": "retard_livraison"})       # jamais le message
        self.assertContains(self.client.get(reverse("boutique:mes_demandes")), "En attente de réponse")

    def test_commande_d_un_autre_client_refusee(self):
        r = self.envoyer(commande="CMD0000030")
        self.assertEqual(r.status_code, 200)                              # le formulaire la refuse
        self.assertFalse(DemandeClient.objects.exists())
        with self.assertRaises(SAV.DemandeImpossible):
            SAV.creer_demande(self.nour, "CMD0000030", "autre", "Question", datetime(2026, 12, 21))

    def test_une_seule_demande_ouverte_par_commande(self):
        self.envoyer()
        self.envoyer(message="Toujours rien.")
        self.assertEqual(DemandeClient.objects.count(), 1)
        self.assertEqual(Evenement.objects.filter(type_evenement="demande_client").count(), 1)
        self.envoyer(commande="CMD0000020")                               # autre commande : acceptée
        self.assertEqual(DemandeClient.objects.count(), 2)

    def test_message_vide_ou_trop_long_refuse(self):
        self.envoyer(message="   ")
        self.envoyer(message="x" * (SAV.LONGUEUR_MAX_MESSAGE + 1))
        self.assertFalse(DemandeClient.objects.exists())

    def test_commande_preremplie_depuis_le_suivi(self):
        r = self.client.get(reverse("boutique:nouvelle_demande") + "?commande=CMD0000020")
        self.assertContains(r, '<option value="CMD0000020" selected>')
        self.assertContains(r, "47,000")                                   # montant au format français
        suivi = self.client.get(reverse("boutique:suivi", args=["CMD0000020"]))
        self.assertContains(suivi, reverse("boutique:nouvelle_demande") + "?commande=CMD0000020")

    def test_reponse_visible_par_le_client(self):
        self.envoyer()
        DemandeClient.objects.update(statut="repondue", reponse="Le colis arrive demain.",
                                     date_reponse=datetime(2026, 12, 21, 15, 0))
        r = self.client.get(reverse("boutique:mes_demandes"))
        self.assertContains(r, "Le colis arrive demain.")
        self.assertContains(r, "Répondue")

    def test_demandes_d_un_autre_client_invisibles(self):
        SAV.creer_demande(self.omar, "CMD0000030", "autre", "Question d'Omar", datetime(2026, 12, 21))
        self.assertNotContains(self.client.get(reverse("boutique:mes_demandes")), "Question d'Omar")

    # ---------------------------------------------------------------- paramètres
    def test_coordonnees_modifiees(self):
        r = self.client.post(reverse("boutique:parametres"),
                             {"action": "profil", "telephone": "91 778 955", "opt_in_email": "on"})
        self.assertRedirects(r, reverse("boutique:parametres"))
        self.nour.refresh_from_db()
        self.assertEqual((self.nour.telephone, self.nour.opt_in_email, self.nour.opt_in_sms), ("+21691778955", True, False))
        self.assertEqual(self.nour.email, "nour@test.tn")                  # l'email ne change pas

    def test_telephone_invalide_refuse(self):
        r = self.client.post(reverse("boutique:parametres"), {"action": "profil", "telephone": "1234"})
        self.assertContains(r, "Le numéro doit compter 8 chiffres.")
        self.nour.refresh_from_db()
        self.assertEqual(self.nour.telephone, "+21625089224")

    def test_mot_de_passe_change_en_restant_connecte(self):
        r = self.client.post(reverse("boutique:parametres"), {
            "action": "mot_de_passe", "old_password": MDP, "new_password1": "Olivier-2027!", "new_password2": "Olivier-2027!"})
        self.assertRedirects(r, reverse("boutique:parametres"))
        self.assertEqual(self.client.get(reverse("boutique:mes_demandes")).status_code, 200)   # toujours connectée
        self.client.logout()
        self.assertTrue(self.client.login(username="nour@test.tn", password="Olivier-2027!"))

    def test_ancien_mot_de_passe_faux_refuse(self):
        self.client.post(reverse("boutique:parametres"), {
            "action": "mot_de_passe", "old_password": "faux", "new_password1": "Olivier-2027!", "new_password2": "Olivier-2027!"})
        self.client.logout()
        self.assertTrue(self.client.login(username="nour@test.tn", password=MDP))

    # ---------------------------------------------------------------- mot de passe oublié
    def test_mot_de_passe_oublie_de_bout_en_bout(self):
        self.client.logout()
        self.assertContains(self.client.get(reverse("boutique:connexion")), reverse("boutique:mdp_oublie"))
        r = self.client.post(reverse("boutique:mdp_oublie"), {"email": "nour@test.tn"})
        self.assertRedirects(r, reverse("boutique:mdp_envoye"))
        self.assertEqual(len(mail.outbox), 1)                                # moteur de test : rien ne part
        lien = re.search(r"https?://[^/]+(/compte/reinitialiser/\S+)", mail.outbox[0].body).group(1)
        r = self.client.get(lien, follow=True)                                # Django cache le jeton puis redirige
        self.assertContains(r, "Nouveau mot de passe")
        r = self.client.post(r.redirect_chain[-1][0], {"new_password1": "Figuier-2027!", "new_password2": "Figuier-2027!"})
        self.assertRedirects(r, reverse("boutique:mdp_termine"))
        self.assertTrue(self.client.login(username="nour@test.tn", password="Figuier-2027!"))

    def test_mot_de_passe_oublie_email_inconnu_meme_reponse(self):
        self.client.logout()
        r = self.client.post(reverse("boutique:mdp_oublie"), {"email": "personne@test.tn"})
        self.assertRedirects(r, reverse("boutique:mdp_envoye"))             # on ne dit pas si le compte existe
        self.assertEqual(len(mail.outbox), 0)

    def test_lien_invalide(self):
        self.client.logout()
        r = self.client.get(reverse("boutique:mdp_reinitialiser", args=["Mg", "faux-jeton"]))
        self.assertContains(r, "Lien expiré")
