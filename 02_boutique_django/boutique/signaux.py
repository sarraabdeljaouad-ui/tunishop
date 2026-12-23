"""
À la connexion, le panier du visiteur anonyme rejoint celui du client.
Chaque mouvement de stock met à jour le stock en cache.
"""
from django.contrib.auth.signals import user_logged_in
from django.core.cache import cache
from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from stocks.models import MouvementStock


@receiver(user_logged_in)
def fusionner_panier(sender, request, user, **kwargs):
    from .panier import fusionner_a_la_connexion
    client = getattr(user, "client", None)
    if request is not None and client is not None:
        fusionner_a_la_connexion(request, client)


@receiver(post_save, sender=MouvementStock)
def stock_apres_mouvement(sender, instance, created, **kwargs):
    from .indicateurs import noter_mouvement
    if created:
        # après validation seulement : une commande annulée en cours de route ne touche pas le cache
        transaction.on_commit(lambda: noter_mouvement(instance.produit_id, instance.quantite))
    else:
        cache.delete("boutique:stock")


@receiver(post_delete, sender=MouvementStock)
def stock_apres_suppression(sender, instance, **kwargs):
    transaction.on_commit(lambda: cache.delete("boutique:stock"))


def _promotions_changees(sender, **kwargs):
    # tout de suite : si la transaction est annulée, on aura seulement relu les promotions une fois de trop
    from .indicateurs import promotions_changees
    promotions_changees()


def brancher_promotions():
    """une promotion créée, modifiée ou supprimée rafraîchit le cache des promotions."""
    from marketing.models import Promotion
    post_save.connect(_promotions_changees, sender=Promotion, dispatch_uid="boutique_promos_save")
    post_delete.connect(_promotions_changees, sender=Promotion, dispatch_uid="boutique_promos_delete")


brancher_promotions()


def _produits_changes(sender, **kwargs):
    from .indicateurs import oublier_produits_actifs
    oublier_produits_actifs()


def brancher_produits():
    """un produit enregistré ou supprimé fait relire la liste des produits actifs."""
    from catalogue.models import Categorie, Produit
    for modele in (Produit, Categorie):
        post_save.connect(_produits_changes, sender=modele, dispatch_uid=f"boutique_actifs_save_{modele.__name__}")
        post_delete.connect(_produits_changes, sender=modele, dispatch_uid=f"boutique_actifs_del_{modele.__name__}")


brancher_produits()
