"""
Création d'une commande depuis le panier.

Tout se passe dans UNE transaction : commande, lignes, paiements, livraison,
mouvements de stock. Si une étape échoue, rien n'est écrit.

Les règles reprennent le générateur (gen_part2.py), pour que
les commandes de la boutique ressemblent à l'historique :
- entrepôt : celui du gouvernorat, sinon le premier qui a TOUT le panier ;
- paiement en ligne : jusqu'à 3 tentatives, prestataire TuniPay ; si toutes
  échouent, la commande est « paiement_echoue », sans livraison ni stock ;
- coût de transport HT = coût de base x (1 + 0,15 x zone) + 0,35 DT/kg au-delà de 2 kg ;
- date prévue : expédition le jour même avant 14 h (sinon le lendemain),
  puis délai de l'entrepôt vers la région + 1 jour, dimanches exclus.
"""
import math
import uuid
from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import transaction
from django.db.models import Sum

from commandes.models import Commande, LigneCommande, Paiement
from logistique.models import Livraison
from referentiel.models import Entrepot, Transporteur
from sav.models import Remboursement
from stocks.models import MouvementStock
from tunishop.horloge import maintenant

from . import panier as P
from .campagnes import campagne_de_la_session
from .identifiants import prochain_identifiant
from .models import CompteurIdentifiant

MILLIEME = Decimal("0.001")
MODES_EN_LIGNE = ("carte_bancaire", "carte_prepayee", "portefeuille_mobile")
MODES_PROPOSES = ("paiement_a_la_livraison", "carte_bancaire", "carte_prepayee", "portefeuille_mobile")
# Le virement, réservé aux professionnels (71 % de leurs commandes en 2025). Il est
# simulé : aucune coordonnée bancaire n'est demandée. Comme le paiement à la livraison, il est
# réglé après l'expédition (générateur : 5 à 40 jours après la livraison), donc sans paiement ici.
MODES_PRO = MODES_PROPOSES + ("virement",)
MODES_DIFFERES = ("paiement_a_la_livraison", "virement")


def modes_proposes(client):
    return MODES_PRO if client is not None and client.type_client == "professionnel" else MODES_PROPOSES
TENTATIVES_MAX = 3
PRESTATAIRE = "TuniPay"
ZONE_K = {"Z1": 0, "Z2": 1, "Z3": 2, "Z4": 3}
# Délai moyen (jours) de chaque entrepôt vers chaque région (générateur, gen_part1.py)
TRANSIT = {
    "ENT01": {"Grand Tunis": 1, "Nord-Est": 1.5, "Nord-Ouest": 2.2, "Centre-Est": 2, "Centre-Ouest": 2.5, "Sud-Est": 3.2, "Sud-Ouest": 3.5},
    "ENT02": {"Grand Tunis": 2, "Nord-Est": 2, "Nord-Ouest": 2.8, "Centre-Est": 1.2, "Centre-Ouest": 1.6, "Sud-Est": 2.4, "Sud-Ouest": 2.8},
    "ENT03": {"Grand Tunis": 3, "Nord-Est": 3, "Nord-Ouest": 3.4, "Centre-Est": 1.5, "Centre-Ouest": 2.2, "Sud-Est": 1.5, "Sud-Ouest": 2.0},
}


class CommandeImpossible(Exception):
    """Le panier ne peut pas devenir une commande (stock, panier vide...)."""


def r3(x):
    return Decimal(x).quantize(MILLIEME, rounding=ROUND_HALF_UP)


def session_simulee(request):
    """Réglages d'une session de la simulation, posés côté serveur ; None pour un vrai visiteur."""
    return request.session.get("sim") if hasattr(request, "session") else None


def canal(request):
    sim = session_simulee(request)
    return sim["canal"] if sim else "site_web"


def appareil(request):
    sim = session_simulee(request)
    if sim:
        return sim["appareil"]
    ua = (request.META.get("HTTP_USER_AGENT") or "").lower()
    if "ipad" in ua or "tablet" in ua:
        return "tablette"
    if "mobi" in ua or "android" in ua:
        return "mobile"
    return "ordinateur"


def stock_par_entrepot(produit_ids):
    """{(produit_id, entrepot_id): quantité disponible}"""
    lignes = (MouvementStock.objects.filter(produit_id__in=produit_ids)
              .values_list("produit_id", "entrepot_id").annotate(q=Sum("quantite")))
    return {(p, e): q for p, e, q in lignes.values_list("produit_id", "entrepot_id", "q")}


def choisir_entrepot(gouvernorat, besoins):
    """Entrepôt de rattachement s'il a tout ; sinon le premier qui a tout ; sinon None."""
    stock = stock_par_entrepot(list(besoins))
    ordre = [gouvernorat.entrepot_rattachement_id] + sorted(
        e for e in Entrepot.objects.values_list("entrepot_id", flat=True) if e != gouvernorat.entrepot_rattachement_id)
    for ent in ordre:
        if ent and all(stock.get((pid, ent), 0) >= q for pid, q in besoins.items()):
            return Entrepot.objects.get(entrepot_id=ent)
    return None


def date_prevue(moment, entrepot_id, region):
    """
    Même calcul que le générateur : le délai part du jour d'expédition, qui n'est ni un
    dimanche ni un jour férié, et la boutique annonce un jour de plus pendant le Black Friday
    et les dix derniers jours du Ramadan. L'historique partait du jour d'expédition
    réel, décalé d'un jour pour 35 % des commandes de ces périodes ; sans cela, la boutique comptait
    en retard des colis que l'historique tenait pour à l'heure (avis de décembre 2026 : 12,9 % en
    retard de 3 jours ou plus, contre 5,5 % en 2025).
    """
    from referentiel.calendrier_commercial import FERIES, jour_calendrier   # calendrier commercial 2026
    jour = moment.date() if moment.hour < 14 else moment.date() + timedelta(days=1)
    while jour.weekday() == 6 or jour in FERIES:    # pas d'expédition le dimanche ni un jour férié
        jour += timedelta(days=1)
    if jour_calendrier(jour).tags & {"bf", "pre_fitr"}:
        jour += timedelta(days=1)                   # délais allongés annoncés
        while jour.weekday() == 6 or jour in FERIES:
            jour += timedelta(days=1)
    delai = math.ceil(TRANSIT.get(entrepot_id, {}).get(region, 2) + 1)
    for _ in range(delai):
        jour += timedelta(days=1)
        if jour.weekday() == 6:
            jour += timedelta(days=1)
    return jour


def cout_transport(transporteur, gouvernorat, poids):
    zone = ZONE_K.get(gouvernorat.zone_livraison, 0)
    return r3(transporteur.cout_base_ht * Decimal(1 + 0.15 * zone)
              + Decimal("0.35") * max(Decimal("0"), poids - 2))


@transaction.atomic
def creer_commande(request, client, adresse, transporteur_id, mode_paiement, tentatives=()):
    """
    tentatives : liste des essais de paiement en ligne, dans l'ordre,
    chacun ("reussi", None) ou ("echoue", code_erreur). Vide pour le paiement à la livraison et le virement.
    Renvoie la commande créée (statut en_preparation ou paiement_echoue).
    """
    if mode_paiement not in modes_proposes(client):
        raise CommandeImpossible("Mode de paiement inconnu.")
    # Verrou : une seule commande se crée à la fois (le stock lu reste vrai jusqu'à l'écriture).
    CompteurIdentifiant.objects.select_for_update().get(prefixe="CMD")

    p = P.panier_courant(request)
    d = P.detail(p, client)
    if not d["lignes"]:
        raise CommandeImpossible("Ton panier est vide.")
    besoins = {}
    for x in d["lignes"]:
        besoins[x["c"]["id"]] = besoins.get(x["c"]["id"], 0) + x["ligne"].quantite

    paye = mode_paiement in MODES_DIFFERES or any(s == "reussi" for s, _ in tentatives)
    entrepot = choisir_entrepot(adresse.gouvernorat, besoins) if paye else None
    if paye and entrepot is None:
        raise CommandeImpossible("Un article n'est plus disponible en quantité suffisante. Vérifie ton panier.")
    transporteur = Transporteur.objects.get(transporteur_id=transporteur_id)
    now = maintenant()

    deja = client.commandes.exclude(statut_commande="paiement_echoue").exists()
    # la dernière campagne cliquée dans la session, sinon celle du coupon
    campagne = campagne_de_la_session(request)
    commande = Commande.objects.create(
        commande_id=prochain_identifiant("CMD"), client=client, date_commande=now,
        canal=canal(request), appareil=appareil(request),
        gouvernorat_livraison=adresse.gouvernorat, ville_livraison=adresse.ville,
        entrepot=entrepot or Entrepot.objects.get(entrepot_id=adresse.gouvernorat.entrepot_rattachement_id),
        campagne_id=campagne.campagne_id if campagne else (d["coupon"].campagne_id if d["coupon"] else None),
        coupon=d["coupon"],
        mode_paiement=mode_paiement, nb_lignes=len(d["lignes"]), nb_articles=d["nb_articles"],
        sous_total_ttc=d["sous_total"], remise_coupon_ttc=d["remise"], frais_livraison_ttc=d["frais"],
        montant_total_ttc=d["total"], statut_commande="en_preparation" if paye else "paiement_echoue",
        est_premiere_commande=not deja, adresse=adresse,
    )

    poids = Decimal("0")
    for num, x in enumerate(d["lignes"], start=1):
        prod, q = x["ligne"].produit, x["ligne"].quantite
        prix = x["c"]["prix"]                       # le prix promo du jour, sinon le prix catalogue
        ttc = r3(prix * q)
        ht = r3(ttc / (1 + Decimal(prod.taux_tva) / 100))
        LigneCommande.objects.create(
            ligne_id=prochain_identifiant("LIG"), commande=commande, num_ligne=num, produit=prod, quantite=q,
            prix_catalogue_ttc=prod.prix_catalogue_ttc_actuel,
            remise_promo_unitaire_ttc=prod.prix_catalogue_ttc_actuel - prix,
            prix_unitaire_ttc=prix, taux_tva=prod.taux_tva,
            montant_ligne_ttc=ttc, montant_ligne_ht=ht, montant_tva=ttc - ht,
            cout_achat_unitaire_ht=prod.cout_achat_unitaire_ht_actuel, taille=x["ligne"].taille,
        )
        poids += prod.poids_kg * q
        if paye:
            MouvementStock.objects.create(
                mouvement_id=prochain_identifiant("MVT"), date_mouvement=now, produit=prod, entrepot=entrepot,
                type_mouvement="vente", quantite=-q, reference_id=commande.commande_id,
                cout_unitaire_ht=prod.cout_achat_unitaire_ht_actuel,
            )

    for n, (statut, code) in enumerate(tentatives, start=1):
        Paiement.objects.create(
            paiement_id=prochain_identifiant("PAY"), commande=commande, num_tentative=n,
            mode_paiement=mode_paiement, montant_ttc=commande.montant_total_ttc, statut_paiement=statut,
            code_erreur=code, date_paiement=now + timedelta(seconds=30 * n), prestataire=PRESTATAIRE,
            reference_transaction="SIM" + uuid.uuid4().hex[:14].upper(),
        )

    if paye:
        region = adresse.gouvernorat.region
        Livraison.objects.create(
            livraison_id=prochain_identifiant("LIV"), commande=commande, entrepot=entrepot,
            transporteur=transporteur, gouvernorat_destination=adresse.gouvernorat,
            date_livraison_prevue=date_prevue(now, entrepot.entrepot_id, region),
            statut_livraison="en_preparation", poids_kg=r3(poids),
            cout_transport_ht=cout_transport(transporteur, adresse.gouvernorat, poids),
        )
        p.statut = "commande"
        p.save(update_fields=["statut"])
    return commande


# ---------------------------------------------------------------- annulation
STATUT_ANNULABLE = "en_preparation"
MODES_EN_LIGNE = ("carte_bancaire", "carte_prepayee", "portefeuille_mobile")     # avant l'expédition ; ensuite, c'est le circuit des retours


def annulable(commande):
    return commande.statut_commande == STATUT_ANNULABLE


@transaction.atomic
def annuler_commande(commande_id, client):
    """
    Annulation par le client, comme dans l'historique (2 269 cas dans le jeu de données, 8 h après la commande en moyenne) :
    statut « annulee », motif « annulation_client », stock rendu par un mouvement « annulation_commande »
    par ligne, livraison prévue supprimée. Payée en ligne, elle ouvre un remboursement « annulation »
    du montant total, « en_cours » : l'historique le règle 1 à 4 jours plus tard. Le paiement,
    lui, reste « reussi », comme dans l'historique.
    """
    c = Commande.objects.select_for_update().get(commande_id=commande_id, client=client)
    if not annulable(c):
        raise CommandeImpossible("Cette commande ne peut plus être annulée : elle a déjà été expédiée.")
    now = maintenant()
    sorties = {m.produit_id: m for m in MouvementStock.objects.filter(reference_id=c.commande_id,
                                                                    type_mouvement="vente")}
    for l in c.lignes.select_related("produit").order_by("num_ligne"):
        vente = sorties.get(l.produit_id)
        MouvementStock.objects.create(
            mouvement_id=prochain_identifiant("MVT"), date_mouvement=now, produit=l.produit,
            entrepot_id=vente.entrepot_id if vente else c.entrepot_id, type_mouvement="annulation_commande",
            quantite=l.quantite, reference_id=c.commande_id,
            cout_unitaire_ht=vente.cout_unitaire_ht if vente else l.produit.cout_achat_unitaire_ht_actuel,
        )
    Livraison.objects.filter(commande=c).delete()
    if c.mode_paiement in MODES_EN_LIGNE and c.paiements.filter(statut_paiement="reussi").exists():
        Remboursement.objects.create(
            remboursement_id=prochain_identifiant("RMB"), commande=c, ligne=None,
            type_remboursement="annulation", motif="annulation_client", quantite=None,
            montant_rembourse_ttc=c.montant_total_ttc, montant_demande_ttc=c.montant_total_ttc,
            date_demande=now, date_reception_retour=None, date_remboursement=None,
            mode_remboursement=c.mode_paiement, statut="en_cours", etat_article=None,
        )
    c.statut_commande = "annulee"
    c.motif_annulation = "annulation_client"
    c.date_annulation = now
    c.save(update_fields=["statut_commande", "motif_annulation", "date_annulation"])
    return c
