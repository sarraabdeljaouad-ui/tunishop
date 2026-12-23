"""
Ce que le back-office lit et fait dans la base des actions, en plus des opérations métier
existantes (logistique, achats, stocks, marketing).

Lecture : etat_commande() relit l'état réel de la commande dans la base des actions (le DWH n'a que la dernière
nuit, et pas la base d'essai) et dit quelles actions sont possibles.
Écriture : changer_transporteur, creer_produit, modifier_produit, creer_fournisseur, inviter_utilisateur.
Toutes ces fonctions sont appelées par backoffice.journal.executer (droit, transaction, journal).
Une règle non respectée lève ActionImpossible : un refus, rien n'est écrit.
"""
import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Sum

from boutique.commande import cout_transport
from catalogue.models import Categorie, PrixHistorique, Produit
from commandes.models import Commande
from logistique.models import Livraison
from logistique.operations import MODES_EN_LIGNE
from referentiel.models import Fournisseur, Transporteur
from sav.models import Remboursement
from stocks.models import MouvementStock


class ActionImpossible(Exception):
    """La demande ne respecte pas une règle : rien n'est écrit, le refus est journalisé."""


def _suivant(modele, champ, defaut_prefixe, defaut_largeur):
    """Identifiant suivant au format du jeu de données (PRD0597 après PRD0596), d'après le plus grand existant."""
    dernier = modele.objects.aggregate(m=Max(champ))["m"]
    m = re.fullmatch(r"([A-Z]+)(\d+)", dernier or "")
    if not m:
        return f"{defaut_prefixe}{1:0{defaut_largeur}d}"
    prefixe, chiffres = m.groups()
    return f"{prefixe}{int(chiffres) + 1:0{len(chiffres)}d}"


def _decimal(x, nom, minimum=Decimal("0")):
    try:
        d = Decimal(str(x)).quantize(Decimal("0.001"))
    except Exception:                                          # noqa: BLE001
        raise ActionImpossible(f"{nom} : nombre attendu.")
    if d < minimum:
        raise ActionImpossible(f"{nom} : {minimum} au moins.")
    return d


# ---------------------------------------------------------------- commande : état réel et actions possibles
def etat_commande(commande_id):
    """Dictionnaire simple (pas d'objet Django), ou None si la commande n'est pas dans la base des actions."""
    c = (Commande.objects.select_related("client", "gouvernorat_livraison").filter(commande_id=commande_id).first())
    if c is None:
        return None
    liv = Livraison.objects.select_related("transporteur", "entrepot").filter(commande=c).first()
    rembs = list(Remboursement.objects.filter(commande=c).order_by("date_demande", "remboursement_id"))
    rendu = {}
    for r in rembs:
        if r.type_remboursement == "retour" and r.statut != "refuse":
            rendu[r.ligne_id] = rendu.get(r.ligne_id, 0) + (r.quantite or 0)
    lignes = [{"ligne_id": l.ligne_id, "produit_id": l.produit_id, "nom_produit": l.produit.nom_produit,
               "quantite": l.quantite, "prix_unitaire_ttc": l.prix_unitaire_ttc, "taille": l.taille,
               "retournable": l.quantite - rendu.get(l.ligne_id, 0)}
              for l in c.lignes.select_related("produit").order_by("num_ligne")]
    paiements = list(c.paiements.order_by("num_tentative"))
    colis_revenu = MouvementStock.objects.filter(reference_id=c.commande_id,
                                                 type_mouvement="retour_echec_livraison").exists()
    e = {
        "commande_id": c.commande_id, "statut": c.statut_commande, "date_commande": c.date_commande,
        "client": f"{c.client.prenom} {c.client.nom}", "client_id": c.client_id,
        "ville": c.ville_livraison, "gouvernorat": c.gouvernorat_livraison.gouvernorat,
        "adresse": f"{c.adresse.ligne_adresse}, {c.adresse.ville}" if c.adresse_id else None,   # sans téléphone
        "mode_paiement": c.mode_paiement, "montant_total_ttc": c.montant_total_ttc,
        "sous_total_ttc": c.sous_total_ttc, "remise_coupon_ttc": c.remise_coupon_ttc,
        "frais_livraison_ttc": c.frais_livraison_ttc,
        "livraison": None if liv is None else {
            "livraison_id": liv.livraison_id, "statut": liv.statut_livraison,
            "transporteur_id": liv.transporteur_id, "transporteur": liv.transporteur.nom_transporteur,
            "entrepot": liv.entrepot.nom_entrepot, "date_expedition": liv.date_expedition,
            "date_prevue": liv.date_livraison_prevue, "date_livraison": liv.date_livraison_reelle,
            "tentatives": liv.nb_tentatives, "poids_kg": liv.poids_kg, "cout_transport_ht": liv.cout_transport_ht},
        "lignes": lignes,
        "remboursements": [{"remboursement_id": r.remboursement_id, "type": r.type_remboursement, "motif": r.motif,
                            "ligne_id": r.ligne_id, "quantite": r.quantite, "montant_ttc": r.montant_rembourse_ttc,
                            "statut": r.statut, "recu": r.date_reception_retour is not None}
                           for r in rembs],
        "paiement_reussi": any(p.statut_paiement == "reussi" for p in paiements),
        "encaisse_a_reverser": any(p.statut_paiement == "encaisse" and p.date_reversement is None for p in paiements),
        "colis_revenu": colis_revenu,
    }
    e["actions"] = actions_possibles(e)
    return e


def actions_possibles(e):
    s, liv = e["statut"], e["livraison"]
    a = []
    if s == "en_preparation" and liv:
        a += ["expedier", "changer_transporteur"]
    if s == "expediee":
        a += ["livrer", "echouer"]
    if s == "livraison_echouee" and not e["colis_revenu"]:
        a.append("colis_retourne")
    if s in ("livree", "partiellement_retournee") and any(l["retournable"] > 0 for l in e["lignes"]):
        a.append("demander_retour")
    if any(r["type"] == "retour" and not r["recu"] and r["statut"] == "en_cours" for r in e["remboursements"]):
        a.append("recevoir_retour")
    if any(r["statut"] == "en_cours" and (r["type"] != "retour" or r["recu"]) for r in e["remboursements"]):
        a.append("rembourser")
    if s in ("livree", "partiellement_retournee", "retournee"):
        a.append("geste_commercial")
    if e["mode_paiement"] == "virement" and s in ("livree", "partiellement_retournee") and not e["paiement_reussi"]:
        a.append("recevoir_virement")
    if e["encaisse_a_reverser"]:
        a.append("reverser_encaissement")
    return a


def exiger(commande_id, action):
    """Refus clair si la commande est absente de la base ou si l'action ne correspond pas à son état."""
    e = etat_commande(commande_id)
    if e is None:
        raise ActionImpossible(f"{commande_id} n'existe pas dans cette base.")
    if action not in e["actions"]:
        raise ActionImpossible(f"{commande_id} est « {e['statut']} » : action « {action} » impossible.")
    return e


@transaction.atomic
def changer_transporteur(commande_id, transporteur_id):
    """Avant l'expédition seulement. Le coût de transport HT est recalculé ; les frais payés par le client restent."""
    exiger(commande_id, "changer_transporteur")
    liv = Livraison.objects.select_for_update().select_related("gouvernorat_destination", "transporteur") \
        .get(commande_id=commande_id)
    t = Transporteur.objects.filter(transporteur_id=transporteur_id).first()
    if t is None:
        raise ActionImpossible(f"Transporteur {transporteur_id} inconnu.")
    if t.transporteur_id == liv.transporteur_id:
        raise ActionImpossible(f"{commande_id} part déjà avec {t.nom_transporteur}.")
    avant = {"transporteur": liv.transporteur.nom_transporteur, "cout_transport_ht": liv.cout_transport_ht}
    liv.transporteur = t
    liv.cout_transport_ht = cout_transport(t, liv.gouvernorat_destination, liv.poids_kg)
    liv.save(update_fields=["transporteur", "cout_transport_ht"])
    return {"avant": avant, "transporteur": t.nom_transporteur, "cout_transport_ht": liv.cout_transport_ht}


# ---------------------------------------------------------------- catalogue
@transaction.atomic
def creer_produit(nom, sku, categorie_id, marque, fournisseur_id, prix_ttc, cout_ht, poids_kg, lancement):
    nom, sku, marque = (nom or "").strip(), (sku or "").strip().upper(), (marque or "").strip()
    if not nom or not sku or not marque:
        raise ActionImpossible("Nom, SKU et marque sont obligatoires.")
    if Produit.objects.filter(sku=sku).exists():
        raise ActionImpossible(f"Le SKU {sku} existe déjà.")
    cat = Categorie.objects.filter(categorie_id=categorie_id).first()
    if cat is None:
        raise ActionImpossible("Catégorie inconnue.")
    if not Fournisseur.objects.filter(fournisseur_id=fournisseur_id).exists():
        raise ActionImpossible("Fournisseur inconnu.")
    prix, cout = _decimal(prix_ttc, "Prix TTC", Decimal("0.001")), _decimal(cout_ht, "Coût HT", Decimal("0.001"))
    if cout * (1 + Decimal(cat.taux_tva) / 100) >= prix:
        raise ActionImpossible("Le prix TTC ne couvre pas le coût d'achat TTC : marge négative.")
    p = Produit.objects.create(
        produit_id=_suivant(Produit, "produit_id", "PRD", 4), sku=sku, nom_produit=nom[:120], categorie=cat,
        marque=marque[:50], fournisseur_id=fournisseur_id, prix_catalogue_ttc_actuel=prix,
        cout_achat_unitaire_ht_actuel=cout, taux_tva=cat.taux_tva,
        poids_kg=_decimal(poids_kg, "Poids", Decimal("0.001")), date_lancement=lancement, date_arret=None,
        statut_produit="actif")
    return {"produit_id": p.produit_id, "sku": sku, "prix_ttc": prix, "cout_ht": cout}


@transaction.atomic
def modifier_produit(produit_id, prix_ttc, cout_ht, statut, jour):
    """
    Convention du jeu de données (vérifiée le 20/12/2026 sur TuniShop_OLTP_TEST) : prix_historique ne garde que des
    périodes closes, toutes avec est_prix_actuel = 0 ; le prix en cours vit dans produit (colonnes *_actuel).
    Un changement de prix ou de coût ajoute donc la période de l'ancien prix, du lendemain de la dernière
    période (ou du lancement) jusqu'à la veille, puis met à jour produit. Statut « arrete » : date d'arrêt = jour.
    """
    p = Produit.objects.select_for_update().filter(produit_id=produit_id).first()
    if p is None:
        raise ActionImpossible(f"{produit_id} n'existe pas dans cette base.")
    if statut not in ("actif", "arrete"):
        raise ActionImpossible("Statut : actif ou arrete.")
    prix, cout = _decimal(prix_ttc, "Prix TTC", Decimal("0.001")), _decimal(cout_ht, "Coût HT", Decimal("0.001"))
    avant = {"prix_ttc": p.prix_catalogue_ttc_actuel, "cout_ht": p.cout_achat_unitaire_ht_actuel,
             "statut": p.statut_produit}
    change_prix = (prix, cout) != (p.prix_catalogue_ttc_actuel, p.cout_achat_unitaire_ht_actuel)
    if not change_prix and statut == p.statut_produit:
        raise ActionImpossible("Rien à modifier.")
    periode = None
    if change_prix:
        if cout * (1 + Decimal(p.taux_tva) / 100) >= prix:
            raise ActionImpossible("Le prix TTC ne couvre pas le coût d'achat TTC : marge négative.")
        derniere = PrixHistorique.objects.filter(produit=p).aggregate(m=Max("date_fin"))["m"]
        debut = derniere + timedelta(days=1) if derniere else p.date_lancement
        fin = jour - timedelta(days=1)
        if debut > fin:
            raise ActionImpossible("Le prix a déjà changé aujourd'hui : un seul changement par jour.")
        h = PrixHistorique.objects.create(prix_id=_suivant(PrixHistorique, "prix_id", "PRX", 5), produit=p,
                                          date_debut=debut, date_fin=fin,
                                          prix_catalogue_ttc=p.prix_catalogue_ttc_actuel,
                                          cout_achat_unitaire_ht=p.cout_achat_unitaire_ht_actuel,
                                          est_prix_actuel=False)
        periode = {"prix_id": h.prix_id, "du": debut, "au": fin}
        p.prix_catalogue_ttc_actuel, p.cout_achat_unitaire_ht_actuel = prix, cout
    p.statut_produit = statut
    p.date_arret = jour if statut == "arrete" else None
    p.save(update_fields=["prix_catalogue_ttc_actuel", "cout_achat_unitaire_ht_actuel", "statut_produit",
                          "date_arret"])
    return {"avant": avant, "prix_ttc": prix, "cout_ht": cout, "statut": statut, "periode_close": periode}


@transaction.atomic
def creer_fournisseur(nom, pays, delai_j, conditions, fiabilite, email):
    """L'e-mail de contact est enregistré, mais jamais renvoyé ni journalisé (masquage)."""
    nom, pays, email = (nom or "").strip(), (pays or "").strip(), (email or "").strip()
    if not nom or not pays or "@" not in email:
        raise ActionImpossible("Nom, pays et e-mail de contact valide sont obligatoires.")
    if Fournisseur.objects.filter(nom_fournisseur__iexact=nom).exists():
        raise ActionImpossible(f"Le fournisseur {nom} existe déjà.")
    fiab = Decimal(str(fiabilite)).quantize(Decimal("0.0001"))
    if not Decimal("0") < fiab <= Decimal("1"):
        raise ActionImpossible("Fiabilité annoncée : entre 0 et 1.")
    if int(delai_j) < 1:
        raise ActionImpossible("Délai : 1 jour au moins.")
    f = Fournisseur.objects.create(fournisseur_id=_suivant(Fournisseur, "fournisseur_id", "FRN", 3),
                                   nom_fournisseur=nom[:60], pays=pays[:30], delai_appro_moyen_j=int(delai_j),
                                   conditions_paiement=(conditions or "")[:50], fiabilite_livraison=fiab,
                                   email_contact=email[:80])
    return {"fournisseur_id": f.fournisseur_id, "nom": f.nom_fournisseur, "email_contact": "masqué"}


# ---------------------------------------------------------------- stocks et achats
def stock_actuel(produit_id, entrepot_id):
    return (MouvementStock.objects.filter(produit_id=produit_id, entrepot_id=entrepot_id)
            .aggregate(q=Sum("quantite"))["q"] or 0)


def commande_achat(fournisseur_id, entrepot_id, quantites, moment):
    """
    Bon de commande au coût d'achat actuel ; livraison prévue = date + délai moyen du fournisseur.
    quantites : {produit_id: quantité}. Un produit d'un autre fournisseur est refusé.
    """
    from achats.operations import passer_commande

    f = Fournisseur.objects.filter(fournisseur_id=fournisseur_id).first()
    if f is None:
        raise ActionImpossible(f"Fournisseur {fournisseur_id} inconnu.")
    quantites = {k: int(v) for k, v in quantites.items() if v and int(v) > 0}
    produits = {p.produit_id: p for p in Produit.objects.filter(produit_id__in=list(quantites))}
    absents = sorted(set(quantites) - set(produits))
    if absents:
        raise ActionImpossible(f"Produits inconnus : {', '.join(absents)}.")
    autres = sorted(pid for pid, p in produits.items() if p.fournisseur_id != fournisseur_id)
    if autres:
        raise ActionImpossible(f"Produits d'un autre fournisseur : {', '.join(autres)}.")
    lignes = [(pid, q, produits[pid].cout_achat_unitaire_ht_actuel) for pid, q in sorted(quantites.items())]
    cf = passer_commande(fournisseur_id, entrepot_id, lignes, moment,
                         moment.date() + timedelta(days=int(f.delai_appro_moyen_j)))
    return {"commande_fournisseur_id": cf.commande_fournisseur_id, "lignes": len(lignes),
            "unites": sum(q for _, q, _ in lignes), "montant_ht": cf.montant_total_ht,
            "livraison_prevue": cf.date_livraison_prevue}


def commandes_achat_en_cours():
    from achats.models import CommandeFournisseur

    return [{"commande_fournisseur_id": c.commande_fournisseur_id, "fournisseur": c.fournisseur.nom_fournisseur,
             "entrepot": c.entrepot.nom_entrepot, "date_commande": c.date_commande,
             "livraison_prevue": c.date_livraison_prevue, "montant_ht": c.montant_total_ht,
             "lignes": [{"ligne_cf_id": l.ligne_cf_id, "produit_id": l.produit_id,
                         "nom_produit": l.produit.nom_produit, "quantite": l.quantite_commandee}
                        for l in c.lignes.select_related("produit").order_by("ligne_cf_id")]}
            for c in CommandeFournisseur.objects.filter(statut="en_cours")
            .select_related("fournisseur", "entrepot").order_by("date_livraison_prevue", "commande_fournisseur_id")]


def inventaire(produit_id, entrepot_id, compte, motif, moment):
    """Stock compté : l'écart avec le stock des mouvements devient un ajustement d'inventaire."""
    from stocks.operations import ajuster

    p = Produit.objects.filter(produit_id=produit_id).first()
    if p is None:
        raise ActionImpossible(f"{produit_id} n'existe pas dans cette base.")
    if int(compte) < 0:
        raise ActionImpossible("Un stock compté n'est pas négatif.")
    avant = stock_actuel(produit_id, entrepot_id)
    ecart = int(compte) - avant
    if ecart == 0:
        raise ActionImpossible(f"Le stock compté ({compte}) égale déjà le stock des mouvements : rien à ajuster.")
    reference = ("INV " + (motif or "").strip())[:20]
    m = ajuster(produit_id, entrepot_id, ecart, moment, reference, p.cout_achat_unitaire_ht_actuel)
    return {"mouvement_id": m.mouvement_id, "stock_avant": avant, "stock_compte": int(compte), "ecart": ecart}


# ---------------------------------------------------------------- administration
@transaction.atomic
def inviter_utilisateur(nom_utilisateur, role, mot_de_passe):
    """Compte du back-office dans un rôle. Le mot de passe provisoire n'est ni renvoyé ni journalisé."""
    from django.contrib.auth import get_user_model
    from django.contrib.auth.models import Group

    nom = (nom_utilisateur or "").strip()
    if not re.fullmatch(r"[\w.@+-]{3,150}", nom):
        raise ActionImpossible("Nom d'utilisateur : 3 caractères au moins, lettres, chiffres, . @ + - _.")
    U = get_user_model()
    if U.objects.filter(username__iexact=nom).exists():
        raise ActionImpossible(f"Le compte {nom} existe déjà.")
    groupe = Group.objects.filter(name=role).first()
    if groupe is None:
        raise ActionImpossible(f"Rôle « {role} » absent : lancer manage.py creer_roles.")
    u = U.objects.create_user(nom, password=mot_de_passe)
    u.groups.add(groupe)
    return {"utilisateur": nom, "role": role, "mot_de_passe": "provisoire, non journalisé"}


def modes_en_ligne():
    return MODES_EN_LIGNE


# ---------------------------------------------------------------- clôture du mois
PREMIER_MOIS_CLOTURABLE = date(2026, 1, 1)    # 2023 à 2025 : historique du jeu de données, clos d'office
STATUTS_CA_RECONNU = ("livree", "partiellement_retournee", "retournee")   # comme est_ca_reconnu du DWH


def _premier(d):
    return date(d.year, d.month, 1)


def _suivant_mois(d):
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def _fin_mois(premier):
    return _suivant_mois(premier) - timedelta(days=1)


def releve_mois(premier):
    """Les chiffres du mois, calculés dans la base des actions. Montants en texte (JSON exact)."""
    from achats.models import CommandeFournisseur
    from marketing.models import DepenseMarketing
    from stocks.models import InventaireMensuel

    fin = _fin_mois(premier)
    debut_dt, fin_dt = datetime.combine(premier, time.min), datetime.combine(fin, time.max)
    cmd = Commande.objects.filter(date_commande__range=(debut_dt, fin_dt))
    reconnues = cmd.filter(statut_commande__in=STATUTS_CA_RECONNU)
    somme = lambda qs, champ: qs.aggregate(s=Sum(champ))["s"] or Decimal("0")
    r = {
        "commandes": cmd.count(),
        "commandes_reconnues": reconnues.count(),
        "ca_reconnu_ttc": somme(reconnues, "montant_total_ttc"),
        "rembourse_ttc": somme(Remboursement.objects.filter(statut="rembourse",
                                                            date_remboursement__range=(debut_dt, fin_dt)),
                               "montant_rembourse_ttc"),
        "achats_ht": somme(CommandeFournisseur.objects.filter(date_commande__range=(debut_dt, fin_dt)),
                           "montant_total_ht"),
        "depenses_marketing_ht": somme(DepenseMarketing.objects.filter(date__range=(premier, fin)), "depense_ht"),
        "valeur_stock_fin_ht": somme(InventaireMensuel.objects.filter(date_inventaire=fin), "valeur_stock_ht"),
    }
    return {k: (str(v.quantize(Decimal("0.001"))) if isinstance(v, Decimal) else v) for k, v in r.items()}


def mois_clos(d):
    """Vrai si le mois de d est clos (ou d'avant 2026 : historique clos d'office)."""
    from .models import ClotureMois
    p = _premier(d)
    return p < PREMIER_MOIS_CLOTURABLE or ClotureMois.objects.filter(mois=p).exists()


def etat_clotures(aujourdhui):
    """Un état par mois de 2026 terminé : clos (relevé figé + écarts) ou ouvert, et le prochain à clore."""
    import json
    from .models import ClotureMois

    figes = {c.mois: c for c in ClotureMois.objects.all()}
    lignes, p, prochain = [], PREMIER_MOIS_CLOTURABLE, None
    while _fin_mois(p) < aujourdhui:
        c = figes.get(p)
        actuel = releve_mois(p)
        if c:
            fige = json.loads(c.releve)
            ecarts = {k: str(Decimal(str(actuel[k])) - Decimal(str(v))) for k, v in fige.items()
                      if k in actuel and Decimal(str(actuel[k])) != Decimal(str(v))}
            lignes.append({"mois": p, "statut": "clos", "cloture_le": c.cloture_le, "par": c.nom_utilisateur,
                           "releve": fige, "actuel": actuel, "ecarts": ecarts})
        else:
            prochain = prochain or p
            lignes.append({"mois": p, "statut": "ouvert", "releve": None, "actuel": actuel, "ecarts": {}})
        p = _suivant_mois(p)
    return {"mois": lignes, "prochain": prochain}


@transaction.atomic
def cloturer_mois(premier, aujourdhui, moment, nom_utilisateur, base):
    """Mois terminé, précédent clos, photo du stock (prise si absente), relevé figé. Pas de réouverture."""
    import json
    from stocks.models import InventaireMensuel
    from stocks.operations import photographier
    from .models import ClotureMois

    premier = _premier(premier)
    if premier < PREMIER_MOIS_CLOTURABLE:
        raise ActionImpossible("Avant 2026 : historique du dataset, clos d'office.")
    if _fin_mois(premier) >= aujourdhui:
        raise ActionImpossible(f"{premier:%m/%Y} n'est pas terminé : clôture possible à partir du "
                               f"{_suivant_mois(premier):%d/%m/%Y}.")
    if ClotureMois.objects.filter(mois=premier).exists():
        raise ActionImpossible(f"{premier:%m/%Y} est déjà clos.")
    precedent = _premier(premier - timedelta(days=1))
    if precedent >= PREMIER_MOIS_CLOTURABLE and not ClotureMois.objects.filter(mois=precedent).exists():
        raise ActionImpossible(f"Clôturer d'abord {precedent:%m/%Y} : les mois se clôturent dans l'ordre.")
    fin = _fin_mois(premier)
    photo = not InventaireMensuel.objects.filter(date_inventaire=fin).exists()
    if photo:
        photographier(fin)
    releve = releve_mois(premier)
    ClotureMois.objects.create(mois=premier, cloture_le=moment, nom_utilisateur=nom_utilisateur, base=base,
                               photo_stock_prise=photo, releve=json.dumps(releve, ensure_ascii=False))
    return {"mois": f"{premier:%m/%Y}", "photo_stock_prise": photo, "releve": releve}


# ================================================================ demandes au service client
def demandes(commande_id=None, client_id=None):
    """Demandes d'une commande ou d'un client, les plus récentes d'abord (lues dans la base des actions)."""
    from sav.models import DemandeClient
    q = DemandeClient.objects.all()
    if commande_id:
        q = q.filter(commande_id=commande_id)
    if client_id:
        q = q.filter(client_id=client_id)
    motifs = dict(DemandeClient.MOTIFS)
    statuts = dict(DemandeClient.STATUTS)
    return [{"demande_id": d.demande_id, "commande_id": d.commande_id, "client_id": d.client_id,
             "motif": motifs.get(d.motif, d.motif), "message": d.message, "statut": d.statut,
             "libelle_statut": statuts.get(d.statut, d.statut), "date_demande": d.date_demande,
             "reponse": d.reponse, "date_reponse": d.date_reponse, "nom_repondant": d.nom_repondant}
            for d in q.order_by("-date_demande")]
