"""
Tests : une commande fait baisser le stock et laisse ses événements.
« Une commande passée en ligne fait baisser le stock et laisse ses événements. »
Lancés avec : python manage.py test boutique
"""
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db.models import Sum
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from clients.models import Adresse, Client
from commandes.models import Commande, Paiement
from evenements.models import Evenement
from logistique.models import Livraison
from referentiel.models import Entrepot, Gouvernorat, Transporteur
from sav.models import Remboursement
from stocks.models import MouvementStock
from tunishop.horloge import horloge_simulee

from . import commande as C
from .models import CompteurIdentifiant, Panier

MDP = "Jasmin-2026!"
MOMENT = datetime(2026, 12, 10, 10, 30)          # jeudi, avant 14 h


def stock(pid, ent=None):
    qs = MouvementStock.objects.filter(produit_id=pid)
    if ent:
        qs = qs.filter(entrepot_id=ent)
    return qs.aggregate(s=Sum("quantite"))["s"] or 0


class BaseCommande(TestCase):
    @classmethod
    def setUpTestData(cls):
        tunis = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis",
                                           zone_livraison="Z1")
        sfax = Gouvernorat.objects.create(gouvernorat_id="G15", gouvernorat="Sfax", region="Centre-Est",
                                          zone_livraison="Z2")
        e1 = Entrepot.objects.create(entrepot_id="ENT01", nom_entrepot="Tunis", ville="Tunis", gouvernorat=tunis,
                                     date_ouverture=date(2020, 1, 1), surface_m2=1000)
        e2 = Entrepot.objects.create(entrepot_id="ENT02", nom_entrepot="Sousse", ville="Sousse", gouvernorat=sfax,
                                     date_ouverture=date(2020, 1, 1), surface_m2=1000)
        tunis.entrepot_rattachement = e1; tunis.save()
        sfax.entrepot_rattachement = e2; sfax.save()
        Transporteur.objects.create(transporteur_id="TR02", nom_transporteur="TunExpress", couverture="national",
                                    cout_base_ht=Decimal("7.8"), ecart_delai_moyen_j=Decimal("-0.3"),
                                    date_debut_contrat=date(2020, 6, 1))
        cat = Categorie.objects.create(categorie_id="CAT11", categorie="Mode", sous_categorie="Chaussures", taux_tva=19,
                                       taux_retour_cible=Decimal("0.15"), marge_brute_cible=Decimal("0.5"))
        Produit.objects.create(produit_id="PRD0323", sku="TS-11-00323", nom_produit="Mocassins Sabra Plus 42",
                               categorie=cat, marque="Sabra", prix_catalogue_ttc_actuel=Decimal("61.900"),
                               cout_achat_unitaire_ht_actuel=Decimal("30.500"), taux_tva=19,
                               poids_kg=Decimal("1.500"), date_lancement=date(2023, 1, 1))
        # Stock : 1 à Tunis, 10 à Sousse
        for mid, ent, q in [("MVT0000001", e1, 1), ("MVT0000002", e2, 10)]:
            MouvementStock.objects.create(mouvement_id=mid, date_mouvement=datetime(2025, 1, 1), produit_id="PRD0323",
                                          entrepot=ent, type_mouvement="reception_fournisseur", quantite=q,
                                          reference_id="CF0001", cout_unitaire_ht=Decimal("30.500"))
        for pref, n, larg, table in [("CMD", 66268, 7, "commande"), ("LIG", 115903, 8, "ligne_commande"),
                                     ("PAY", 64493, 7, "paiement"), ("LIV", 61793, 7, "livraison"),
                                     ("MVT", 140184, 7, "mouvement_stock"), ("RMB", 8815, 6, "remboursement"), ("AVI", 9314, 6, "avis")]:
            CompteurIdentifiant.objects.create(prefixe=pref, dernier_numero=n, largeur=larg, table_cible=table)
        u = get_user_model().objects.create_user("nour@test.tn", "nour@test.tn", MDP)
        cls.cliente = Client.objects.create(client_id="CLI016001", type_client="particulier", prenom="Nour",
                                            nom="Ben Ali", genre="F", email="nour@test.tn", telephone="+21622123456",
                                            gouvernorat=tunis, ville="La Marsa", date_inscription=datetime(2026, 12, 10),
                                            canal_inscription="acces_direct", compte=u)
        cls.adresse = Adresse.objects.create(client=cls.cliente, nom_complet="Nour Ben Ali", telephone="+21622123456",
                                             ligne_adresse="12 rue de Carthage", ville="La Marsa", gouvernorat=tunis,
                                             est_principale=True, cree_le=datetime(2026, 12, 10))

    def setUp(self):
        cache.clear()
        self.client.login(username="nour@test.tn", password=MDP)

    def remplir_panier(self, quantite=2):
        self.client.post(reverse("boutique:panier_ajouter", args=["PRD0323"]), {"quantite": quantite, "taille": "42"})

    def commander(self, mode="paiement_a_la_livraison"):
        with horloge_simulee(MOMENT):
            self.client.get(reverse("boutique:commande"))
            return self.client.post(reverse("boutique:commande"), {
                "adresse": self.adresse.adresse_id, "transporteur": "TR02", "mode_paiement": mode})


class CommandeTests(BaseCommande):
    # ---------------------------------------------------------------- condition de passage
    def test_condition_de_passage_stock_et_evenements(self):
        self.remplir_panier(2)
        avant = stock("PRD0323")
        r = self.commander()
        self.assertRedirects(r, reverse("boutique:confirmation", args=["CMD0066269"]))

        c = Commande.objects.get(commande_id="CMD0066269")
        self.assertEqual((c.statut_commande, c.nb_articles, c.montant_total_ttc), ("en_preparation", 2, Decimal("130.800")))
        self.assertEqual((c.sous_total_ttc, c.frais_livraison_ttc), (Decimal("123.800"), Decimal("7.000")))
        self.assertTrue(c.est_premiere_commande)
        l = c.lignes.get()
        self.assertEqual((l.ligne_id, l.taille, l.montant_ligne_ttc, l.montant_ligne_ht),
                         ("LIG00115904", "42", Decimal("123.800"), Decimal("104.034")))

        # Le stock baisse de 2 : l'entrepôt de Tunis n'a qu'1 article, c'est Sousse qui expédie
        self.assertEqual(stock("PRD0323"), avant - 2)
        mvt = MouvementStock.objects.get(type_mouvement="vente")
        self.assertEqual((mvt.mouvement_id, mvt.entrepot_id, mvt.quantite, mvt.reference_id),
                         ("MVT0140185", "ENT02", -2, "CMD0066269"))

        liv = Livraison.objects.get(commande=c)
        self.assertEqual((liv.livraison_id, liv.statut_livraison, liv.entrepot_id), ("LIV0061794", "en_preparation", "ENT02"))
        self.assertEqual(liv.cout_transport_ht, Decimal("8.150"))   # 7,8 x (1 + 0) + 0,35 x (3 - 2)
        self.assertEqual(liv.date_livraison_prevue, date(2026, 12, 14))

        types = list(Evenement.objects.order_by("evenement_id").values_list("type_evenement", flat=True))
        for t in ("ajout_panier", "debut_commande", "choix_livraison", "commande_confirmee"):
            self.assertIn(t, types)
        self.assertEqual(Evenement.objects.get(type_evenement="commande_confirmee").commande_id, "CMD0066269")
        self.assertEqual(Panier.objects.get(client=self.cliente).statut, "commande")
        self.assertFalse(Paiement.objects.exists())                  # payé au livreur, plus tard

        r = self.client.get(reverse("boutique:confirmation", args=["CMD0066269"]))
        self.assertContains(r, "Merci Nour, ta commande est confirmée.")
        self.assertContains(r, "Livraison prévue le 14/12/2026")

    def test_carte_refusee_deux_fois_puis_acceptee(self):
        self.remplir_panier(1)
        self.assertRedirects(self.commander("carte_bancaire"), reverse("boutique:commande_paiement"))
        url = reverse("boutique:commande_paiement")
        with horloge_simulee(MOMENT):
            self.client.post(url, {"action": "refuser", "code_erreur": "fonds_insuffisants"})
            self.client.post(url, {"action": "refuser", "code_erreur": "carte_expiree"})
            self.client.post(url, {"action": "accepter"})
        c = Commande.objects.get()
        self.assertEqual(c.statut_commande, "en_preparation")
        self.assertEqual(list(c.paiements.order_by("num_tentative").values_list("statut_paiement", "code_erreur")),
                         [("echoue", "fonds_insuffisants"), ("echoue", "carte_expiree"), ("reussi", None)])
        self.assertEqual(Evenement.objects.filter(type_evenement="paiement_refuse").count(), 2)
        self.assertEqual(stock("PRD0323"), 10)

    def test_trois_refus_commande_en_echec_sans_toucher_au_stock(self):
        self.remplir_panier(1)
        self.commander("portefeuille_mobile")
        with horloge_simulee(MOMENT):
            for _ in range(3):
                self.client.post(reverse("boutique:commande_paiement"), {"action": "refuser"})
        c = Commande.objects.get()
        self.assertEqual(c.statut_commande, "paiement_echoue")
        self.assertEqual(c.paiements.filter(statut_paiement="echoue").count(), 3)
        self.assertFalse(Livraison.objects.exists())
        self.assertEqual(stock("PRD0323"), 11)
        self.assertEqual(Panier.objects.get(client=self.cliente).statut, "actif")   # panier conservé

    def test_rupture_entre_panier_et_confirmation_rien_n_est_ecrit(self):
        self.remplir_panier(2)
        MouvementStock.objects.create(mouvement_id="MVT9999999", date_mouvement=datetime(2026, 12, 10),
                                      produit_id="PRD0323", entrepot_id="ENT02", type_mouvement="vente",
                                      quantite=-10, reference_id="AUTRE", cout_unitaire_ht=Decimal("30.5"))
        r = self.commander()
        self.assertRedirects(r, reverse("boutique:panier"))
        self.assertFalse(Commande.objects.exists())
        self.assertEqual(CompteurIdentifiant.objects.get(prefixe="CMD").dernier_numero, 66268)

    def test_confirmation_d_un_autre_client_interdite(self):
        self.remplir_panier(1)
        self.commander()
        self.client.logout()
        get_user_model().objects.create_user("autre@test.tn", "autre@test.tn", MDP)
        self.client.login(username="autre@test.tn", password=MDP)
        self.assertEqual(self.client.get(reverse("boutique:confirmation", args=["CMD0066269"])).status_code, 404)


class ReglesTests(TestCase):
    def test_date_prevue_ferie_et_black_friday(self):
        # commandé le jeudi 19/03 à 15 h : l'Aïd (20 au 22/03) repousse l'expédition au lundi 23/03
        self.assertEqual(C.date_prevue(datetime(2026, 3, 19, 15, 0), "ENT01", "Grand Tunis"),
                         C.date_prevue(datetime(2026, 3, 23, 10, 0), "ENT01", "Grand Tunis"))
        # semaine du Black Friday (21 au 30/11) : un jour de plus que le même mardi une semaine avant
        avant = C.date_prevue(datetime(2026, 11, 17, 10, 0), "ENT01", "Grand Tunis")
        pendant = C.date_prevue(datetime(2026, 11, 24, 10, 0), "ENT01", "Grand Tunis")
        self.assertEqual((pendant - avant).days, 8)

    def test_date_prevue_dimanche_et_heure(self):
        # samedi 12/12/2026 à 15 h : expédition lundi 14 (dimanche sauté), 2 jours de délai -> mercredi 16
        self.assertEqual(C.date_prevue(datetime(2026, 12, 12, 15, 0), "ENT01", "Grand Tunis"), date(2026, 12, 16))

    def test_cout_transport(self):
        t = Transporteur(cout_base_ht=Decimal("6.5"))
        g = Gouvernorat(zone_livraison="Z3")
        self.assertEqual(C.cout_transport(t, g, Decimal("1.88")), Decimal("8.450"))   # 6,5 x 1,30, pas de surpoids


class ProfessionnelTests(BaseCommande):
    """Jusqu'à 20 articles par ligne et le virement, pour les professionnels seulement."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        MouvementStock.objects.create(mouvement_id="MVT0000003", date_mouvement=datetime(2025, 1, 1),
                                      produit_id="PRD0323", entrepot_id="ENT01", type_mouvement="reception_fournisseur",
                                      quantite=40, reference_id="CF0002", cout_unitaire_ht=Decimal("30.500"))

    def devenir_pro(self):
        Client.objects.filter(pk=self.cliente.pk).update(type_client="professionnel", raison_sociale="Ben Ali Services Sarl",
                                                         matricule_fiscal="1234567A/B/M/000", date_naissance=None)

    def test_un_particulier_reste_plafonne_a_10_sans_virement(self):
        self.remplir_panier(15)
        self.assertEqual(Panier.objects.get(client=self.cliente).lignes.get().quantite, 10)
        self.assertNotContains(self.client.get(reverse("boutique:commande")), 'value="virement"')
        self.commander("virement")
        self.assertFalse(Commande.objects.filter(commande_id="CMD0066269").exists())

    def test_un_professionnel_peut_commander_15_et_payer_par_virement(self):
        self.devenir_pro()
        self.remplir_panier(15)
        self.assertEqual(Panier.objects.get(client=self.cliente).lignes.get().quantite, 15)
        self.assertContains(self.client.get(reverse("boutique:commande")), 'value="virement"')
        r = self.commander("virement")
        self.assertRedirects(r, reverse("boutique:confirmation", args=["CMD0066269"]))
        c = Commande.objects.get(commande_id="CMD0066269")
        # réglé après la livraison : aucun paiement à la commande, mais le stock est réservé
        self.assertEqual((c.statut_commande, c.mode_paiement, c.nb_articles), ("en_preparation", "virement", 15))
        self.assertFalse(Paiement.objects.filter(commande=c).exists())
        self.assertEqual(MouvementStock.objects.get(type_mouvement="vente").quantite, -15)

    def test_plafond_de_20_pour_un_professionnel(self):
        self.devenir_pro()
        self.remplir_panier(25)
        self.assertEqual(Panier.objects.get(client=self.cliente).lignes.get().quantite, 20)


class StockEnCacheTests(BaseCommande):
    """Le stock affiché reste exact alors qu'il est gardé en cache."""

    def test_le_cache_suit_les_ventes(self):
        from .indicateurs import stock_par_produit
        self.assertEqual(stock_par_produit()["PRD0323"], 11)      # met le stock en cache
        self.remplir_panier(2)
        with self.captureOnCommitCallbacks(execute=True):    # le cache se met à jour à la validation
            self.commander()
        self.assertEqual(stock_par_produit()["PRD0323"], 9)
        self.assertEqual(stock_par_produit()["PRD0323"], stock("PRD0323"))


class PanierEtAnnulationTests(BaseCommande):
    """Vider le panier, la corbeille, annuler une commande en préparation."""

    def test_vider_le_panier(self):
        self.remplir_panier(2)
        r = self.client.get(reverse("boutique:panier"))
        self.assertContains(r, "Vider le panier")
        self.assertContains(r, "ligne-panier__corbeille")
        r = self.client.post(reverse("boutique:panier_vider"), follow=True)
        self.assertContains(r, "Ton panier est vide.")
        self.assertFalse(Panier.objects.get(client=self.cliente).lignes.exists())
        self.assertTrue(Evenement.objects.filter(type_evenement="retrait_panier").exists())

    def commande_passee(self, mode="paiement_a_la_livraison"):
        self.remplir_panier(2)
        self.commander(mode)
        return Commande.objects.get(commande_id="CMD0066269")

    def test_annuler_une_commande_en_preparation(self):
        c = self.commande_passee()
        url = reverse("boutique:annuler_commande", args=[c.commande_id])
        self.assertContains(self.client.get(reverse("boutique:suivi", args=[c.commande_id])), "Annuler ma commande")
        self.assertContains(self.client.get(url), "Oui, annuler ma commande")
        self.assertEqual(stock("PRD0323"), 9)
        r = self.client.post(url, follow=True)
        self.assertContains(r, "Ta commande est annulée.")
        c.refresh_from_db()
        self.assertEqual((c.statut_commande, c.motif_annulation), ("annulee", "annulation_client"))
        self.assertIsNotNone(c.date_annulation)
        # comme l'historique : stock rendu, plus de livraison, un événement
        self.assertEqual(stock("PRD0323"), 11)
        self.assertEqual(MouvementStock.objects.get(type_mouvement="annulation_commande").quantite, 2)
        self.assertFalse(Livraison.objects.filter(commande=c).exists())
        self.assertTrue(Evenement.objects.filter(type_evenement="commande_annulee", commande=c).exists())
        # une seconde fois : refusée, rien ne bouge
        self.client.post(url)
        self.assertEqual(MouvementStock.objects.filter(type_mouvement="annulation_commande").count(), 1)

    def test_paiement_en_ligne_annonce_le_remboursement(self):
        self.remplir_panier(1)
        self.commander("carte_bancaire")
        with horloge_simulee(MOMENT):
            self.client.post(reverse("boutique:commande_paiement"), {"action": "accepter"})
        r = self.client.post(reverse("boutique:annuler_commande", args=["CMD0066269"]), follow=True)
        self.assertContains(r, "Ton remboursement est en cours")
        # comme l'historique : le paiement reste réussi, un remboursement « annulation » est ouvert
        self.assertEqual(Paiement.objects.get(commande_id="CMD0066269").statut_paiement, "reussi")
        rb = Remboursement.objects.get(commande_id="CMD0066269")
        self.assertEqual((rb.remboursement_id, rb.type_remboursement, rb.motif, rb.statut, rb.mode_remboursement),
                         ("RMB008816", "annulation", "annulation_client", "en_cours", "carte_bancaire"))
        self.assertEqual(rb.montant_demande_ttc, Commande.objects.get(pk="CMD0066269").montant_total_ttc)

    def test_paiement_a_la_livraison_sans_remboursement(self):
        self.commande_passee()
        self.client.post(reverse("boutique:annuler_commande", args=["CMD0066269"]))
        self.assertFalse(Remboursement.objects.exists())

    def test_pas_d_annulation_apres_expedition(self):
        c = self.commande_passee()
        Commande.objects.filter(pk=c.pk).update(statut_commande="expediee")
        url = reverse("boutique:annuler_commande", args=[c.commande_id])
        self.assertNotContains(self.client.get(reverse("boutique:suivi", args=[c.commande_id])), "Annuler ma commande")
        r = self.client.post(url, follow=True)
        self.assertContains(r, "ne peut plus être annulée")
        self.assertEqual(Commande.objects.get(pk=c.pk).statut_commande, "expediee")
        self.assertFalse(MouvementStock.objects.filter(type_mouvement="annulation_commande").exists())
