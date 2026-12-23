"""
Tests : passer une commande fournisseur et la réceptionner.
Lancés avec : python manage.py test achats
"""
from datetime import date, datetime
from decimal import Decimal

from django.test import TestCase

from boutique.models import CompteurIdentifiant
from catalogue.models import Categorie, Produit
from referentiel.models import Entrepot, Fournisseur, Gouvernorat
from stocks.models import MouvementStock

from . import operations as OP
from .models import CommandeFournisseur


def monde_achats():
    """Deux produits d'un fournisseur, un entrepôt, les compteurs de l'historique."""
    g = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis", zone_livraison="Z1")
    e = Entrepot.objects.create(entrepot_id="ENT01", nom_entrepot="Tunis", ville="Tunis", gouvernorat=g,
                                date_ouverture=date(2020, 1, 1), surface_m2=1000)
    g.entrepot_rattachement = e
    g.save()
    f = Fournisseur.objects.create(fournisseur_id="FRN001", nom_fournisseur="Huilerie du Sahel", pays="Tunisie",
                                   delai_appro_moyen_j=10, conditions_paiement="30 jours", fiabilite_livraison=Decimal("0.9"),
                                   email_contact="contact@huilerie.example")
    cat = Categorie.objects.create(categorie_id="CAT16", categorie="Épicerie fine", sous_categorie="Produits du terroir",
                                   taux_tva=7, taux_retour_cible=Decimal("0.01"), marge_brute_cible=Decimal("0.3"))
    for k in (1, 2):
        Produit.objects.create(produit_id=f"PRD000{k}", sku=f"SKU-{k}", nom_produit=f"Huile {k}", categorie=cat, marque="Test",
                               prix_catalogue_ttc_actuel=Decimal("20.000"), cout_achat_unitaire_ht_actuel=Decimal("10.000"),
                               taux_tva=7, poids_kg=Decimal("1.000"), date_lancement=date(2023, 1, 1), fournisseur=f)
    for pref, n, larg, table in [("CF", 10370, 6, "commande_fournisseur"), ("LCF", 11793, 7, "ligne_commande_fournisseur"),
                                 ("MVT", 140184, 7, "mouvement_stock"), ("INV", 56562, 7, "inventaire_mensuel")]:
        CompteurIdentifiant.objects.create(prefixe=pref, dernier_numero=n, largeur=larg, table_cible=table)
    return g, e, f


class AchatsTests(TestCase):
    def setUp(self):
        self.g, self.e, self.f = monde_achats()
        self.moment = datetime(2026, 1, 5, 10, 0)

    def commander(self):
        return OP.passer_commande("FRN001", "ENT01", [("PRD0001", 20, 10.0124), ("PRD0002", 5, 9.5)],
                                  self.moment, date(2026, 1, 15))

    def test_passer_commande(self):
        cf = self.commander()
        self.assertEqual((cf.commande_fournisseur_id, cf.statut), ("CF010371", "en_cours"))
        lignes = list(cf.lignes.order_by("ligne_cf_id"))
        self.assertEqual([l.ligne_cf_id for l in lignes], ["LCF0011794", "LCF0011795"])
        self.assertEqual(lignes[0].cout_unitaire_ht, Decimal("10.012"))
        self.assertEqual(lignes[0].montant_ligne_ht, Decimal("200.240"))
        self.assertEqual(cf.montant_total_ht, Decimal("247.740"))        # 20 × 10,012 + 5 × 9,5 (coûts arrondis, comme l'historique)
        self.assertIsNone(lignes[0].quantite_recue)
        self.assertFalse(MouvementStock.objects.exists())                 # rien n'entre avant la réception

    def test_bon_incoherent_refuse(self):
        for lignes in ([], [("PRD0001", 2, 1), ("PRD0001", 3, 1)], [("PRD0001", 0, 1)]):
            with self.assertRaises(OP.AchatImpossible):
                OP.passer_commande("FRN001", "ENT01", lignes, self.moment, date(2026, 1, 15))
        self.assertFalse(CommandeFournisseur.objects.exists())

    def test_reception_complete(self):
        cf = self.commander()
        arrivee = datetime(2026, 1, 14, 8, 0)
        cf = OP.receptionner(cf.commande_fournisseur_id, arrivee)
        self.assertEqual((cf.statut, cf.date_reception), ("receptionnee", arrivee))
        mvts = MouvementStock.objects.filter(reference_id=cf.commande_fournisseur_id).order_by("mouvement_id")
        self.assertEqual([(m.produit_id, m.quantite, m.type_mouvement) for m in mvts],
                         [("PRD0001", 20, "reception_fournisseur"), ("PRD0002", 5, "reception_fournisseur")])
        self.assertEqual(mvts[0].cout_unitaire_ht, Decimal("10.012"))

    def test_reception_partielle_sans_reliquat(self):
        cf = self.commander()
        cf = OP.receptionner(cf.commande_fournisseur_id, datetime(2026, 1, 14, 8), {"LCF0011794": 13})
        self.assertEqual(cf.statut, "partiellement_receptionnee")
        self.assertEqual(sorted(cf.lignes.values_list("quantite_recue", flat=True)), [5, 13])
        # le manque n'est pas relivré : le bon est clos
        with self.assertRaises(OP.AchatImpossible):
            OP.receptionner(cf.commande_fournisseur_id, datetime(2026, 1, 20, 8))

    def test_reception_incoherente_refusee(self):
        cf = self.commander()
        with self.assertRaises(OP.AchatImpossible):
            OP.receptionner(cf.commande_fournisseur_id, datetime(2026, 1, 14, 8), {"LCF0011794": 21})
        with self.assertRaises(OP.AchatImpossible):
            OP.receptionner(cf.commande_fournisseur_id, datetime(2026, 1, 4, 8))      # avant la commande
        cf.refresh_from_db()
        self.assertEqual(cf.statut, "en_cours")
        self.assertFalse(MouvementStock.objects.exists())
