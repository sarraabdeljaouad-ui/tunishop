"""
Ponctualité des transporteurs, calculée sur les livraisons réelles.

Sert la fiche produit (« le transporteur le plus ponctuel de ta région »)
et l'écran Livraison et paiement (« 7,7 % de colis en retard en 2025 »).
Un colis est en retard s'il est livré après sa date de livraison prévue.
"""
from statistics import median

from django.core.cache import cache
from django.utils.text import slugify

from logistique.models import Livraison
from referentiel.models import Gouvernorat, Transporteur

ANNEE_REFERENCE = 2025      # dernière année complète de l'historique
MIN_LIVRAISONS = 100        # en dessous, un taux de retard n'est pas assez fiable pour classer
DUREE_CACHE = 3600


def ponctualite(region, annee=ANNEE_REFERENCE):
    """
    [{transporteur, nom, livrees, en_retard, taux_retard, delai_median_j}, ...]
    pour une région, du plus ponctuel au moins ponctuel.
    """
    def calcul():
        lignes = (Livraison.objects
                  .filter(gouvernorat_destination__region=region,
                          date_livraison_reelle__year=annee,
                          statut_livraison="livree")
                  .values_list("transporteur_id", "date_livraison_reelle", "date_livraison_prevue",
                               "commande__date_commande"))
        par_tr = {}
        for tr, reelle, prevue, commandee in lignes:
            s = par_tr.setdefault(tr, {"livrees": 0, "en_retard": 0, "delais": []})
            s["livrees"] += 1
            s["en_retard"] += reelle.date() > prevue
            s["delais"].append((reelle - commandee).total_seconds() / 86400)
        noms = dict(Transporteur.objects.values_list("transporteur_id", "nom_transporteur"))
        resultat = [{
            "transporteur": tr, "nom": noms.get(tr, tr), "livrees": s["livrees"], "en_retard": s["en_retard"],
            "taux_retard": 100 * s["en_retard"] / s["livrees"],
            "delai_median_j": median(s["delais"]),
        } for tr, s in par_tr.items() if s["livrees"]]
        return sorted(resultat, key=lambda x: x["taux_retard"])
    return cache.get_or_set(f"boutique:ponctualite:{slugify(region)}:{annee}", calcul, DUREE_CACHE)


def plus_ponctuel(region):
    """Le plus ponctuel parmi les transporteurs qui ont livré assez de colis dans la région."""
    fiables = [s for s in ponctualite(region) if s["livrees"] >= MIN_LIVRAISONS]
    return fiables[0] if fiables else None


def gouvernorats():
    return list(Gouvernorat.objects.order_by("gouvernorat").values("gouvernorat_id", "gouvernorat", "region"))
