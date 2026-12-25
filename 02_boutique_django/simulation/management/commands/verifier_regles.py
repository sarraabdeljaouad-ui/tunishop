"""
Les 16 règles métier que la chaîne de nuit ne contrôle pas (DEC-40), vérifiées sur une année de la boutique.

Les codes sont ceux de docs/dictionnaire_donnees/03_Regles_de_qualite.xlsx, feuille 3_Regles_metier.
Lecture seule : rien n'est modifié dans la base.

    python manage.py verifier_regles                 l'année 2026
    python manage.py verifier_regles --annee 2025    l'historique, pour comparer

Trois règles se lisent un peu autrement dans la boutique que dans l'historique :
- DQ-23 : une commande servie est une commande payée ou à payer, avec un entrepôt ;
- DQ-31 : le segment CRM est figé au 31/12/2025. Il doit être celui des données de référence, et « aucun »
  pour un client inscrit ensuite ;
- DQ-32 : l'historique marque la première commande passée, même refusée par la banque ; la boutique marque
  toute commande passée avant le premier achat réussi.
"""
import csv
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db.models import Sum

from catalogue.models import PrixHistorique, Produit
from clients.models import Client
from commandes.models import Commande, LigneCommande, Paiement
from logistique.models import Livraison
from marketing.models import Campagne, Coupon
from referentiel.calendrier_commercial import FERIES_FIXES, jours_feries
from sav.models import Remboursement
from simulation.moteur import nom_base
from stocks.models import MouvementStock

REFERENCE = Path(__file__).resolve().parents[4] / "01_donnees_reference" / "reference"
DERNIERE_COMMANDE_HISTORIQUE = "CMD0066268"
PREPAYES = {"carte_bancaire", "carte_prepayee", "portefeuille_mobile"}
LIVREES = {"livree", "partiellement_retournee", "retournee"}
STATUT_LIVRAISON = {"livree": "livree", "retournee": "livree", "partiellement_retournee": "livree",
                    "livraison_echouee": "echec_retour_expediteur", "expediee": "en_transit",
                    "en_preparation": "en_preparation"}
MILLIME = Decimal("0.0015")


def feries_autour(annee):
    """Les jours fériés de l'année, et ceux à date fixe de la suivante (retours demandés en janvier)."""
    if annee == 2026:
        feries = set(jours_feries(2026))
    else:
        with open(REFERENCE / "dim_calendrier.csv", encoding="utf-8-sig", newline="") as f:
            feries = {date.fromisoformat(x["date"][:10]) for x in csv.DictReader(f)
                      if x["est_jour_ferie"].strip().lower() in ("true", "1", "oui") and x["date"][:4] == str(annee)}
    return feries | {date(annee + 1, *map(int, x.split("-"))) for x in FERIES_FIXES}


def jour_ouvrable(d, n, feries):
    """Le n-ième jour ouvrable (lundi à vendredi, hors fériés) après d ; d est d'abord ramené à un jour ouvrable."""
    ouvrable = lambda x: x.weekday() < 5 and x not in feries
    while not ouvrable(d):
        d += timedelta(days=1)
    while n:
        d += timedelta(days=1)
        n -= ouvrable(d)
    return d


def segments_de_reference():
    with open(REFERENCE / "clients.csv", encoding="utf-8-sig", newline="") as f:
        return {x["client_id"]: x["segment_fidelite"] for x in csv.DictReader(f)}


class Verification:
    """Lit l'année une fois, puis passe chaque règle : {code: (libellé, lignes vues, identifiants en écart)}."""

    def __init__(self, annee):
        self.annee, self.resultats = annee, {}
        periode = (datetime(annee, 1, 1), datetime(annee, 12, 31, 23, 59, 59))
        lire = lambda modele, prefixe, *champs: list(
            modele.objects.filter(**{prefixe + "date_commande__range": periode}).values(*champs).iterator())
        self.cmd = {c["commande_id"]: c for c in lire(
            Commande, "", "commande_id", "client_id", "date_commande", "statut_commande", "mode_paiement",
            "sous_total_ttc", "remise_coupon_ttc", "frais_livraison_ttc", "montant_total_ttc", "coupon_id",
            "campagne_id", "entrepot_id", "nb_articles")}
        self.lignes = lire(LigneCommande, "commande__", "ligne_id", "commande_id", "produit_id", "taux_tva",
                           "prix_catalogue_ttc", "cout_achat_unitaire_ht")
        self.liv = {x["commande_id"]: x for x in lire(Livraison, "commande__", "commande_id", "statut_livraison",
                                                      "entrepot_id", "date_livraison_reelle")}
        self.pay = defaultdict(list)
        for x in lire(Paiement, "commande__", "commande_id", "num_tentative", "mode_paiement", "statut_paiement",
                      "montant_ttc", "date_paiement", "date_reversement"):
            self.pay[x["commande_id"]].append(x)
        self.retours = [x for x in lire(Remboursement, "commande__", "remboursement_id", "commande_id",
                                        "type_remboursement", "statut", "date_demande")
                        if x["type_remboursement"] == "retour" and x["statut"] != "refuse"]
        self.verifier()

    def noter(self, code, libelle, vues, ecarts):
        self.resultats[code] = (libelle, vues, sorted(set(ecarts)))

    def reussis(self, commande_id):
        return [x for x in self.pay.get(commande_id, ()) if x["statut_paiement"] in ("reussi", "encaisse")]

    def verifier(self):
        C = self.cmd
        self.noter("DQ-07", "Frais de livraison : 7 DT, offerts dès 150 DT après remise", len(C), [
            i for i, c in C.items()
            if c["frais_livraison_ttc"] != (7 if c["sous_total_ttc"] - c["remise_coupon_ttc"] < 150 else 0)])
        self.noter("DQ-08", "Remise entre 0 et le sous-total, nulle sans coupon", len(C), [
            i for i, c in C.items() if not 0 <= c["remise_coupon_ttc"] <= c["sous_total_ttc"]
            or (c["remise_coupon_ttc"] and not c["coupon_id"])])

        produits = {p["produit_id"]: p for p in Produit.objects.values(
            "produit_id", "taux_tva", "prix_catalogue_ttc_actuel", "cout_achat_unitaire_ht_actuel")}
        self.noter("DQ-09", "TVA de 7, 13 ou 19 %, égale à celle du produit", len(self.lignes), [
            x["ligne_id"] for x in self.lignes
            if x["taux_tva"] not in (7, 13, 19) or x["taux_tva"] != produits[x["produit_id"]]["taux_tva"]])

        # l'historique garde les périodes closes ; le prix en cours est dans la fiche du produit
        periodes = defaultdict(list)
        for p in PrixHistorique.objects.values_list("produit_id", "date_debut", "date_fin", "prix_catalogue_ttc",
                                                    "cout_achat_unitaire_ht"):
            periodes[p[0]].append(p[1:])

        def bon_prix(x):
            d, p = C[x["commande_id"]]["date_commande"].date(), produits[x["produit_id"]]
            closes = periodes[x["produit_id"]]
            valides = [(prix, cout) for debut, fin, prix, cout in closes if debut <= d <= fin]
            if not valides and all(fin < d for _, fin, _, _ in closes):
                valides = [(p["prix_catalogue_ttc_actuel"], p["cout_achat_unitaire_ht_actuel"])]
            return (x["prix_catalogue_ttc"], x["cout_achat_unitaire_ht"]) in valides
        self.noter("DQ-10", "Prix et coût de la ligne valides à la date de commande", len(self.lignes),
                   [x["ligne_id"] for x in self.lignes if not bon_prix(x)])

        inscrits = {i: (d, s) for i, d, s in Client.objects.values_list("client_id", "date_inscription", "segment_fidelite")}
        self.noter("DQ-11", "Inscription avant la commande", len(C),
                   [i for i, c in C.items() if inscrits[c["client_id"]][0] > c["date_commande"]])

        ecarts = []
        for i, c in C.items():
            attendu, liv = STATUT_LIVRAISON.get(c["statut_commande"]), self.liv.get(i)
            if (attendu is None) != (liv is None) or (liv and (liv["statut_livraison"] != attendu
                                                              or liv["entrepot_id"] != c["entrepot_id"])):
                ecarts.append(i)
        self.noter("DQ-13", "Statuts de la commande et de la livraison cohérents", len(C), ecarts)

        self.noter("DQ-14", "Un paiement réussi au plus, égal au total", len(C), [
            i for i, c in C.items() if len(self.reussis(i)) > 1
            or any(abs(x["montant_ttc"] - c["montant_total_ttc"]) > MILLIME for x in self.reussis(i))])
        self.noter("DQ-15", "Commande livrée ou payée d'avance : un paiement réussi", len(C), [
            i for i, c in C.items() if not self.reussis(i) and (
                (c["statut_commande"] in LIVREES and c["mode_paiement"] != "virement")
                or (c["mode_paiement"] in PREPAYES and c["statut_commande"] != "paiement_echoue"))])
        refusees = [i for i, c in C.items() if c["statut_commande"] == "paiement_echoue"]
        self.noter("DQ-16", "Paiement échoué : ni réussite, ni livraison, 3 essais au plus", len(refusees),
                   [i for i in refusees if self.reussis(i) or i in self.liv or not 1 <= len(self.pay.get(i, ())) <= 3])

        a_la_livraison = [(i, x) for i in C for x in self.reussis(i) if x["mode_paiement"] == "paiement_a_la_livraison"]
        self.noter("DQ-17", "Paiement à la livraison : encaissé à la livraison, reversé ensuite", len(a_la_livraison), [
            i for i, x in a_la_livraison if self.liv.get(i) is None or self.liv[i]["date_livraison_reelle"] is None
            or x["date_paiement"].date() != self.liv[i]["date_livraison_reelle"].date()
            or (x["date_reversement"] and x["date_reversement"] < x["date_paiement"].date())])

        feries, ecarts = feries_autour(self.annee), []
        for r in self.retours:
            livree = (self.liv.get(r["commande_id"]) or {}).get("date_livraison_reelle")
            if livree is None or r["date_demande"].date() > jour_ouvrable(livree.date(), 10, feries):
                ecarts.append(r["remboursement_id"])
        self.noter("DQ-18", "Retour accepté demandé dans les 10 jours ouvrables", len(self.retours), ecarts)

        sorties = dict(MouvementStock.objects.filter(type_mouvement="vente").values_list("reference_id")
                       .annotate(q=Sum("quantite")).values_list("reference_id", "q"))
        self.noter("DQ-23", "Sorties de stock égales aux articles des commandes servies", len(C), [
            i for i, c in C.items() if -sorties.get(i, 0) != (
                c["nb_articles"] if c["entrepot_id"] and c["statut_commande"] != "paiement_echoue" else 0)])

        campagnes = {i: (a, b) for i, a, b in Campagne.objects.values_list("campagne_id", "date_debut", "date_fin")}
        venues = {i: c for i, c in C.items() if c["campagne_id"]}
        self.noter("DQ-27", "Campagne en cours le jour de la commande", len(venues), [
            i for i, c in venues.items()
            if not campagnes[c["campagne_id"]][0] <= c["date_commande"].date() <= campagnes[c["campagne_id"]][1]])

        # l'ordre des commandes de chaque client, toutes années confondues
        premieres, reussie, vues, bienvenue = {}, set(), set(), set()
        doublons = []
        for i, cl, statut, marque, coupon in (Commande.objects.order_by("date_commande", "commande_id").values_list(
                "commande_id", "client_id", "statut_commande", "est_premiere_commande", "coupon_id").iterator()):
            historique = i <= DERNIERE_COMMANDE_HISTORIQUE
            premieres[i] = (marque, cl not in (vues if historique else reussie))
            vues.add(cl)
            if statut != "paiement_echoue":
                reussie.add(cl)
                if coupon == "BIENVENUE10":
                    if cl in bienvenue:
                        doublons.append(i)
                    bienvenue.add(cl)
        self.noter("DQ-32", "Première commande bien marquée", len(C),
                   [i for i in C if premieres[i][0] != premieres[i][1]])

        coupons = {x["code_coupon"]: x for x in Coupon.objects.values(
            "code_coupon", "date_debut", "date_fin", "montant_min_ttc", "reserve_premiere_commande")}
        avec = {i: c for i, c in C.items() if c["coupon_id"]}

        def coupon_faux(i, c):
            k, d = coupons[c["coupon_id"]], c["date_commande"].date()
            return (d < k["date_debut"] or (k["date_fin"] and d > k["date_fin"]) or c["sous_total_ttc"] < k["montant_min_ttc"]
                    or (k["reserve_premiere_commande"] and not premieres[i][0]))
        self.noter("DQ-28", "Coupon valable : dates, minimum, première commande", len(avec),
                   [i for i, c in avec.items() if coupon_faux(i, c)] + [i for i in doublons if i in C])

        reference = segments_de_reference()
        self.noter("DQ-31", "Segment CRM figé au 31/12/2025", len(inscrits),
                   [i for i, (_, s) in inscrits.items() if s != reference.get(i, "aucun")])


class Command(BaseCommand):
    help = "Vérifie les 16 règles métier sans contrôle automatique, sur une année (lecture seule)."

    def add_arguments(self, parser):
        parser.add_argument("--annee", type=int, default=2026)

    def handle(self, *args, **o):
        self.stdout.write(f"Base : {nom_base()} · année {o['annee']}")
        v = Verification(o["annee"])
        if not v.cmd:
            raise CommandError(f"Aucune commande en {o['annee']}.")
        faux = 0
        for code, (libelle, vues, ecarts) in sorted(v.resultats.items()):
            faux += bool(ecarts)
            self.stdout.write(f"{code}  {'ÉCART   ' if ecarts else 'Conforme'}  {vues:7d} vues  {len(ecarts):5d} écart(s)  {libelle}"
                              + (f"  [{', '.join(ecarts[:5])}{'…' if len(ecarts) > 5 else ''}]" if ecarts else ""))
        self.stdout.write(f"=== {len(v.resultats) - faux} règles conformes sur {len(v.resultats)}")
        if faux:
            raise CommandError(f"{faux} règle(s) en écart.")
