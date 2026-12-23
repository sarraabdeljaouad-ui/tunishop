"""
L'après-commande simulé : chaque jour, ce que l'entrepôt, les
transporteurs et la banque font des commandes en cours.

Les règles sont celles du générateur (gen_part2.py), qui a produit le jeu de données :
- expédition le jour même avant 14 h, sinon le jour d'expédition suivant (pas le
  dimanche ni un jour férié), entre 10 h et 18 h ; pendant le Black Friday et avant
  l'Aïd el-Fitr, 35 % des colis prennent un jour de plus ;
- transit : base entrepôt × région + écart du transporteur (+1,4 jour pour TR03
  depuis juillet 2024), + 1,2 (Black Friday), + 0,8 (avant l'Aïd), + 0,4 (fin
  d'année), plus un aléa gamma ; 88 % des colis livrés au premier passage ;
- échec : 1 % ; 6 % pour le paiement à la livraison, + 5 points pour une première
  commande, + 3 au-delà de 400 DT, + 3 si plus d'un jour de retard, + 3 avec TR03 ;
  le colis revient à l'entrepôt 2 à 6 jours après ;
- argent : reversement du paiement à la livraison 3 à 10 jours après l'encaissement ; virement
  5 à 39 jours après la livraison ; remboursement 1 à 4 jours après l'annulation ou
  le retour du colis ;
- geste commercial : 15 % des commandes livrées avec 3 jours de retard ou plus,
  un bon d'achat de 10 ou 20 DT, 1 à 3 jours après.

Chaque commande tire son propre plan, avec un générateur aléatoire nourri par la
graine et son identifiant : le plan est le même d'une exécution à l'autre, et
une exécution peut reprendre là où la précédente s'est arrêtée.

Les décisions du client, passées par les pages de la boutique (agir) :
- annulation avant l'expédition : 4,5 % des commandes payées à la livraison, 2,5 % des
  autres, entre 5 % et 80 % du temps qui sépare la commande de l'expédition ;
- retour d'un article : taux de retour de sa catégorie (catalogue), × 1,6 après 2 jours de
  retard, × 0,6 pour un professionnel, × 1,2 de compensation ; demandé 0 à 9 jours ouvrés après la livraison ;
  l'article arrive 2 à 5 jours après ; 80 % revendables (100 % pour une taille ou un
  changement d'avis) ; 20 % des non-revendables refusés ; remboursé 1 à 7 jours après ;
- avis : 14 % des commandes livrées, 26 % après un retard de 2 jours ou un retour,
  1 à 15 jours après la livraison ; note 5 à 1 (55, 28, 9, 4, 4 %), baissée par le retard
  ou un retour pour défaut ; un commentaire deux fois sur trois.
Écarts assumés : les 4 % de demandes de retour hors délai de l'historique n'existent pas (la
boutique ne les propose pas) ; le profil « chasseur de promos » (+30 % de retours) n'existe
pas dans la simulation.
"""
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db.models import Prefetch, Q

from boutique.commande import TRANSIT
from commandes.models import Commande, LigneCommande, Paiement
from logistique import operations as OP
from logistique.models import Livraison
from sav.models import Remboursement
from stocks.models import MouvementStock

from . import calendrier as K

PROBA_ANNULATION = {"paiement_a_la_livraison": 0.045, "autre": 0.025}
MOTIFS_RETOUR = {
    "Mode": ["taille_inadaptee", "taille_inadaptee", "taille_inadaptee", "ne_correspond_pas_a_la_description",
             "qualite_decevante", "changement_d_avis"],
    "default": ["produit_defectueux", "ne_correspond_pas_a_la_description", "changement_d_avis",
                "erreur_de_preparation", "colis_endommage"],
}
NOTES = [(5, 0.55), (4, 0.28), (3, 0.09), (2, 0.04), (1, 0.04)]
TEXTES = {  # générateur, gen_part3.py
    "pos": ["Très satisfait, produit conforme et livraison rapide.", "Excellent rapport qualité/prix, je recommande.",
            "Behi barcha, livraison fi wa9tha.", "Produit de bonne qualité, emballage soigné.", "Rien à dire, parfait !",
            "Mriguel, merci TuniShop.", "Conforme à la photo, très contente.", "Deuxième commande, toujours aussi satisfait."],
    "neu": ["Produit correct mais livraison un peu longue.", "Moyen, je m'attendais à mieux.",
            "Bon produit mais emballage abîmé.", "Ça va, sans plus."],
    "neg": ["Livraison très en retard, aucun suivi.", "Produit non conforme à la description.",
            "Qualité décevante, je ne recommande pas.", "Le livreur n'a jamais appelé.", "Taille trop petite, retour compliqué.",
            "Khayeb, ma3jebnich.", "Service client injoignable."],
}
PROBA_ECHEC = {"base": 0.01, "livraison": 0.06, "premiere": 0.05, "gros_panier": 0.03, "retard": 0.03, "tr03": 0.03}
PREMIER_PASSAGE, SECOND_PASSAGE = 0.88, 0.83


def jour_expedition(d):
    while d.weekday() == 6 or d in K.FERIES:
        d += timedelta(days=1)
    return d


@dataclass
class Plan:
    expedition: datetime
    livraison: datetime            # livraison réussie, ou dernier passage en échec
    tentatives: int
    echec: bool
    retour_colis: datetime         # échec : retour à l'entrepôt


def alea(graine, cle):
    return random.Random(f"{graine}-{cle}")


def premier_jour_simule():
    return jour_expedition(K.DEBUT)


def planifier(c, liv, graine):
    """
    Le plan d'une commande, d'après ses données et le générateur. Une commande
    de 2025 encore en cours ne bouge pas avant le premier jour simulé.
    """
    rng = alea(graine, c.commande_id)
    ot = c.date_commande
    if liv.date_expedition:                            # déjà expédiée (fin 2025)
        ship_t = liv.date_expedition
        sd = ship_t.date()
    else:
        base_ship = ot if ot.hour < 14 else ot + timedelta(days=1)
        sd = jour_expedition(max(base_ship.date(), premier_jour_simule()))
        if K.jour_calendrier(sd).tags & {"bf", "pre_fitr"} and rng.random() < 0.35:
            sd = jour_expedition(sd + timedelta(days=1))
        ship_t = datetime.combine(sd, time(rng.randint(10, 17), rng.randint(0, 59)))
        if ship_t <= ot:
            ship_t = ot + timedelta(hours=2)
    region = liv.gouvernorat_destination.region
    base = TRANSIT.get(liv.entrepot_id, {}).get(region, 2)
    extra = float(liv.transporteur.ecart_delai_moyen_j)
    if liv.transporteur_id == "TR03":
        extra += 1.4                                   # TR03 dégradé depuis juillet 2024
    stags = K.jour_calendrier(sd).tags
    extra += 1.2 * ("bf" in stags) + 0.8 * ("pre_fitr" in stags) + 0.4 * ("fin_annee" in stags)
    transit = max(1, int(round(base + extra + rng.gammavariate(2, 0.45) - 0.7)))
    tentatives = 1 if rng.random() < PREMIER_PASSAGE else (2 if rng.random() < SECOND_PASSAGE else 3)
    dd = max(sd + timedelta(days=transit + tentatives - 1), premier_jour_simule())
    while dd.weekday() == 6 or dd in K.FERIES:
        dd += timedelta(days=1)
    del_t = datetime.combine(dd, time(rng.randint(9, 18), rng.randint(0, 59)))
    if del_t <= ship_t:
        del_t = ship_t + timedelta(hours=20)
    retard = (dd - liv.date_livraison_prevue).days
    p = PROBA_ECHEC["base"]
    if c.mode_paiement == "paiement_a_la_livraison":
        p = (PROBA_ECHEC["livraison"] + PROBA_ECHEC["premiere"] * c.est_premiere_commande
             + PROBA_ECHEC["gros_panier"] * (c.montant_total_ttc > 400) + PROBA_ECHEC["retard"] * (retard > 1)
             + PROBA_ECHEC["tr03"] * (liv.transporteur_id == "TR03"))
    echec = rng.random() < p
    if echec:
        tentatives = 2 if rng.random() < 0.5 else 3
    retour_colis = datetime.combine(dd + timedelta(days=rng.randint(2, 6)), time(9, 0))
    return Plan(ship_t, del_t, tentatives, echec, retour_colis)


def _au_plus_tot(moment, debut_jour):
    """Une étape prévue avant le jour traité (commande de 2025) se fait au début de ce jour."""
    return max(moment, debut_jour)


class Journal:
    """Ce que la journée a fait, pour la ligne de sortie et simulation_jour."""

    def __init__(self):
        self.n = {}

    def __call__(self, cle):
        self.n[cle] = self.n.get(cle, 0) + 1

    def get(self, cle):
        return self.n.get(cle, 0)


def traiter_jour(d, graine, horloge, garder=lambda objet: None):
    """
    Applique tout ce qui est dû au jour d. horloge(moment) fixe l'heure simulée ;
    garder(objet) est appelé avant de modifier une ligne qui existait avant l'exécution.
    """
    j = Journal()
    debut = datetime.combine(d, time(8, 0))
    fin = datetime.combine(d, time(23, 59, 59))
    plans = {}

    def plan(c, liv):
        if c.commande_id not in plans:
            plans[c.commande_id] = planifier(c, liv, graine)
        return plans[c.commande_id]

    # 1. Expéditions et livraisons
    encours = (Livraison.objects.filter(statut_livraison__in=("en_preparation", "en_transit"),
                                        commande__statut_commande__in=("en_preparation", "expediee"),
                                        commande__date_commande__lte=fin)
               .select_related("commande", "transporteur", "gouvernorat_destination").order_by("commande_id"))
    for liv in encours:
        c = liv.commande
        p = plan(c, liv)
        if c.statut_commande == "en_preparation" and p.expedition <= fin:
            garder(c), garder(liv)
            with horloge(_au_plus_tot(p.expedition, debut)):
                OP.expedier(c.commande_id, _au_plus_tot(p.expedition, debut))
            j("expeditions")
            c.statut_commande = "expediee"
        if c.statut_commande == "expediee" and p.livraison <= fin:
            garder(c), garder(liv)
            moment = _au_plus_tot(p.livraison, debut)
            with horloge(moment):
                if p.echec:
                    OP.echouer(c.commande_id, moment, p.tentatives)
                    j("echecs")
                else:
                    OP.livrer(c.commande_id, moment, p.tentatives)
                    j("livraisons")

    # 2. Colis en échec revenus à l'entrepôt
    revenus = set(MouvementStock.objects.filter(type_mouvement="retour_echec_livraison")
                  .values_list("reference_id", flat=True).distinct())
    for liv in (Livraison.objects.filter(statut_livraison="echec_retour_expediteur",
                                         commande__statut_commande="livraison_echouee",
                                         date_dernier_evenement__gte=datetime.combine(d - timedelta(days=10), time()))
                .select_related("commande", "transporteur", "gouvernorat_destination")):
        c = liv.commande
        if c.commande_id in revenus:
            continue
        moment = _au_plus_tot(plan(c, liv).retour_colis, debut)
        if moment <= fin:
            garder(c)
            for r in c.remboursements.all():
                garder(r)                    # la date de retour du colis y est notée
            with horloge(moment):
                OP.recevoir_colis_retourne(c.commande_id, moment)
            j("colis_revenus")

    # 3. Remboursements en cours : 1 à 4 jours après l'annulation ou le retour du colis
    for r in Remboursement.objects.filter(statut="en_cours", type_remboursement="annulation").select_related("commande"):
        depart = r.date_reception_retour if r.motif == "echec_livraison" else r.date_demande
        if depart is None:
            continue                         # colis pas encore revenu
        moment = _au_plus_tot(depart + timedelta(days=alea(graine, r.remboursement_id).randint(1, 4)), debut)
        if moment <= fin:
            garder(r)
            with horloge(moment):
                OP.rembourser(r.remboursement_id, moment)
            j("remboursements")

    # 4. Reversements du paiement à la livraison (3 à 10 jours) et virements (5 à 39 jours après la livraison)
    for pay in Paiement.objects.filter(statut_paiement="encaisse", date_reversement=None):
        jour = pay.date_paiement.date() + timedelta(days=alea(graine, pay.paiement_id).randint(3, 10))
        if jour <= d:
            garder(pay)
            OP.reverser_encaissement(pay.commande_id, max(jour, d))
            j("reversements")
    payes = Paiement.objects.filter(statut_paiement="reussi").values("commande_id")
    for liv in (Livraison.objects.filter(commande__mode_paiement="virement", statut_livraison="livree")
                .exclude(commande_id__in=payes).select_related("commande")):
        moment = liv.date_livraison_reelle + timedelta(days=alea(graine, "VIR" + liv.commande_id).randint(5, 39))
        moment = _au_plus_tot(moment, debut)
        if moment <= fin:
            with horloge(moment):
                OP.recevoir_virement(liv.commande_id, moment)
            j("virements")

    # 5. Gestes commerciaux : 15 % des livraisons simulées avec 3 jours de retard ou plus
    deja = set(Remboursement.objects.filter(type_remboursement="geste_commercial").values_list("commande_id", flat=True))
    for liv in (Livraison.objects.filter(statut_livraison="livree",
                                         date_livraison_reelle__gte=datetime.combine(max(d - timedelta(days=4), K.DEBUT), time()),
                                         date_livraison_reelle__lte=fin)):
        if liv.commande_id in deja or (liv.date_livraison_reelle.date() - liv.date_livraison_prevue).days < 3:
            continue
        rng = alea(graine, "GES" + liv.commande_id)
        if rng.random() >= 0.15:
            continue
        moment = liv.date_livraison_reelle + timedelta(days=rng.randint(1, 3))
        if moment <= fin:
            moment = _au_plus_tot(moment, debut)
            with horloge(moment):
                OP.geste_commercial(liv.commande_id, Decimal(rng.choice([10, 20])), moment)
            j("gestes")
    return j


# ---------------------------------------------------------------- les décisions du client
def jours_ouvres_apres(d, n):
    """n jours ouvrés (lundi à vendredi, hors jours fériés) après d : délai de rétractation de l'historique."""
    while d.weekday() >= 5 or d in K.FERIES:
        d += timedelta(days=1)
    for _ in range(n):
        d += timedelta(days=1)
        while d.weekday() >= 5 or d in K.FERIES:
            d += timedelta(days=1)
    return d


def plan_annulation(c, liv, graine):
    """Moment où le client annule, ou None. Seulement pour les commandes passées pendant la simulation."""
    if c.date_commande.date() < K.DEBUT or liv.date_expedition:
        return None
    rng = alea(graine, "ANN" + c.commande_id)
    p = PROBA_ANNULATION["paiement_a_la_livraison" if c.mode_paiement == "paiement_a_la_livraison" else "autre"]
    if rng.random() >= p:
        return None
    ship = planifier(c, liv, graine).expedition
    return c.date_commande + (ship - c.date_commande) * rng.uniform(0.05, 0.8)


def lignes_de(c):
    """Les lignes d'une commande, par numéro : préchargées si possible, sinon lues."""
    if "lignes" in getattr(c, "_prefetched_objects_cache", {}):
        return sorted(c.lignes.all(), key=lambda l: l.num_ligne)
    return list(c.lignes.select_related("produit__categorie").order_by("num_ligne"))


# Compensation : sans le profil « chasseur de promos » (+30 % de retours) ni les demandes
# hors délai, la première année simulée donnait 10,2 % de retours par livraison contre 12,2 % en 2025
# (lignes retournées : × 0,8 par rayon ; statuts « retournée » et « partiellement retournée » : × 0,9).
# 1,2 est le rapport 12,2 / 10,2 : il rapproche les deux mesures sans dépasser les statuts de 2025.
COMPENSATION_RETOURS = 1.2


def plan_retours(c, liv, graine):
    """[(ligne, quantité, motif, moment de la demande, mode de remboursement)] d'une commande livrée."""
    if liv.date_livraison_reelle is None or liv.date_livraison_reelle.date() < K.DEBUT:
        return []
    retard = (liv.date_livraison_reelle.date() - liv.date_livraison_prevue).days
    pro = c.client.type_client == "professionnel"
    plans = []
    for l in lignes_de(c):
        rng = alea(graine, "RET" + l.ligne_id)
        pr = (float(l.produit.categorie.taux_retour_cible) * (1.6 if retard >= 2 else 1.0) * (0.6 if pro else 1.0)
              * COMPENSATION_RETOURS)
        if rng.random() >= pr:
            continue
        motifs = MOTIFS_RETOUR["Mode" if l.produit.categorie.categorie == "Mode" else "default"]
        motif = rng.choice(motifs)
        if retard >= 3 and rng.random() < 0.3:
            motif = "livraison_trop_tardive"
        q = l.quantite if l.quantite == 1 or rng.random() < 0.6 else rng.randint(1, l.quantite - 1)
        if rng.random() < 0.04:
            continue                         # hors délai dans l'historique : la boutique ne le propose pas
        jour = jours_ouvres_apres(liv.date_livraison_reelle.date(), rng.randint(0, 9))
        moment = datetime.combine(jour, time(rng.randint(8, 21), rng.randint(0, 59)))
        if moment <= liv.date_livraison_reelle:
            moment = liv.date_livraison_reelle + timedelta(minutes=rng.randint(60, 300))
        moment = min(moment, liv.date_livraison_reelle + timedelta(days=13, hours=23))
        if c.mode_paiement == "paiement_a_la_livraison":
            mode = "virement" if rng.random() < 0.55 else "bon_achat"
        else:
            mode = None                      # même moyen de paiement : la page ne demande rien
        plans.append((l, q, motif, moment, mode))
    return plans


def plan_avis(c, liv, graine, retours):
    """(ligne, note, commentaire, moment) ou None."""
    if liv.date_livraison_reelle is None or liv.date_livraison_reelle.date() < K.DEBUT:
        return None
    rng = alea(graine, "AVI" + c.commande_id)
    retard = (liv.date_livraison_reelle.date() - liv.date_livraison_prevue).days
    if rng.random() >= 0.14 + (0.12 if retard >= 2 or retours else 0):
        return None
    lignes = lignes_de(c)
    l = lignes[rng.randrange(len(lignes))]
    note = float(rng.choices([n for n, _ in NOTES], weights=[w for _, w in NOTES])[0])
    if retard >= 3:
        note -= rng.uniform(1, 2.5)
    elif retard >= 1:
        note -= rng.uniform(0, 1)
    motif = next((m for (lr, _, m, _, _) in retours if lr.ligne_id == l.ligne_id), None)
    if motif in ("produit_defectueux", "ne_correspond_pas_a_la_description", "qualite_decevante", "colis_endommage"):
        note -= rng.uniform(1.5, 3)
    note = int(min(5, max(1, round(note))))
    moment = liv.date_livraison_reelle + timedelta(days=rng.randint(1, 15), hours=rng.randint(0, 11))
    texte = ""
    if rng.random() > 0.35:
        texte = rng.choice(TEXTES["pos" if note >= 4 else ("neu" if note == 3 else "neg")])
    return l, note, texte, moment


def actions_client(d, graine, agir, garder=lambda objet: None):
    """
    Les décisions du jour d, chacune par une session sur les pages de la boutique :
    agir(type, commande, moment, donnees) ouvre la session et renvoie True si elle a abouti.
    Appelée avant traiter_jour : une commande annulée n'est pas expédiée.
    """
    j = Journal()
    debut, fin = datetime.combine(d, time(0, 0)), datetime.combine(d, time(23, 59, 59))
    a_faire = []
    for liv in (Livraison.objects.filter(statut_livraison="en_preparation", commande__statut_commande="en_preparation",
                                         commande__date_commande__gte=datetime.combine(K.DEBUT, time()),
                                         commande__date_commande__lte=fin)
                .select_related("commande", "transporteur", "gouvernorat_destination")):
        ct = plan_annulation(liv.commande, liv, graine)
        if ct and debut <= ct <= fin:
            a_faire.append((ct, "annulation", liv.commande, liv, {}))
    livrees = (Livraison.objects.filter(statut_livraison="livree",
                                        date_livraison_reelle__gte=datetime.combine(max(d - timedelta(days=16), K.DEBUT), time()),
                                        date_livraison_reelle__lte=fin)
               .select_related("commande__client", "transporteur", "gouvernorat_destination")
               # lignes, remboursements et avis lus en 3 requêtes pour toutes les commandes, pas 4 par commande
               .prefetch_related(Prefetch("commande__lignes",
                                          queryset=LigneCommande.objects.select_related("produit__categorie")),
                                 "commande__remboursements", "commande__avis"))
    for liv in livrees:
        c = liv.commande
        retours = plan_retours(c, liv, graine)
        deja = {r.ligne_id for r in c.remboursements.all() if r.type_remboursement == "retour"}
        for l, q, motif, moment, mode in retours:
            if debut <= moment <= fin and l.ligne_id not in deja:
                donnees = {"ligne": l.ligne_id, "quantite": q, "motif": motif}
                if mode:
                    donnees["mode_remboursement"] = mode
                a_faire.append((moment, "retour", c, liv, donnees))
        av = plan_avis(c, liv, graine, retours)
        if av and debut <= av[3] <= fin and not c.avis.all():
            a_faire.append((av[3], "avis", c, liv, {"ligne": av[0].ligne_id, "note": av[1], "commentaire": av[2]}))
    for moment, genre, c, liv, donnees in sorted(a_faire, key=lambda x: (x[0], x[2].commande_id)):
        garder(c), garder(liv)
        nom = {"annulation": "annulations", "retour": "retours", "avis": "avis"}[genre]
        # impossible : client d'une commande de 2025 sans compte, sans email ou avec un email partagé
        j(nom if agir(genre, c, moment, donnees) else nom + "_impossibles")
    return j


def traiter_retours(d, graine, horloge, garder=lambda objet: None):
    """Back-office des retours : réception et contrôle de l'article, puis remboursement."""
    j = Journal()
    debut, fin = datetime.combine(d, time(8, 0)), datetime.combine(d, time(23, 59, 59))
    for r in (Remboursement.objects.filter(type_remboursement="retour", statut="en_cours")
              .select_related("commande").order_by("remboursement_id")):
        rng = alea(graine, "REC" + r.remboursement_id)
        reception = r.date_demande + timedelta(days=rng.randint(2, 5))
        revendable = rng.random() < 0.8 or r.motif in ("taille_inadaptee", "changement_d_avis")
        refuse = (not revendable) and rng.random() < 0.2
        remboursement = reception + timedelta(days=rng.randint(1, 7))
        if r.date_reception_retour is None and reception <= fin:
            garder(r), garder(r.commande)
            moment = _au_plus_tot(reception, debut)
            with horloge(moment):
                OP.recevoir_retour(r.remboursement_id, moment, revendable, refuse)
            j("retours_recus")
            if refuse:
                continue
            r.refresh_from_db()
        if r.date_reception_retour is not None and r.statut == "en_cours":
            moment = max(remboursement, r.date_reception_retour + timedelta(hours=1))
            if moment <= fin:
                garder(r)
                moment = _au_plus_tot(moment, debut)
                with horloge(moment):
                    OP.rembourser(r.remboursement_id, moment)
                j("retours_rembourses")
    return j
