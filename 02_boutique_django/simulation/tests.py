"""
Tests : le moteur de la simulation.
Lancés avec : python manage.py test simulation
"""
from collections import Counter
from datetime import date
from decimal import Decimal

from unittest import mock

from django.core.cache import cache
from django.test import RequestFactory, TestCase, override_settings

from boutique import commande as C
from evenements.journal import cle_session as cle_journal

from catalogue.models import Categorie, Produit
from evenements.models import Evenement

from . import calendrier as K
from django.contrib.auth import get_user_model

import numpy as np

from boutique.models import Panier
from clients.models import Adresse, Client
from commandes.models import Commande
from logistique.models import Livraison
from stocks.models import MouvementStock

from .moteur import SimulationRefusee, annuler, cle_session, simuler, verifier_periode
from .population import JAMAIS, SEGMENTS, mesurer_taux, segments, tirer_acheteurs

User = get_user_model()
from .tirages import Tirages

AUJOURDHUI = date(2026, 12, 10)


class CalendrierTests(TestCase):
    def test_total_exact(self):
        self.assertEqual(sum(K.cibles().values()), 42_989)

    def test_la_premiere_partie_de_l_annee_garde_ses_cibles(self):
        # empreinte des 344 cibles simulées avec l'ancienne fin d'année (10/12) et 40 000 commandes
        import hashlib
        debut = {d: n for d, n in K.cibles().items() if d <= K.FIN_PREMIERE_PARTIE}
        self.assertEqual((len(debut), sum(debut.values())), (344, 40_000))
        empreinte = hashlib.sha256(",".join(str(debut[d]) for d in sorted(debut)).encode()).hexdigest()
        self.assertEqual(empreinte[:16], "e516e9114b6218cc")

    def test_inscriptions_au_meme_rythme(self):
        c = K.cibles(K.TOTAL_INSCRIPTIONS)
        self.assertAlmostEqual(sum(n for d, n in c.items() if d <= K.FIN_PREMIERE_PARTIE), 7_275, delta=1)

    def test_periode_de_2026(self):
        c = K.cibles()
        self.assertEqual(min(c), date(2026, 1, 1))
        self.assertEqual(max(c), date(2026, 12, 31))

    def test_facteurs_de_l_historique(self):
        j = K.jour_calendrier
        self.assertEqual(j(date(2026, 3, 15)).periode, "pre_aid_fitr")        # 10 derniers jours du Ramadan
        self.assertAlmostEqual(j(date(2026, 3, 5)).facteur, 1.0 * 1.25 * 1.2)  # jeudi, soldes et Ramadan
        self.assertAlmostEqual(j(date(2026, 3, 20)).facteur, 0.92 * 0.75)      # vendredi férié (Aïd, Indépendance)
        self.assertAlmostEqual(j(date(2026, 11, 27)).facteur, 0.92 * 1.7 * 1.6)  # Black Friday
        self.assertTrue(j(date(2026, 2, 19)).ramadan)
        self.assertFalse(j(date(2026, 3, 20)).ramadan)

    def test_le_black_friday_est_le_jour_le_plus_charge(self):
        c = K.cibles()
        self.assertEqual(max(c, key=c.get), date(2026, 11, 27))

    def test_les_jours_varient_comme_en_2025(self):
        # même mesure que sur 2025 : log(jour / médiane des 14 voisins), jour de semaine corrigé
        import numpy as np
        c = K.cibles()
        ds = sorted(c)
        adj = np.array([c[d] / K.FACTEUR_JOUR[d.weekday()] for d in ds])
        res = np.array([np.log(adj[i] / np.median(np.r_[adj[i - 7:i], adj[i + 1:i + 8]])) for i in range(7, len(ds) - 7)])
        mad = 1.4826 * np.median(np.abs(res - np.median(res)))
        self.assertTrue(0.15 < mad < 0.20, mad)      # 2025 : 0,173

    def test_une_cible_ne_depend_pas_du_decoupage(self):
        c = K.cibles()
        bloc = K.cibles(du=date(2026, 7, 1), au=date(2026, 9, 30))
        self.assertEqual(bloc, {d: n for d, n in c.items() if date(2026, 7, 1) <= d <= date(2026, 9, 30)})


class TiragesTests(TestCase):
    def test_meme_graine_meme_resultat(self):
        a, b = Tirages(42), Tirages(42)
        self.assertEqual([a.canal_appareil() for _ in range(50)], [b.canal_appareil() for _ in range(50)])

    def test_application_toujours_sur_mobile(self):
        t = Tirages(1)
        for _ in range(500):
            canal, appareil = t.canal_appareil()
            if canal != "site_web":
                self.assertEqual(appareil, "mobile")

    def test_repartition_proche_de_2025(self):
        t = Tirages(3)
        n = Counter(t.canal_appareil()[0] for _ in range(20_000))
        self.assertAlmostEqual(n["application_mobile"] / 20_000, 0.467, delta=0.015)
        self.assertAlmostEqual(n["site_web"] / 20_000, 0.412, delta=0.015)


class GardeFousTests(TestCase):
    def test_pas_de_date_apres_aujourd_hui(self):
        with self.assertRaises(SimulationRefusee):
            verifier_periode(date(2026, 12, 1), date(2026, 12, 10), aujourd_hui=date(2026, 12, 5))

    def test_la_fin_de_l_annee_attend_le_1er_janvier(self):
        fin = date(2026, 12, 11), date(2026, 12, 31)
        for jour in (date(2026, 12, 24), date(2026, 12, 31)):
            with self.assertRaises(SimulationRefusee):
                verifier_periode(*fin, aujourd_hui=jour)
            with self.assertRaises(SimulationRefusee):                       # ni en partie
                verifier_periode(date(2026, 12, 11), date(2026, 12, 20), aujourd_hui=jour)
        verifier_periode(*fin, aujourd_hui=date(2027, 1, 1))
        verifier_periode(date(2026, 12, 1), date(2026, 12, 10), aujourd_hui=AUJOURDHUI)

    def test_pas_hors_de_2026(self):
        with self.assertRaises(SimulationRefusee):
            verifier_periode(date(2025, 12, 31), date(2026, 1, 2), aujourd_hui=AUJOURDHUI)

    def test_cle_de_session(self):
        self.assertEqual(cle_session(3, date(2026, 1, 5), 12), "SIM-0003-20260105-00012")


def peupler():
    """Un petit monde : un gouvernorat, des clients inscrits en 2025 sans compte, et trois cas sans réactivation."""
    from datetime import datetime
    from boutique.models import CompteurIdentifiant
    from clients.models import Client
    from referentiel.models import Gouvernorat

    from referentiel.models import Entrepot, Transporteur
    from stocks.models import MouvementStock

    g = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis", zone_livraison="Z1")
    e = Entrepot.objects.create(entrepot_id="ENT01", nom_entrepot="Tunis", ville="Tunis", gouvernorat=g,
                                date_ouverture=date(2020, 1, 1), surface_m2=1000)
    g.entrepot_rattachement = e
    g.save()
    Transporteur.objects.create(transporteur_id="TR02", nom_transporteur="TunExpress", couverture="national",
                                cout_base_ht=Decimal("7.8"), ecart_delai_moyen_j=Decimal("-0.3"),
                                date_debut_contrat=date(2020, 6, 1))
    for pref, n, larg, table in [("CLI", 16000, 6, "client"), ("CMD", 66268, 7, "commande"),
                                 ("LIG", 115903, 8, "ligne_commande"), ("PAY", 64493, 7, "paiement"),
                                 ("LIV", 61793, 7, "livraison"), ("MVT", 140184, 7, "mouvement_stock"),
                                 ("RMB", 8815, 6, "remboursement"), ("AVI", 9314, 6, "avis"),
                                 ("CF", 10370, 6, "commande_fournisseur"), ("LCF", 11793, 7, "ligne_commande_fournisseur"),
                                 ("INV", 56562, 7, "inventaire_mensuel"),
                                 ("CMP", 152, 4, "campagne"), ("MKT", 3427, 6, "depense_marketing")]:
        CompteurIdentifiant.objects.create(prefixe=pref, dernier_numero=n, largeur=larg, table_cible=table)
    MouvementStock.objects.create(mouvement_id="MVT0000001", date_mouvement=datetime(2025, 1, 1), produit_id="PRD0001",
                                  entrepot=e, type_mouvement="reception_fournisseur", quantite=100000,
                                  reference_id="CF0001", cout_unitaire_ht=Decimal("10.000"))
    fiche = dict(type_client="particulier", genre="F", gouvernorat=g, ville="Tunis",
                 canal_inscription="reseaux_sociaux", date_inscription=datetime(2025, 6, 1, 10, 0),
                 date_naissance=date(1995, 6, 1))
    for k in range(1, 41):
        Client.objects.create(client_id=f"CLI{k:06d}", prenom="Amira", nom="Gharbi", email=f"amira.gharbi{k}@gmail.com",
                              telephone=f"+2162000{k:04d}", **fiche)
    # la moitié des inscrits 2025 sont des professionnels dans ce petit monde : les deux cas sortent vite
    for k in range(50, 90):
        Client.objects.create(client_id=f"CLI{k:06d}", prenom="Zied", nom="Sfar", email=f"zied.sfar{k}@gmail.com",
                              telephone=f"+2162200{k:04d}", **{**fiche, "type_client": "professionnel",
                              "date_naissance": None, "raison_sociale": "Sfar Services Sarl",
                              "matricule_fiscal": "7896641R/B/M/000"})
    Client.objects.create(client_id="CLI000041", prenom="Sans", nom="Email", email=None, telephone="+21620009999", **fiche)
    for k in (42, 43):
        Client.objects.create(client_id=f"CLI{k:06d}", prenom="Email", nom="Partage", email="partage@gmail.com",
                              telephone=f"+2162100{k:04d}", **fiche)


TAILLE = dict(total=4000, total_inscriptions=800)   # environ 12 commandes et 2 inscriptions par jour début janvier


@override_settings(ALLOWED_HOSTS=["localhost"])
class MondeSimule(TestCase):
    @classmethod
    def setUpTestData(cls):
        cat = Categorie.objects.create(categorie_id="CAT16", categorie="Épicerie fine", sous_categorie="Produits du terroir",
                                       taux_tva=7, taux_retour_cible=Decimal("0.01"), marge_brute_cible=Decimal("0.3"))
        Produit.objects.create(produit_id="PRD0001", sku="SKU-1", nom_produit="Huile d'olive", categorie=cat, marque="Test",
                               prix_catalogue_ttc_actuel=Decimal("20.000"), cout_achat_unitaire_ht_actuel=Decimal("10.000"),
                               taux_tva=7, poids_kg=Decimal("1.000"), date_lancement=date(2023, 1, 1))
        peupler()

    def setUp(self):
        cache.clear()

    def lancer(self, du=date(2026, 1, 1), au=date(2026, 1, 2), graine=7):
        return simuler(du, au, graine, sortie=lambda m: None, aujourd_hui=AUJOURDHUI, **TAILLE)


@override_settings(ALLOWED_HOSTS=["localhost"])
class MoteurTests(MondeSimule):
    def test_a_blanc_n_ecrit_rien(self):
        simuler(date(2026, 1, 1), date(2026, 1, 2), 7, a_blanc=True, sortie=lambda m: None, aujourd_hui=AUJOURDHUI)
        self.assertEqual(Evenement.objects.count(), 0)

    def test_chaque_session_laisse_une_page_vue_de_son_client(self):
        ex = self.lancer()
        # chaque session ouvre l'accueil une fois, sauf les décisions après la commande,
        # qui ouvrent la page de suivi de leur commande
        evts = Evenement.objects.filter(type_evenement="page_vue", details__page__in=("accueil", "suivi"))
        self.assertEqual(evts.count(), ex.sessions)
        self.assertFalse(evts.filter(client=None).exists())
        self.assertTrue(all(e.session_cle.startswith(f"SIM-{ex.execution_id:04d}-") for e in evts))
        self.assertEqual({e.horodatage.date() for e in evts}, {date(2026, 1, 1), date(2026, 1, 2)})

    def test_commandes_visees_et_inscriptions(self):
        ex = self.lancer()
        cibles, insc = K.cibles(TAILLE["total"]), K.cibles(TAILLE["total_inscriptions"])
        for j in ex.jours.all():
            self.assertEqual(j.acheteurs, cibles[j.jour])          # chaque commande visée a son client
            self.assertEqual(j.inscriptions, insc[j.jour])
            # une session par client venu commander, une par panier abandonné,
            # plus une par inscrit qui ne commande pas
            self.assertEqual(j.abandons, cibles[j.jour])
            self.assertTrue(j.acheteurs + j.abandons <= j.sessions <= j.acheteurs + j.abandons + j.inscriptions)

    def test_chaque_commande_visee_devient_une_commande(self):
        ex = self.lancer()
        cibles = K.cibles(TAILLE["total"])
        for j in ex.jours.all():
            self.assertEqual((j.commandes, j.impossibles), (cibles[j.jour], 0))
        cmd = Commande.objects.filter(commande_id__in=ex.commandes.values("commande_id"))
        self.assertEqual(cmd.count(), sum(j.commandes for j in ex.jours.all()))
        # chaque commande confirmée (et pas annulée depuis) a sa livraison et fait baisser le stock
        for c in cmd.exclude(statut_commande__in=("paiement_echoue", "annulee")):
            self.assertTrue(Livraison.objects.filter(commande=c).exists())
            self.assertTrue(MouvementStock.objects.filter(reference_id=c.commande_id, type_mouvement="vente").exists())
        # le tunnel de vente laisse ses traces
        types = set(Evenement.objects.values_list("type_evenement", flat=True))
        self.assertTrue({"vue_produit", "ajout_panier", "debut_commande", "choix_livraison", "commande_confirmee"} <= types)
        # les paniers abandonnés restent actifs, ceux des commandes sont « commande »
        self.assertTrue(Panier.objects.filter(statut="actif").exists())
        self.assertTrue(Panier.objects.filter(statut="commande").exists())

    def test_inscriptions_par_le_formulaire(self):
        ex = self.lancer()
        inscrits = Client.objects.filter(date_inscription__year=2026)
        self.assertEqual(inscrits.count(), ex.comptes.filter(action="inscription").count())
        for c in inscrits:
            self.assertIsNotNone(c.compte)
            self.assertEqual(c.canal_inscription, "reseaux_sociaux")   # seul canal du petit monde
            self.assertEqual(c.date_inscription.date().year, 2026)

    def test_type_et_age_des_inscrits(self):
        self.lancer(au=date(2026, 1, 9))
        inscrits = Client.objects.filter(date_inscription__year=2026)
        self.assertEqual({c.type_client for c in inscrits}, {"particulier", "professionnel"})
        for c in inscrits:
            if c.type_client == "particulier":
                # le seul âge du petit monde : 30 ans à l'inscription
                self.assertEqual((c.date_inscription.date() - c.date_naissance).days,
                                 (date(2025, 6, 1) - date(1995, 6, 1)).days)
                self.assertIsNone(c.matricule_fiscal)
            else:
                self.assertIsNone(c.date_naissance)
                self.assertRegex(c.matricule_fiscal, r"^\d{7}[A-Z]/[ABDNP]/M/000$")
                self.assertTrue(c.raison_sociale.startswith(c.nom))

    def test_reactivations_par_le_formulaire(self):
        ex = self.lancer()
        reactives = Client.objects.filter(client_id__in=ex.comptes.filter(action="reactivation").values("client_id"))
        self.assertTrue(reactives.exists())
        self.assertFalse(reactives.filter(compte=None).exists())
        # sans email ou avec un email partagé : jamais réactivés
        self.assertFalse(reactives.filter(client_id__in=["CLI000041", "CLI000042", "CLI000043"]).exists())

    def test_un_client_revenu_garde_son_compte(self):
        ex = self.lancer(au=date(2026, 1, 9))
        par_client = Counter(Evenement.objects.values_list("client_id", flat=True))
        revenus = [c for c, n in par_client.items() if n > 1]
        self.assertTrue(revenus)
        # un seul compte par client, même s'il revient plusieurs fois
        self.assertEqual(ex.comptes.filter(client_id__in=revenus, action="reactivation").count(),
                         len(set(revenus) & set(ex.comptes.filter(action="reactivation").values_list("client_id", flat=True))))

    def test_meme_graine_meme_resultat(self):
        ex1 = self.lancer(graine=9)
        r1 = sorted(Evenement.objects.values_list("horodatage", "client_id"))
        annuler(ex1.execution_id, sortie=lambda m: None)
        self.lancer(graine=9)
        r2 = sorted(Evenement.objects.values_list("horodatage", "client_id"))
        self.assertEqual([h for h, _ in r1], [h for h, _ in r2])
        # les historiques revenus sont les mêmes (les nouveaux inscrits changent d'identifiant)
        self.assertEqual([c for _, c in r1 if c < "CLI016000"], [c for _, c in r2 if c < "CLI016000"])

    def test_annulation(self):
        ex = self.lancer()
        annuler(ex.execution_id, sortie=lambda m: None)
        ex.refresh_from_db()
        self.assertEqual((ex.statut, Evenement.objects.count(), ex.jours.count()), ("annulee", 0, 0))
        self.assertFalse(Client.objects.filter(date_inscription__year=2026).exists())
        self.assertFalse(Client.objects.exclude(compte=None).exists())
        self.assertFalse(User.objects.exists())
        # commandes, stock, paniers et adresses défaits
        self.assertFalse(Commande.objects.exists())
        self.assertFalse(MouvementStock.objects.filter(type_mouvement="vente").exists())
        self.assertFalse(Panier.objects.exists())
        self.assertFalse(Adresse.objects.exists())
        self.assertFalse(ex.commandes.exists())

    def test_annulation_refusee_sur_la_base_principale(self):
        with mock.patch("simulation.moteur.nom_base", return_value="TuniShop_OLTP"):
            with self.assertRaises(SimulationRefusee):
                annuler(1, sortie=lambda m: None)


class PopulationTests(TestCase):
    def test_segments(self):
        j = 1000
        insc = np.array([990, 900, 500, 100, 100, 100])
        derniere = np.array([JAMAIS, JAMAIS, JAMAIS, 995, 700, 100])
        n365 = np.array([0, 0, 0, 12, 1, 0])
        noms = [SEGMENTS[k] for k in segments(j, insc, derniere, n365)]
        self.assertEqual(noms, ["J0", "J1", "J2", "F10-r0", "F1-r180", "F0-r730"])

    def test_mesure_sur_un_cas_simple(self):
        # deux clients inscrits en 2024 : l'un commande chaque mois de 2025, l'autre jamais
        clients = [(0, date(2024, 1, 1)), (1, date(2024, 1, 1))]
        commandes = [(0, date(2025, m, 15)) for m in range(1, 13)]
        mesures, _ = mesurer_taux(clients, commandes, 2025)
        self.assertEqual(sum(m[0] for m in mesures.values()), 12)
        self.assertEqual(sum(m[1] for m in mesures.values()), 2 * 365)
        # la première commande compte dans J2 (jamais commandé), les suivantes dans les segments F
        self.assertEqual(mesures["J2"][0], 1)
        self.assertEqual(mesures["F1-r30"][0], 1)

    def test_le_tirage_suit_les_taux(self):
        rng = np.random.default_rng(1)
        seg = np.array([SEGMENTS.index("F20-r0")] * 50 + [SEGMENTS.index("F1-r180")] * 50)
        n = Counter()
        for _ in range(400):
            for i in tirer_acheteurs(rng, seg, np.ones(100, bool), 5):
                n["fort" if i < 50 else "faible"] += 1
        self.assertGreater(n["fort"], 20 * n["faible"])

    def test_inegibles_jamais_tires(self):
        rng = np.random.default_rng(1)
        seg = np.zeros(10, dtype=int)
        eligibles = np.array([True] * 3 + [False] * 7)
        self.assertTrue(set(tirer_acheteurs(rng, seg, eligibles, 10)) <= {0, 1, 2})


class SessionSimuleeTests(TestCase):
    """La commande et le journal lisent le canal, l'appareil et la clé de la session simulée."""

    def requete(self, sim=None):
        from django.contrib.sessions.backends.db import SessionStore
        r = RequestFactory().get("/", HTTP_USER_AGENT="Mozilla/5.0 (Windows NT 10.0)")
        r.session = SessionStore()
        if sim:
            r.session["sim"] = sim
        return r

    def test_vrai_visiteur(self):
        r = self.requete()
        self.assertEqual((C.canal(r), C.appareil(r)), ("site_web", "ordinateur"))
        self.assertFalse(cle_journal(r).startswith("SIM-"))

    def test_visiteur_simule(self):
        r = self.requete({"cle": "SIM-0001-20260101-00001", "canal": "application_mobile", "appareil": "mobile"})
        self.assertEqual((C.canal(r), C.appareil(r)), ("application_mobile", "mobile"))
        self.assertEqual(cle_journal(r), "SIM-0001-20260101-00001")


class CatalogueTests(TestCase):
    """Les tirages de panier, sans passer par les pages."""

    @classmethod
    def setUpTestData(cls):
        cat = Categorie.objects.create(categorie_id="CAT19", categorie="Fournitures & Livres", sous_categorie="Fournitures scolaires",
                                       taux_tva=7, taux_retour_cible=Decimal("0.01"), marge_brute_cible=Decimal("0.3"))
        cat2 = Categorie.objects.create(categorie_id="CAT16", categorie="Épicerie fine", sous_categorie="Produits du terroir",
                                        taux_tva=7, taux_retour_cible=Decimal("0.01"), marge_brute_cible=Decimal("0.3"))
        for pid, c in (("PRD0001", cat), ("PRD0002", cat2)):
            Produit.objects.create(produit_id=pid, sku=f"SKU-{pid}", nom_produit="Cahier", categorie=c, marque="Test",
                                   prix_catalogue_ttc_actuel=Decimal("5.000"), cout_achat_unitaire_ht_actuel=Decimal("2.000"),
                                   taux_tva=7, poids_kg=Decimal("0.200"), date_lancement=date(2023, 1, 1))

    def test_la_rentree_pousse_les_fournitures(self):
        from .parcours import Catalogue
        import random
        cat = Catalogue()
        stock = {"PRD0001": 100, "PRD0002": 100}
        def part(tags):
            rng, n = random.Random(1), Counter()
            for _ in range(2000):
                for pid, q, t in cat.panier(rng, "particulier", tags, stock):
                    n[pid] += 1
            return n["PRD0001"] / sum(n.values())
        self.assertAlmostEqual(part(frozenset()), 0.5, delta=0.04)
        self.assertAlmostEqual(part(frozenset({"rentree"})), 0.8, delta=0.04)      # 4,0 contre 1 : 4/5

    def test_un_produit_epuise_n_est_jamais_choisi(self):
        from .parcours import Catalogue
        import random
        cat, rng = Catalogue(), random.Random(2)
        for _ in range(300):
            self.assertEqual({p for p, _, _ in cat.panier(rng, "particulier", frozenset(), {"PRD0001": 0, "PRD0002": 5})},
                             {"PRD0002"})


@override_settings(ALLOWED_HOSTS=["localhost"])
class ApresCommandeTests(MondeSimule):
    """Expéditions, livraisons, échecs, argent, jour après jour."""

    def test_les_commandes_avancent(self):
        from datetime import time
        from .apres_commande import planifier
        ex = self.lancer(au=date(2026, 1, 12))
        cmd = (Commande.objects.filter(commande_id__in=ex.commandes.values("commande_id"))
               .exclude(statut_commande__in=("paiement_echoue", "annulee")))       # annulée : plus de livraison
        statuts = Counter(cmd.values_list("statut_commande", flat=True))
        self.assertTrue(statuts["livree"] > 0)
        for c in cmd.select_related("livraison"):
            liv = c.livraison
            if liv.date_expedition:
                # jamais expédiée avant la commande, ni un dimanche ou un jour férié
                self.assertGreater(liv.date_expedition, c.date_commande)
                self.assertNotEqual(liv.date_expedition.weekday(), 6)
                self.assertNotIn(liv.date_expedition.date(), K.FERIES)
            if liv.date_livraison_reelle:
                self.assertGreater(liv.date_livraison_reelle, liv.date_expedition)
                self.assertNotEqual(liv.date_livraison_reelle.weekday(), 6)
            # le plan est le même à chaque calcul
            self.assertEqual(planifier(c, liv, 7), planifier(c, liv, 7))
        self.assertTrue(any(j.apres_commande for j in ex.jours.all()))

    def test_une_seule_annulation_a_la_fois(self):
        ex1 = self.lancer(au=date(2026, 1, 2))
        ex2 = self.lancer(du=date(2026, 1, 3), au=date(2026, 1, 4))
        with self.assertRaises(SimulationRefusee):
            annuler(ex1.execution_id, sortie=lambda m: None)       # la plus récente d'abord
        annuler(ex2.execution_id, sortie=lambda m: None)
        annuler(ex1.execution_id, sortie=lambda m: None)
        self.assertFalse(Commande.objects.exists())
        self.assertFalse(MouvementStock.objects.filter(type_mouvement="vente").exists())


class AccelerationTests(TestCase):
    """Le hachage rapide reste un PBKDF2 que Django vérifie et remet à niveau."""

    def test_mot_de_passe_simule(self):
        from django.contrib.auth.hashers import check_password, identify_hasher, make_password
        from .acceleration import PBKDF2Simulation
        h = PBKDF2Simulation().encode("Sim-abcdefghijkl", "selselselsel")
        self.assertTrue(h.startswith("pbkdf2_sha256$1000$"))
        self.assertTrue(check_password("Sim-abcdefghijkl", h))          # vérifié par le hacheur normal
        self.assertFalse(check_password("autre", h))
        self.assertTrue(identify_hasher(h).must_update(h))               # rechiffré à la première connexion
        self.assertFalse(make_password("x").startswith("pbkdf2_sha256$1000$"))   # le site ne change pas


@override_settings(ALLOWED_HOSTS=["localhost"])
class DecisionsClientTests(MondeSimule):
    """Annulations, retours et avis passent par les pages de la boutique."""

    def test_trois_semaines(self):
        Categorie.objects.filter(categorie_id="CAT16").update(taux_retour_cible=Decimal("0.5"))   # pour en voir
        ex = self.lancer(au=date(2026, 1, 21))
        types = Counter(Evenement.objects.filter(session_cle__startswith=f"SIM-{ex.execution_id:04d}-")
                        .values_list("type_evenement", flat=True))
        self.assertGreater(types["retour_demande"], 0)
        self.assertGreater(types["avis_publie"], 0)
        # chaque décision laisse sa trace en base, datée après la livraison
        from sav.models import Avis, Remboursement
        for r in Remboursement.objects.filter(type_remboursement="retour"):
            self.assertGreater(r.date_demande, r.commande.livraison.date_livraison_reelle)
            self.assertLessEqual((r.date_demande - r.commande.livraison.date_livraison_reelle).days, 14)
        for a in Avis.objects.all():
            self.assertGreater(a.date_avis, a.commande.livraison.date_livraison_reelle)
        for c in Commande.objects.filter(statut_commande="annulee"):
            self.assertFalse(Livraison.objects.filter(commande=c).exists())
            self.assertTrue(Evenement.objects.filter(type_evenement="commande_annulee", commande=c).exists())
        # tout se défait
        annuler(ex.execution_id, sortie=lambda m: None)
        self.assertFalse(Remboursement.objects.exists())
        self.assertFalse(Avis.objects.exists())

    def test_plans_reproductibles(self):
        from .apres_commande import plan_annulation, plan_avis, plan_retours
        ex = self.lancer(au=date(2026, 1, 9))
        for c in Commande.objects.filter(commande_id__in=ex.commandes.values("commande_id")).select_related("livraison"):
            liv = getattr(c, "livraison", None)
            if liv is None:
                continue
            self.assertEqual(plan_annulation(c, liv, 7), plan_annulation(c, liv, 7))
            r = plan_retours(c, liv, 7)
            self.assertEqual([x[1:] for x in r], [x[1:] for x in plan_retours(c, liv, 7)])
            self.assertEqual(plan_avis(c, liv, 7, r), plan_avis(c, liv, 7, r))


class AchatsSimulesTests(MondeSimule):
    """un bon de l'historique encore en cours arrive pendant l'exécution, et l'annulation le remet en cours."""

    def test_bon_de_la_v1_recu_puis_remis_en_cours(self):
        from achats.models import CommandeFournisseur, LigneCommandeFournisseur
        from referentiel.models import Fournisseur
        from . import approvisionnement as A

        Fournisseur.objects.create(fournisseur_id="FRN001", nom_fournisseur="Huilerie", pays="Tunisie",
                                   delai_appro_moyen_j=1, conditions_paiement="30 jours",
                                   fiabilite_livraison=Decimal("1"), email_contact="c@h.example")
        from datetime import datetime
        cf = CommandeFournisseur.objects.create(commande_fournisseur_id="CF010370", fournisseur_id="FRN001",
                                                entrepot_id="ENT01", date_commande=datetime(2025, 12, 31, 15),
                                                date_livraison_prevue=date(2026, 1, 1), statut="en_cours",
                                                montant_total_ht=Decimal("100"))
        LigneCommandeFournisseur.objects.create(ligne_cf_id="LCF0011793", commande_fournisseur=cf, produit_id="PRD0001",
                                                quantite_commandee=10, cout_unitaire_ht=Decimal("10"),
                                                montant_ligne_ht=Decimal("100"))
        plan = A.planifier_reception(cf, 1, 1.0, [("LCF0011793", 10)], 7)
        ex = self.lancer(au=plan.jour)
        cf.refresh_from_db()
        self.assertIn(cf.statut, ("receptionnee", "partiellement_receptionnee"))
        self.assertTrue(MouvementStock.objects.filter(reference_id="CF010370", type_mouvement="reception_fournisseur").exists())
        self.assertEqual(ex.jours.get(jour=plan.jour).stocks["receptions"], 1)
        annuler(ex.execution_id, sortie=lambda m: None)
        cf.refresh_from_db()
        self.assertEqual((cf.statut, cf.date_reception), ("en_cours", None))
        self.assertIsNone(LigneCommandeFournisseur.objects.get(pk="LCF0011793").quantite_recue)
        self.assertFalse(MouvementStock.objects.filter(reference_id="CF010370").exists())


class MarketingSimuleTests(MondeSimule):
    """la première exécution de 2026 crée le plan marketing, son annulation le retire."""

    def test_plan_cree_puis_annule(self):
        from marketing.models import Campagne, Coupon, DepenseMarketing
        ex = self.lancer()
        self.assertTrue(Campagne.objects.filter(date_debut__year=2026).exists())
        self.assertTrue(Coupon.objects.exists())
        annuler(ex.execution_id, sortie=lambda m: None)
        self.assertFalse(Campagne.objects.exists())
        self.assertFalse(Coupon.objects.exists())
        self.assertFalse(DepenseMarketing.objects.exists())


class SuiteTests(MondeSimule):
    """l'année se simule en plusieurs fois, sans trou ni doublon."""

    def test_reprise_au_lendemain(self):
        ex = self.lancer(au=date(2026, 1, 2))
        with self.assertRaises(SimulationRefusee):                      # doublon
            self.lancer(du=date(2026, 1, 2), au=date(2026, 1, 3))
        with self.assertRaises(SimulationRefusee):                      # trou
            self.lancer(du=date(2026, 1, 4), au=date(2026, 1, 4))
        suite = self.lancer(du=date(2026, 1, 3), au=date(2026, 1, 3))
        self.assertEqual(list(suite.jours.values_list("jour", flat=True)), [date(2026, 1, 3)])
        annuler(suite.execution_id, sortie=lambda m: None)
        annuler(ex.execution_id, sortie=lambda m: None)
        with self.assertRaises(SimulationRefusee):                      # tout annulé : on repart du 01/01
            self.lancer(du=date(2026, 1, 3), au=date(2026, 1, 3))


class TauxParTypeTests(TestCase):
    """à segment égal, un professionnel est tiré plus souvent qu'un particulier."""

    def test_poids_par_type(self):
        import numpy as np
        from .population import SEGMENTS, TAUX_PAR_TYPE, tirer_acheteurs
        k = SEGMENTS.index("F1-r30")
        self.assertGreater(TAUX_PAR_TYPE["professionnel"]["F1-r30"], 1.5 * TAUX_PAR_TYPE["particulier"]["F1-r30"])
        seg = np.full(2000, k)
        pro = np.arange(2000) < 1000
        rng = np.random.default_rng(1)
        tires = np.concatenate([tirer_acheteurs(rng, seg, np.ones(2000, dtype=bool), 50, pro) for _ in range(40)])
        self.assertGreater((tires < 1000).mean(), 0.6)            # sans le type, ce serait 0,5
        sans_type = np.concatenate([tirer_acheteurs(rng, seg, np.ones(2000, dtype=bool), 50) for _ in range(40)])
        self.assertAlmostEqual((sans_type < 1000).mean(), 0.5, delta=0.05)


class IdentitesParBlocTests(TestCase):
    """un nouveau lancement de simuler ne rejoue pas les identités du précédent."""

    def repartitions(self):
        from .identites import Repartitions
        return Repartitions(genre=[("F", 1), ("M", 1)], lieu=[(("TUN", "Tunis"), 1)], canal=[("acces_direct", 1)],
                            consentement=[((True, False), 1)], domaine=[("gmail.com", 1)], prefixe=[("2", 1), ("5", 1)])

    def identites(self, du, jours, par_jour=3):
        import random
        from datetime import timedelta
        from .identites import Identites
        ident = Identites(random.Random(20261215), self.repartitions(), set(), graine=20261215)  # un lancement neuf
        sortie = []
        for k in range(jours):
            for _ in range(par_jour):
                f, _canal = ident.nouvelle(du + timedelta(days=k))
                sortie.append((f["prenom"], f["nom"], f["telephone"]))
        return sortie

    def test_deux_blocs_ne_rejouent_pas_les_identites(self):
        bloc1 = self.identites(date(2026, 1, 1), 5)
        bloc3 = self.identites(date(2026, 7, 1), 5)
        self.assertEqual(set(bloc1) & set(bloc3), set())

    def test_meme_jour_meme_rang_meme_identite(self):
        self.assertEqual(self.identites(date(2026, 1, 1), 2), self.identites(date(2026, 1, 1), 2))
