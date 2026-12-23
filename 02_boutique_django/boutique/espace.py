"""
Espace client et suivi de commande.

Toutes les données viennent des tables de l'OLTP : commande, ligne_commande,
livraison, avis. Les zones qui dépendent d'un modèle ML (avantage fidélité,
retard probable) ne s'affichent que si l'analyse existe : rien de factice ici.

Règles affichées :
- « Commandes » : toutes les commandes du client, quel que soit leur statut ;
- « Total des commandes livrées » : somme des montants TTC au statut « livrée » ;
- « Mode de paiement préféré » : le mode le plus fréquent dans ses commandes ;
- « Commande en cours » : la plus récente au statut « en préparation » ou « expédiée » ;
- « À racheter » : produits des commandes livrées, du plus récent achat au plus
  ancien puis du plus cher au moins cher, hors produits d'une commande en cours,
  produits arrêtés ou sans stock ; 4 au maximum.
- « Adresse principale » : choisir une autre adresse principale fait
  suivre le gouvernorat et la ville du client. C'est le changement de résidence
  que la SCD2 de dim_client historise (attributs suivis : gouvernorat, ville, segment).
"""
from django.db import transaction
from django.db.models import Count, Sum

from catalogue.models import Produit
from commandes.models import Commande, LigneCommande
from tunishop.horloge import aujourd_hui

from .fiche import TAILLES
from .indicateurs import cartes, stock_par_produit

STATUTS_EN_COURS = ("en_preparation", "expediee")
NB_A_RACHETER = 4

MODES_COURTS = {
    "paiement_a_la_livraison": "À la livraison",
    "carte_bancaire": "Carte bancaire",
    "carte_prepayee": "Carte prépayée",
    "portefeuille_mobile": "Portefeuille mobile",
    "virement": "Virement",
}

ETAPES = ["Commande confirmée", "Préparée et expédiée", "En transit", "En cours de livraison", "Livrée"]


def livraison_de(commande):
    try:
        return commande.livraison
    except Commande.livraison.RelatedObjectDoesNotExist:
        return None


def statut_affiche(commande, livraison=None):
    """(libellé, ton) affiché dans le tableau ; le ton choisit la couleur de la pastille."""
    s = commande.statut_commande
    if s in STATUTS_EN_COURS:
        if livraison and livraison.statut_livraison == "en_transit":
            return "En transit", "info"
        return ("Expédiée", "info") if s == "expediee" else ("En préparation", "info")
    tons = {"livree": "ok", "livraison_echouee": "alerte", "paiement_echoue": "alerte",
            "annulee": "neutre", "retournee": "neutre", "partiellement_retournee": "neutre"}
    return commande.get_statut_commande_display(), tons.get(s, "neutre")


def ligne_tableau(commande):
    liv = livraison_de(commande)
    libelle, ton = statut_affiche(commande, liv)
    if commande.statut_commande in STATUTS_EN_COURS:
        action = "suivre"
    elif commande.statut_commande == "livree":
        action = "racheter"
    else:
        action = "voir"
    return {"c": commande, "liv": liv, "statut": libelle, "ton": ton, "action": action,
            "annulable": commande.statut_commande == "en_preparation"}


def commandes_du_client(client):
    return (client.commandes.select_related("livraison__transporteur")
            .order_by("-date_commande", "-commande_id"))


def indicateurs(client):
    qs = client.commandes.all()
    mode = (qs.values("mode_paiement").annotate(n=Count("commande_id"))
            .order_by("-n", "mode_paiement").first())
    return {
        "nb_commandes": qs.count(),
        "total_livrees": qs.filter(statut_commande="livree").aggregate(s=Sum("montant_total_ttc"))["s"] or 0,
        "mode_prefere": MODES_COURTS.get(mode["mode_paiement"], mode["mode_paiement"]) if mode else "Aucun",
    }


def commande_en_cours(client):
    c = commandes_du_client(client).filter(statut_commande__in=STATUTS_EN_COURS).first()
    return suivi(c) if c else None


def a_racheter(client, nombre=NB_A_RACHETER):
    en_cours = set(LigneCommande.objects.filter(commande__client=client,
                                                commande__statut_commande__in=STATUTS_EN_COURS)
                   .values_list("produit_id", flat=True))
    lignes = (LigneCommande.objects.filter(commande__client=client, commande__statut_commande="livree")
              .order_by("-commande__date_commande", "-prix_unitaire_ttc")
              .values_list("produit_id", flat=True))
    stock = stock_par_produit()
    retenus = []
    for pid in lignes:
        if pid in en_cours or pid in retenus or (stock.get(pid) or 0) <= 0:
            continue
        retenus.append(pid)
    produits = {p.produit_id: p for p in Produit.objects.select_related("categorie")
                .filter(produit_id__in=retenus, statut_produit=Produit.Statut.ACTIF)}
    return cartes([produits[pid] for pid in retenus if pid in produits][:nombre])


def dernier_avis(client):
    return client.avis.select_related("produit").order_by("-date_avis").first()


# ------------------------------------------------------------------ suivi d'une commande
def suivi(commande):
    """Tout ce qu'affichent la carte « Commande en cours » et la page de suivi."""
    liv = livraison_de(commande)
    s = commande.statut_commande
    atteintes = [
        s != "paiement_echoue" and s != "annulee",
        bool(liv and liv.date_expedition),
        bool(liv and liv.statut_livraison in ("en_transit", "livree", "echec_retour_expediteur")),
        bool(liv and liv.statut_livraison in ("livree", "echec_retour_expediteur")),
        bool(liv and liv.statut_livraison == "livree"),
    ]
    derniere = max((i for i, a in enumerate(atteintes) if a), default=-1)
    complete = atteintes[-1]

    details = [
        commande.date_commande.strftime("%d/%m/%Y"),
        f"{liv.date_expedition:%d/%m/%Y} · {liv.transporteur.nom_transporteur}" if liv and liv.date_expedition else "",
        f"Colis {liv.livraison_id}" if liv else "",
        (f"Prévu le {liv.date_livraison_prevue:%d/%m/%Y}" if liv and not atteintes[3] else
         ("Retour à l'expéditeur" if liv and liv.statut_livraison == "echec_retour_expediteur" else "")),
        f"{liv.date_livraison_reelle:%d/%m/%Y}" if liv and liv.date_livraison_reelle else "",
    ]
    etapes = []
    for i, nom in enumerate(ETAPES):
        if i < derniere or (i == derniere and complete):
            etat = "fait"
        elif i == derniere:
            etat = "actuel"
        else:
            etat = "a_venir"
        etapes.append({"nom": nom, "etat": etat, "detail": details[i]})

    depassee = bool(liv and liv.date_livraison_reelle is None and s in STATUTS_EN_COURS
                    and liv.date_livraison_prevue < aujourd_hui())
    libelle, ton = statut_affiche(commande, liv)
    return {
        "c": commande, "liv": liv, "statut": libelle, "ton": ton,
        "etapes": etapes, "progression": round(100 * (derniere + 1) / len(ETAPES)) if derniere >= 0 else 0,
        "titre": _titre(commande, liv), "date_depassee": depassee,
        "a_payer_au_livreur": commande.mode_paiement == "paiement_a_la_livraison" and s in STATUTS_EN_COURS,
        "mode": MODES_COURTS.get(commande.mode_paiement, commande.mode_paiement),
    }


def _titre(commande, liv):
    s = commande.statut_commande
    if s == "paiement_echoue":
        return "Le paiement n'a pas abouti"
    if s == "annulee":
        return "Ta commande est annulée"
    if liv is None:
        return "Ta commande est en préparation"
    if liv.statut_livraison == "livree":
        return "Ton colis est livré"
    if liv.statut_livraison == "echec_retour_expediteur":
        return "Ton colis n'a pas pu être livré"
    if liv.statut_livraison == "en_transit":
        return "Ton colis est en route"
    return "Ta commande est en préparation"


# ------------------------------------------------------------------ racheter
def lignes_a_remettre(commande):
    """Sépare les lignes d'une commande : (remettables, refusées avec la raison)."""
    stock = stock_par_produit()
    ok, refus = [], []
    for l in commande.lignes.select_related("produit__categorie"):
        p = l.produit
        tailles = TAILLES.get(p.categorie.sous_categorie)
        if p.statut_produit != Produit.Statut.ACTIF:
            refus.append((p, "n'est plus vendu"))
        elif (stock.get(p.produit_id) or 0) < l.quantite:
            refus.append((p, "n'a plus assez de stock"))
        elif tailles and l.taille not in tailles[1]:
            refus.append((p, f"attend ta {tailles[0].lower()}"))
        else:
            ok.append(l)
    return ok, refus


@transaction.atomic
def definir_adresse_principale(client, adresse):
    """L'adresse devient la seule adresse principale du client ; son gouvernorat et sa ville
    deviennent ceux du client. Renvoie True si la résidence du client a changé."""
    client.adresses.exclude(pk=adresse.pk).filter(est_principale=True).update(est_principale=False)
    if not adresse.est_principale:
        adresse.est_principale = True
        adresse.save(update_fields=["est_principale"])
    change = (client.gouvernorat_id, client.ville) != (adresse.gouvernorat_id, adresse.ville)
    if change:
        client.gouvernorat_id, client.ville = adresse.gouvernorat_id, adresse.ville
        client.save(update_fields=["gouvernorat", "ville"])
    return change
