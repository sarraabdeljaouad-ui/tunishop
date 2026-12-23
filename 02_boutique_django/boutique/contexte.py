"""Données présentes sur toutes les pages : menu des rayons, compteur du panier."""
from .indicateurs import nb_produits_actifs
from .panier import nb_articles
from .rayons import liste_rayons


def boutique(request):
    return {
        "rayons_menu": liste_rayons(),
        "nb_produits_actifs": nb_produits_actifs(),
        "panier_nb_articles": nb_articles(request),
    }
