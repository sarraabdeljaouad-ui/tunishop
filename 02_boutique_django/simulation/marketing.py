"""
Le marketing simulé.

Les règles sont celles du générateur (gen_part1.py, gen_part2.py, gen_part3.py et regles_metier.md, § 2 et 9) :
- le plan de l'année : 8 temps forts (Ramadan, avant l'Aïd, soldes d'hiver et d'été, rentrée, Black Friday,
  fêtes, été), chacun sur 3 à 5 canaux tirés au hasard, ± 3 jours autour de la date et ± 3 jours de durée ;
  plus 14 + 4 × (année - 2023) campagnes « toujours actives » de 7 à 27 jours, canal tiré selon sa part ;
  budget du jour tiré entre les bornes du canal × (1 + 0,25 × (année - 2023)), × 1,6 pour le Black Friday,
  le Ramadan et l'Aïd ; objectif 40/45/15 % (acquisition, conversion, fidélisation), 5/45/50 % par email et SMS ;
  catégorie ciblée selon le thème ; un coupon pour 45 % des campagnes (80 % en pourcentage : 10, 15 ou 20 %,
  plafond 60 DT ; sinon 10 à 30 DT), avec un minimum de 60 à 150 DT ;
- une commande vient d'une campagne en cours dans 30 % des cas, tirée selon budget du jour × force du canal ;
  le client saisit le code de la campagne 6 fois sur 10 ;
- un inscrit vient d'une campagne d'acquisition en cours dans 55 % des cas ; son canal d'inscription suit
  le canal de la campagne ;
- chaque jour de campagne : dépense = budget du jour × 0,75 à 1,15, ramenée au budget total ;
  impressions = dépense / CPM × 1 000 × 0,8 à 1,2 ; clics = impressions × taux de clic × 0,7 à 1,3.

Écarts assumés : le profil « chasseur de promos » de l'historique (55 % d'attribution) n'existe pas dans la simulation ; l'effet de
l'intensité marketing sur le nombre de commandes et d'inscriptions est déjà dans la cible du jour ;
les paniers abandonnés n'arrivent pas par une campagne (l'historique n'en a pas).

Les prix promotionnels (regles_metier.md § 2 et gen_part1.py) :
- soldes d'hiver (1er février - 7 mars) et d'été (1er août - 7 septembre) : 60 % des articles de mode femme,
  mode homme, chaussures et décoration & linge, remisés de 20, 30, 40 ou 50 % (le même taux aux deux soldes) ;
- semaine du Black Friday (vendredi - 6 jours à lundi + 3) : 50 % des articles d'électronique et
  d'électroménager, remisés de 10, 15, 20 ou 30 % ;
- prix payé = prix catalogue × (1 - taux), au « ,900 » inférieur, calculé par la boutique au moment de la vente.

Le plan d'une année est tiré une seule fois, avec la graine et l'année : la première exécution qui touche 2026
le crée, les suivantes le réutilisent, et l'annulation de cette exécution le supprime.
"""
import random
from datetime import date, timedelta

import numpy as np

from marketing import operations as MKG
from marketing.models import Campagne, Coupon, DepenseMarketing, Promotion

from . import calendrier as K

# canal : (part, budget du jour min, max, CPM, taux de clic, force d'attribution)
CANAUX = {
    "facebook_ads": (0.27, 150, 900, 4.5, 0.012, 1.0),
    "instagram_ads": (0.20, 120, 800, 5.5, 0.010, 0.9),
    "google_ads": (0.16, 120, 700, 12.0, 0.035, 1.3),
    "tiktok_ads": (0.13, 100, 700, 2.8, 0.009, 0.45),
    "emailing": (0.10, 20, 80, 1.2, 0.030, 1.6),
    "sms": (0.07, 40, 150, 25.0, 0.020, 0.9),
    "influence": (0.07, 300, 1500, 6.0, 0.006, 0.8),
}
NOMS = {"ramadan": "Ramadan Karim", "pre_fitr": "Spécial Aïd", "soldes": "Soldes", "rentree": "Rentrée scolaire",
        "bf": "Black Friday", "fin_annee": "Fêtes de fin d'année", "ete": "Été", "permanent": "Toujours actif"}
CODES = {"ramadan": "RAMADAN", "pre_fitr": "AID", "soldes": "SOLDES", "rentree": "RENTREE", "bf": "BF",
         "fin_annee": "FETES", "ete": "ETE", "permanent": "PROMO"}
LIBELLES_CANAL = {c: c.replace("_", " ").title() for c in CANAUX}
PART_ATTRIBUEE = 0.30
PART_CODE_SAISI = 0.60
PART_ACQUISITION = 0.55


def temps_forts(annee):
    """(thème, début, durée en jours) de l'année, comme les ancres de l'historique."""
    if annee != 2026:
        raise ValueError("Le calendrier religieux n'est connu que pour 2026 (calendrier.py).")
    return [("ramadan", K.RAMADAN[0], 30), ("pre_fitr", K.AID_FITR - timedelta(days=10), 10),
            ("soldes", date(annee, 2, 1), 35), ("soldes", date(annee, 8, 1), 35),
            ("rentree", date(annee, 8, 25), 30), ("bf", K.dernier_vendredi_novembre(annee) - timedelta(days=6), 10),
            ("fin_annee", date(annee, 12, 12), 20), ("ete", date(annee, 6, 20), 40)]


def plan_existe(annee):
    return Campagne.objects.filter(date_debut__year=annee).exists()


def planifier_annee(annee, graine):
    """Crée les campagnes et les coupons de l'année s'ils n'existent pas encore. Renvoie le nombre de campagnes créées."""
    if plan_existe(annee):
        return 0
    rng = np.random.default_rng([graine, annee, 37])
    canaux = list(CANAUX)
    parts = np.array([v[0] for v in CANAUX.values()])
    parts = parts / parts.sum()
    debut_annee, fin_annee = date(annee, 1, 1), date(annee, 12, 31)
    lignes = []
    for theme, s, duree in temps_forts(annee):
        for ch in rng.choice(canaux, size=int(rng.integers(3, 6)), replace=False):
            lignes.append((theme, str(ch), s + timedelta(days=int(rng.integers(-3, 3))), duree + int(rng.integers(-3, 4))))
    for _ in range(14 + (annee - 2023) * 4):
        ch = str(rng.choice(canaux, p=parts))
        lignes.append(("permanent", ch, debut_annee + timedelta(days=int(rng.integers(0, 350))), int(rng.integers(7, 28))))
    pris = {c.upper() for c in Coupon.objects.values_list("code_coupon", flat=True)}
    from catalogue.models import Categorie
    categories = set(Categorie.objects.values_list("categorie_id", flat=True))
    creees = []
    for theme, ch, s, duree in lignes:
        s = max(s, debut_annee)
        e = min(s + timedelta(days=duree - 1), fin_annee)
        bmin, bmax = CANAUX[ch][1], CANAUX[ch][2]
        bj = float(rng.uniform(bmin, bmax)) * (1 + 0.25 * (annee - 2023)) * (1.6 if theme in ("bf", "ramadan", "pre_fitr") else 1)
        p_obj = [0.4, 0.45, 0.15] if ch not in ("emailing", "sms") else [0.05, 0.45, 0.5]
        objectif = str(rng.choice(["acquisition", "conversion", "fidelisation"], p=p_obj))
        categorie = None
        if theme == "rentree":
            categorie = "CAT19"
        elif theme == "bf" and rng.random() < 0.5:
            categorie = str(rng.choice(["CAT01", "CAT03", "CAT06"]))
        elif theme in ("soldes", "pre_fitr") and rng.random() < 0.5:
            categorie = str(rng.choice(["CAT09", "CAT10", "CAT11"]))
        elif theme == "ramadan" and rng.random() < 0.5:
            categorie = str(rng.choice(["CAT16", "CAT14"]))
        c = MKG.creer_campagne("", ch, objectif, theme, s, e, bj * ((e - s).days + 1),
                               categorie if categorie in categories else None)
        c.nom_campagne = (f"{NOMS[theme]} {annee} - {LIBELLES_CANAL[ch]}"
                          + ("" if theme != "permanent" else f" #{int(c.campagne_id[3:])}"))
        c.save(update_fields=["nom_campagne"])
        creees.append(c)
    for c in creees:                       # les coupons après les campagnes, comme l'historique
        if rng.random() < 0.45:
            base = f"{CODES[c.theme]}{str(annee)[2:]}"
            code, n = base + c.canal[:2].upper(), 1
            while code in pris:
                n += 1
                code = f"{base}{c.canal[:2].upper()}{n}"
            pris.add(code)
            pourcentage = rng.random() < 0.8
            valeur = float(rng.choice([10, 15, 20])) if pourcentage else float(rng.choice([10, 15, 20, 30]))
            MKG.creer_coupon(c, code, "pourcentage" if pourcentage else "montant_fixe", valeur,
                             float(rng.choice([60, 80, 100, 150])), 60.0 if pourcentage else None)
    return len(creees)


def budget_jour(c):
    return float(c.budget_ht) / ((c.date_fin - c.date_debut).days + 1)


class Marketing:
    """Les campagnes en cours un jour donné, pour attribuer les visites des clients simulés."""

    def __init__(self, d):
        self.d = d
        self.actives = list(Campagne.objects.filter(date_debut__lte=d, date_fin__gte=d).order_by("campagne_id"))
        self.codes = {cp.campagne_id: cp.code_coupon
                      for cp in Coupon.objects.filter(campagne__in=self.actives)}
        self.poids = [budget_jour(c) * CANAUX[c.canal][5] for c in self.actives]
        self.acquisition = [c for c in self.actives if c.objectif == "acquisition"]

    def pour_un_achat(self, rng):
        """La campagne cliquée avant un achat (30 %, selon budget × force du canal), ou None."""
        if not self.actives or rng.random() >= PART_ATTRIBUEE:
            return None
        return rng.choices(self.actives, weights=self.poids, k=1)[0]

    def pour_une_inscription(self, rng):
        """La campagne d'acquisition cliquée avant de créer un compte (55 %), ou None."""
        if not self.acquisition or rng.random() >= PART_ACQUISITION:
            return None
        return self.acquisition[rng.randrange(len(self.acquisition))]

    def code_saisi(self, campagne, rng):
        """Le code de la campagne, si elle en a un et que le client le saisit (6 fois sur 10)."""
        code = self.codes.get(campagne.campagne_id) if campagne else None
        return code if code and rng.random() < PART_CODE_SAISI else None


def depenses_campagne(c, graine):
    """{jour: dépense HT} de toute la campagne, tirée une fois : la somme ne dépasse pas le budget."""
    rng = np.random.default_rng([graine, int(c.campagne_id[3:]), 91])
    jours = [c.date_debut + timedelta(days=k) for k in range((c.date_fin - c.date_debut).days + 1)]
    bj = budget_jour(c)
    sp = np.minimum(bj * rng.uniform(0.75, 1.15, len(jours)), bj * 1.15)
    sp = sp * min(1.0, bj * len(jours) / sp.sum())
    return dict(zip(jours, sp))


def depenses_du_jour(d, graine):
    """Une ligne de dépense par campagne en cours, en fin de journée, avec les commandes qu'elle a rapportées."""
    n = {"campagnes_actives": 0, "depenses_ht": 0.0}
    for c in Campagne.objects.filter(date_debut__lte=d, date_fin__gte=d).order_by("campagne_id"):
        if DepenseMarketing.objects.filter(campagne=c, date=d).exists():
            continue
        s = depenses_campagne(c, graine)[d]
        cpm, ctr = CANAUX[c.canal][3], CANAUX[c.canal][4]
        rng = random.Random(f"{graine}-{c.campagne_id}-{d.isoformat()}")
        impressions = int(s / cpm * 1000 * rng.uniform(0.8, 1.2))
        clics = int(impressions * ctr * rng.uniform(0.7, 1.3))
        MKG.enregistrer_depense(c, d, s, impressions, clics)
        n["campagnes_actives"] += 1
        n["depenses_ht"] += s
    n["depenses_ht"] = round(n["depenses_ht"])
    return n


SOUS_CATEGORIES_SOLDES = ("Mode Femme", "Mode Homme", "Chaussures", "Décoration & Linge")
CATEGORIES_BF = ("Électronique & High-Tech", "Électroménager")


def periodes_promo(annee):
    bf = K.dernier_vendredi_novembre(annee)
    return {"soldes": [(date(annee, 2, 1), date(annee, 3, 7)), (date(annee, 8, 1), date(annee, 9, 7))],
            "bf": [(bf - timedelta(days=6), bf + timedelta(days=3))]}


def planifier_promotions(annee, graine):
    """Les promotions de l'année, une seule fois. Renvoie le nombre de lignes créées."""
    from catalogue.models import Produit

    if Promotion.objects.filter(date_debut__year=annee).exists():
        return 0
    rng = np.random.default_rng([graine, annee, 53])
    periodes = periodes_promo(annee)
    n = 0
    for p in Produit.objects.select_related("categorie").order_by("produit_id"):
        tirage_soldes, tirage_bf = rng.random(), rng.random()          # tirés pour chaque produit : plan stable
        taux_soldes, taux_bf = float(rng.choice([0.2, 0.3, 0.4, 0.5])), float(rng.choice([0.1, 0.15, 0.2, 0.3]))
        for theme, retenu, taux in (("soldes", p.categorie.sous_categorie in SOUS_CATEGORIES_SOLDES and tirage_soldes < 0.6,
                                     taux_soldes),
                                    ("bf", p.categorie.categorie in CATEGORIES_BF and tirage_bf < 0.5, taux_bf)):
            if not retenu:
                continue
            for debut, fin in periodes[theme]:
                if p.date_lancement > fin or (p.date_arret and p.date_arret < debut):
                    continue                                       # pas encore lancé ou déjà arrêté
                MKG.creer_promotion(p.produit_id, theme, debut, fin, taux)
                n += 1
    return n
