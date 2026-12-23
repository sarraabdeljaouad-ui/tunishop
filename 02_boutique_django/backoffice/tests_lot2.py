"""Services du back-office (backoffice/services.py), sur SQLite."""
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from achats.tests import monde_achats
from boutique.tests_commande import BaseCommande
from catalogue.models import PrixHistorique, Produit
from logistique import operations as OP
from logistique.models import Livraison
from referentiel.models import Fournisseur, Transporteur
from stocks.models import MouvementStock

from . import services as S

JOUR = date(2026, 12, 19)
MAINTENANT = datetime(2026, 12, 19, 10, 0)


class CommandeTests(BaseCommande):
    def setUp(self):
        super().setUp()
        Transporteur.objects.create(transporteur_id="TR03", nom_transporteur="Rapid Poste", couverture="national",
                                    cout_base_ht=Decimal("9.000"), ecart_delai_moyen_j=Decimal("0.5"),
                                    date_debut_contrat=date(2023, 1, 1))
        self.remplir_panier(2)
        self.commander()
        self.cid = "CMD0066269"

    def test_absente_et_etat(self):
        self.assertIsNone(S.etat_commande("CMD9999999"))
        with self.assertRaises(S.ActionImpossible):
            S.exiger("CMD9999999", "expedier")
        e = S.etat_commande(self.cid)
        self.assertEqual(e["statut"], "en_preparation")
        self.assertEqual(e["actions"], ["expedier", "changer_transporteur"])

    def test_changer_de_transporteur_puis_parcours(self):
        r = S.changer_transporteur(self.cid, "TR03")
        self.assertEqual(r["transporteur"], "Rapid Poste")
        self.assertEqual(Livraison.objects.get(commande_id=self.cid).transporteur_id, "TR03")
        with self.assertRaises(S.ActionImpossible):
            S.changer_transporteur(self.cid, "TR03")              # déjà ce transporteur
        OP.expedier(self.cid, MAINTENANT)
        with self.assertRaises(S.ActionImpossible):
            S.changer_transporteur(self.cid, "TR02")              # expédiée : trop tard
        self.assertEqual(S.etat_commande(self.cid)["actions"], ["livrer", "echouer"])
        OP.livrer(self.cid, MAINTENANT)
        e = S.etat_commande(self.cid)
        self.assertIn("demander_retour", e["actions"])
        self.assertIn("reverser_encaissement", e["actions"])
        ligne = e["lignes"][0]["ligne_id"]
        OP.demander_retour(self.cid, ligne, 1, "taille_inadaptee", MAINTENANT, "bon_achat")
        e = S.etat_commande(self.cid)
        self.assertEqual(e["statut"], "partiellement_retournee")
        self.assertIn("recevoir_retour", e["actions"])
        self.assertNotIn("rembourser", e["actions"])              # pas avant la réception de l'article


class CatalogueTests(TestCase):
    def setUp(self):
        monde_achats()

    def test_creer_produit(self):
        r = S.creer_produit("Huile 3", "sku-3", "CAT16", "Test", "FRN001", "25", "12", "1", JOUR)
        self.assertEqual(r["produit_id"], "PRD0003")
        self.assertEqual(Produit.objects.get(pk="PRD0003").sku, "SKU-3")
        with self.assertRaises(S.ActionImpossible):
            S.creer_produit("Autre", "SKU-3", "CAT16", "Test", "FRN001", "25", "12", "1", JOUR)    # SKU pris
        with self.assertRaises(S.ActionImpossible):
            S.creer_produit("Perte", "SKU-4", "CAT16", "Test", "FRN001", "10", "12", "1", JOUR)    # marge négative

    def test_modifier_prix_garde_l_historique(self):
        # comme le jeu de données : une période close 2023-01-01 → 2025-12-31, indicateur 0
        PrixHistorique.objects.create(prix_id="PRX01601", produit_id="PRD0001", date_debut=date(2023, 1, 1),
                                      date_fin=date(2025, 12, 31), prix_catalogue_ttc=Decimal("20"),
                                      cout_achat_unitaire_ht=Decimal("10"), est_prix_actuel=False)
        Produit.objects.filter(pk="PRD0001").update(prix_catalogue_ttc_actuel=Decimal("21"))
        r = S.modifier_produit("PRD0001", "22", "10", "actif", JOUR)
        h = list(PrixHistorique.objects.filter(produit_id="PRD0001").order_by("date_debut"))
        self.assertEqual([(x.date_debut, x.date_fin, x.prix_catalogue_ttc, x.est_prix_actuel) for x in h][-1],
                         (date(2026, 1, 1), date(2026, 12, 18), Decimal("21.000"), False))
        self.assertFalse(PrixHistorique.objects.filter(est_prix_actuel=True).exists())
        self.assertEqual(Produit.objects.get(pk="PRD0001").prix_catalogue_ttc_actuel, Decimal("22.000"))
        self.assertEqual((r["periode_close"]["prix_id"], r["periode_close"]["au"]), ("PRX01602", date(2026, 12, 18)))
        with self.assertRaises(S.ActionImpossible):
            S.modifier_produit("PRD0001", "23", "10", "actif", JOUR)      # deux changements le même jour
        S.modifier_produit("PRD0002", "20", "10", "arrete", JOUR)
        p = Produit.objects.get(pk="PRD0002")
        self.assertEqual((p.statut_produit, p.date_arret), ("arrete", JOUR))
        with self.assertRaises(S.ActionImpossible):
            S.modifier_produit("PRD0002", "20", "10", "arrete", JOUR)     # rien à modifier

    def test_creer_fournisseur_masque_l_email(self):
        r = S.creer_fournisseur("Dattes du Sud", "Tunisie", 7, "30 jours", "0.95", "contact@dattes.example")
        self.assertEqual((r["fournisseur_id"], r["email_contact"]), ("FRN002", "masqué"))
        self.assertEqual(Fournisseur.objects.get(pk="FRN002").email_contact, "contact@dattes.example")
        with self.assertRaises(S.ActionImpossible):
            S.creer_fournisseur("dattes du sud", "Tunisie", 7, "", "0.9", "a@b.example")

    def test_commande_achat_reception_et_inventaire(self):
        r = S.commande_achat("FRN001", "ENT01", {"PRD0001": 10, "PRD0002": 0}, MAINTENANT)
        self.assertEqual((r["lignes"], r["unites"], r["livraison_prevue"]), (1, 10, date(2026, 12, 29)))
        self.assertEqual(len(S.commandes_achat_en_cours()), 1)
        with self.assertRaises(S.ActionImpossible):
            S.commande_achat("FRN001", "ENT01", {"PRD9999": 1}, MAINTENANT)
        from achats.operations import receptionner
        receptionner(r["commande_fournisseur_id"], MAINTENANT)
        self.assertEqual(S.stock_actuel("PRD0001", "ENT01"), 10)
        inv = S.inventaire("PRD0001", "ENT01", 8, "casse", MAINTENANT)
        self.assertEqual((inv["stock_avant"], inv["ecart"]), (10, -2))
        self.assertEqual(MouvementStock.objects.get(pk=inv["mouvement_id"]).reference_id, "INV casse")
        with self.assertRaises(S.ActionImpossible):
            S.inventaire("PRD0001", "ENT01", 8, "", MAINTENANT)


class AdministrationTests(TestCase):
    def test_inviter(self):
        from django.core.management import call_command
        call_command("creer_roles", verbosity=0)
        r = S.inviter_utilisateur("caissiere", "Finance", "Provisoire-123")
        self.assertNotIn("Provisoire-123", str(r))
        u = get_user_model().objects.get(username="caissiere")
        self.assertTrue(u.check_password("Provisoire-123"))
        self.assertTrue(u.has_perm("backoffice.agir_finance"))
        with self.assertRaises(S.ActionImpossible):
            S.inviter_utilisateur("caissiere", "Finance", "x")


class ClotureTests(BaseCommande):
    """Lot 3 : clôture du mois."""

    def setUp(self):
        super().setUp()
        from boutique.models import CompteurIdentifiant
        CompteurIdentifiant.objects.get_or_create(prefixe="INV", defaults={
            "dernier_numero": 0, "largeur": 7, "table_cible": "inventaire_mensuel"})
        self.remplir_panier(2)
        self.commander()

    def test_regles_et_releve(self):
        from .models import ClotureMois
        aujourdhui = date(2026, 3, 5)
        with self.assertRaises(S.ActionImpossible):
            S.cloturer_mois(date(2025, 12, 1), aujourdhui, MAINTENANT, "t", "b")     # historique : clos d'office
        with self.assertRaises(S.ActionImpossible):
            S.cloturer_mois(date(2026, 2, 1), aujourdhui, MAINTENANT, "t", "b")      # janvier pas encore clos
        with self.assertRaises(S.ActionImpossible):
            S.cloturer_mois(date(2026, 3, 1), aujourdhui, MAINTENANT, "t", "b")      # mars pas terminé
        r = S.cloturer_mois(date(2026, 1, 1), aujourdhui, MAINTENANT, "t", "b")
        self.assertTrue(r["photo_stock_prise"])                                        # photo absente : prise
        self.assertEqual(set(r["releve"]), {"commandes", "commandes_reconnues", "ca_reconnu_ttc", "rembourse_ttc",
                                            "achats_ht", "depenses_marketing_ht", "valeur_stock_fin_ht"})
        with self.assertRaises(S.ActionImpossible):
            S.cloturer_mois(date(2026, 1, 1), aujourdhui, MAINTENANT, "t", "b")      # déjà clos
        c = ClotureMois.objects.get()
        with self.assertRaises(ValueError):
            c.save()                                                                    # pas de modification
        e = S.etat_clotures(aujourdhui)
        self.assertEqual([m["statut"] for m in e["mois"]], ["clos", "ouvert"])
        self.assertEqual(e["prochain"], date(2026, 2, 1))
        self.assertTrue(S.mois_clos(date(2026, 1, 20)) and S.mois_clos(date(2024, 6, 1)))
        self.assertFalse(S.mois_clos(date(2026, 2, 1)))


class RegleDateTests(TestCase):
    def test_action_refusee_si_le_mois_du_jour_est_clos(self):
        from unittest import mock
        from django.contrib.auth import get_user_model
        from .journal import executer
        from .models import JournalAction
        u = get_user_model().objects.create_superuser("chef", password="x")
        with mock.patch("backoffice.services.mois_clos", return_value=True):
            statut, message, _ = executer(u, "agir_finance", "test", "x", "1", "essai", lambda: {"ok": 1})
        self.assertEqual(statut, "refusee")
        self.assertIn("mois", message)
        self.assertEqual(JournalAction.objects.get().statut, "refusee")
