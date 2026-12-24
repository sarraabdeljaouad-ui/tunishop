"""Tests : gabarit commun. Lancés avec : python manage.py test boutique"""
import re
from decimal import Decimal
from datetime import date
from pathlib import Path

from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from catalogue.models import Categorie, Produit
from boutique.rayons import PICTOS
from boutique.templatetags.boutique_extras import dt, picto


def creer_produit(pid, categorie, statut="actif"):
    return Produit.objects.create(
        produit_id=pid, sku=f"SKU-{pid}", nom_produit=f"Produit {pid}", categorie=categorie, marque="Test",
        prix_catalogue_ttc_actuel=Decimal("52.900"), cout_achat_unitaire_ht_actuel=Decimal("30.000"),
        taux_tva=19, poids_kg=Decimal("1.000"), date_lancement=date(2024, 1, 1), statut_produit=statut,
    )


class GabaritTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        mode = Categorie.objects.create(categorie_id="CAT11", categorie="Mode", sous_categorie="Chaussures",
                                        taux_tva=19, taux_retour_cible=Decimal("0.15"), marge_brute_cible=Decimal("0.5"))
        creer_produit("PRD0001", mode)
        creer_produit("PRD0002", mode)
        creer_produit("PRD0003", mode, statut="arrete")

    def test_accueil_affiche_les_9_rayons_et_compte_les_produits_actifs(self):
        r = self.client.get(reverse("boutique:accueil"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.context["rayons"]), 9)
        mode = next(x for x in r.context["rayons"] if x["nom"] == "Mode")
        self.assertEqual(mode["nb_produits"], 2)              # le produit arrêté n'est pas compté
        self.assertContains(r, "Rechercher parmi 2 produits")

    def test_animations_chargees_apres_la_feuille_commune(self):
        html = self.client.get(reverse("boutique:accueil")).content.decode()
        self.assertLess(html.index("boutique/css/tunishop.css"), html.index("boutique/css/animations.css"))

    def test_lien_de_rayon(self):
        r = self.client.get(reverse("boutique:rayon", args=["electronique-high-tech"]))
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'class="actif"')

    def test_rayon_inconnu(self):
        self.assertEqual(self.client.get("/rayon/inconnu/").status_code, 404)

    def test_pages_en_construction(self):
        for nom in ("recherche", "panier"):
            self.assertEqual(self.client.get(reverse(f"boutique:{nom}")).status_code, 200)

    def test_format_des_prix(self):
        self.assertEqual(dt(Decimal("52.9")), "52,900 DT")
        self.assertEqual(dt(Decimal("1498313.568")), "1 498 313,568 DT")


class AnimationsTests(TestCase):
    """Les animations s'ajoutent à la page : elles ne la conditionnent jamais."""

    def test_aucun_mouvement_si_l_appareil_demande_de_les_reduire(self):
        css = Path(finders.find("boutique/css/animations.css")).read_text(encoding="utf-8")
        css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        avant, dedans = css.split("@media (prefers-reduced-motion: no-preference) {", 1)
        self.assertEqual(avant.strip(), "")
        niveau = 1
        for i, c in enumerate(dedans):
            niveau += {"{": 1, "}": -1}.get(c, 0)
            if niveau == 0:
                break
        for ligne in dedans[i + 1:].strip().splitlines():                        # hors du bloc : seulement les définitions
            self.assertTrue(ligne.startswith("@keyframes "), ligne)
        self.assertNotIn("infinite", css)                                        # aucune boucle
        definies = set(re.findall(r"@keyframes (\w+)", css))
        utilisees = set(re.findall(r"animation(?:-name)?: ([a-z]+)", dedans[:i]))
        self.assertEqual(utilisees, definies)

    def test_chaque_pictogramme_a_un_corps_une_ombre_et_un_geste(self):
        css = Path(finders.find("boutique/css/animations.css")).read_text(encoding="utf-8")
        for nom in set(PICTOS.values()):
            svg = str(picto(nom))
            self.assertIn(f'class="picto picto--{nom}"', svg)
            self.assertEqual((svg.count('class="p-corps"'), svg.count('class="p-ombre"')), (1, 1), nom)
            self.assertIn(f".picto--{nom} ", css)
