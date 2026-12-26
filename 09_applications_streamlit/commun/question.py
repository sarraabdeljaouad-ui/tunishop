"""
Une question en français, traduite en choix du mode guidé. Sans modèle d'IA : un vocabulaire, des synonymes, des règles.

La même question donne toujours la même réponse, et l'écran montre ce qui a été compris :
1. chaque mot inconnu est rapproché du mot connu le plus proche (« comandes » devient « commandes ») ;
2. la période est lue, puis les groupes de mots les plus longs : indicateurs, axes, valeurs à filtrer, visuel ;
3. un mot peut avoir plusieurs sens (« canal » de vente ou de publicité) : on garde celui qui va avec le reste ;
4. ce qui n'est pas compris est dit. Ce qui changerait le sens (exclusion, axe impossible, deux sujets) fait refuser la question :
   y répondre quand même donnerait un chiffre faux.
Les tournures parlées (« combien on a vendu », « quel canal rapporte le plus ») sont traduites d'abord : voir TOURNURES.
Le résultat est un requeteur.Choix, contrôlé par les mêmes règles que l'écran guidé.
"""
from __future__ import annotations

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from itertools import product
from pathlib import Path

from rapidfuzz.distance import OSA

from commun import requeteur as Q
from commun.recherche import normaliser

SEPARE = "zsep"                        # entoure une tournure traduite : « canal » et « ventes » ne deviennent pas « canal de vente »
COUPURE = "|"                          # un groupe de mots ne passe pas par-dessus « par » ou « selon »


# ---------------------------------------------------------------- vocabulaire
# Indicateurs. Plusieurs codes : du plus courant au moins courant, le premier qui accepte les axes demandés est gardé.
INDICATEURS = [
    (["KPI-04", "KPI-07"], "chiffre affaires; ca; vente; chiffre affaires reconnu; ca reconnu; recette; revenu"),
    (["KPI-04"], "ca ttc; chiffre affaires ttc; ca reconnu ttc"),
    (["KPI-07"], "ca ht; chiffre affaires ht; ca reconnu ht; vente ht"),
    (["KPI-06"], "ca net; chiffre affaires net; ca net ttc"),
    (["KPI-03"], "montant brut commande; montant commande; ca commande; montant commande ttc"),
    (["KPI-01"], "commande; nombre commande; nb commande; cmd; nombre cmd; volume commande; commande passee"),
    (["KPI-02"], "commande valide"),
    (["KPI-34"], "commande reconnue; commande aboutie"),
    (["KPI-10"], "panier moyen; panier; valeur moyenne commande; montant moyen commande"),
    (["KPI-49"], "article par commande; article commande; nombre article commande; taille panier"),
    (["KPI-11"], "part application mobile; part application; part mobile"),
    (["KPI-12"], "part paiement livraison; part cod"),
    (["KPI-13", "KPI-40"], "echec paiement; taux echec paiement; taux echec paiement ligne; paiement echoue"),
    (["KPI-40"], "echec tentative paiement; taux echec tentative; taux echec tentative paiement"),
    (["KPI-35"], "taux annulation; annulation"),
    (["KPI-21"], "annulation rupture; taux annulation rupture"),
    (["KPI-16", "KPI-36"], "taux refus; refus; refus livraison; taux refus livraison; colis refuse"),
    (["KPI-30"], "client; client actif; nombre client; nombre client actif; nb client"),
    (["KPI-51"], "nouveau client; nouvel client; nombre nouveau client; client gagne; premier achat"),
    (["KPI-31"], "taux reachat; reachat"),
    (["KPI-52"], "ca par client; ca par client actif; chiffre affaires par client; panier par client; ca client actif; ca reconnu client actif"),
    (["KPI-08"], "marge; marge brute; marge brute ht; benefice"),
    (["KPI-09"], "taux marge; taux marge brute; pourcentage marge"),
    (["KPI-50"], "remise; taux remise; remise moyenne; taux remise produit; promotion"),
    (["KPI-18"], "taux retour; retour; article retourne; retour client"),
    (["KPI-37"], "cible retour; taux retour cible"),
    (["KPI-38"], "ecart cible retour; ecart cible; ecart taux retour cible; retour face cible"),
    (["KPI-56"], "remboursement; montant rembourse; montant remboursement"),
    (["KPI-55"], "delai remboursement; delai moyen remboursement; duree remboursement"),
    (["KPI-14"], "livraison heure; taux livraison heure; colis heure; ponctualite; livre temps; livraison temps; livre heure; arrive heure; otd"),
    (["KPI-42", "KPI-25"], "retard; taux retard; livraison retard; colis retard; retard livraison"),
    (["KPI-43", "KPI-25"], "retard moyen; retard moyen colis"),
    (["KPI-25"], "retard fournisseur; retard moyen fournisseur"),
    (["KPI-45"], "retard ligne recue; retard fournisseur ligne; retard fournisseur ligne recue"),
    (["KPI-15", "KPI-41"], "delai livraison; delai moyen livraison; duree livraison; temps livraison; delai transport"),
    (["KPI-41"], "delai commande livraison; delai moyen commande livraison"),
    (["KPI-44"], "premier passage; livraison premier passage; taux livraison premier passage"),
    (["KPI-17"], "cout transport; cout moyen transport; cout transport par colis; cout moyen transport par colis; cout par colis; frais transport; cout livraison"),
    (["KPI-22"], "stock; valeur stock; valeur stock ht; valeur inventaire"),
    (["KPI-48"], "rupture; taux rupture; rupture stock; taux rupture stock"),
    (["KPI-24"], "taux service; taux service fournisseur; service fournisseur"),
    (["KPI-46"], "delai approvisionnement; delai moyen approvisionnement; delai fournisseur; delai appro"),
    (["KPI-47"], "reception partielle; taux reception partielle"),
    (["KPI-26"], "depense marketing; depense; budget marketing; depense publicitaire; depense publicite; publicite"),
    (["KPI-27"], "roas; retour depense publicitaire; rentabilite publicite"),
    (["KPI-28"], "cout par clic; cout clic; cpc"),
    (["KPI-29"], "cout acquisition; cout acquisition client; cac"),
    (["KPI-53"], "taux conversion; conversion; conversion clic; taux conversion clic"),
    (["KPI-33"], "delai reversement; delai moyen reversement; reversement"),
    (["KPI-20"], "note; note moyenne; note moyenne avis; satisfaction; note client; avis"),
    (["KPI-54"], "avis negatif; part avis negatif; mauvais avis"),
    # connus du catalogue, pas lus par le requêteur : la raison est donnée
    (["KPI-05"], "remboursement verse"),
    (["KPI-19"], "sous categorie dessus cible"),
    (["KPI-23"], "couverture stock; couverture; jour stock"),
    (["KPI-32"], "part client segment or; part client or; part segment or"),
    (["KPI-39"], "retour colis livre"),
    (["KPI-57"], "entonnoir; conversion entonnoir"),
]
AXES = [
    (["annee"], "annee; annuel; an"), (["trimestre"], "trimestre; trimestriel"), (["mois"], "mois; mensuel; mensuelle"),
    (["canal", "canal_media"], "canal; canal vente"), (["canal_media"], "canal media; media; canal publicitaire; reseau publicitaire"),
    (["appareil"], "appareil; type appareil; terminal"), (["gouvernorat"], "gouvernorat"), (["statut"], "statut; statut commande"),
    (["segment"], "segment; segment fidelite; fidelite; segment client"), (["entrepot"], "entrepot; depot"),
    (["mode_paiement"], "mode paiement; moyen paiement; type paiement"), (["univers"], "univers; categorie; rayon; famille; famille produit"),
    (["sous_categorie"], "sous categorie; sous famille"), (["produit"], "produit; reference; article"),
    (["fournisseur"], "fournisseur"), (["pays"], "pays; pays fournisseur"), (["transporteur"], "transporteur; livreur"),
    (["zone"], "zone; zone livraison"), (["tranche_poids"], "tranche poids; poids; poids colis"),
    (["tranche_panier"], "tranche panier; tranche montant"), (["premiere_commande"], "premiere commande"),
    (["campagne"], "campagne; campagne marketing; campagne publicitaire"), (["motif"], "motif; motif retour; motif remboursement; raison"),
]
VISUELS = [("secteurs", "secteur; camembert; graphique secteur"), ("anneau", "anneau; donut; graphique anneau"),
           ("barres", "barre; histogramme; graphique barre; diagramme barre"), ("courbe", "courbe; ligne; graphique ligne"),
           ("tableau", "tableau; table; liste; tableur"), ("carte", "carte; carte kpi; chiffre seul")]
MOIS = ["janvier", "fevrier", "mars", "avril", "mai", "juin", "juillet", "aout", "septembre", "octobre", "novembre", "decembre"]
EXCLUSIONS = {"sans", "hors", "sauf", "excepte", "exclure", "exclu", "exclue", "excluant", "non", "pas", "ni"}
SEUILS = {"inferieur", "inferieure", "superieur", "superieure", "depasse", "depassant", "dessous"}
# mots justes, que le requêteur ne lit pas : ne pas les prendre pour une faute (« quantité » n'est pas « qualité »)
HORS_SUJET = """quantite region ville age sexe genre prix salaire employe vendeur magasin concurrent prevision objectif budget weekend
fidele chinois italien turc francais espagnol tunisien""".split()
SANS_INDICATEUR = {"quantite", "prix", "salaire", "age"}        # une mesure que le catalogue n'a pas : ne pas en donner une autre
# mots qui désignent souvent la chose dont on parle, pas la mesure : « les clients sont-ils contents ? »
FAIBLES = {"client", "commande", "clients", "commandes"}
COURANTS = {m for ligne in (Path(__file__).resolve().parents[1] / "assets" / "requeteur" / "mots_courants.txt").read_text(encoding="utf-8").splitlines()
            if not ligne.startswith("#") for m in ligne.split()}
COUPE = {"par", "selon", "suivant", "chaque"}
TROP_FIN = {"jour", "journalier", "quotidien", "quotidienne", "semaine", "hebdomadaire", "heure", "hier", "aujourd"}
VIDES = set("""a ai ainsi alors as au aucun aussi autre aux avec avoir beaucoup bien bonjour ce ceci cela celle celui ces cet cette chez ci combien
comment connaitre c d dans de depuis des detail dis donc donne donner du elle elles en entre est et etaient etait ete etre eu evolue fait faire faut global globale
graphique ils il indicateur j je jusque jusqu l la le les leur leurs liste lequel laquelle lesquels lui m ma mais me meilleur meilleure merci mes moi moins mon montre montrer
affiche afficher veux voudrais voir vois n ne nos notre nous on ont ou où parmi peux peut plait plus pour pourquoi presente quand que quel quelle quels quelles qu qui
quoi repartition repartis repartir resultat s sa se ses si soit son sont sous sur sympa t ta te tes toi ton total totale tous tout toute toutes top tres tri trie trier tu un une votre vos vous y
stp svp livre rapport tunishop entreprise boutique societe mieux souvent fort forte gens personne difference faut il elle va vont alors peu plutot apres classement classe calcule calculer cherche realise realisee nombre taux moyen moyenne montant niveau comparaison pourcentage""".split())
TEMPS_MOTS = set("""dernier derniere passe passee precedent precedente cours courant courante premier premiere deuxieme troisieme quatrieme dernieres derniers
compare comparer comparee versus vs contre face evolution evoluer tendance progression augmentation hausse baisse croissance n1 debut fin""".split())
TROP_COURTS = 3                        # un mot de 3 lettres ou moins ne se corrige pas : « ca », « or », « sms »


# Tournures parlées, sans accents. (condition ou None, motif, remplacement), dans l'ordre ; la condition porte sur toute la question.
PUB = r"\b(?:pubs?|publicit\w*|marketing|campagnes?|media)\b"
TOURNURES = [(c and re.compile(c), re.compile(m), x) for c, m, x in [
    (None, r"\bqu est ce qu[ei]?\b", "ce qui"),
    (None, r"\best ce qu[ei]?\b", " "),
    (None, r"\b(?:quel(?:le)?s? )?(?:type|sorte|genre|categorie)s? (?:de |d )?(?:produit|article)s?\b", "quel univers"),
    (r"\bgagn\w*", r"\b(?:d |de l )?argent\b", " "),
    (r"\bcommandes?\b|\bcomm?andes?\b", r"\b(?:recu|recue|recues|recus|passe|passee|passees|passes)\b(?! \w*mois)", " "),
    (r"\bstock\b", r"\breste\w*\b", " "),
    (None, r"\bqu avant\b", " compare a l annee derniere "),
    (r"\bretards?\b", r"(?<!rapid )(?<!poste )\bcolis\b|\blivraisons?\b(?! (?:en )?retard)", " "),
    (None, r"\bentre (?:la )?commande et (?:la )?livraison\b", "commande livraison"),
    (None, r"\b(mois|trimestre|annee) (?:apres|par) \1\b|\bd un (?:mois) a l autre\b", " par mois "),
    (None, r"\b(?:chaque|toutes les|differentes|les differentes) annees?\b|\bau fil des (?:annees|ans)\b|\bd une annee a l autre\b", " par annee "),
    (rf"{PUB}.*\b(?:marche\w*|rentab\w*|efficace\w*|meilleure?s?)\b", r"\b(?:marche(?:nt)?|rentab\w*|efficaces?)\b(?: le (?:mieux|plus)| bien)?", " roas "),
    (r"\b(?:canal|canaux|produits?|univers|famille|rayon|article|gouvernorat|mois)\b(?!.*\broas\b)", r"\bmarche(?:nt)?(?: le)?(?: mieux| plus| bien)\b", " ventes "),
    (None, r"\b(?:plus|moins|mieux) qu (?:en )?(20\d\d)\b", r" compare a \1 "),
    (None, r"\b(?:plus|moins|mieux) que? (l an dernier|l annee derniere)\b", r" compare a \1 "),
    (r"^(?!.*\baffaires\b)", r"\b(?:de |le |du )chiffre\b(?! seul)", " ventes "),
    (r"\bpremiere fois\b", r"\bclients?\b", " nouveaux clients "),
    (r"\bclients?\b.*\bpremiere fois\b", r"\b(?:ont |a )?(?:commande|achete)\w*\b|\b(?:pour )?(?:la |une )?premiere fois\b", " "),
    (r"\bcampagnes?\b", r"\bcoute\w*\b", " depense "),
    (r"\brapport(?:e|ent)\b.*\bclients?\b", r"\brapport(?:e|ent)\b.*?\bclients?\b(?: en moyenne)?", " ca par client "),
    (r"\bpaiements?\b", r"\b(?:echou\w*|rate(?:s|nt)?)\b", " echec paiement "),
    (None, r"\brembours(?:e|ons|ent|er)\b", " remboursement "),
    (None, r"\b(?:arriv\w*|livre\w*) (?:a temps|a l heure)\b", " livraison heure "),
    (r"\blivraison heure\b", r"\b(?:les |nos |la |une )?(?:(?<!rapid )colis|livraisons?(?! heure)|commandes?)\b", " "),
    (r"\bclients?\b.*\bcommandent\b", r"\bclients?\b", " "),
    (None, r"\bcommandent\b", " commandes "),
    (r"\broas\b", r"\bquelles? (?:pubs?|publicites?)\b", " par canal media "),
    (None, r"\bpubs?\b", "publicite"),
    (None, r"\b(?:ce|quoi) (?:qui |que |qu on )?(?:se |on )?(vend\w*)\b", r" par produit \1 "),
    # dépense d'un client : à la commande, ou en tout
    (rf"^(?!.*{PUB}).*\bclients?\b.*\bdepens\w*.*\b(?:commandes?|achats?)\b|^(?!.*{PUB}).*\bdepens\w*.*\b(?:par|chaque) (?:commandes?|achats?)\b",
     r"\bdepens\w*(?: en)?(?: moyenne)?\b", " panier moyen "),
    (r"panier moyen", r"\b(?:un |des |les |nos |d un )?clients?\b(?! or\b)|\b(?:a |par )?(?:chaque |une )?(?:commandes?|achats?)\b", " "),
    (rf"^(?!.*{PUB}).*(?:\bclients?\b.*\bdepens\w*|\bdepens\w*.*\bclients?\b)", r"\bdepens\w*(?: en)?(?: moyenne)?\b", "zdepense"),
    (r"\bzdepense\b", r"\b(?:un |des |les |nos |d un |chaque |par )*clients?\b(?: en moyenne)?", " "),
    (None, r"\bzdepense\b", " ca par client "),
    (None, r"\bpar date (?:de |d )?\w+\b", " "),
    # clients qui reviennent, produits qui reviennent
    (r"\bclients?\b.*\b(?:revien\w*|rachet\w*)", r"\b(?:revien\w*|rachet\w*)\b", " reachat "),
    (None, r"\b(?:revien\w*|renvo[iy]\w*|retourn(?:ent|er))\b", " taux retour "),
    (r"\b(?:argent|rend\w*)\b.*\bclients?\b", r"\bargent\b|\brend(?:u\w*|re|ons)\b", " remboursement "),
    # délais, coûts
    (None, r"\bproblemes? de (?:delais?|retards?|ponctualite)\b", " taux retard "),
    (None, r"\b(?:temps|delai)\b.*?\b(?:livrer|livre|livres|livree|livrees|recevoir)\b", " delai livraison "),
    (r"\b(?:transporteurs?|livreurs?|livraisons?|livre)\b", r"\b(?:lent|lente|lents|lentes|rapides?|vite)\b", " delai livraison "),
    (r"\bdelai livraison\b", r"(?<!delai )\blivraisons?\b", " "),
    (r"\bcout(?:e|ent|er)\b.*\bclients?\b", r"\b(?:un |des )?(?:nouveaux? )?clients?\b", " "),
    (r"\bcout(?:e|ent|er)\b.*\b(?:livraisons?|colis|livrer)\b|\b(?:transporteurs?|livreurs?)\b.*\bc(?:out(?:e|ent)|her\w*)\b",
     r"\b(?:la |une |les )?(?:livraisons?|livrer|colis)\b(?: d un colis)?", " "),
    # ventes, marge, stock
    (None, r"(?<!client )(?<!clients )\bgagn\w+\b", " marge "),
    (r"\b(?:personnes?|gens|clients?)\b.*\bachet\w*", r"\b(?:personnes?|gens)\b", " clients "),
    (r"^(?!.*\bclients?\b)", r"\bachet\w*\b", " ventes "),
    (r"\bclients?\b", r"\b(?:qui )?(?:ont |a )?achet\w*\b", " "),
    (None, r"\b(?:vendu\w*|vend|vendent|vendre|vendons|rapporte|rapportent|rapporter)\b", " ventes "),
    (None, r"\b(?:manqu\w*(?: en stock)?|epuis\w*|en rupture de stock)\b", " rupture "),
    (r"\butilis\w*.*\bapplication\b", r"\bapplication\b(?: mobile)?", " part application mobile "),
    (None, r"\b(?:utilis\w*)\b", " "),
    (None, r"\b(?:contents?|contentes?|mecontents?|satisfaits?|satisfaites?)\b", " satisfaction "),
    (None, r"\b(?:montent|(?:baiss|augment|diminu|progress)er|augmentent|progressent|baissent|diminuent|diminue|monte|augmentee?s?|baissee?s?|diminuee?s?|progressee?s?)\b", " evolution "),
]]
# (condition sur les mots « coute » et « cher », traités après : le sens dépend du reste de la question)
GENERALE = re.compile(r"\bcomment (?:se porte\w*|vont?|va|ca va|marche\w*)\b|\bou en (?:est|sont|sommes)\b")


def traduire_tournures(texte: str) -> tuple[str, bool]:
    """« quel canal rapporte le plus » : « quel canal ventes le plus ». Rend aussi True si la question est générale (« comment va Sfax »)."""
    t = normaliser(re.sub(r"\boù\b|\bou\b(?= (?:on|est.ce|se|nos)\b)", " par gouvernorat ", texte, flags=re.I))
    if t in {normaliser(k["nom"]) for k in Q.catalogue().values()}:
        return t, False                                        # un nom exact du catalogue : rien à traduire
    cout = ("cout acquisition" if re.search(r"\bcout(?:e|ent|er)\b.*\bclients?\b", t) else
            "cout transport" if re.search(r"\b(?:transporteurs?|livreurs?|livraisons?|livrer|colis)\b", t) else "")
    for condition, motif, remplacement in TOURNURES:
        if condition is None or condition.search(t):
            r = remplacement if " par " in remplacement or not remplacement.startswith(" ") or not remplacement.strip() else f" {SEPARE}{remplacement}{SEPARE} "
            t = motif.sub(r, t)
    if cout:
        t = re.sub(r"\bcout(?:e|ent|er)\b(?: (?:le |la )?(?:plus|moins))?(?: cher\w*)?|\bchers?\b|\bcheres?\b", f" {SEPARE} {cout} {SEPARE} ", t)
    generale = bool(GENERALE.search(t) or re.search(r"\bmeilleure?s?\b", t))
    return " ".join(GENERALE.sub(" ", t).split()), generale


INVARIABLES = {"mois", "annee", "hors", "sous", "temps", "depuis", "cours", "debut", "sans", "roas"}


def racine(mot: str) -> str:
    """Pluriel et féminin en -ée : « livrées » et « livré » se valent."""
    if mot in INVARIABLES:
        return mot
    if len(mot) > 3 and (mot.endswith("s") or mot.endswith("eaux")):
        mot = mot[:-1]
    return mot[:-1] if mot.endswith("ee") and mot != "annee" else mot


def mots(texte: str) -> list[str]:
    return [racine(m) for m in normaliser(texte).split()]


def _groupe(texte: str) -> tuple[str, ...]:
    """Les mots utiles d'une expression du vocabulaire."""
    m = [COUPURE if x in COUPE else x for x in mots(texte) if x not in MOTS_VIDES]
    return tuple(m) or tuple(mots(texte))


MOTS_VIDES = {racine(m) for m in VIDES} - COUPE - {"taux", "moyen", "moyenne", "montant", "nombre", "chiffre", "sous", "livre", "liste", "premier", "premiere"}
FACULTATIFS = {"taux", "moyen", "moyenne", "montant", "nombre", "sous", "livre", "liste", "premier", "premiere", "part", "valeur", "chiffre"}


@dataclass
class Vocabulaire:
    """Groupes de mots connus, et ce qu'ils veulent dire : (genre, sens possibles)."""
    groupes: dict[tuple[str, ...], list[tuple[str, tuple]]] = field(default_factory=dict)
    noms: dict[str, str] = field(default_factory=dict)         # racine : mot tel qu'il s'écrit
    coeur: set[str] = field(default_factory=set)               # mots des indicateurs, axes et périodes
    long: int = 1

    def ajouter(self, texte: str, genre: str, sens: tuple, coeur: bool = True) -> None:
        g = _groupe(texte)
        if not g:
            return
        place = self.groupes.setdefault(g, [])
        if (genre, sens) not in place:
            place.append((genre, sens))
        for m in normaliser(texte).split():
            self.noms.setdefault(racine(m), m)
            if coeur:
                self.coeur.add(racine(m))
        self.long = max(self.long, len(g))


# axe : vue où lire ses valeurs. Une seule lecture par axe ; les axes à ordre fixe n'en demandent pas.
SOURCES = {"canal": "commandes", "appareil": "commandes", "gouvernorat": "commandes", "statut": "commandes", "mode_paiement": "commandes",
           "entrepot": "stock", "univers": "stock", "produit": "stock", "sous_categorie": "ventes", "fournisseur": "achats", "pays": "achats",
           "transporteur": "livraisons", "zone": "livraisons", "canal_media": "marketing", "campagne": "marketing", "motif": "remboursements"}
VALEURS_FIXES = {a.cle: list(a.ordre) for a in Q.AXES.values() if a.ordre}


def vocabulaire(valeurs: dict[str, list[str]]) -> Vocabulaire:
    """valeurs : pour chaque axe, les valeurs présentes dans les vues (« Sfax », « TunExpress »...)."""
    v = Vocabulaire()
    for codes, textes in INDICATEURS:
        for t in textes.split(";"):
            v.ajouter(t, "indicateur", tuple(codes))
    for code, k in Q.catalogue().items():                      # le nom exact du catalogue marche toujours
        v.ajouter(k["nom"], "indicateur", (code,))
    for axes, textes in AXES:
        for t in textes.split(";"):
            v.ajouter(t, "axe", tuple(axes))
    for visuel, textes in VISUELS:
        for t in textes.split(";"):
            v.ajouter(t, "visuel", (visuel,))
    for m in (*MOIS, *TEMPS_MOTS, *COUPE, *TROP_FIN, *EXCLUSIONS, *SEUILS):
        v.noms.setdefault(racine(m), m)
        v.coeur.add(racine(m))
    for m in HORS_SUJET:
        v.noms.setdefault(racine(m), m)
    for axe, liste in valeurs.items():
        for x in liste:
            if x in ("Oui", "Non", "Inconnu", "Non applicable", "aucun", "Sans transporteur"):
                continue
            if axe == "segment":                               # « or » et « argent » seuls sont trop ambigus
                v.ajouter(f"segment {x}", "valeur", ((axe, x),), False)
                v.ajouter(f"client {x}", "valeur", ((axe, x),), False)
                continue
            v.ajouter(x, "valeur", ((axe, x),), False)
            if axe == "zone":
                v.ajouter(f"zone {x[1:]}", "valeur", ((axe, x),), False)
            if axe in ("univers", "sous_categorie") and " & " in x:    # « électronique » pour « Électronique & High-Tech »
                v.ajouter(x.split(" & ")[0], "valeur", ((axe, x),), False)
            if axe == "entrepot":                              # « sahel » pour « Entrepôt Sahel »
                v.ajouter(re.sub(r"^Entrepôt (Grand )?", "", x), "valeur", ((axe, x),), False)
            if axe == "canal" and x.startswith("Site web"):    # « site web » : les trois appareils
                v.ajouter("site web", "valeur", ((axe, x),), False)
            if axe == "campagne":                              # sans son numéro
                v.ajouter(re.sub(r"\s*\(\w+\)$", "", x), "valeur", ((axe, x),), False)
    return v


# ---------------------------------------------------------------- résultat
@dataclass
class Comprehension:
    choix: Q.Choix | None = None
    compris: list[tuple[str, str]] = field(default_factory=list)        # (rubrique, sens) : montré tel quel
    corrections: list[tuple[str, str]] = field(default_factory=list)    # (écrit, lu)
    inconnus: list[str] = field(default_factory=list)                   # mots jamais compris
    laisses: list[str] = field(default_factory=list)                    # compris, mais pas utilisables : phrases
    refus: str | None = None
    suggestions: list[str] = field(default_factory=list)                # noms d'indicateurs proches


# ---------------------------------------------------------------- étape 1 : fautes
def _seuil(mot: str) -> int:
    return 0 if len(mot) <= TROP_COURTS else 1 if len(mot) <= 6 else 2


def corriger(liste: list[str], v: Vocabulaire) -> tuple[list[str], list[tuple[str, str]]]:
    """Remplace un mot inconnu par le mot connu le plus proche. Une seule faute sur un mot court, deux sur un mot long."""
    connus = set(v.noms) | MOTS_VIDES | FACULTATIFS
    sortie, corrections = [], []
    for m in liste:
        if m in connus or m in COURANTS or m in (COUPURE, SEPARE) or re.search(r"\d", m) or not _seuil(m):
            sortie.append(m)
            continue
        proches = []
        for c in connus:
            if abs(len(c) - len(m)) <= _seuil(m) and len(c) > TROP_COURTS:
                d = OSA.distance(m, c, score_cutoff=_seuil(m))
                if d <= _seuil(m) and (c[0] == m[0] or d == 1):
                    proches.append((d, c not in v.coeur, c[0] != m[0], abs(len(c) - len(m)), c))
        if proches:
            c = min(proches)[-1]
            sortie.append(c)
            if c not in MOTS_VIDES:
                corrections.append((m, v.noms.get(c, c)))
        else:
            sortie.append(m)
    return sortie, corrections


# ---------------------------------------------------------------- étape 2 : période
def _fin_de_mois(a: int, m: int) -> date:
    return date(a, m, calendar.monthrange(a, m)[1])


def lire_periode(texte: str, jour: date) -> tuple[str, dict]:
    """Enlève la période du texte. Rend le reste et {periode, debut, fin, comparer, annees}."""
    p: dict = {"comparer": False, "contre": None}
    mois = "|".join(racine(m) for m in MOIS)
    rang = {racine(m): i for i, m in enumerate(MOIS, 1)}

    def annee_du_mois(m: int) -> int:                          # « mars » : le dernier mois de mars commencé
        return jour.year if m <= jour.month else jour.year - 1

    def poser(debut: date, fin: date) -> None:
        p.setdefault("periode", "perso")
        p.setdefault("debut", debut)
        p.setdefault("fin", max(debut, min(fin, jour)))

    # comparaison : à lire avant les années
    avant = r"(?:l )?(?:annee derniere|an dernier|annee precedente|annee passe|an passe|annee d avant|an d avant|n 1|n1)"
    if m := re.search(r"\b(?:de|entre) (20\d\d) (?:a|et) (20\d\d)\b|\bdepuis (20\d\d)\b(?=.*\bannee\b)|(?<=annee) depuis (20\d\d)\b", texte):
        a, b = (int(m[1]), int(m[2])) if m[1] else (int(m[3] or m[4]), jour.year)      # « de 2023 à 2026 » : toutes les années
        p["liste"] = list(range(min(a, b), max(a, b) + 1))
        texte = texte.replace(m[0], f" {COUPURE} ")
    # « 2024, 2025 et 2026 », « 2025 comparé à 2023 » : une couleur par année
    dites = {int(a) for a in re.findall(r"\b20\d\d\b", texte)}
    if len(dites) > 1 and not re.search(rf"\b({mois}|[tq][1-4]|(?:premier|deuxieme|troisieme|quatrieme|dernier|1er|[2-4]e(?:me)?) trimestre)\b", texte):
        p["liste"] = sorted(dites | set(p.get("liste", [])))
        texte = re.sub(r"\b20\d\d\b(?: (?:vs|versus|contre|et|a|avec)\b(?= 20))*", f" {COUPURE} ", texte)
        texte = re.sub(r"\bcompar\w*\b", " ", texte)
    if m := re.search(rf"\b(?:compar\w*|vs|versus|contre|rapport|face)(?: \w{{1,2}})* (?:{avant}|(20\d\d))\b", texte):
        p.update(comparer=not m[1], contre=int(m[1]) if m[1] else None)
        texte = texte.replace(m[0], f" {COUPURE} ")

    def _trimestre(n: int, a: str | None) -> None:
        if not n:                                              # « dernier trimestre » : le dernier terminé
            q = (jour.month - 1) // 3
            n, annee = (q, jour.year) if q else (4, jour.year - 1)
        else:
            annee = int(a) if a else (jour.year if 3 * n - 2 <= jour.month else jour.year - 1)
        poser(date(annee, 3 * n - 2, 1), _fin_de_mois(annee, 3 * n))

    def _deux_mois(m) -> None:                                 # « janvier et février » : une seule période s'ils se suivent
        a = int(m[3] or annee_du_mois(rang[m[1]]))
        if rang[m[2]] == rang[m[1]] + 1:
            poser(date(a, rang[m[1]], 1), _fin_de_mois(a, rang[m[2]]))
        else:
            p["separees"] = True

    regles = [
        (rf"\b(?:entre|de|du|d) ({mois}) (?:et|a|au|jusque|jusqu a) ({mois})(?: (20\d\d))?\b", lambda m: poser(
            date(int(m[3] or annee_du_mois(rang[m[1]])), rang[m[1]], 1),
            _fin_de_mois(int(m[3] or annee_du_mois(rang[m[1]])), rang[m[2]]))),
        (rf"\bdepuis (?:le debut )?(?:de )?({mois})(?: (20\d\d))?\b", lambda m: poser(date(int(m[2] or annee_du_mois(rang[m[1]])), rang[m[1]], 1), jour)),
        (r"\bdepuis (20\d\d)\b", lambda m: poser(date(int(m[1]), 1, 1), jour)),
        (rf"\b({mois}) et ({mois})(?: (20\d\d))?\b", _deux_mois),
        (rf"\b(?:mois (?:de |d )?)?({mois}) (20\d\d)\b", lambda m: poser(date(int(m[2]), rang[m[1]], 1), _fin_de_mois(int(m[2]), rang[m[1]]))),
        (r"\b(?:t|q)([1-4])(?: (20\d\d))?\b", lambda m: _trimestre(int(m[1]), m[2])),
        (r"\b(1er|premier|2e|2eme|deuxieme|3e|3eme|troisieme|4e|4eme|quatrieme|dernier) trimestre(?: (?:de )?(20\d\d))?\b",
         lambda m: _trimestre({"1": 1, "p": 1, "2": 2, "d": 2, "3": 3, "t": 3, "4": 4, "q": 4}[m[1][0]] if m[1] != "dernier" else 0, m[2])),
        (r"\b(\d{1,3}) dernier jour\b", lambda m: poser(jour - timedelta(days=int(m[1]) - 1), jour)),
        (r"\b(\d{1,2}) dernier mois\b", lambda m: poser(_moins_mois(jour, int(m[1]) - 1), jour)),
        (r"\bmois (?:dernier|precedent|passe)\b", lambda m: poser(_moins_mois(jour, 1), date(jour.year, jour.month, 1) - timedelta(days=1))),
        (r"\b(?:ce mois|mois en cours|mois courant)\b", lambda m: poser(date(jour.year, jour.month, 1), jour)),
        (rf"\b{avant}\b", lambda m: p.setdefault("periode", str(jour.year - 1))),
        (r"\b(?:cette annee|annee en cours|depuis le debut de l annee|annee courante)\b", lambda m: p.setdefault("periode", "a-date")),
        (rf"\b(?:mois (?:de |d )?)?({mois})\b", lambda m: poser(date(annee_du_mois(rang[m[1]]), rang[m[1]], 1), _fin_de_mois(annee_du_mois(rang[m[1]]), rang[m[1]]))),
    ]

    for motif, effet in regles:
        if m := re.search(motif, texte):
            if "periode" in p:                                 # une période est déjà lue : ne pas en oublier une en silence
                p["separees"] = True
            effet(m)
            texte = texte[:m.start()] + f" {COUPURE} " + texte[m.end():]
    if re.search(rf"\b({mois})\b", texte):                     # un mois lu, un autre encore là
        p["separees"] = True
    annees = sorted({int(a) for a in re.findall(r"\b(20\d\d)\b", texte)})
    texte = re.sub(r"\b20\d\d\b", f" {COUPURE} ", texte)
    if annees and "periode" in p:
        p["separees"] = True
    elif annees:
        if len(annees) == 1:
            p["periode"] = str(annees[0])
        else:
            p["separees"] = True
    if p["contre"]:                                            # « l'an dernier comparé à 2023 »
        base = jour.year if p.get("periode", "a-date") == "a-date" else int(p["periode"]) if p["periode"].isdigit() else None
        if base is None or p.get("liste"):
            p["separees"] = True
        elif base != p["contre"]:
            p["liste"] = sorted({base, p["contre"]})
    if p.get("liste") and "separees" not in p:
        if p.get("periode") not in (None, "a-date") and not p["contre"]:
            p["separees"] = True
        p["periode"] = "annees" if len(p["liste"]) > 1 else str(p["liste"][0])
    return texte, p


def _moins_mois(jour: date, n: int) -> date:
    m = jour.year * 12 + jour.month - 1 - n
    return date(m // 12, m % 12 + 1, 1)


# ---------------------------------------------------------------- étape 3 : groupes de mots
def _reperer(liste: list[str], v: Vocabulaire) -> tuple[list[tuple[str, tuple, str, bool]], list[str], list[str]]:
    """Le groupe connu le plus long d'abord. Rend [(genre, sens, mots, après « par »)] dans l'ordre, les mots restants, et ceux qui suivent « par »."""
    utiles = [m for m in liste if m not in MOTS_VIDES or m in v.noms and m in ("livre", "liste")]
    trouves, restes, coupes, i = [], [], [], 0
    while i < len(utiles):
        for n in range(min(v.long, len(utiles) - i), 0, -1):
            g = tuple(utiles[i:i + n])
            if g in v.groupes:
                genres = v.groupes[g]
                genre = next((x for x in ("indicateur", "axe", "valeur", "visuel") if any(y == x for y, _ in genres)))
                sens = tuple(s for y, t in genres if y == genre for s in t)
                trouves.append((genre, sens, " ".join(v.noms.get(m, m) for m in g), i > 0 and utiles[i - 1] == COUPURE))
                i += n
                break
        else:
            if utiles[i] not in (COUPURE, SEPARE) and utiles[i] not in FACULTATIFS:
                restes.append(utiles[i])
                if i and utiles[i - 1] == COUPURE:
                    coupes.append(utiles[i])
            i += 1
    return trouves, restes, coupes


def _choisir_sens(ind: list[tuple], axes: list[tuple], valeurs: list[tuple]) -> tuple[list[str], str] | None:
    """Parmi les sens possibles, ceux qui gardent le plus d'indicateurs, puis d'axes et de filtres."""
    meilleur = None
    lisibles = [[c for c in sens if Q.sujet_de(c)] for sens in ind]
    for sujet in Q.SUJETS.values():
        codes_sujet = {i.code for i in sujet.indicateurs}
        par_mention = [[c for c in sens if c in codes_sujet] for sens in lisibles]
        pris = [k for k, x in enumerate(par_mention) if x]
        if not pris:
            continue
        for combo in product(*(par_mention[k] for k in pris)):
            codes = list(dict.fromkeys(combo))[:Q.INDICATEURS_MAX]
            permis = Q.axes_permis(sujet.cle, codes)
            ok = sum(any(a in permis for a in s) for s in axes) + sum(any(a in permis for a, _ in s) for s in valeurs)
            recul = sum(ind[k].index(c) for k, c in zip(pris, combo))
            note = (len(pris), 0 in pris, ok, -recul)
            if meilleur is None or note > meilleur[0]:
                meilleur = (note, codes, sujet.cle, pris)
    return meilleur and (meilleur[1], meilleur[2], meilleur[3])


def _noms_axes(sujet: str, codes: list[str]) -> str:
    return ", ".join(Q.AXES[a].libelle.lower() for a in Q.axes_permis(sujet, codes))


def comprendre(question: str, v: Vocabulaire, jour: date) -> Comprehension:
    r = Comprehension()
    if not normaliser(question):
        r.refus = "Écrire une question."
        return r
    # dates écrites en chiffres, avant que la ponctuation disparaisse
    dates = []
    for j, m, a in re.findall(r"\b(\d{1,2})/(\d{1,2})/(20\d\d)\b", question):
        try:
            dates.append(date(int(a), int(m), int(j)))
        except ValueError:
            r.refus = f"La date {j}/{m}/{a} n'existe pas."
            return r
    texte = re.sub(r"\b\d{1,2}/\d{1,2}/20\d\d\b", " ", question)
    texte = re.sub(r"\bn\s*-\s*1\b", "n1", texte, flags=re.I)

    if re.search(r"\bpourquoi\b", normaliser(texte)):
        r.refus = "Le requêteur donne des chiffres, pas des causes. Demander l'indicateur, puis l'axe qui peut l'expliquer (« taux de retour par motif »)."
        return r
    tourne, generale = traduire_tournures(texte)

    ecrits = {racine(normaliser(m)): m for m in re.findall(r"\w+", texte)}      # pour montrer le mot tel qu'il a été écrit
    liste, corrections = corriger(mots(tourne), v)
    r.corrections = [(ecrits.get(a, a), b) for a, b in corrections]
    if x := next((m for m in liste if m in EXCLUSIONS), None):
        r.refus = f"« {ecrits.get(x, x)} » demande une exclusion, que le requêteur ne sait pas faire. Dans l'onglet Guidé, choisir les valeurs à garder."
        return r
    if any(m in SEUILS for m in liste) or re.search(r"\b(plus|moins) d[e'’] ?\d+(?!\s*kg)", question, re.I) and "kg" not in question.lower() and "dt" not in normaliser(question).split():
        r.refus = "Un seuil (« plus de », « inférieur à ») ne se demande pas ici. Le tableau se trie par un clic sur sa colonne."
        return r
    contre = bool(re.search(r"\b(vs|versus|contre|compar\w*)\b", " ".join(liste)))
    texte, p = lire_periode(" ".join(liste), jour)
    if p.get("separees"):
        r.refus = "Plusieurs périodes séparées : une requête lit une seule période. Demander « entre janvier et mars », ou « par mois »."
        return r
    if dates:
        p.update(periode="perso", debut=min(dates), fin=max(dates) if len(dates) > 1 else jour if "depuis" in liste else dates[0])
    evolution = bool(re.search(r"\b(evolution|evoluer|evolue|tendance|progression|augmentation|hausse|baisse|croissance)\b", texte))
    liste = [COUPURE if m in COUPE else SEPARE if m == "et" else m for m in texte.split()]
    trouves, restes, coupes = _reperer(liste, v)

    fins = [m for m in restes if m in TROP_FIN]
    if fins:
        r.refus = "Le requêteur lit au plus fin par mois : ni par jour, ni par semaine. Demander « par mois », ou des dates (« du 01/02/2026 au 15/02/2026 »)."
        return r
    r.inconnus = list(dict.fromkeys(ecrits.get(m, m) for m in restes if m not in TROP_FIN and m not in TEMPS_MOTS and not (m.isdigit() and len(m) < 3)))
    if nombres := [m for m in restes if m.isdigit() and len(m) < 3]:
        r.laisses.append(f"« {nombres[0]} » n'a pas servi. Le nombre de lignes ne se choisit pas : les barres montrent les {Q.BARRES_MAX} plus grandes valeurs.")

    if x := next((m for m in restes if m in SANS_INDICATEUR), None):
        r.refus = f"« {ecrits.get(x, x)} » : aucun indicateur du catalogue ne la mesure."
        return r
    if x := next((t for t in trouves if t[0] == "indicateur" and t[3] and t[2] in FAIBLES), None):
        r.refus = f"« {x[2]} » n'est pas un axe : le requêteur ne détaille pas ligne par ligne. Pour un client, voir sa fiche dans la Vue 360."
        return r
    ecartes: list[str] = []
    # « les clients sont-ils contents » : une mesure précise passe devant, sauf si les deux sont demandées (« CA et commandes »)
    if any(t[0] == "indicateur" and t[2] not in FAIBLES for t in trouves):
        gardes = [t for t in trouves if not (t[0] == "indicateur" and t[2] in FAIBLES
                                              and not re.search(rf"\bet (?:\w{{1,3}} |nombre de )*{t[2].rstrip('s')}|\b{t[2].rstrip('s')}s? et\b", tourne))]
        ecartes, trouves = list(dict.fromkeys(t[2] for t in trouves if t not in gardes)), gardes
    par_defaut = generale and not any(t[0] == "indicateur" for t in trouves)
    if par_defaut:
        trouves.append(("indicateur", ("KPI-04", "KPI-07"), "ventes", False))
    ind = [s for g, s, *_ in trouves if g == "indicateur"]
    axes = [s for g, s, *_ in trouves if g == "axe"]
    valeurs = [s for g, s, *_ in trouves if g == "valeur"]
    if not ind and any(a == "segment" for sens in valeurs for a, _ in sens):
        trouves.append(("indicateur", ("KPI-30",), "clients", False))      # « clients or » : les clients de ce segment
        ind = [("KPI-30",)]
    choix = _choisir_sens(ind, axes, valeurs) if ind else None
    if not choix:
        connu = next((c for s in ind for c in s if c in Q.ABSENTS), None)
        r.refus = (f"{Q.catalogue()[connu]['nom']} ({connu}) n'est pas encore lisible ici. {Q.ABSENTS[connu]}." if connu
                   else "Aucun indicateur reconnu dans la question.")
        r.suggestions = proches(question) if not connu else []
        return r
    codes, sujet, pris = choix
    s = Q.SUJETS[sujet]
    noms = ", ".join(s.indicateur(c).nom for c in codes)
    if autres := [Q.catalogue()[sens[0]]["nom"] for k, sens in enumerate(ind) if k not in pris]:
        r.refus = f"« {noms} » et « {autres[0]} » viennent de deux sujets différents. Une requête en lit un seul : poser deux questions."
        return r
    dits = [t[2] for t in trouves if t[0] == "indicateur"]
    if r.inconnus and all(x in FAIBLES for x in dits):          # « les clients se plaignent » : compter les clients n'y répond pas
        r.refus = f"Question comprise en partie seulement : « {r.inconnus[0]} » n'est pas compris, et « {noms} » seul n'y répondrait pas."
        r.suggestions = proches(question)
        return r
    coupes += [m for m in re.findall(r"\bquel(?:le)?s? (\w+)", tourne) if racine(m) in restes]      # « quelle ville achète le plus »
    if coupes:
        mot = ecrits.get(coupes[0], coupes[0])
        proche = " Le plus proche : « par gouvernorat »." if coupes[0] in ("ville", "region") else ""
        r.refus = f"« {mot} » n'est pas un axe connu.{proche} Axes possibles ici : {_noms_axes(sujet, codes)}."
        return r
    r.compris.append(("Indicateur" if len(codes) == 1 else "Indicateurs", noms + (" (choisi par défaut)" if par_defaut else "")))
    if ecartes:                                                # un mot laissé sans le dire serait une réponse à une autre question
        r.laisses.append(f"« {'», « '.join(ecartes)} » n'a pas servi : la réponse donne « {noms} », pour toutes les données de la période.")
    permis = Q.axes_permis(sujet, codes)

    filtres: dict[str, list[str]] = {}
    for _, sens, *_ in (t for t in trouves if t[0] == "valeur"):
        possibles = [(a, x) for a, x in sens if a in permis]
        if possibles:
            a = possibles[0][0]
            for b, x in possibles:                             # deux campagnes du même nom : les deux
                if b == a and x not in filtres.setdefault(a, []):
                    filtres[a].append(x)
        elif sens[0] != ("statut", "Livrée"):                  # « quel transporteur livre... » : un verbe, pas un statut
            # répondre sans ce filtre donnerait un chiffre qui a l'air juste
            r.refus = f"« {sens[0][1]} » ({Q.AXES[sens[0][0]].libelle.lower()}) ne peut pas filtrer : {noms}. Axes possibles : {_noms_axes(sujet, codes)}."
            r.suggestions = []
            return r

    retenus: list[str] = []
    for _, sens, *_ in (t for t in trouves if t[0] == "axe"):
        a = next((x for x in sens if x in permis), None)
        if a is None:
            r.refus = f"« {Q.AXES[sens[0]].libelle} » n'est pas un axe de : {noms}. Axes possibles : {_noms_axes(sujet, codes)}."
            return r
        elif a in filtres and len(filtres[a]) == 1:
            continue                                           # « le canal application mobile » : un filtre, pas un axe
        elif a not in retenus:
            retenus.append(a)
    if contre and len(retenus) < 2:                                 # « Sfax contre Tunis » : une ligne pour chacun
        retenus += [a for a, x in filtres.items() if len(x) > 1 and a not in retenus][:1]
    if retenus.count("annee") and "periode" not in p:          # « le CA par année » : toutes les années
        p.update(periode="annees", liste=list(range(Q.PREMIERE_ANNEE, jour.year + 1))[-Q.ANNEES_MAX:])
    if p.get("periode") == "annees":
        retenus = [a for a in retenus if a != "annee"]
        if min(p["liste"]) < Q.PREMIERE_ANNEE or max(p["liste"]) > jour.year:
            r.refus = f"Les données vont de {Q.PREMIERE_ANNEE} à {jour.year}."
            return r
        if len(p["liste"]) > Q.ANNEES_MAX:
            r.refus = f"{Q.ANNEES_MAX} années au plus sur un même visuel."
            return r
    if evolution and p.get("periode") != "annees" and not p["comparer"] and not any(Q.AXES[a].temps for a in retenus) and len(retenus) < 2:
        retenus.append("mois")
    if len(retenus) > 2:
        r.laisses.append("Deux axes au plus : " + ", ".join(Q.AXES[a].libelle for a in retenus[2:]) + " laissé de côté.")
        retenus = retenus[:2]
    if retenus:
        r.compris.append(("Axe" if len(retenus) == 1 else "Axes", ", ".join(Q.AXES[a].libelle for a in retenus)))
    for a, x in filtres.items():
        r.compris.append((f"Filtre {Q.AXES[a].libelle.lower()}", ", ".join(x)))

    c = Q.Choix(sujet, codes, retenus, filtres, p.get("periode", "a-date"), annees=[str(a) for a in p.get("liste", [])])
    if c.periode == "perso":
        if p["debut"] > jour:
            r.refus = f"Cette période commence après les dernières données, du {jour:%d/%m/%Y}."
            return r
        c.debut, c.fin = p["debut"].isoformat(), p["fin"].isoformat()
    elif c.periode not in ("a-date", "annees") and not Q.PREMIERE_ANNEE <= int(c.periode) <= jour.year:
        r.refus = f"Les données vont de {Q.PREMIERE_ANNEE} à {jour.year}."
        return r
    if c.periode == str(jour.year):
        c.periode = "a-date"                                   # l'année en cours s'arrête aux dernières données
    r.compris.append(("Période", Q.libelle_periode(c, jour) + ("" if "periode" in p else " (non précisée)")))

    raisons = Q.raisons(c)
    lus = retenus or c.axes_lus
    temps = len(retenus) == 1 and Q.AXES[retenus[0]].temps
    c.visuel = "tableau" if len(codes) > 1 or len(retenus) == 2 else "carte" if not lus else "courbe" if temps else "barres"
    if voulu := next((s[0] for g, s, *_ in trouves if g == "visuel"), None):
        if raisons[voulu]:
            r.laisses.append(f"{Q.VISUELS[voulu]} impossible : {raisons[voulu]}. Voici : {Q.VISUELS[c.visuel].lower()}.")
        else:
            c.visuel = voulu
            r.compris.append(("Visuel", Q.VISUELS[voulu]))
    if p["comparer"]:
        an = Q.bornes(c, jour)[0].year
        if c.periode == "annees":
            pass                                               # les années sont déjà côte à côte
        elif len(retenus) == 2 or c.visuel in ("anneau", "secteurs") or an <= Q.PREMIERE_ANNEE:
            r.laisses.append("Comparaison à l'année précédente impossible avec ces choix.")
        else:
            c.comparer = True
            r.compris.append(("Comparaison", "année précédente"))
    Q.valider(c)
    r.choix = c
    return r


def proches(question: str, n: int = 3) -> list[str]:
    """Les indicateurs lisibles dont le nom ressemble le plus à la question."""
    from rapidfuzz import fuzz
    q = " ".join(m for m in mots(question) if m not in MOTS_VIDES)
    notes = [(fuzz.token_set_ratio(q, " ".join(mots(k["nom"]))), k["nom"]) for c, k in Q.catalogue().items() if Q.sujet_de(c)]
    return [nom for note, nom in sorted(notes, reverse=True)[:n] if note >= 45]
