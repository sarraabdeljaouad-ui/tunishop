"""
Les parcours d'achat de la simulation.

Ce qui est mesuré dans le jeu de données (commandes 2025, du 01/01 au 10/12) :
- le choix des produits : leurs ventes de 2025, séparément pour les particuliers et
  les professionnels (2024 et 2025 pour les professionnels, trop peu nombreux sinon) ;
- le nombre de lignes et les quantités, par type de client ;
- le mode de paiement, par type de client et par région ;
- le transporteur, par région de livraison.

- le coupon BIENVENUE10 : 38,9 % des premières commandes qui y ont droit (50 DT au moins).

Ce qui vient du générateur (gen_part1.py et gen_part2.py) :
- le poids saisonnier des catégories (rentrée, Ramadan, Black Friday...) ;
- le paiement en ligne : 88 % de réussite par essai, 70 % de chances de réessayer
  après un refus, 3 essais au plus.

Ce qui est une hypothèse, sans donnée dans le jeu de données :
- l'entrée dans la boutique : la moitié par le rayon, l'autre par la recherche ;
- les paniers abandonnés : un par commande, quittés
  au panier (60 %), au début de la commande (25 %) ou à l'écran de paiement (15 %) ;
- la taille d'un article de mode : au hasard parmi les tailles proposées.
"""
from collections import Counter, defaultdict
from datetime import date

from boutique.commande import choisir_entrepot, stock_par_entrepot
from boutique.fiche import TAILLES
from boutique.indicateurs import stock_par_produit
from boutique.models import LignePanier, Panier
from boutique.panier import quantite_max
from boutique.rayons import liste_rayons
from catalogue.models import Produit
from clients.models import Adresse, Client
from commandes.models import Commande, LigneCommande, Paiement
from logistique.models import Livraison

# Poids saisonnier des catégories, repris du générateur (CATS, 12e champ)
SAISON = {
    "CAT01": {"bf": 2.2, "fin_annee": 1.3}, "CAT02": {"bf": 1.6}, "CAT03": {"bf": 2.0, "rentree": 1.7},
    "CAT04": {"bf": 1.8, "fin_annee": 1.4}, "CAT05": {"bf": 2.2}, "CAT06": {"ramadan": 1.4, "pre_adha": 1.6, "bf": 1.6},
    "CAT07": {"pre_adha": 1.5, "bf": 1.7}, "CAT08": {"ete": 2.8}, "CAT09": {"soldes": 1.7, "pre_fitr": 2.3},
    "CAT10": {"soldes": 1.6, "pre_fitr": 2.1}, "CAT11": {"soldes": 1.6, "pre_fitr": 2.0, "rentree": 1.3},
    "CAT12": {"fin_annee": 1.6, "pre_fitr": 1.4, "ete": 1.2}, "CAT14": {"ramadan": 1.7, "pre_adha": 1.4},
    "CAT15": {"soldes": 1.3, "pre_fitr": 1.3}, "CAT16": {"ramadan": 2.3, "pre_fitr": 1.4},
    "CAT17": {"pre_fitr": 1.7, "fin_annee": 1.4, "rentree": 1.2}, "CAT18": {"ete": 1.5}, "CAT19": {"rentree": 4.0},
}
LISSAGE = 0.1                # poids ajouté à chaque produit (un produit sans vente reste possible)
REUSSITE_PAIEMENT = 0.88
REESSAI_APRES_REFUS = 0.70
ESSAIS_MAX = 3
# 2025 : BIENVENUE10 sur 1 193 des 3 065 premières commandes de particuliers d'au moins 50 DT (38,9 %).
# La règle de l'historique s'applique quand aucun code de campagne n'est passé : 40 % (gen_part2.py).
COUPON_BIENVENUE, PART_BIENVENUE = "BIENVENUE10", 0.40
ENTREE_PAR_RAYON = 0.5
ABANDON_ETAPES = [("panier", 0.60), ("debut_commande", 0.25), ("paiement", 0.15)]

CODES_ERREUR = [c for c, _ in Paiement.CODES_ERREUR]

ANNEE_REFERENCE = 2025
FIN_REFERENCE = date(2025, 12, 11)          # les tirages gardent la référence de la première partie de l'année


def _trie(compteur):
    return sorted(compteur.items())


class Catalogue:
    """Tout ce que les parcours tirent au sort, lu une fois au lancement."""

    def __init__(self):
        debut = date(ANNEE_REFERENCE, 1, 1)
        slugs = {r["nom"]: r["slug"] for r in liste_rayons()}
        self.produits = {}
        for p in Produit.objects.filter(statut_produit=Produit.Statut.ACTIF).select_related("categorie"):
            tailles = TAILLES.get(p.categorie.sous_categorie)
            self.produits[p.produit_id] = {
                "categorie": p.categorie_id, "sous_categorie": p.categorie.sous_categorie,
                "rayon": slugs.get(p.categorie.categorie), "mot": p.nom_produit.split()[0],
                "tailles": tailles[1] if tailles else None,
            }
        ventes = {"particulier": Counter(), "professionnel": Counter()}
        self.quantites = defaultdict(list)          # (type, produit) -> quantités vendues
        self.quantites_sc = defaultdict(list)       # (type, sous-catégorie) -> quantités vendues
        lignes = LigneCommande.objects.filter(
            commande__date_commande__gte=date(ANNEE_REFERENCE - 1, 1, 1), commande__date_commande__lt=FIN_REFERENCE
        ).values_list("produit_id", "quantite", "commande__client__type_client", "commande__date_commande",
                      "produit__categorie__sous_categorie")
        for pid, q, t, d, sc in lignes:
            if t == "particulier" and d.date() < debut:
                continue                              # 2024 : professionnels seulement
            ventes[t][pid] += 1
            self.quantites[(t, pid)].append(q)
            self.quantites_sc[(t, sc)].append(q)
        ids = sorted(self.produits)
        # LISSAGE : un produit sans vente en 2025 garde une petite chance d'être choisi
        self.ventes = {t: [(pid, ventes[t][pid] + LISSAGE) for pid in ids] for t in ventes}

        cmd = Commande.objects.filter(date_commande__gte=debut, date_commande__lt=FIN_REFERENCE)
        self.nb_lignes = {t: _trie(Counter(cmd.filter(client__type_client=t).values_list("nb_lignes", flat=True)))
                          for t in ("particulier", "professionnel")}
        modes = defaultdict(Counter)
        for t, region, m in cmd.values_list("client__type_client", "gouvernorat_livraison__region", "mode_paiement"):
            modes[(t, region) if t == "particulier" else (t, None)][m] += 1
        self.modes = {k: _trie(v) for k, v in modes.items()}
        transp = defaultdict(Counter)
        for region, tr in Livraison.objects.filter(commande__in=cmd).values_list(
                "gouvernorat_destination__region", "transporteur_id"):
            transp[region][tr] += 1
        self.transporteurs = {k: _trie(v) for k, v in transp.items()}

    # ------------------------------------------------------------------ tirages
    def panier(self, rng, type_client, tags, stock):
        """Les lignes d'un panier : [(produit, quantité, taille)], selon 2025 et la saison du jour."""
        n_lignes = _tirer(rng, self.nb_lignes.get(type_client) or [(1, 1)])
        candidats, poids = [], []
        for pid, v in self.ventes[type_client]:
            if (stock.get(pid) or 0) <= 0:
                continue                      # un client n'ajoute pas un produit affiché « épuisé »
            f = 1.0
            for tag, x in SAISON.get(self.produits[pid]["categorie"], {}).items():
                if tag in tags:
                    f *= x
            candidats.append(pid)
            poids.append(v * f)
        lignes, choisis = [], set()
        for _ in range(min(n_lignes, len(candidats))):
            pid = rng.choices(candidats, weights=poids, k=1)[0]
            if pid in choisis:
                continue                      # comme l'historique : produits distincts, une ligne de moins
            choisis.add(pid)
            q = self.quantite(rng, type_client, pid)
            p = self.produits[pid]
            taille = rng.choice(p["tailles"]) if p["tailles"] else None
            lignes.append((pid, max(1, min(q, stock.get(pid) or 0)), taille))
        return lignes

    def quantite(self, rng, type_client, pid):
        observees = self.quantites.get((type_client, pid)) or \
            self.quantites_sc.get((type_client, self.produits[pid]["sous_categorie"])) or [1]
        plafond = 20 if type_client == "professionnel" else 10
        return min(rng.choice(observees), plafond)

    def mode(self, rng, type_client, region):
        cle = (type_client, region) if type_client == "particulier" else (type_client, None)
        return _tirer(rng, self.modes.get(cle) or [("paiement_a_la_livraison", 1)])

    def transporteur(self, rng, region):
        if not self.transporteurs.get(region):
            from referentiel.models import Transporteur
            return Transporteur.objects.order_by("transporteur_id").values_list("transporteur_id", flat=True).first()
        return _tirer(rng, self.transporteurs[region])


def _tirer(rng, couples):
    valeurs, poids = zip(*couples)
    return rng.choices(valeurs, weights=poids, k=1)[0]


def adresse_de(client):
    return Adresse.objects.filter(client=client).order_by("-est_principale", "adresse_id").first()


def vider_panier(v, client):
    """Un panier laissé lors d'une visite précédente : le client retire les articles (retrait_panier)."""
    p = Panier.objects.filter(client=client, statut="actif").first()
    if p is None:
        return
    ids = list(LignePanier.objects.filter(panier=p).values_list("ligne_panier_id", flat=True))
    if ids:
        v.get("/panier/")
        for lid in ids:
            v.post(f"/panier/ligne/{lid}/supprimer/")


def remplir_panier(v, cat, rng, client, lignes):
    """Navigation, fiches produits et ajouts au panier. Renvoie le nombre de lignes ajoutées."""
    if not lignes:
        return 0
    premier = cat.produits[lignes[0][0]]
    if rng.random() < ENTREE_PAR_RAYON and premier["rayon"]:
        v.get(f"/rayon/{premier['rayon']}/")
    else:
        v.get("/recherche/", {"q": premier["mot"]})
    for pid, q, taille in lignes:
        v.get(f"/produit/{pid}/")
        donnees = {"quantite": q}
        if taille:
            donnees["taille"] = taille
        v.post(f"/panier/ajouter/{pid}/", donnees)
    v.get("/panier/")
    p = Panier.objects.filter(client=client, statut="actif").first()
    return LignePanier.objects.filter(panier=p).count() if p else 0


def creer_adresse(v, client):
    v.post("/commande/adresse/", {
        "nom_complet": f"{client.prenom} {client.nom}"[:70], "telephone": client.telephone[-8:],
        "ligne_adresse": f"{(int(client.client_id[3:]) % 97) + 1} rue de la République",
        "ville": client.ville, "gouvernorat": client.gouvernorat_id,
    })


def ajuster_au_stock(v, client):
    """
    Avant de payer, le client ramène son panier à ce qu'un seul entrepôt
    peut livrer, comme un vrai client qui lit « Un article n'est plus disponible en quantité
    suffisante » et baisse la quantité. Sans cela, la boutique refuse l'achat : un professionnel,
    qui commande souvent 10 à 20 exemplaires, perdait ainsi près d'une commande sur cinq.
    L'entrepôt retenu est celui qui garde le plus d'articles, dans l'ordre de la boutique
    (rattachement d'abord). Renvoie le nombre d'articles retirés.
    """
    p = Panier.objects.filter(client=client, statut="actif").first()
    lignes = list(LignePanier.objects.filter(panier=p).order_by("pk")) if p else []
    besoins = Counter()
    for l in lignes:
        besoins[l.produit_id] += l.quantite
    gouvernorat = client.gouvernorat
    if not lignes or choisir_entrepot(gouvernorat, besoins) is not None:
        return 0
    stock = stock_par_entrepot(list(besoins))
    entrepots = [gouvernorat.entrepot_rattachement_id] + sorted({e for _, e in stock} - {gouvernorat.entrepot_rattachement_id})
    garde = lambda e: sum(min(q, max(0, stock.get((pid, e), 0))) for pid, q in besoins.items())
    meilleur = max(entrepots, key=lambda e: (garde(e), -entrepots.index(e)))
    reste = {pid: max(0, stock.get((pid, meilleur), 0)) for pid in besoins}
    retires = 0
    for l in lignes:
        q = min(l.quantite, reste[l.produit_id])
        reste[l.produit_id] -= q
        if q == 0:
            v.post(f"/panier/ligne/{l.pk}/supprimer/")
        elif q < l.quantite:
            v.post(f"/panier/ligne/{l.pk}/modifier/", {"quantite": q})
        retires += l.quantite - q
    return retires


def code_du_panier(client):
    return Panier.objects.filter(client=client, statut="actif").values_list("code_coupon", flat=True).first()


def acheter(v, cat, rng, client, tags, premiere, code_campagne=None):
    """
    Un parcours d'achat complet. Renvoie (resultat, commande_id) :
    resultat vaut « confirmee », « paiement_echoue » ou « impossible » (panier vide, rupture).
    code_campagne : le code de la campagne cliquée, saisi au panier (refusé sous son minimum).
    """
    vider_panier(v, client)
    lignes = cat.panier(rng, client.type_client, tags, stock_par_produit())
    if not remplir_panier(v, cat, rng, client, lignes):
        return "impossible", None
    ajuster_au_stock(v, client)
    if not LignePanier.objects.filter(panier__client=client, panier__statut="actif").exists():
        return "impossible", None
    if code_campagne:
        v.post("/panier/coupon/", {"code": code_campagne})
    if (code_du_panier(client) is None and premiere and client.type_client == "particulier"
            and rng.random() < PART_BIENVENUE):
        v.post("/panier/coupon/", {"code": COUPON_BIENVENUE})   # refusé par la boutique sous 50 DT
    avant = set(Commande.objects.filter(client=client).values_list("commande_id", flat=True))
    v.get("/commande/")
    adresse = adresse_de(client)
    if adresse is None:
        creer_adresse(v, client)
        adresse = adresse_de(client)
        v.get("/commande/", {"adresse": adresse.adresse_id})
    region = adresse.gouvernorat.region
    mode = cat.mode(rng, client.type_client, region)
    v.post("/commande/", {"adresse": adresse.adresse_id, "transporteur": cat.transporteur(rng, region),
                          "mode_paiement": mode})
    if mode not in ("paiement_a_la_livraison", "virement"):
        v.get("/commande/paiement/")
        for essai in range(1, ESSAIS_MAX + 1):
            if rng.random() < REUSSITE_PAIEMENT:
                v.post("/commande/paiement/", {"action": "accepter"})
                break
            v.post("/commande/paiement/", {"action": "refuser", "code_erreur": rng.choice(CODES_ERREUR)})
            if essai < ESSAIS_MAX and rng.random() > REESSAI_APRES_REFUS:
                v.post("/commande/paiement/", {"action": "abandonner"})
                break
    nouvelles = Commande.objects.filter(client=client).exclude(commande_id__in=avant)
    c = nouvelles.order_by("-commande_id").first()
    if c is None:
        return "impossible", None
    return ("paiement_echoue" if c.statut_commande == "paiement_echoue" else "confirmee"), c.commande_id


def abandonner(v, cat, rng, client, tags):
    """Un panier abandonné : le client remplit son panier puis quitte la boutique. Renvoie l'étape."""
    vider_panier(v, client)
    lignes = cat.panier(rng, client.type_client, tags, stock_par_produit())
    if not remplir_panier(v, cat, rng, client, lignes):
        return "panier"
    etape = _tirer(rng, ABANDON_ETAPES)
    if etape == "panier":
        return etape
    v.get("/commande/")
    adresse = adresse_de(client)
    if etape == "paiement" and adresse is not None:
        region = adresse.gouvernorat.region
        mode = cat.mode(rng, client.type_client, region)
        if mode in ("paiement_a_la_livraison", "virement"):
            return "debut_commande"           # ces modes valident la commande : il s'arrête avant
        v.post("/commande/", {"adresse": adresse.adresse_id, "transporteur": cat.transporteur(rng, region),
                              "mode_paiement": mode})
        v.get("/commande/paiement/")
        return "paiement"
    return "debut_commande"


__all__ = ["Catalogue", "acheter", "abandonner", "Client"]
