"""
Les stocks et les achats fournisseurs simulés.

Les règles sont celles du générateur (gen_part2.py et regles_metier.md, § 5), qui a produit le jeu de données :
- réapprovisionnement automatique chaque jour ouvré (ni samedi, ni dimanche, ni jour férié), produit par
  produit et entrepôt par entrepôt :
  demande moyenne = articles commandés sur les 28 derniers jours (aujourd'hui compris) / 28, comptés dans
  l'entrepôt de rattachement du gouvernorat de livraison ;
  point de commande = demande moyenne × (délai du fournisseur + 6 jours) ;
  on commande quand stock + quantité déjà en commande <= point de commande ;
  quantité = demande moyenne × (délai + 36 jours) - stock - en commande, au moins 3, arrondie aux 5 supérieurs
  au-delà de 10 ;
  pas de commande pour un produit arrêté dans moins de (délai + 10) jours ;
  un bon par fournisseur et par entrepôt, émis entre 9 h et 16 h, coût d'achat × 0,97 à 1,03 ;
- livraison prévue = date de commande + délai du fournisseur ;
  livraison réelle = délai × aléa lognormal (écart-type 0,15), + 3 à 15 jours si le fournisseur n'est pas
  fiable ce jour-là (au-delà de sa fiabilité annoncée), ni le dimanche ni un jour férié, à 8 h ;
  6 % des lignes reçues en partie (50 % à 95 %), sans reliquat ;
- fin de mois, à 20 h : sur les couples produit × entrepôt de plus de 5 articles, 2 % perdent 1 à 3
  articles et 0,4 % en gagnent 1 ou 2 (démarque, erreurs de comptage) ; puis la photo du stock.

Un contrôle sur 20 jours ouvrés de 2025 tirés au hasard redonne 442 des 451 lignes de commande fournisseur
de l'historique, à la quantité près.

Écarts assumés : le fournisseur perturbé de 2025 (scénario ponctuel de l'historique) ne l'est plus ; le coût
d'achat 2026 est le coût actuel du catalogue (l'historique n'a pas de coût 2026) ; les commandes refusées
pour rupture n'existent pas dans la boutique, donc elles ne comptent pas dans la demande.

Chaque bon tire son propre plan de réception, avec un générateur nourri par la graine et son identifiant :
le plan est le même d'une exécution à l'autre, et il vaut aussi pour les bons de l'historique encore en cours.
"""
import math
import random
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache

from django.db.models import Sum

from achats import operations as ACH
from achats.models import CommandeFournisseur, LigneCommandeFournisseur
from catalogue.models import Produit
from commandes.models import LigneCommande
from referentiel.models import Fournisseur, Gouvernorat
from stocks import operations as STK

from . import calendrier as K

FENETRE_DEMANDE = 28
MARGE_POINT_COMMANDE = 6
COUVERTURE_CIBLE = 36
GARDE_ARRET = 10
QUANTITE_MIN = 3
ARRONDI = 5
ECART_TYPE_DELAI = 0.15
RETARD_NON_FIABLE = (3, 15)
PART_PARTIELLE = 0.06
PARTIEL = (0.50, 0.95)
HEURE_RECEPTION = 8
ARRIVEE_FOURNISSEURS = time(HEURE_RECEPTION)
HEURES_COMMANDE = (9, 16)
HEURE_INVENTAIRE = 20
DEMARQUE = (0.02, 1, 3)
SURPLUS = (0.004, 1, 2)
STOCK_MIN_INVENTAIRE = 5
FIN_HISTORIQUE = date(2025, 12, 31)          # dernier jour du jeu de données : un bon de l'historique en cours arrive après


@lru_cache(maxsize=None)
def _feries(annee):
    return K.jours_feries(annee)


def jour_ouvre(d):
    return d.weekday() < 5 and d not in _feries(d.year)


def fin_de_mois(d):
    return (d + timedelta(days=1)).day == 1


def quantite_a_commander(demande_jour, delai, stock, en_commande):
    """La règle de l'historique pour un produit dans un entrepôt : None si rien à commander."""
    if demande_jour <= 0 or stock + en_commande > demande_jour * (delai + MARGE_POINT_COMMANDE):
        return None
    q = max(int(math.ceil(demande_jour * (delai + COUVERTURE_CIBLE) - stock - en_commande)), QUANTITE_MIN)
    if q > 2 * ARRONDI:
        q = int(math.ceil(q / ARRONDI) * ARRONDI)
    return q


@dataclass
class PlanReception:
    jour: date
    recues: dict          # {ligne_cf_id: quantité reçue}


def planifier_reception(cf, delai, fiabilite, lignes, graine):
    """Le jour d'arrivée du bon et la quantité reçue de chaque ligne (lignes : [(ligne_cf_id, quantité)])."""
    rng = random.Random(f"{graine}-{cf.commande_fournisseur_id}")
    commande = cf.date_commande.date()
    for _ in range(200):           # un bon de l'historique en cours n'est pas arrivé avant la fin du jeu de données
        lt = delai * rng.lognormvariate(0, ECART_TYPE_DELAI)
        if rng.random() > fiabilite:
            lt += rng.randint(*RETARD_NON_FIABLE)
        jour = commande + timedelta(days=int(round(lt)))
        while jour.weekday() == 6 or jour in _feries(jour.year):
            jour += timedelta(days=1)
        if jour > FIN_HISTORIQUE:
            break
    else:
        jour = FIN_HISTORIQUE + timedelta(days=1)
    recues = {}
    for ligne_id, q in lignes:
        recues[ligne_id] = q if rng.random() > PART_PARTIELLE else int(q * rng.uniform(*PARTIEL))
    return PlanReception(jour, recues)


def receptions_du_jour(d, graine, garder=lambda objet: None):
    """Les bons en cours dont la livraison arrive aujourd'hui (ou plus tôt, s'il en reste un en retard)."""
    n = {"receptions": 0, "receptions_partielles": 0}
    fournisseurs = {f.fournisseur_id: f for f in Fournisseur.objects.all()}
    moment = datetime.combine(d, time(HEURE_RECEPTION))
    for cf in (CommandeFournisseur.objects.filter(statut="en_cours").prefetch_related("lignes")
               .order_by("commande_fournisseur_id")):
        objets = sorted(cf.lignes.all(), key=lambda l: l.ligne_cf_id)
        lignes = [(l.ligne_cf_id, l.quantite_commandee) for l in objets]
        f = fournisseurs[cf.fournisseur_id]
        plan = planifier_reception(cf, f.delai_appro_moyen_j, float(f.fiabilite_livraison), lignes, graine)
        if plan.jour > d:
            continue
        garder(cf)
        for ligne in objets:
            garder(ligne)
        cf = ACH.receptionner(cf.commande_fournisseur_id, max(moment, cf.date_commande), plan.recues)
        n["receptions"] += 1
        if cf.statut == "partiellement_receptionnee":
            n["receptions_partielles"] += 1
    return n


def demande_par_produit_entrepot(d):
    """{(produit_id, entrepot_id): articles commandés par jour}, sur les 28 derniers jours, aujourd'hui compris."""
    rattachement = dict(Gouvernorat.objects.values_list("gouvernorat_id", "entrepot_rattachement_id"))
    debut = datetime.combine(d - timedelta(days=FENETRE_DEMANDE - 1), time.min)
    fin = datetime.combine(d, time(23, 59, 59))
    demande = {}
    for p, g, q in (LigneCommande.objects.filter(commande__date_commande__range=(debut, fin))
                    .values_list("produit_id", "commande__gouvernorat_livraison_id")
                    .annotate(q=Sum("quantite")).values_list("produit_id", "commande__gouvernorat_livraison_id", "q")):
        cle = (p, rattachement[g])
        demande[cle] = demande.get(cle, 0) + q / FENETRE_DEMANDE
    return demande


def en_commande_par_produit_entrepot():
    return {(p, e): q for p, e, q in LigneCommandeFournisseur.objects.filter(commande_fournisseur__statut="en_cours")
            .values_list("produit_id", "commande_fournisseur__entrepot_id").annotate(q=Sum("quantite_commandee"))
            .values_list("produit_id", "commande_fournisseur__entrepot_id", "q")}


def reapprovisionner(d, graine):
    """Les bons de commande du jour ouvré d, décidés sur le stock du soir. Renvoie le décompte."""
    n = {"commandes_fournisseurs": 0, "lignes_achat": 0, "articles_commandes": 0}
    if not jour_ouvre(d):
        return n
    rng = random.Random(f"{graine}-achats-{d.isoformat()}")
    stock = STK.stock_par_produit_entrepot()
    en_commande = en_commande_par_produit_entrepot()
    produits = {p.produit_id: p for p in Produit.objects.filter(date_lancement__lte=d, fournisseur__isnull=False)
                .select_related("fournisseur")}
    groupes = {}
    for (p, e), demande in sorted(demande_par_produit_entrepot(d).items()):
        prod = produits.get(p)
        if prod is None:
            continue
        delai = prod.fournisseur.delai_appro_moyen_j
        if prod.date_arret and prod.date_arret <= d + timedelta(days=delai + GARDE_ARRET):
            continue
        q = quantite_a_commander(demande, delai, stock.get((p, e), 0), en_commande.get((p, e), 0))
        if q:
            groupes.setdefault((prod.fournisseur_id, e), []).append((prod, q))
    for (f, e), lignes in sorted(groupes.items()):
        delai = lignes[0][0].fournisseur.delai_appro_moyen_j
        moment = datetime.combine(d, time(rng.randint(*HEURES_COMMANDE)))
        achats = [(prod.produit_id, q, float(prod.cout_achat_unitaire_ht_actuel) * rng.uniform(0.97, 1.03))
                  for prod, q in lignes]
        ACH.passer_commande(f, e, achats, moment, d + timedelta(days=delai))
        n["commandes_fournisseurs"] += 1
        n["lignes_achat"] += len(achats)
        n["articles_commandes"] += sum(q for _, q, _ in achats)
    return n


def inventaire(d, graine):
    """Fin de mois : la démarque et les surplus à 20 h, puis la photo du stock."""
    n = {"ajustements": 0, "inventaire_lignes": 0}
    if not fin_de_mois(d):
        return n
    rng = random.Random(f"{graine}-inventaire-{d.isoformat()}")
    moment = datetime.combine(d, time(HEURE_INVENTAIRE))
    reference = f"INV-{d:%Y%m}"
    couts = dict(Produit.objects.values_list("produit_id", "cout_achat_unitaire_ht_actuel"))
    candidats = sorted(k for k, q in STK.stock_par_produit_entrepot(moment).items() if q > STOCK_MIN_INVENTAIRE)
    tirages = [(k, rng.random(), rng.random()) for k in candidats]
    for (p, e), a, b in tirages:
        if a < DEMARQUE[0]:
            STK.ajuster(p, e, -rng.randint(DEMARQUE[1], DEMARQUE[2]), moment, reference, couts[p])
            n["ajustements"] += 1
    for (p, e), a, b in tirages:
        if b < SURPLUS[0]:
            STK.ajuster(p, e, rng.randint(SURPLUS[1], SURPLUS[2]), moment, reference, couts[p])
            n["ajustements"] += 1
    n["inventaire_lignes"] = STK.photographier(d)
    return n
