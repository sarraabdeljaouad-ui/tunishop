"""Retourner un article et donner son avis, depuis l'espace client."""
from datetime import datetime

from django.urls import reverse

from commandes.models import Commande
from evenements.models import Evenement
from logistique import operations as OP
from sav.models import Avis, Remboursement
from stocks.models import MouvementStock
from tunishop.horloge import horloge_simulee

from .tests_commande import BaseCommande, stock

CID = "CMD0066269"
LIVRAISON = datetime(2026, 12, 14, 15, 0)
APRES = datetime(2026, 12, 16, 10, 0)


class RetourAvisTests(BaseCommande):
    def livree(self, quantite=2, mode="paiement_a_la_livraison"):
        self.remplir_panier(quantite)
        self.commander(mode)
        if mode == "carte_bancaire":
            with horloge_simulee(datetime(2026, 12, 10, 10, 31)):
                self.client.post(reverse("boutique:commande_paiement"), {"action": "accepter"})
        OP.expedier(CID, datetime(2026, 12, 11, 11, 0))
        OP.livrer(CID, LIVRAISON)
        return Commande.objects.get(pk=CID)

    def ligne(self):
        return Commande.objects.get(pk=CID).lignes.get().ligne_id

    def test_les_boutons_apparaissent_apres_la_livraison(self):
        self.livree()
        with horloge_simulee(APRES):
            r = self.client.get(reverse("boutique:suivi", args=[CID]))
        self.assertContains(r, "Retourner un article")
        self.assertContains(r, "Donner mon avis")
        self.assertNotContains(r, "Annuler ma commande")

    def test_retour_partiel_paye_a_la_livraison(self):
        self.livree(quantite=2)
        url = reverse("boutique:retour", args=[CID])
        with horloge_simulee(APRES):
            self.assertContains(self.client.get(url), 'value="bon_achat"')        # payé à la livraison : il choisit
            r = self.client.post(url, {"ligne": self.ligne(), "quantite": 1, "motif": "taille_inadaptee"})
            self.assertContains(r, "Choisis comment être remboursé")
            r = self.client.post(url, {"ligne": self.ligne(), "quantite": 1, "motif": "taille_inadaptee",
                                       "mode_remboursement": "bon_achat"}, follow=True)
        self.assertContains(r, "Ta demande de retour est enregistrée")
        rb = Remboursement.objects.get(type_remboursement="retour")
        self.assertEqual((rb.quantite, rb.motif, rb.statut, rb.mode_remboursement), (1, "taille_inadaptee", "en_cours", "bon_achat"))
        self.assertEqual(Commande.objects.get(pk=CID).statut_commande, "partiellement_retournee")
        self.assertTrue(Evenement.objects.filter(type_evenement="retour_demande").exists())
        self.assertContains(r, "Retour de 1")                                # visible sur la page de suivi

    def test_retour_complet_paye_par_carte(self):
        self.livree(quantite=1, mode="carte_bancaire")
        with horloge_simulee(APRES):
            url = reverse("boutique:retour", args=[CID])
            self.assertNotContains(self.client.get(url), 'value="bon_achat"')     # même moyen de paiement
            self.client.post(url, {"ligne": self.ligne(), "quantite": 1, "motif": "produit_defectueux"})
        self.assertEqual(Remboursement.objects.get(type_remboursement="retour").mode_remboursement, "carte_bancaire")
        self.assertEqual(Commande.objects.get(pk=CID).statut_commande, "retournee")

    def test_pas_plus_que_la_quantite_achetee(self):
        self.livree(quantite=2)
        with horloge_simulee(APRES):
            r = self.client.post(reverse("boutique:retour", args=[CID]), {
                "ligne": self.ligne(), "quantite": 3, "motif": "changement_d_avis", "mode_remboursement": "virement"})
        self.assertContains(r, "au plus")
        self.assertFalse(Remboursement.objects.exists())

    def test_delai_de_14_jours(self):
        self.livree()
        with horloge_simulee(datetime(2026, 12, 29, 16, 0)):
            r = self.client.get(reverse("boutique:retour", args=[CID]), follow=True)
        self.assertContains(r, "dans les 14 jours")

    def test_reception_et_remboursement(self):
        self.livree(quantite=2)
        self.assertEqual(stock("PRD0323"), 9)
        rb = OP.demander_retour(CID, self.ligne(), 2, "taille_inadaptee", APRES, "virement")
        OP.recevoir_retour(rb.remboursement_id, datetime(2026, 12, 19, 9, 0), revendable=True)
        self.assertEqual(stock("PRD0323"), 11)                           # revendable : il revient en stock
        OP.rembourser(rb.remboursement_id, datetime(2026, 12, 21, 9, 0))
        self.assertEqual(Remboursement.objects.get(pk=rb.pk).statut, "rembourse")

    def test_article_abime_mis_au_rebut_et_retour_refuse(self):
        self.livree(quantite=2)
        rb = OP.demander_retour(CID, self.ligne(), 1, "colis_endommage", APRES, "virement")
        OP.recevoir_retour(rb.remboursement_id, datetime(2026, 12, 19, 9, 0), revendable=False)
        types = sorted(MouvementStock.objects.filter(reference_id=CID).values_list("type_mouvement", flat=True))
        self.assertEqual(types, ["mise_au_rebut", "retour_client_non_revendable", "vente"])
        self.assertEqual(stock("PRD0323"), 9)                            # entré puis jeté
        rb2 = OP.demander_retour(CID, self.ligne(), 1, "qualite_decevante", APRES, "virement")
        OP.recevoir_retour(rb2.remboursement_id, datetime(2026, 12, 19, 10, 0), revendable=False, refuse=True)
        rb2.refresh_from_db()
        self.assertEqual((rb2.statut, rb2.montant_rembourse_ttc), ("refuse", 0))
        self.assertEqual(Commande.objects.get(pk=CID).statut_commande, "partiellement_retournee")

    def test_donner_un_avis(self):
        self.livree()
        url = reverse("boutique:donner_avis", args=[CID])
        with horloge_simulee(APRES):
            r = self.client.post(url, {"ligne": self.ligne(), "note": 4, "commentaire": "Très bien."}, follow=True)
        self.assertContains(r, "Merci pour ton avis")
        a = Avis.objects.get()
        self.assertEqual((a.avis_id, a.note, a.commentaire, a.achat_verifie), ("AVI009315", 4, "Très bien.", True))
        self.assertTrue(Evenement.objects.filter(type_evenement="avis_publie").exists())
        with horloge_simulee(APRES):
            r = self.client.get(url, follow=True)
        self.assertContains(r, "ont déjà un avis")
