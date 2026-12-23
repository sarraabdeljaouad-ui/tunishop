"""
Le panier : trouver celui du visiteur, ajouter, modifier, calculer les totaux.

Règles reprises du jeu de données :
- livraison offerte si le sous-total après remise atteint 150 DT, sinon 7 DT TTC ;
- remise d'un coupon : pourcentage plafonné, ou montant fixe ; montant minimum ;
  coupon de bienvenue réservé à la première commande.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from commandes.models import Commande
from marketing.models import Coupon
from tunishop.horloge import maintenant

from .indicateurs import SEUIL_LIVRAISON_OFFERTE, cartes
from .models import LignePanier, Panier

FRAIS_LIVRAISON = Decimal("7.000")
QUANTITE_MAX = 10
QUANTITE_MAX_PRO = 20     # Les professionnels achètent souvent par 12 ou 15 (jeu de données 2025)


def quantite_max(client):
    """Plafond d'articles par ligne : 20 pour un professionnel, 10 sinon."""
    return QUANTITE_MAX_PRO if client is not None and client.type_client == "professionnel" else QUANTITE_MAX
MILLIEME = Decimal("0.001")


def client_de(request):
    if request.user.is_authenticated:
        return getattr(request.user, "client", None)
    return None


def _panier_anonyme(request):
    # On garde l'identifiant du panier dans la session : Django change la clé de
    # session à la connexion, mais conserve son contenu.
    pid = request.session.get("panier_id")
    return Panier.objects.filter(panier_id=pid, client__isnull=True, statut="actif").first() if pid else None


def panier_courant(request, creer=False):
    """Panier actif du client connecté, sinon celui du visiteur anonyme."""
    client = client_de(request)
    if client:
        p = Panier.objects.filter(client=client, statut="actif").order_by("-modifie_le").first()
    else:
        p = _panier_anonyme(request)
    if p is None and creer:
        if not request.session.session_key:
            request.session.save()
        now = maintenant()
        p = Panier.objects.create(session_cle=request.session.session_key, client=client, cree_le=now, modifie_le=now)
        if client is None:
            request.session["panier_id"] = p.panier_id
    return p


@transaction.atomic
def fusionner_a_la_connexion(request, client):
    """Les articles mis au panier avant la connexion rejoignent le panier du client."""
    anonyme = _panier_anonyme(request)
    request.session.pop("panier_id", None)
    if not anonyme or not anonyme.lignes.exists():
        return
    cible = Panier.objects.filter(client=client, statut="actif").order_by("-modifie_le").first()
    if cible is None:
        anonyme.client = client
        anonyme.save(update_fields=["client"])
        return
    for l in anonyme.lignes.all():
        existante = cible.lignes.filter(produit=l.produit, taille=l.taille).first()
        if existante:
            existante.quantite = min(quantite_max(client), existante.quantite + l.quantite)
            existante.save(update_fields=["quantite"])
        else:
            l.panier = cible
            l.save(update_fields=["panier"])
    anonyme.statut = "fusionne"
    anonyme.save(update_fields=["statut"])
    cible.modifie_le = maintenant()
    cible.save(update_fields=["modifie_le"])


def ajouter(panier, produit, quantite, taille=None):
    """Ajoute (ou cumule) une ligne ; renvoie la quantité finale."""
    maxi = quantite_max(panier.client)
    ligne = panier.lignes.filter(produit=produit, taille=taille).first()
    if ligne:
        ligne.quantite = min(maxi, ligne.quantite + quantite)
        ligne.save(update_fields=["quantite"])
    else:
        ligne = LignePanier.objects.create(panier=panier, produit=produit, taille=taille,
                                           quantite=min(maxi, quantite), ajoute_le=maintenant())
    panier.modifie_le = maintenant()
    panier.save(update_fields=["modifie_le"])
    return ligne.quantite


def nb_articles(request):
    p = panier_courant(request)
    return sum(p.lignes.values_list("quantite", flat=True)) if p else 0


# ------------------------------------------------------------------ coupons
def verifier_coupon(code, sous_total, client):
    """Renvoie (coupon, None) si valable, sinon (None, message)."""
    coupon = Coupon.objects.filter(code_coupon__iexact=(code or "").strip()).first()
    if coupon is None:
        return None, "Ce code promo n'existe pas."
    jour = maintenant().date()
    if jour < coupon.date_debut or (coupon.date_fin and jour > coupon.date_fin):
        return None, "Ce code promo n'est pas valable aujourd'hui."
    if sous_total < coupon.montant_min_ttc:
        minimum = f"{coupon.montant_min_ttc:.3f}".replace(".", ",")
        return None, f"Ce code demande au moins {minimum} DT d'achats."
    if coupon.reserve_premiere_commande and client and client.commandes.exclude(
            statut_commande__in=("annulee", "paiement_echoue")).exists():
        return None, "Ce code est réservé à la première commande."
    return coupon, None


def coupons_utilisables(client):
    """7.6 (« Mes avantages ») : coupons valables aujourd'hui pour ce client, mêmes règles que verifier_coupon
    sauf le montant minimum, qui dépend du panier et s'affiche à côté du code."""
    jour = maintenant().date()
    deja_commande = bool(client) and client.commandes.exclude(statut_commande__in=("annulee", "paiement_echoue")).exists()
    qs = Coupon.objects.filter(date_debut__lte=jour).exclude(date_fin__lt=jour)
    if deja_commande:
        qs = qs.exclude(reserve_premiere_commande=True)
    return list(qs.order_by("date_fin", "code_coupon"))


def remise(coupon, sous_total):
    if coupon is None:
        return Decimal("0")
    if coupon.type_remise == "pourcentage":
        r = sous_total * coupon.valeur / 100
        if coupon.plafond_remise_ttc is not None:
            r = min(r, coupon.plafond_remise_ttc)
    else:
        r = min(coupon.valeur, sous_total)
    return r.quantize(MILLIEME, rounding=ROUND_HALF_UP)


# ------------------------------------------------------------------ totaux
def detail(panier, client=None):
    """Lignes enrichies (carte produit, stock) et totaux du panier."""
    if panier is None:
        return {"lignes": [], "sous_total": Decimal("0"), "remise": Decimal("0"), "frais": Decimal("0"),
                "total": Decimal("0"), "nb_articles": 0, "reste_pour_livraison_offerte": SEUIL_LIVRAISON_OFFERTE,
                "coupon": None, "alerte_coupon": None, "progression": 0}
    lignes = list(panier.lignes.select_related("produit__categorie"))
    par_id = {c["id"]: c for c in cartes([l.produit for l in lignes])}
    sortie, sous_total = [], Decimal("0")
    for l in lignes:
        c = par_id[l.produit_id]
        montant = (c["prix"] * l.quantite).quantize(MILLIEME)
        sous_total += montant
        sortie.append({"ligne": l, "c": c, "montant": montant,
                       "stock_insuffisant": l.quantite > c["stock"]})

    coupon, alerte = panier.code_coupon, None
    if coupon:
        coupon, alerte = verifier_coupon(coupon.code_coupon, sous_total, client)
    r = remise(coupon, sous_total)
    base = sous_total - r
    frais = Decimal("0") if base >= SEUIL_LIVRAISON_OFFERTE or not lignes else FRAIS_LIVRAISON
    return {
        "lignes": sortie, "sous_total": sous_total, "remise": r, "frais": frais, "total": base + frais,
        "nb_articles": sum(l.quantite for l in lignes), "coupon": coupon, "alerte_coupon": alerte,
        "reste_pour_livraison_offerte": max(Decimal("0"), SEUIL_LIVRAISON_OFFERTE - base),
        "progression": min(100, int(base * 100 / SEUIL_LIVRAISON_OFFERTE)) if lignes else 0,
    }
