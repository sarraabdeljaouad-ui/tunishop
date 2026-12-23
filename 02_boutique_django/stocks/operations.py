"""
Les opérations de stock, réutilisées par la simulation et, plus tard, par le back-office.

stock_par_produit_entrepot : le stock de chaque produit dans chaque entrepôt (somme des mouvements).
ajuster                    : un ajustement d'inventaire (démarque, erreur de comptage).
photographier              : la photo du stock en fin de mois (inventaire_mensuel), comme l'historique.
"""
from datetime import datetime, time
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Q, Sum

from boutique.identifiants import prochain_identifiant, reserver_identifiants
from catalogue.models import Produit
from referentiel.models import Entrepot

from .models import InventaireMensuel, MouvementStock


class StockImpossible(Exception):
    """L'opération rendrait le stock incohérent."""


def stock_par_produit_entrepot(jusqua=None):
    """{(produit_id, entrepot_id): quantité}, à un instant donné si jusqua est fourni (inclus)."""
    qs = MouvementStock.objects.all()
    if jusqua is not None:
        qs = qs.filter(date_mouvement__lte=jusqua)
    return {(p, e): q for p, e, q in qs.values_list("produit_id", "entrepot_id").annotate(q=Sum("quantite"))
            .values_list("produit_id", "entrepot_id", "q")}


@transaction.atomic
def ajuster(produit_id, entrepot_id, quantite, moment, reference, cout_unitaire_ht):
    """Ajustement d'inventaire signé : négatif pour une démarque, positif pour un surplus trouvé."""
    if quantite == 0:
        raise StockImpossible("Un ajustement de 0 ne laisse aucune trace utile.")
    if quantite < 0:
        stock = (MouvementStock.objects.filter(produit_id=produit_id, entrepot_id=entrepot_id)
                 .aggregate(q=Sum("quantite"))["q"] or 0)
        if stock + quantite < 0:
            raise StockImpossible("Le stock ne descend jamais sous zéro.")
    return MouvementStock.objects.create(
        mouvement_id=prochain_identifiant("MVT"), date_mouvement=moment, produit_id=produit_id,
        entrepot_id=entrepot_id, type_mouvement="ajustement_inventaire", quantite=quantite,
        reference_id=reference, cout_unitaire_ht=cout_unitaire_ht)


@transaction.atomic
def photographier(fin_mois):
    """
    Une ligne par produit lancé et par entrepôt, au dernier jour du mois à 23:59:59 :
    le stock, la quantité commandée aux fournisseurs et pas encore reçue, la valeur au coût actuel.
    """
    from achats.models import LigneCommandeFournisseur

    if InventaireMensuel.objects.filter(date_inventaire=fin_mois).exists():
        raise StockImpossible(f"L'inventaire du {fin_mois:%d/%m/%Y} existe déjà.")
    limite = datetime.combine(fin_mois, time(23, 59, 59))
    stock = stock_par_produit_entrepot(limite)
    en_commande = {
        (p, e): q for p, e, q in LigneCommandeFournisseur.objects
        .filter(commande_fournisseur__date_commande__lte=limite)
        .filter(Q(commande_fournisseur__date_reception__isnull=True) | Q(commande_fournisseur__date_reception__gt=limite))
        .values_list("produit_id", "commande_fournisseur__entrepot_id")
        .annotate(q=Sum("quantite_commandee"))
        .values_list("produit_id", "commande_fournisseur__entrepot_id", "q")}
    entrepots = sorted(Entrepot.objects.values_list("entrepot_id", flat=True))
    produits = Produit.objects.filter(date_lancement__lte=fin_mois).order_by("produit_id")
    lignes = []
    ids = iter(reserver_identifiants("INV", len(entrepots) * produits.count()))
    for e in entrepots:                          # même ordre que l'historique : date, entrepôt, produit
        for p in produits:
            q = stock.get((p.produit_id, e), 0)
            if q < 0:
                raise StockImpossible(f"Stock négatif pour {p.produit_id} à {e}.")
            cout = p.cout_achat_unitaire_ht_actuel
            lignes.append(InventaireMensuel(
                inventaire_id=next(ids), date_inventaire=fin_mois, produit_id=p.produit_id,
                entrepot_id=e, stock_fin_mois=q, quantite_en_commande=en_commande.get((p.produit_id, e), 0),
                cout_unitaire_ht=cout,
                valeur_stock_ht=(cout * q).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)))
    InventaireMensuel.objects.bulk_create(lignes, batch_size=200)   # SQL Server : 2 100 paramètres au plus
    return len(lignes)
