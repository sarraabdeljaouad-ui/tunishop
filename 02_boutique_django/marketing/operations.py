"""
Les opérations marketing, réutilisées par la simulation et, plus tard, par le back-office.

creer_campagne       : une campagne (canal, objectif, thème, dates, budget).
creer_coupon         : le code de réduction d'une campagne.
campagne_active      : une campagne en cours à une date donnée, ou None.
enregistrer_depense  : la dépense d'une campagne pour un jour, avec ce qu'elle a rapporté ce jour-là.

Prix promotionnels :
creer_promotion      : un prix promotionnel pour un produit et une période.
taux_du_jour         : les taux de remise en cours un jour donné.
prix_promo           : le prix remisé, au « ,900 » inférieur, jamais au-dessus du prix catalogue.
"""
import math
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Count, Q, Sum

from boutique.identifiants import prochain_identifiant

from .models import Campagne, Coupon, DepenseMarketing, Promotion


class MarketingImpossible(Exception):
    """L'opération ne respecte pas une règle du marketing."""


def r3(x):
    return Decimal(str(x)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


@transaction.atomic
def creer_campagne(nom, canal, objectif, theme, debut, fin, budget_ht, categorie_id=None):
    if fin < debut:
        raise MarketingImpossible("Une campagne finit après avoir commencé.")
    if budget_ht <= 0:
        raise MarketingImpossible("Une campagne a un budget.")
    return Campagne.objects.create(
        campagne_id=prochain_identifiant("CMP"), nom_campagne=nom[:80], canal=canal, objectif=objectif,
        theme=theme, categorie_ciblee_id=categorie_id, date_debut=debut, date_fin=fin, budget_ht=r3(budget_ht))


@transaction.atomic
def creer_coupon(campagne, code, type_remise, valeur, montant_min_ttc, plafond_remise_ttc=None):
    """Le coupon vaut pendant les dates de sa campagne. Un code déjà pris est refusé."""
    if Coupon.objects.filter(code_coupon__iexact=code).exists():
        raise MarketingImpossible(f"Le code {code} existe déjà.")
    if type_remise == "pourcentage" and not 0 < valeur < 100:
        raise MarketingImpossible("Un pourcentage de remise est entre 0 et 100.")
    return Coupon.objects.create(
        code_coupon=code, type_remise=type_remise, valeur=Decimal(str(valeur)), montant_min_ttc=r3(montant_min_ttc),
        plafond_remise_ttc=r3(plafond_remise_ttc) if plafond_remise_ttc is not None else None,
        date_debut=campagne.date_debut, date_fin=campagne.date_fin, campagne=campagne,
        reserve_premiere_commande=False)


def campagne_active(campagne_id, jour):
    if not campagne_id:
        return None
    return Campagne.objects.filter(campagne_id=campagne_id, date_debut__lte=jour, date_fin__gte=jour).first()


def resultats_du_jour(campagne_id, jour):
    """Commandes attribuées ce jour-là (hors paiement échoué), dont premières commandes, et leur CA TTC."""
    from commandes.models import Commande

    r = (Commande.objects.filter(campagne_id=campagne_id, date_commande__date=jour)
         .exclude(statut_commande="paiement_echoue")
         .aggregate(n=Count("commande_id"), nouveaux=Count("commande_id", filter=Q(est_premiere_commande=True)),
                    ca=Sum("montant_total_ttc")))
    return r["n"], r["nouveaux"], r["ca"] or Decimal("0")


@transaction.atomic
def enregistrer_depense(campagne, jour, depense_ht, impressions, clics):
    """Une ligne par campagne et par jour ; les clics couvrent au moins les commandes attribuées (règle de l'historique)."""
    if not campagne.date_debut <= jour <= campagne.date_fin:
        raise MarketingImpossible(f"{campagne.campagne_id} n'est pas active le {jour:%d/%m/%Y}.")
    n, nouveaux, ca = resultats_du_jour(campagne.campagne_id, jour)
    clics = max(clics, n)
    return DepenseMarketing.objects.create(
        depense_id=prochain_identifiant("MKT"), campagne=campagne, date=jour, canal=campagne.canal,
        depense_ht=r3(depense_ht), impressions=max(impressions, clics), clics=clics,
        commandes_attribuees=n, nouveaux_clients_attribues=nouveaux, ca_attribue_ttc=r3(ca))


@transaction.atomic
def creer_promotion(produit_id, theme, debut, fin, taux):
    taux = Decimal(str(taux)).quantize(Decimal("0.001"))
    if not Decimal("0") < taux < Decimal("1"):
        raise MarketingImpossible("Un taux de remise est entre 0 et 1.")
    if fin < debut:
        raise MarketingImpossible("Une promotion finit après avoir commencé.")
    if Promotion.objects.filter(produit_id=produit_id, date_debut__lte=fin, date_fin__gte=debut).exists():
        raise MarketingImpossible(f"{produit_id} a déjà une promotion sur ces dates.")
    return Promotion.objects.create(promotion_id=prochain_identifiant("PRM"), produit_id=produit_id, theme=theme,
                                    date_debut=debut, date_fin=fin, taux_remise=taux)


def taux_du_jour(produit_ids, jour):
    """{produit_id: taux} des promotions en cours ce jour-là (une seule par produit et par date)."""
    return dict(Promotion.objects.filter(produit_id__in=list(produit_ids), date_debut__lte=jour, date_fin__gte=jour)
                .values_list("produit_id", "taux_remise"))


def prix_900(x):
    """Prix psychologique tunisien en ,900 (règle de l'historique) : 129,900 DT."""
    x = float(x)
    return Decimal(str(round(math.floor(x) + 0.9, 3))) if x >= 1 else Decimal("0.900")


def prix_promo(prix_catalogue, taux):
    if not taux:
        return prix_catalogue
    return min(prix_900(prix_catalogue * (1 - taux)), prix_catalogue).quantize(Decimal("0.001"))
