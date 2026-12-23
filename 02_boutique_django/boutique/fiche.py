"""Données de la fiche produit : avis, tailles, produits proches."""
from django.db.models import Count

from sav.models import Avis

from . import intelligence
from .indicateurs import cartes, liste_produits_actifs

# Tailles proposées (choix enregistré sur la ligne, sans stock par taille)
TAILLES = {
    "Chaussures": ("Pointure", ["38", "39", "40", "41", "42", "43", "44", "45"]),
    "Mode Femme": ("Taille", ["XS", "S", "M", "L", "XL"]),
    "Mode Homme": ("Taille", ["S", "M", "L", "XL", "XXL"]),
}
AVIS_PAR_DEFAUT = 4
AVIS_MAX = 100


def repartition_notes(produit):
    """[(5, n, %), (4, n, %), ...] pour les barres de la fiche."""
    comptes = dict(Avis.objects.filter(produit=produit).values_list("note").annotate(n=Count("avis_id")))
    total = sum(comptes.values())
    return [(n, comptes.get(n, 0), round(100 * comptes.get(n, 0) / total) if total else 0) for n in range(5, 0, -1)]


def liste_avis(produit, filtre, tous):
    qs = Avis.objects.filter(produit=produit).order_by("-date_avis")
    if filtre == "5":
        qs = qs.filter(note=5)
    elif filtre == "commentaires":
        qs = qs.exclude(commentaire__isnull=True).exclude(commentaire="")
    nb = qs.count()
    return list(qs[:AVIS_MAX if tous else AVIS_PAR_DEFAUT]), nb


def tu_aimeras_aussi(produit, nombre=4):
    """Même sous-catégorie, en stock, les mieux vendus."""
    voisins = cartes([p for p in liste_produits_actifs()
                      if p.categorie_id == produit.categorie_id and p.produit_id != produit.produit_id])
    return sorted((c for c in voisins if c["en_stock"]), key=lambda c: -c["ventes"])[:nombre]


def achetent_aussi(produit, exclure=(), nombre=4):
    """« Les clients achètent aussi » = propositions du notebook 11 (TuniShop_ANALYTICS), dans leur ordre,
    limitées aux produits actifs et en stock au moment de l'affichage, sans ceux déjà montrés (exclure)."""
    ids = [i for i in intelligence.recos_pour(produit.produit_id) if i != produit.produit_id and i not in set(exclure)]
    if not ids:
        return []
    actifs = {p.produit_id: p for p in liste_produits_actifs() if p.produit_id in ids}
    rang = {i: k for k, i in enumerate(ids)}
    return [c for c in sorted(cartes(actifs.values()), key=lambda c: rang[c["id"]]) if c["en_stock"]][:nombre]
