"""
Tests : espace client et suivi de commande.
Lancés avec : python manage.py test boutique
"""
from datetime import date, datetime
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from clients.models import Adresse, Client
from commandes.models import Commande, LigneCommande
from evenements.models import Evenement
from logistique.models import Livraison
from referentiel.models import Entrepot, Gouvernorat, Transporteur
from sav.models import Avis
from stocks.models import MouvementStock
from tunishop.horloge import horloge_simulee

from . import espace as E

MDP = "Jasmin-2026!"
D = Decimal


class EspaceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        tunis = Gouvernorat.objects.create(gouvernorat_id="G01", gouvernorat="Tunis", region="Grand Tunis",
                                           zone_livraison="Z1")
        ent = Entrepot.objects.create(entrepot_id="ENT01", nom_entrepot="Tunis", ville="Tunis", gouvernorat=tunis,
                                      date_ouverture=date(2020, 1, 1), surface_m2=1000)
        tr = Transporteur.objects.create(transporteur_id="TR03", nom_transporteur="SahelLog", couverture="national",
                                         cout_base_ht=D("7.8"), ecart_delai_moyen_j=D("1.0"),
                                         date_debut_contrat=date(2020, 6, 1))
        mode = Categorie.objects.create(categorie_id="CAT09", categorie="Mode", sous_categorie="Mode Femme",
                                        taux_tva=19, taux_retour_cible=D("0.15"), marge_brute_cible=D("0.5"))
        para = Categorie.objects.create(categorie_id="CAT13", categorie="Beauté & Santé", sous_categorie="Parapharmacie",
                                        taux_tva=7, taux_retour_cible=D("0.05"), marge_brute_cible=D("0.5"))

        def produit(pid, cat, prix, statut="actif"):
            return Produit.objects.create(produit_id=pid, sku=f"SKU-{pid}", nom_produit=f"Produit {pid}", categorie=cat,
                                          marque="Test", prix_catalogue_ttc_actuel=D(prix),
                                          cout_achat_unitaire_ht_actuel=D("10.000"), taux_tva=cat.taux_tva,
                                          poids_kg=D("1.000"), date_lancement=date(2023, 1, 1), statut_produit=statut)
        cls.kaftan = produit("PRD0001", mode, "43.900")         # taille obligatoire
        cls.vitamines = produit("PRD0002", para, "23.900")
        cls.creme = produit("PRD0003", para, "83.900")          # aussi dans la commande en cours
        cls.sans_stock = produit("PRD0004", para, "19.900")
        cls.arrete = produit("PRD0005", para, "9.900", statut="arrete")
        for i, (p, q) in enumerate([(cls.kaftan, 5), (cls.vitamines, 5), (cls.creme, 5), (cls.arrete, 5)], 1):
            MouvementStock.objects.create(mouvement_id=f"MVT{i:07d}", date_mouvement=datetime(2025, 1, 1), produit=p,
                                          entrepot=ent, type_mouvement="reception_fournisseur", quantite=q,
                                          reference_id="CF0001", cout_unitaire_ht=D("10.000"))

        U = get_user_model()
        cls.khadija = Client.objects.create(
            client_id="CLI007402", type_client="particulier", prenom="Khadija", nom="Saidi", genre="F",
            email="khadija@test.tn", telephone="+21625089224", gouvernorat=tunis, ville="Tunis",
            date_inscription=datetime(2024, 4, 2), canal_inscription="acces_direct",
            compte=U.objects.create_user("khadija@test.tn", "khadija@test.tn", MDP))
        autre = Client.objects.create(
            client_id="CLI000001", type_client="particulier", prenom="Omar", nom="Test", genre="M",
            email="omar@test.tn", telephone="+21620000000", gouvernorat=tunis, ville="Tunis",
            date_inscription=datetime(2024, 1, 1), canal_inscription="acces_direct")

        n = {"lig": 0}

        def commande(cid, client, quand, statut, mode, lignes, livraison=None):
            total = sum(D(p.prix_catalogue_ttc_actuel) * q for p, q, _ in lignes)
            c = Commande.objects.create(
                commande_id=cid, client=client, date_commande=quand, canal="site_web", appareil="ordinateur",
                gouvernorat_livraison=tunis, ville_livraison="Tunis", mode_paiement=mode, nb_lignes=len(lignes),
                nb_articles=sum(q for _, q, _ in lignes), sous_total_ttc=total, remise_coupon_ttc=0,
                frais_livraison_ttc=0, montant_total_ttc=total, statut_commande=statut)
            for i, (p, q, taille) in enumerate(lignes, 1):
                n["lig"] += 1
                LigneCommande.objects.create(
                    ligne_id=f"LIG{n['lig']:08d}", commande=c, num_ligne=i, produit=p, quantite=q,
                    prix_catalogue_ttc=p.prix_catalogue_ttc_actuel, remise_promo_unitaire_ttc=0,
                    prix_unitaire_ttc=p.prix_catalogue_ttc_actuel, taux_tva=p.taux_tva,
                    montant_ligne_ttc=p.prix_catalogue_ttc_actuel * q, montant_ligne_ht=0, montant_tva=0,
                    cout_achat_unitaire_ht=D("10.000"), taille=taille)
            if livraison:
                statut_liv, expe, prevue, reelle = livraison
                Livraison.objects.create(
                    livraison_id=f"LIV{cid[-7:]}", commande=c, entrepot=ent, transporteur=tr,
                    gouvernorat_destination=tunis, date_expedition=expe, date_livraison_prevue=prevue,
                    date_livraison_reelle=reelle, statut_livraison=statut_liv, poids_kg=D("1"), cout_transport_ht=D("8"))
            return c

        # Ancienne commande livrée (2024), puis livrée (2025), puis en transit, puis paiement échoué
        cls.c1 = commande("CMD0000010", cls.khadija, datetime(2024, 12, 19, 16, 0), "livree", "paiement_a_la_livraison",
                          [(cls.creme, 2, None), (cls.sans_stock, 1, None)],
                          ("livree", datetime(2024, 12, 20, 9), date(2024, 12, 23), datetime(2024, 12, 22, 11)))
        cls.c2 = commande("CMD0000020", cls.khadija, datetime(2025, 7, 7, 15, 0), "livree", "paiement_a_la_livraison",
                          [(cls.kaftan, 1, None), (cls.vitamines, 1, None), (cls.arrete, 1, None)],
                          ("livree", datetime(2025, 7, 8, 9), date(2025, 7, 10), datetime(2025, 7, 9, 14)))
        cls.c3 = commande("CMD0000030", cls.khadija, datetime(2025, 12, 29, 10, 42), "expediee", "paiement_a_la_livraison",
                          [(cls.creme, 1, None)],
                          ("en_transit", datetime(2025, 12, 29, 14, 52), date(2026, 1, 1), None))
        cls.c4 = commande("CMD0000040", cls.khadija, datetime(2026, 12, 10, 14, 24), "paiement_echoue", "carte_bancaire",
                          [(cls.vitamines, 1, None)])
        cls.c_autre = commande("CMD0000050", autre, datetime(2025, 1, 1, 10, 0), "livree", "carte_bancaire",
                               [(cls.vitamines, 1, None)])
        Avis.objects.create(avis_id="AVI0000001", commande=cls.c1, ligne=cls.c1.lignes.first(), produit=cls.creme,
                            client=cls.khadija, date_avis=datetime(2025, 1, 5), note=1,
                            commentaire="Produit non conforme à la description.")

    def setUp(self):
        cache.clear()
        self.client.login(username="khadija@test.tn", password=MDP)

    # ---------------------------------------------------------------- vue d'ensemble
    def test_indicateurs(self):
        k = E.indicateurs(self.khadija)
        self.assertEqual(k["nb_commandes"], 4)                          # toutes, y compris l'échouée
        self.assertEqual(k["total_livrees"], D("167.800") + D("19.900") + D("43.900") + D("23.900") + D("9.900"))
        self.assertEqual(k["mode_prefere"], "À la livraison")          # 3 commandes sur 4

    def test_commande_en_cours_et_progression(self):
        with horloge_simulee(datetime(2026, 12, 10, 15, 0)):
            s = E.commande_en_cours(self.khadija)
        self.assertEqual(s["c"].commande_id, "CMD0000030")
        self.assertEqual(s["statut"], "En transit")
        self.assertEqual(s["progression"], 60)                          # 3 étapes sur 5
        self.assertEqual([e["etat"] for e in s["etapes"]], ["fait", "fait", "actuel", "a_venir", "a_venir"])
        self.assertTrue(s["date_depassee"])                             # prévue le 01/01/2026
        self.assertTrue(s["a_payer_au_livreur"])

    def test_a_racheter(self):
        ids = [c["id"] for c in E.a_racheter(self.khadija)]
        # Du plus récent achat au plus ancien, puis du plus cher au moins cher.
        # Exclus : la crème (commande en cours), le produit sans stock, le produit arrêté.
        self.assertEqual(ids, ["PRD0001", "PRD0002"])

    def test_page_vue_d_ensemble(self):
        r = self.client.get(reverse("boutique:compte"))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, "Bonjour Khadija")
        self.assertContains(r, "Cliente depuis")
        self.assertContains(r, "Produit non conforme à la description.")
        self.assertEqual([x["c"].commande_id for x in r.context["commandes"]],
                         ["CMD0000040", "CMD0000030", "CMD0000020", "CMD0000010"])
        self.assertEqual([x["action"] for x in r.context["commandes"]], ["voir", "suivre", "racheter", "racheter"])
        self.assertTrue(Evenement.objects.filter(type_evenement="page_vue", client=self.khadija).exists())

    def test_compte_sans_fiche_client(self):
        get_user_model().objects.create_user("admin@test.tn", "admin@test.tn", MDP)
        self.client.login(username="admin@test.tn", password=MDP)
        self.assertContains(self.client.get(reverse("boutique:compte")), "Compte sans fiche client")

    def test_pages_du_menu(self):
        for nom in ("mes_commandes", "mes_adresses", "mes_avis", "mes_avantages", "parametres", "mes_demandes",
                    "nouvelle_demande", "favoris"):
            self.assertEqual(self.client.get(reverse(f"boutique:{nom}")).status_code, 200, nom)
        # un client connecté va droit à « Mes demandes »
        self.assertRedirects(self.client.get(reverse("boutique:service_client")), reverse("boutique:mes_demandes"))

    def test_visiteur_renvoye_vers_la_connexion(self):
        self.client.logout()
        r = self.client.get(reverse("boutique:mes_commandes"))
        self.assertRedirects(r, reverse("boutique:connexion") + "?next=" + reverse("boutique:mes_commandes"))

    # ---------------------------------------------------------------- suivi
    def test_suivi_en_transit(self):
        r = self.client.get(reverse("boutique:suivi", args=["CMD0000030"]))
        self.assertContains(r, "Ton colis est en route")
        self.assertContains(r, "Colis LIV0000030")
        self.assertContains(r, "À payer au livreur")

    def test_suivi_livree(self):
        s = E.suivi(self.c2)
        self.assertEqual(s["titre"], "Ton colis est livré")
        self.assertEqual([e["etat"] for e in s["etapes"]], ["fait"] * 5)
        self.assertFalse(s["a_payer_au_livreur"])

    def test_suivi_paiement_echoue(self):
        r = self.client.get(reverse("boutique:suivi", args=["CMD0000040"]))
        self.assertContains(r, "Le paiement n&#x27;a pas abouti")
        self.assertNotContains(r, "suivi__etapes")

    def test_commande_d_un_autre_client_404(self):
        self.assertEqual(self.client.get(reverse("boutique:suivi", args=["CMD0000050"])).status_code, 404)
        self.assertEqual(self.client.post(reverse("boutique:racheter", args=["CMD0000050"])).status_code, 404)

    # ---------------------------------------------------------------- racheter
    def test_racheter(self):
        r = self.client.post(reverse("boutique:racheter", args=["CMD0000020"]), follow=True)
        self.assertRedirects(r, reverse("boutique:panier"))
        lignes = {l.produit_id: l.quantite for l in r.context["panier"].lignes.all()}
        self.assertEqual(lignes, {"PRD0002": 1})                 # seules les vitamines passent
        texte = " ".join(str(m) for m in r.context["messages"])
        self.assertIn("attend ta taille", texte)                  # kaftan : taille inconnue dans l'historique
        self.assertIn("n'est plus vendu", texte)                  # produit arrêté
        ev = Evenement.objects.get(type_evenement="ajout_panier")
        self.assertEqual(ev.details["source"], "racheter")

    def test_racheter_refuse_le_get(self):
        self.assertEqual(self.client.get(reverse("boutique:racheter", args=["CMD0000020"])).status_code, 405)

    # ---------------------------------------------------------------- adresses
    def _adresses(self):
        sfax = Gouvernorat.objects.create(gouvernorat_id="G13", gouvernorat="Sfax", region="Centre-Est", zone_livraison="Z2")
        tunis = Gouvernorat.objects.get(pk="G01")
        a1 = Adresse.objects.create(client=self.khadija, nom_complet="Khadija Saidi", telephone="+21625089224",
                                    ligne_adresse="4 rue de Marseille", ville="Tunis", gouvernorat=tunis,
                                    est_principale=True, cree_le=datetime(2026, 1, 1))
        a2 = Adresse.objects.create(client=self.khadija, nom_complet="Khadija Saidi", telephone="+21625089224",
                                    ligne_adresse="12 avenue Habib Bourguiba", ville="Sfax", gouvernorat=sfax,
                                    est_principale=False, cree_le=datetime(2026, 2, 1))
        return a1, a2

    def test_adresse_principale_fait_suivre_la_residence(self):
        a1, a2 = self._adresses()
        r = self.client.post(reverse("boutique:adresse_principale", args=[a2.adresse_id]))
        self.assertRedirects(r, reverse("boutique:mes_adresses"))
        k = Client.objects.get(pk="CLI007402")
        self.assertEqual((k.gouvernorat_id, k.ville), ("G13", "Sfax"))
        a1.refresh_from_db(); a2.refresh_from_db()
        self.assertEqual((a1.est_principale, a2.est_principale), (False, True))
        # Revenir à la première adresse : la résidence revient, une seule adresse principale
        self.assertTrue(E.definir_adresse_principale(k, a1))
        self.assertEqual(Client.objects.get(pk="CLI007402").ville, "Tunis")
        self.assertEqual(k.adresses.filter(est_principale=True).count(), 1)

    def test_adresse_principale_protegee(self):
        a1, a2 = self._adresses()
        self.assertEqual(self.client.get(reverse("boutique:adresse_principale", args=[a2.adresse_id])).status_code, 405)
        self.client.logout()
        self.client.login(username="khadija@test.tn", password=MDP)
        omar = Client.objects.get(pk="CLI000001")
        a3 = Adresse.objects.create(client=omar, nom_complet="Omar Test", telephone="+21620000000", ligne_adresse="1 rue X",
                                    ville="Tunis", gouvernorat_id="G01", cree_le=datetime(2026, 1, 1))
        self.assertEqual(self.client.post(reverse("boutique:adresse_principale", args=[a3.adresse_id])).status_code, 404)
        self.assertFalse(Adresse.objects.get(pk=a3.pk).est_principale)

    def test_ajout_d_adresse_depuis_mes_adresses(self):
        r = self.client.post(reverse("boutique:commande_adresse") + "?retour=adresses", {
            "nom_complet": "Khadija Saidi", "telephone": "+21625089224", "ligne_adresse": "4 rue de Marseille",
            "ville": "Tunis", "gouvernorat": "G01"})
        self.assertRedirects(r, reverse("boutique:mes_adresses"))
        self.assertContains(self.client.get(reverse("boutique:mes_adresses")), "4 rue de Marseille")
