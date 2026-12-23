"""
Tests : le plan marketing 2026 et l'attribution des visites simulées.
Lancés avec : python manage.py test simulation
"""
import random
from datetime import date

from django.test import TestCase

from boutique.models import CompteurIdentifiant
from marketing.models import Campagne, Coupon, DepenseMarketing, Promotion

from . import marketing as M


class PlanTests(TestCase):
    def setUp(self):
        for pref, n, larg, table in [("CMP", 152, 4, "campagne"), ("MKT", 3427, 6, "depense_marketing")]:
            CompteurIdentifiant.objects.create(prefixe=pref, dernier_numero=n, largeur=larg, table_cible=table)

    def test_plan_de_l_annee(self):
        n = M.planifier_annee(2026, 7)
        camps = list(Campagne.objects.all())
        self.assertEqual(n, len(camps))
        self.assertEqual(sum(c.theme == "permanent" for c in camps), 26)           # 14 + 4 × 3
        self.assertTrue(8 * 3 <= n - 26 <= 8 * 5)                                 # 8 temps forts, 3 à 5 canaux
        for c in camps:
            self.assertTrue(date(2026, 1, 1) <= c.date_debut <= c.date_fin <= date(2026, 12, 31))
            bmin, bmax = M.CANAUX[c.canal][1] * 1.75, M.CANAUX[c.canal][2] * 1.75 * 1.6
            self.assertTrue(bmin - 0.01 <= M.budget_jour(c) <= bmax + 0.01, c)
        rentree = [c for c in camps if c.theme == "rentree"]
        self.assertTrue(rentree and all(c.categorie_ciblee_id is None for c in rentree))   # CAT19 absente ici
        for cp in Coupon.objects.all():
            self.assertEqual((cp.date_debut, cp.date_fin), (cp.campagne.date_debut, cp.campagne.date_fin))
        # une seule fois par année
        self.assertEqual(M.planifier_annee(2026, 7), 0)

    def test_meme_graine_meme_plan(self):
        M.planifier_annee(2026, 7)
        p1 = sorted(Campagne.objects.values_list("canal", "theme", "date_debut", "budget_ht"))
        Coupon.objects.all().delete()
        Campagne.objects.all().delete()
        M.planifier_annee(2026, 7)
        self.assertEqual(p1, sorted(Campagne.objects.values_list("canal", "theme", "date_debut", "budget_ht")))

    def test_depenses_dans_le_budget(self):
        M.planifier_annee(2026, 7)
        for c in Campagne.objects.all()[:10]:
            sp = M.depenses_campagne(c, 7)
            self.assertLessEqual(sum(sp.values()), float(c.budget_ht) + 0.01)
            self.assertTrue(all(v <= M.budget_jour(c) * 1.15 + 1e-6 for v in sp.values()))
        c = Campagne.objects.order_by("date_debut").first()
        M.depenses_du_jour(c.date_debut, 7)
        d = DepenseMarketing.objects.get(campagne=c)
        self.assertLessEqual(d.clics, d.impressions)
        M.depenses_du_jour(c.date_debut, 7)                                         # pas de doublon
        self.assertEqual(DepenseMarketing.objects.filter(campagne=c).count(), 1)

    def test_attribution_des_visites(self):
        M.planifier_annee(2026, 7)
        mk = M.Marketing(date(2026, 3, 1))                                          # Ramadan et soldes en cours
        rng = random.Random(1)
        achats = [mk.pour_un_achat(rng) for _ in range(4000)]
        part = sum(a is not None for a in achats) / len(achats)
        self.assertAlmostEqual(part, 0.30, delta=0.03)
        self.assertTrue(all(a in mk.actives for a in achats if a))
        inscriptions = [mk.pour_une_inscription(rng) for _ in range(4000)]
        self.assertTrue(all(c.objectif == "acquisition" for c in inscriptions if c))
        self.assertIsNone(M.Marketing(date(2025, 1, 2)).pour_un_achat(rng))      # aucune campagne ce jour-là


class PromotionsPlanTests(TestCase):
    """les promotions 2026 suivent les règles de l'historique."""

    def tearDown(self):
        # l'annulation de la transaction du test ne prévient pas le cache des promotions
        from boutique.indicateurs import promotions_changees
        promotions_changees()
        super().tearDown()

    def setUp(self):
        from decimal import Decimal
        from catalogue.models import Categorie, Produit
        CompteurIdentifiant.objects.create(prefixe="PRM", dernier_numero=0, largeur=6, table_cible="promotion")
        cats = {"CAT11": ("Mode", "Chaussures"), "CAT01": ("Électronique & High-Tech", "Smartphones"),
                "CAT16": ("Épicerie fine", "Produits du terroir")}
        for cid, (c, sc) in cats.items():
            cat = Categorie.objects.create(categorie_id=cid, categorie=c, sous_categorie=sc, taux_tva=19,
                                           taux_retour_cible=Decimal("0.1"), marge_brute_cible=Decimal("0.3"))
            for k in range(40):
                Produit.objects.create(produit_id=f"P{cid[3:]}{k:03d}", sku=f"S{cid}{k}", nom_produit="x", categorie=cat,
                                       marque="m", prix_catalogue_ttc_actuel=Decimal("100"),
                                       cout_achat_unitaire_ht_actuel=Decimal("50"), taux_tva=19, poids_kg=Decimal("1"),
                                       date_lancement=date(2023, 1, 1))

    def test_regles(self):
        from decimal import Decimal
        n = M.planifier_promotions(2026, 7)
        self.assertGreater(n, 0)
        promos = list(Promotion.objects.select_related("produit__categorie"))
        self.assertFalse([p for p in promos if p.produit.categorie_id == "CAT16"])          # pas d'épicerie
        soldes = [p for p in promos if p.theme == "soldes"]
        bf = [p for p in promos if p.theme == "bf"]
        self.assertTrue(all(p.produit.categorie_id == "CAT11" for p in soldes))
        self.assertTrue(all(p.produit.categorie_id == "CAT01" for p in bf))
        self.assertTrue({p.taux_remise for p in soldes} <= {Decimal(x) for x in ("0.2", "0.3", "0.4", "0.5")})
        self.assertTrue({p.taux_remise for p in bf} <= {Decimal(x) for x in ("0.1", "0.15", "0.2", "0.3")})
        self.assertEqual({(p.date_debut, p.date_fin) for p in soldes},
                         {(date(2026, 2, 1), date(2026, 3, 7)), (date(2026, 8, 1), date(2026, 9, 7))})
        self.assertEqual({(p.date_debut, p.date_fin) for p in bf}, {(date(2026, 11, 21), date(2026, 11, 30))})
        # même taux aux deux soldes ; environ 60 % et 50 % des produits concernés
        par_produit = {}
        for p in soldes:
            par_produit.setdefault(p.produit_id, set()).add(p.taux_remise)
        self.assertTrue(all(len(t) == 1 for t in par_produit.values()))
        self.assertTrue(14 <= len(par_produit) <= 34)
        self.assertTrue(10 <= len(bf) <= 30)
        self.assertEqual(M.planifier_promotions(2026, 7), 0)                                  # une seule fois
