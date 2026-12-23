"""
Indicateurs affichés sur les cartes produits : ventes, note, stock.

Trois requêtes groupées pour tout le catalogue (596 produits), au lieu
d'une requête par carte. Ventes et notes changent peu : elles sont gardées
en cache 5 minutes. Le stock est aussi gardé en cache : la somme
de tous les mouvements depuis 2021 prenait les trois quarts du temps d'une page.
Chaque nouveau mouvement met le cache à jour (signaux.py) : il reste exact.
"""
import time

from django.core.cache import cache
from django.db.models import Avg, Count, Sum

from catalogue.models import Produit
from marketing.operations import prix_promo
from tunishop.horloge import maintenant
from commandes.models import LigneCommande
from sav.models import Avis
from stocks.models import MouvementStock

from .rayons import PICTOS, rayon_par_nom

STATUTS_NON_VENDUS = ("annulee", "paiement_echoue")
SEUIL_STOCK_FAIBLE = 10          # « Plus que N en stock » à partir de ce seuil
SEUIL_LIVRAISON_OFFERTE = 150    # DT TTC, règle du jeu de données
DUREE_CACHE = 300                # secondes


def ventes_par_produit():
    """Quantités vendues depuis 2023, hors commandes annulées ou impayées."""
    def calcul():
        return dict(
            LigneCommande.objects.exclude(commande__statut_commande__in=STATUTS_NON_VENDUS)
            .values_list("produit_id").annotate(q=Sum("quantite")).values_list("produit_id", "q")
        )
    return cache.get_or_set("boutique:ventes", calcul, DUREE_CACHE)


def notes_par_produit():
    """{produit_id: (note moyenne, nombre d'avis)}"""
    def calcul():
        return {
            pid: (float(moy), n)
            for pid, moy, n in Avis.objects.values_list("produit_id")
            .annotate(m=Avg("note"), n=Count("avis_id")).values_list("produit_id", "m", "n")
        }
    return cache.get_or_set("boutique:notes", calcul, DUREE_CACHE)


def note_globale():
    """(note moyenne de tous les avis, nombre d'avis)"""
    r = Avis.objects.aggregate(m=Avg("note"), n=Count("avis_id"))
    return (float(r["m"] or 0), r["n"])


CLE_STOCK = "boutique:stock"


def _calcul_stock():
    return dict(
        MouvementStock.objects.values_list("produit_id").annotate(s=Sum("quantite"))
        .values_list("produit_id", "s")
    )


def stock_par_produit():
    """Stock disponible, tous entrepôts : somme des mouvements signés."""
    return cache.get_or_set(CLE_STOCK, _calcul_stock, DUREE_CACHE)


def noter_mouvement(produit_id, quantite):
    """Reporte un mouvement dans le stock en cache, s'il y est ; sinon il sera recalculé."""
    stock = cache.get(CLE_STOCK)
    if stock is not None:
        stock[produit_id] = (stock.get(produit_id) or 0) + quantite
        cache.set(CLE_STOCK, stock, DUREE_CACHE)


def cartes(produits):
    """Transforme des produits en cartes prêtes à afficher."""
    ventes, notes, stock = ventes_par_produit(), notes_par_produit(), stock_par_produit()
    produits = list(produits)
    taux = promotions_du_jour(maintenant().date())                                # promotions du jour
    resultat = []
    for p in produits:
        t = taux.get(p.produit_id)
        prix = prix_promo(p.prix_catalogue_ttc_actuel, t)
        moyenne, nb_avis = notes.get(p.produit_id, (None, 0))
        qte_stock = max(stock.get(p.produit_id, 0) or 0, 0)
        rayon = rayon_par_nom(p.categorie.categorie)
        resultat.append({
            "produit": p,
            "id": p.produit_id,
            "nom": p.nom_produit,
            "marque": p.marque,
            "sous_categorie": p.categorie.sous_categorie,
            "categorie_id": p.categorie_id,
            "prix": prix,                                    # le prix payé aujourd'hui
            "prix_catalogue": p.prix_catalogue_ttc_actuel,
            "en_promo": prix < p.prix_catalogue_ttc_actuel,
            "remise_pct": int(round(t * 100)) if prix < p.prix_catalogue_ttc_actuel else 0,     # le taux annoncé
            "picto": PICTOS.get(p.categorie.sous_categorie, "livre"),
            "fond": rayon["fond"] if rayon else "#EEF1F5",
            "encre": rayon["encre"] if rayon else "#5B6B7C",
            "ventes": ventes.get(p.produit_id, 0) or 0,
            "note": moyenne,
            "etoiles": round(moyenne) if moyenne else 0,
            "nb_avis": nb_avis,
            "stock": qte_stock,
            "en_stock": qte_stock > 0,
            "stock_faible": 0 < qte_stock <= SEUIL_STOCK_FAIBLE,
            "livraison_offerte": prix >= SEUIL_LIVRAISON_OFFERTE,
            "date_lancement": p.date_lancement,
            "badge": None,
        })
    return resultat


def produits_actifs():
    return Produit.objects.filter(statut_produit=Produit.Statut.ACTIF).select_related("categorie")


# la liste des produits actifs, avec leur catégorie, gardée 5 minutes dans le processus.
# L'accueil et la recherche la relisaient en entier à chaque page (9 s par journée simulée).
# Un produit enregistré ou supprimé dans ce processus la fait relire (signaux.py).
_ACTIFS = {"jusqua": 0.0, "liste": None}


def liste_produits_actifs():
    maintenant_s = time.monotonic()
    if _ACTIFS["liste"] is None or maintenant_s > _ACTIFS["jusqua"]:
        _ACTIFS["liste"] = list(produits_actifs())
        _ACTIFS["jusqua"] = maintenant_s + DUREE_CACHE
    return _ACTIFS["liste"]


def oublier_produits_actifs():
    _ACTIFS["liste"] = None


def prix_du_jour(produit):
    """le prix payé aujourd'hui pour un produit (promotion comprise)."""
    t = promotions_du_jour(maintenant().date()).get(produit.produit_id)
    return prix_promo(produit.prix_catalogue_ttc_actuel, t)


# les promotions d'un jour sont lues une fois puis gardées en cache.
# Une promotion créée, modifiée ou supprimée dans ce processus change la génération (signaux.py) :
# le cache reste exact. Créée par un autre processus (shell, autre serveur), elle apparaît au plus
# tard après DUREE_CACHE_PROMOS secondes.
DUREE_CACHE_PROMOS = 60
CLE_GENERATION_PROMOS = "boutique:promos:generation"


def promotions_du_jour(jour):
    """{produit_id: taux de remise} de toutes les promotions en cours ce jour-là."""
    generation = cache.get_or_set(CLE_GENERATION_PROMOS, 0, None)
    return cache.get_or_set(f"boutique:promos:{generation}:{jour.isoformat()}",
                            lambda: taux_du_jour_tous(jour), DUREE_CACHE_PROMOS)


def taux_du_jour_tous(jour):
    from marketing.models import Promotion
    return dict(Promotion.objects.filter(date_debut__lte=jour, date_fin__gte=jour)
                .values_list("produit_id", "taux_remise"))


def promotions_changees():
    try:
        cache.incr(CLE_GENERATION_PROMOS)
    except ValueError:
        cache.set(CLE_GENERATION_PROMOS, 1, None)


def nb_produits_actifs():
    """Le nombre affiché dans la barre de recherche, sur chaque page (gardé en cache)."""
    return cache.get_or_set("boutique:nb_actifs",
                            lambda: Produit.objects.filter(statut_produit=Produit.Statut.ACTIF).count(), DUREE_CACHE)
