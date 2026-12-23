"""
Les opérations de l'après-commande.

Une seule règle, à un seul endroit : la simulation appelle ces fonctions chaque
jour simulé, le futur back-office les appellera pour de vrai. Elles ne décident
de rien (ni quand, ni si un colis échoue) : elles appliquent un fait, daté.

Les effets reprennent ceux du générateur (gen_part2.py), qui a produit le jeu de données :
- expédition : livraison « en_transit », commande « expediee » ;
- livraison : « livree » ; paiement à la livraison encaissé par le transporteur ;
- échec : « echec_retour_expediteur » / « livraison_echouee » ; commande payée en
  ligne : remboursement « annulation » (motif echec_livraison) ; au retour du colis
  à l'entrepôt, mouvements « retour_echec_livraison » ;
- virement d'un professionnel : paiement « reussi » 5 à 40 jours après la livraison ;
- retour client : remboursement « retour » ; à la réception, mouvement « retour_client »
  ou « retour_client_non_revendable » suivi d'une « mise_au_rebut » ;
- geste commercial : bon d'achat de 10 ou 20 DT après un gros retard.
"""
import uuid
from datetime import timedelta
from decimal import Decimal

from django.db import transaction

from boutique.identifiants import prochain_identifiant
from commandes.models import Commande, Paiement
from sav.models import Avis, Remboursement
from stocks.models import MouvementStock

from .models import Livraison

MODES_EN_LIGNE = ("carte_bancaire", "carte_prepayee", "portefeuille_mobile")


class OperationImpossible(Exception):
    """L'opération ne correspond pas à l'état de la commande (déjà expédiée, déjà livrée...)."""


def _verifier(objet, champ, attendus):
    if getattr(objet, champ) not in attendus:
        raise OperationImpossible(f"{objet.pk} : {champ} vaut « {getattr(objet, champ)} », attendu {attendus}.")


def _mouvements(commande, entrepot_id, moment, type_mouvement, quantites=None):
    """Un mouvement par ligne (ou par ligne listée dans quantites : {ligne_id: quantité})."""
    for l in commande.lignes.select_related("produit").order_by("num_ligne"):
        q = l.quantite if quantites is None else quantites.get(l.ligne_id, 0)
        if not q:
            continue
        sens = -1 if type_mouvement == "mise_au_rebut" else 1
        MouvementStock.objects.create(
            mouvement_id=prochain_identifiant("MVT"), date_mouvement=moment, produit=l.produit,
            entrepot_id=entrepot_id, type_mouvement=type_mouvement, quantite=sens * q,
            reference_id=commande.commande_id, cout_unitaire_ht=l.produit.cout_achat_unitaire_ht_actuel,
        )


def _remboursement(commande, type_r, motif, montant, moment, mode, ligne=None, quantite=None,
                   statut="en_cours", date_remboursement=None):
    return Remboursement.objects.create(
        remboursement_id=prochain_identifiant("RMB"), commande=commande, ligne=ligne,
        type_remboursement=type_r, motif=motif, quantite=quantite,
        montant_rembourse_ttc=montant, montant_demande_ttc=montant, date_demande=moment,
        date_reception_retour=None, date_remboursement=date_remboursement,
        mode_remboursement=mode, statut=statut, etat_article=None,
    )


# ---------------------------------------------------------------- livraison
@transaction.atomic
def expedier(commande_id, moment):
    c = Commande.objects.select_for_update().get(commande_id=commande_id)
    _verifier(c, "statut_commande", ("en_preparation",))
    liv = Livraison.objects.select_for_update().get(commande=c)
    liv.statut_livraison, liv.date_expedition, liv.date_dernier_evenement = "en_transit", moment, moment
    liv.save(update_fields=["statut_livraison", "date_expedition", "date_dernier_evenement"])
    c.statut_commande = "expediee"
    c.save(update_fields=["statut_commande"])


@transaction.atomic
def livrer(commande_id, moment, tentatives=1):
    c = Commande.objects.select_for_update().get(commande_id=commande_id)
    _verifier(c, "statut_commande", ("expediee",))
    liv = Livraison.objects.select_for_update().select_related("transporteur").get(commande=c)
    liv.statut_livraison, liv.date_livraison_reelle = "livree", moment
    liv.nb_tentatives, liv.date_dernier_evenement = tentatives, moment
    liv.save(update_fields=["statut_livraison", "date_livraison_reelle", "nb_tentatives", "date_dernier_evenement"])
    c.statut_commande = "livree"
    c.save(update_fields=["statut_commande"])
    if c.mode_paiement == "paiement_a_la_livraison":
        Paiement.objects.create(
            paiement_id=prochain_identifiant("PAY"), commande=c, num_tentative=1, mode_paiement=c.mode_paiement,
            montant_ttc=c.montant_total_ttc, statut_paiement="encaisse", code_erreur=None, date_paiement=moment,
            prestataire=liv.transporteur.nom_transporteur, reference_transaction=_reference(),
            date_reversement=None,
        )


@transaction.atomic
def echouer(commande_id, moment, tentatives):
    """Le livreur renonce : le colis repart vers l'entrepôt. Payée en ligne, la commande est remboursée."""
    c = Commande.objects.select_for_update().get(commande_id=commande_id)
    _verifier(c, "statut_commande", ("expediee",))
    liv = Livraison.objects.select_for_update().get(commande=c)
    liv.statut_livraison, liv.nb_tentatives, liv.date_dernier_evenement = "echec_retour_expediteur", tentatives, moment
    liv.save(update_fields=["statut_livraison", "nb_tentatives", "date_dernier_evenement"])
    c.statut_commande = "livraison_echouee"
    c.save(update_fields=["statut_commande"])
    if c.mode_paiement in MODES_EN_LIGNE and c.paiements.filter(statut_paiement="reussi").exists():
        _remboursement(c, "annulation", "echec_livraison", c.montant_total_ttc, moment, c.mode_paiement)


@transaction.atomic
def recevoir_colis_retourne(commande_id, moment):
    """Le colis en échec revient à l'entrepôt : le stock remonte."""
    c = Commande.objects.select_for_update().get(commande_id=commande_id)
    _verifier(c, "statut_commande", ("livraison_echouee",))
    if MouvementStock.objects.filter(reference_id=c.commande_id, type_mouvement="retour_echec_livraison").exists():
        raise OperationImpossible(f"{commande_id} : colis déjà revenu.")
    _mouvements(c, c.livraison.entrepot_id, moment, "retour_echec_livraison")
    Remboursement.objects.filter(commande=c, type_remboursement="annulation", motif="echec_livraison",
                                 date_reception_retour=None).update(date_reception_retour=moment)


# ---------------------------------------------------------------- argent
def _reference():
    return "TXN" + uuid.uuid4().hex[:10].upper()


@transaction.atomic
def reverser_encaissement(commande_id, jour):
    """Le transporteur reverse à TuniShop l'argent encaissé à la livraison (3 à 10 jours dans l'historique)."""
    p = Paiement.objects.select_for_update().get(commande_id=commande_id, statut_paiement="encaisse")
    if p.date_reversement is not None:
        raise OperationImpossible(f"{commande_id} : déjà reversé.")
    p.date_reversement = jour
    p.save(update_fields=["date_reversement"])


@transaction.atomic
def recevoir_virement(commande_id, moment):
    c = Commande.objects.select_for_update().get(commande_id=commande_id)
    if c.mode_paiement != "virement" or c.paiements.filter(statut_paiement="reussi").exists():
        raise OperationImpossible(f"{commande_id} : pas de virement attendu.")
    Paiement.objects.create(
        paiement_id=prochain_identifiant("PAY"), commande=c, num_tentative=1, mode_paiement="virement",
        montant_ttc=c.montant_total_ttc, statut_paiement="reussi", code_erreur=None, date_paiement=moment,
        prestataire="Banque", reference_transaction=_reference(), date_reversement=None,
    )


@transaction.atomic
def rembourser(remboursement_id, moment):
    r = Remboursement.objects.select_for_update().get(remboursement_id=remboursement_id)
    _verifier(r, "statut", ("en_cours",))
    r.statut, r.date_remboursement = "rembourse", moment
    r.save(update_fields=["statut", "date_remboursement"])


@transaction.atomic
def geste_commercial(commande_id, montant, moment):
    """Bon d'achat après un gros retard (10 ou 20 DT, réglé tout de suite)."""
    c = Commande.objects.get(commande_id=commande_id)
    return _remboursement(c, "geste_commercial", "retard_livraison", Decimal(montant), moment, "bon_achat",
                          statut="rembourse", date_remboursement=moment)


# ---------------------------------------------------------------- retours clients
def statut_apres_retours(commande):
    """« retournee » si toutes les lignes reviennent en entier, « partiellement_retournee » sinon."""
    retours = commande.remboursements.filter(type_remboursement="retour").exclude(statut="refuse")
    if not retours.exists():
        return "livree"
    rendu = {}
    for r in retours:
        rendu[r.ligne_id] = rendu.get(r.ligne_id, 0) + (r.quantite or 0)
    lignes = list(commande.lignes.all())
    if all(rendu.get(l.ligne_id, 0) >= l.quantite for l in lignes):
        return "retournee"
    return "partiellement_retournee"


@transaction.atomic
def demander_retour(commande_id, ligne_id, quantite, motif, moment, mode_remboursement):
    """Demande de retour d'un client : remboursement « retour » en cours, au prorata de la remise."""
    c = Commande.objects.select_for_update().get(commande_id=commande_id)
    _verifier(c, "statut_commande", ("livree", "partiellement_retournee"))
    l = c.lignes.get(ligne_id=ligne_id)
    deja = sum(r.quantite or 0 for r in Remboursement.objects.filter(ligne=l, type_remboursement="retour")
               .exclude(statut="refuse"))
    if quantite < 1 or deja + quantite > l.quantite:
        raise OperationImpossible(f"{ligne_id} : quantité à retourner invalide.")
    ratio = 1 - (c.remise_coupon_ttc / c.sous_total_ttc if c.sous_total_ttc else 0)
    montant = (l.prix_unitaire_ttc * quantite * Decimal(ratio)).quantize(Decimal("0.001"))
    r = _remboursement(c, "retour", motif, montant, moment, mode_remboursement, ligne=l, quantite=quantite)
    c.statut_commande = statut_apres_retours(c)
    c.save(update_fields=["statut_commande"])
    return r


@transaction.atomic
def recevoir_retour(remboursement_id, moment, revendable, refuse=False):
    """L'article revient : contrôle de l'état ; refusé, rien n'est remboursé et la commande est recalculée."""
    r = Remboursement.objects.select_for_update().select_related("commande", "ligne").get(remboursement_id=remboursement_id)
    _verifier(r, "type_remboursement", ("retour",))
    if r.date_reception_retour is not None:
        raise OperationImpossible(f"{remboursement_id} : retour déjà reçu.")
    c = r.commande
    r.date_reception_retour = moment
    r.etat_article = "revendable" if revendable else "non_revendable"
    if refuse:
        r.statut, r.montant_rembourse_ttc = "refuse", Decimal("0")
    r.save(update_fields=["date_reception_retour", "etat_article", "statut", "montant_rembourse_ttc"])
    if not refuse:
        entrepot = c.livraison.entrepot_id
        q = {r.ligne_id: r.quantite}
        if revendable:
            _mouvements(c, entrepot, moment, "retour_client", q)
        else:
            _mouvements(c, entrepot, moment, "retour_client_non_revendable", q)
            _mouvements(c, entrepot, moment + timedelta(minutes=30), "mise_au_rebut", q)
    c.statut_commande = statut_apres_retours(c)
    c.save(update_fields=["statut_commande"])


# ---------------------------------------------------------------- avis
@transaction.atomic
def donner_avis(commande_id, ligne_id, note, commentaire, moment):
    c = Commande.objects.get(commande_id=commande_id)
    _verifier(c, "statut_commande", ("livree", "partiellement_retournee", "retournee"))
    l = c.lignes.select_related("produit").get(ligne_id=ligne_id)
    if Avis.objects.filter(ligne=l).exists():
        raise OperationImpossible(f"{ligne_id} : un avis existe déjà.")
    if not 1 <= int(note) <= 5:
        raise OperationImpossible("La note va de 1 à 5.")
    return Avis.objects.create(avis_id=prochain_identifiant("AVI"), commande=c, ligne=l, produit=l.produit,
                               client_id=c.client_id, date_avis=moment, note=int(note),
                               commentaire=(commentaire or None), achat_verifie=True)
