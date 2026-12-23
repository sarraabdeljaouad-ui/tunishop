"""Tests : comptes et du seuil de ponctualité. Lancés avec : python manage.py test boutique"""
import re
import time
from datetime import date, datetime
from unittest import mock

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase
from django.urls import reverse

from clients.models import Client
from referentiel.models import Gouvernorat

from . import livraison_stats
from .models import CompteurIdentifiant

User = get_user_model()
MDP = "Jasmin-2026!"


def client_historique(cid, email, tel="+21691778955", g=None):
    return Client.objects.create(
        client_id=cid, type_client="particulier", prenom="Khadija", nom="Saidi", genre="F", email=email,
        telephone=tel, gouvernorat=g, ville="Tunis", date_inscription=datetime(2024, 4, 2, 10, 0),
        canal_inscription="acces_direct")


class ComptesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.tunis = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis",
                                               zone_livraison="Z1")
        CompteurIdentifiant.objects.create(prefixe="CLI", dernier_numero=16000, largeur=6, table_cible="client")
        client_historique("CLI000101", "khadija.saidi@gmail.com", g=cls.tunis)
        client_historique("CLI000102", "partage@yahoo.fr", g=cls.tunis)
        client_historique("CLI000103", "Partage@yahoo.fr", g=cls.tunis)   # même email, casse différente

    def inscrire(self, email="nour.benali@gmail.com", **autres):
        donnees = {"type_client": "particulier", "date_naissance": "1995-03-14",
                   "prenom": "Nour", "nom": "Ben Ali", "genre": "F", "email": email, "telephone": "22 123 456",
                   "gouvernorat": "G01", "ville": "La Marsa", "mot_de_passe": MDP, "confirmation": MDP}
        donnees.update(autres)
        return self.client.post(reverse("boutique:inscription"), donnees)

    # ---------------------------------------------------------------- inscription
    def test_inscription_cree_client_et_compte_et_connecte(self):
        r = self.inscrire()
        self.assertRedirects(r, reverse("boutique:compte"))
        c = Client.objects.get(client_id="CLI016001")
        self.assertEqual((c.email, c.telephone, c.compte.username), ("nour.benali@gmail.com", "+21622123456",
                                                                   "nour.benali@gmail.com"))
        self.assertContains(self.client.get(reverse("boutique:compte")), "Bonjour Nour")

    def test_inscription_refusee_si_email_d_un_client_historique(self):
        r = self.inscrire(email="KHADIJA.SAIDI@gmail.com")
        self.assertContains(r, "réactive ton espace")
        self.assertFalse(Client.objects.filter(client_id="CLI016001").exists())
        self.assertEqual(CompteurIdentifiant.objects.get(prefixe="CLI").dernier_numero, 16000)

    def test_mot_de_passe_trop_simple_refuse(self):
        r = self.inscrire(mot_de_passe="12345678", confirmation="12345678")
        self.assertEqual(r.status_code, 200)
        self.assertFalse(User.objects.exists())

    def test_telephone_invalide(self):
        self.assertContains(self.inscrire(telephone="12"), "8 chiffres")

    # ---------------------------------------------------------------- type, âge, professionnel
    def test_particulier_avec_sa_date_de_naissance(self):
        self.inscrire()
        c = Client.objects.get(client_id="CLI016001")
        self.assertEqual((c.type_client, c.date_naissance, c.raison_sociale, c.matricule_fiscal),
                         ("particulier", date(1995, 3, 14), None, None))

    def test_particulier_sans_date_de_naissance_refuse(self):
        self.assertContains(self.inscrire(date_naissance=""), "obligatoire pour un particulier")
        self.assertFalse(Client.objects.filter(client_id="CLI016001").exists())

    def test_moins_de_18_ans_refuse(self):
        aujourdhui = date.today()
        mineur = aujourdhui.replace(year=aujourdhui.year - 17).isoformat()
        self.assertContains(self.inscrire(date_naissance=mineur), "18 ans")
        majeur = date(aujourdhui.year - 18, aujourdhui.month, 1).isoformat()
        self.assertRedirects(self.inscrire(date_naissance=majeur), reverse("boutique:compte"))

    def test_professionnel(self):
        r = self.inscrire(type_client="professionnel", date_naissance="1980-01-01",
                          raison_sociale="Ben Ali Services Sarl", matricule_fiscal="1234567a/b/m/000")
        self.assertRedirects(r, reverse("boutique:compte"))
        c = Client.objects.get(client_id="CLI016001")
        # pas de date de naissance pour un professionnel, matricule en majuscules
        self.assertEqual((c.type_client, c.date_naissance, c.raison_sociale, c.matricule_fiscal),
                         ("professionnel", None, "Ben Ali Services Sarl", "1234567A/B/M/000"))

    def test_professionnel_sans_raison_sociale_ni_matricule_valide(self):
        r = self.inscrire(type_client="professionnel", raison_sociale="", matricule_fiscal="12345")
        self.assertContains(r, "raison sociale est obligatoire")
        self.assertContains(r, "Format attendu")
        self.assertFalse(Client.objects.filter(client_id="CLI016001").exists())

    # ---------------------------------------------------------------- réactivation (par lien)
    def demander(self, email, tel):
        return self.client.post(reverse("boutique:reactivation"), {"email": email, "telephone": tel})

    def lien_recu(self):
        self.assertEqual(len(mail.outbox), 1)
        return re.search(r"https?://[^/\s]+(/compte/reactivation/\S+)", mail.outbox[-1].body).group(1)

    def reactiver(self, email, tel):
        self.demander(email, tel)
        return self.client.post(self.lien_recu(), {"mot_de_passe": MDP, "confirmation": MDP})

    def test_reactivation_d_un_client_historique(self):
        r = self.demander("Khadija.Saidi@gmail.com", "91 778 955")
        self.assertRedirects(r, reverse("boutique:reactivation_envoyee"))
        self.assertIsNone(Client.objects.get(client_id="CLI000101").compte)    # rien n'est créé sans le lien
        self.assertEqual(mail.outbox[0].to, ["khadija.saidi@gmail.com"])
        r = self.client.post(self.lien_recu(), {"mot_de_passe": MDP, "confirmation": MDP})
        self.assertRedirects(r, reverse("boutique:compte"))
        self.assertEqual(Client.objects.get(client_id="CLI000101").compte.username, "khadija.saidi@gmail.com")
        # puis connexion classique
        self.client.post(reverse("boutique:deconnexion"))
        r = self.client.post(reverse("boutique:connexion"), {"username": "KHADIJA.SAIDI@gmail.com", "password": MDP})
        self.assertRedirects(r, reverse("boutique:compte"))

    def test_reactivation_refusee_si_email_partage(self):
        self.assertContains(self.demander("partage@yahoo.fr", "91778955"), "contacte le service client")
        self.assertEqual(len(mail.outbox), 0)
        self.assertFalse(User.objects.exists())

    def test_reactivation_refusee_si_telephone_faux_sans_reveler_l_email(self):
        r1 = self.demander("khadija.saidi@gmail.com", "99 999 999")
        r2 = self.demander("inconnu@gmail.com", "91 778 955")
        for r in (r1, r2):
            self.assertContains(r, "Aucun client ne correspond")
        self.assertEqual(len(mail.outbox), 0)

    def test_double_reactivation(self):
        self.reactiver("khadija.saidi@gmail.com", "91778955")
        self.client.post(reverse("boutique:deconnexion"))
        self.assertContains(self.demander("khadija.saidi@gmail.com", "91778955"), "déjà activé")

    def test_lien_deja_utilise_ou_falsifie(self):
        self.demander("khadija.saidi@gmail.com", "91778955")
        lien = self.lien_recu()
        self.client.post(lien, {"mot_de_passe": MDP, "confirmation": MDP})
        self.client.post(reverse("boutique:deconnexion"))
        self.assertContains(self.client.get(lien), "Lien invalide ou expiré", status_code=400)
        self.assertContains(self.client.get(lien[:-4] + "abc/"), "Lien invalide ou expiré", status_code=400)

    def test_lien_expire_apres_une_heure(self):
        self.demander("khadija.saidi@gmail.com", "91778955")
        lien = self.lien_recu()
        with mock.patch("django.core.signing.time.time", return_value=time.time() + 3601):
            self.assertContains(self.client.get(lien), "Lien invalide ou expiré", status_code=400)
        self.assertIsNone(Client.objects.get(client_id="CLI000101").compte)

    def test_lien_annule_si_l_email_change(self):
        self.demander("khadija.saidi@gmail.com", "91778955")
        lien = self.lien_recu()
        Client.objects.filter(client_id="CLI000101").update(email="autre@gmail.com")
        self.assertContains(self.client.get(lien), "Lien invalide ou expiré", status_code=400)

    # ---------------------------------------------------------------- accès
    def test_mon_compte_exige_une_connexion(self):
        r = self.client.get(reverse("boutique:compte"))
        self.assertRedirects(r, reverse("boutique:connexion") + "?next=" + reverse("boutique:compte"))

    def test_deconnexion_seulement_en_post(self):
        self.assertEqual(self.client.get(reverse("boutique:deconnexion")).status_code, 405)


class SeuilPonctualiteTests(TestCase):
    def test_un_transporteur_avec_trop_peu_de_colis_n_est_pas_classe(self):
        stats = [{"nom": "TunExpress", "livrees": 45, "taux_retard": 0.0},
                 {"nom": "Rapid Colis", "livrees": 511, "taux_retard": 5.1}]
        with mock.patch.object(livraison_stats, "ponctualite", return_value=stats):
            self.assertEqual(livraison_stats.plus_ponctuel("Sud-Est")["nom"], "Rapid Colis")
        with mock.patch.object(livraison_stats, "ponctualite", return_value=stats[:1]):
            self.assertIsNone(livraison_stats.plus_ponctuel("Sud-Est"))
