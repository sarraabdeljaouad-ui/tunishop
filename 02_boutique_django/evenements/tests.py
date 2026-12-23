from datetime import datetime

from django.test import TestCase

from tunishop.horloge import horloge_simulee

from .journal import enregistrer
from .models import Evenement


class JournalTests(TestCase):
    def test_evenement_date_par_l_horloge(self):
        with horloge_simulee(datetime(2026, 3, 15, 10, 0)):
            e = enregistrer("recherche", session_cle="SIM-0001", texte="enceinte bluetooth", resultats=6)
        self.assertEqual(e.horodatage, datetime(2026, 3, 15, 10, 0))
        self.assertEqual(e.details, {"texte": "enceinte bluetooth", "resultats": 6})

    def test_type_inconnu_refuse(self):
        with self.assertRaises(ValueError):
            enregistrer("achat_magique", session_cle="SIM-0001")
        self.assertEqual(Evenement.objects.count(), 0)

    def test_session_obligatoire(self):
        with self.assertRaises(ValueError):
            enregistrer("page_vue")

    def test_evenement_depuis_une_vraie_requete(self):
        # La page d'accueil de l'administration suffit à créer une session.
        reponse = self.client.get("/admin/login/")
        requete = reponse.wsgi_request
        e = enregistrer("page_vue", requete, page="/admin/login/")
        self.assertTrue(e.session_cle)
        self.assertIsNone(e.client)
