"""Les opérations de l'après-commande (logistique/operations.py)."""
from datetime import date, datetime
from decimal import Decimal

from django.urls import reverse

from boutique.tests_commande import MOMENT, BaseCommande, stock
from commandes.models import Commande, Paiement
from sav.models import Remboursement
from stocks.models import MouvementStock
from tunishop.horloge import horloge_simulee

from . import operations as OP
from .models import Livraison

EXPEDITION = datetime(2026, 12, 11, 11, 0)
ARRIVEE = datetime(2026, 12, 14, 15, 0)


class OperationsTests(BaseCommande):
    def commande(self, mode="paiement_a_la_livraison", quantite=2):
        self.remplir_panier(quantite)
        self.commander(mode)
        if mode == "carte_bancaire":
            with horloge_simulee(MOMENT):
                self.client.post(reverse("boutique:commande_paiement"), {"action": "accepter"})
        return "CMD0066269"

    def test_expedier_puis_livrer_un_paiement_a_la_livraison(self):
        cid = self.commande()
        OP.expedier(cid, EXPEDITION)
        liv = Livraison.objects.get(commande_id=cid)
        self.assertEqual((liv.statut_livraison, liv.date_expedition), ("en_transit", EXPEDITION))
        self.assertEqual(Commande.objects.get(pk=cid).statut_commande, "expediee")
        OP.livrer(cid, ARRIVEE, tentatives=2)
        liv.refresh_from_db()
        self.assertEqual((liv.statut_livraison, liv.date_livraison_reelle, liv.nb_tentatives), ("livree", ARRIVEE, 2))
        # le livreur encaisse ; le reversement à TuniShop vient plus tard
        p = Paiement.objects.get(commande_id=cid)
        self.assertEqual((p.statut_paiement, p.prestataire, p.date_reversement), ("encaisse", "TunExpress", None))
        OP.reverser_encaissement(cid, date(2026, 12, 18))
        self.assertEqual(Paiement.objects.get(commande_id=cid).date_reversement, date(2026, 12, 18))
        with self.assertRaises(OP.OperationImpossible):
            OP.reverser_encaissement(cid, date(2026, 12, 19))

    def test_l_ordre_des_etapes_est_impose(self):
        cid = self.commande()
        with self.assertRaises(OP.OperationImpossible):
            OP.livrer(cid, ARRIVEE)                      # pas encore expédiée
        OP.expedier(cid, EXPEDITION)
        with self.assertRaises(OP.OperationImpossible):
            OP.expedier(cid, EXPEDITION)                 # déjà expédiée

    def test_echec_rembourse_une_commande_payee_en_ligne(self):
        cid = self.commande("carte_bancaire")
        self.assertEqual(stock("PRD0323"), 9)
        OP.expedier(cid, EXPEDITION)
        OP.echouer(cid, ARRIVEE, tentatives=3)
        c = Commande.objects.get(pk=cid)
        self.assertEqual((c.statut_commande, c.livraison.statut_livraison, c.livraison.nb_tentatives),
                         ("livraison_echouee", "echec_retour_expediteur", 3))
        r = Remboursement.objects.get(commande_id=cid)
        self.assertEqual((r.type_remboursement, r.motif, r.statut), ("annulation", "echec_livraison", "en_cours"))
        # le colis revient : stock rendu, une seule fois
        OP.recevoir_colis_retourne(cid, datetime(2026, 12, 17, 9, 0))
        self.assertEqual(stock("PRD0323"), 11)
        self.assertEqual(MouvementStock.objects.get(type_mouvement="retour_echec_livraison").quantite, 2)
        with self.assertRaises(OP.OperationImpossible):
            OP.recevoir_colis_retourne(cid, datetime(2026, 12, 18, 9, 0))
        OP.rembourser(r.remboursement_id, datetime(2026, 12, 19, 10, 0))
        r.refresh_from_db()
        self.assertEqual((r.statut, r.date_reception_retour), ("rembourse", datetime(2026, 12, 17, 9, 0)))

    def test_echec_d_un_paiement_a_la_livraison_sans_remboursement(self):
        cid = self.commande()
        OP.expedier(cid, EXPEDITION)
        OP.echouer(cid, ARRIVEE, tentatives=2)
        self.assertFalse(Remboursement.objects.exists())
        self.assertFalse(Paiement.objects.filter(commande_id=cid).exists())

    def test_virement_apres_livraison(self):
        from clients.models import Client
        Client.objects.filter(pk=self.cliente.pk).update(type_client="professionnel", raison_sociale="Ben Ali Sarl",
                                                         matricule_fiscal="1234567A/B/M/000", date_naissance=None)
        cid = self.commande("virement")
        OP.expedier(cid, EXPEDITION)
        OP.livrer(cid, ARRIVEE)
        self.assertFalse(Paiement.objects.filter(commande_id=cid).exists())
        OP.recevoir_virement(cid, datetime(2026, 12, 28, 10, 0))
        p = Paiement.objects.get(commande_id=cid)
        self.assertEqual((p.mode_paiement, p.statut_paiement, p.prestataire), ("virement", "reussi", "Banque"))
        with self.assertRaises(OP.OperationImpossible):
            OP.recevoir_virement(cid, datetime(2026, 12, 29, 10, 0))

    def test_geste_commercial(self):
        cid = self.commande()
        r = OP.geste_commercial(cid, Decimal("20"), datetime(2026, 12, 16, 10, 0))
        self.assertEqual((r.type_remboursement, r.motif, r.mode_remboursement, r.statut, r.montant_rembourse_ttc),
                         ("geste_commercial", "retard_livraison", "bon_achat", "rembourse", Decimal("20")))
