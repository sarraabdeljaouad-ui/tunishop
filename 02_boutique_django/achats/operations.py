"""
Les opérations d'achat, réutilisées par la simulation et, plus tard, par le back-office.

passer_commande : un bon de commande chez un fournisseur, livré dans un entrepôt.
receptionner    : la marchandise arrive, en tout ou en partie, en une seule fois (l'historique ne fait pas de reliquat).
"""
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction

from boutique.identifiants import prochain_identifiant
from stocks.models import MouvementStock

from .models import CommandeFournisseur, LigneCommandeFournisseur


class AchatImpossible(Exception):
    """L'opération ne correspond pas à l'état du bon de commande."""


def r3(x):
    return Decimal(str(x)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)


@transaction.atomic
def passer_commande(fournisseur_id, entrepot_id, lignes, moment, livraison_prevue):
    """
    lignes : [(produit_id, quantité, coût unitaire HT)], un produit une seule fois.
    Renvoie le bon de commande, « en cours ».
    """
    if not lignes:
        raise AchatImpossible("Un bon de commande sans ligne n'a pas de sens.")
    produits = [p for p, _, _ in lignes]
    if len(set(produits)) != len(produits):
        raise AchatImpossible("Un produit apparaît deux fois dans le bon.")
    if any(q <= 0 for _, q, _ in lignes):
        raise AchatImpossible("Une quantité commandée doit être positive.")
    cf = CommandeFournisseur.objects.create(
        commande_fournisseur_id=prochain_identifiant("CF"), fournisseur_id=fournisseur_id,
        entrepot_id=entrepot_id, date_commande=moment, date_livraison_prevue=livraison_prevue,
        date_reception=None, statut="en_cours", montant_total_ht=Decimal("0"))
    total = Decimal("0")
    for produit_id, q, cout in lignes:
        cout = r3(cout)
        montant = r3(cout * q)
        LigneCommandeFournisseur.objects.create(
            ligne_cf_id=prochain_identifiant("LCF"), commande_fournisseur=cf, produit_id=produit_id,
            quantite_commandee=q, quantite_recue=None, cout_unitaire_ht=cout, montant_ligne_ht=montant)
        total += cout * q
    cf.montant_total_ht = r3(total)
    cf.save(update_fields=["montant_total_ht"])
    return cf


@transaction.atomic
def receptionner(commande_fournisseur_id, moment, quantites=None):
    """
    La livraison du fournisseur arrive à l'entrepôt.
    quantites : {ligne_cf_id: quantité reçue} ; une ligne absente est reçue en entier.
    Une ligne reçue en partie clôt quand même la ligne : le manque n'est pas relivré.
    """
    quantites = quantites or {}
    cf = CommandeFournisseur.objects.select_for_update().get(commande_fournisseur_id=commande_fournisseur_id)
    if cf.statut != "en_cours":
        raise AchatImpossible(f"{cf.commande_fournisseur_id} est déjà réceptionné.")
    if moment < cf.date_commande:
        raise AchatImpossible("Une réception ne précède pas la commande.")
    partiel = False
    for ligne in cf.lignes.order_by("ligne_cf_id"):
        recue = quantites.get(ligne.ligne_cf_id, ligne.quantite_commandee)
        if not 0 <= recue <= ligne.quantite_commandee:
            raise AchatImpossible(f"{ligne.ligne_cf_id} : on ne reçoit pas plus que la quantité commandée.")
        partiel |= recue < ligne.quantite_commandee
        ligne.quantite_recue = recue
        ligne.save(update_fields=["quantite_recue"])
        if recue:
            MouvementStock.objects.create(
                mouvement_id=prochain_identifiant("MVT"), date_mouvement=moment, produit_id=ligne.produit_id,
                entrepot_id=cf.entrepot_id, type_mouvement="reception_fournisseur", quantite=recue,
                reference_id=cf.commande_fournisseur_id, cout_unitaire_ht=ligne.cout_unitaire_ht)
    cf.statut = "partiellement_receptionnee" if partiel else "receptionnee"
    cf.date_reception = moment
    cf.save(update_fields=["statut", "date_reception"])
    return cf
