"""
Moteur du requêteur : des choix de l'écran à une requête SQL, sans Streamlit ni connexion.

- un sujet = une vue du schéma requeteur, avec un seul grain : les indicateurs d'une requête viennent du même sujet ;
- un indicateur = un code du catalogue, avec les axes que le catalogue lui donne, moins ceux que le grain interdit ;
- le SQL n'assemble que des morceaux écrits ici ; les valeurs des filtres et les dates passent en paramètres ;
- les règles des visuels sont dans raisons() : un visuel interdit a toujours une phrase qui l'explique.
"""
from __future__ import annotations

import calendar
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from functools import lru_cache

from commun import config
from commun.periode import PREMIERE_ANNEE, meme_jour_annee_precedente

LIGNES_MAX = 10_000
PARTS_MAX = 6                          # anneau et secteurs : au-delà, « Autres »
BARRES_MAX = 20
INDICATEURS_MAX = 6
ANNEES_MAX = 5                         # années comparées sur un même visuel
CATALOGUE = config.DOSSIER_APP / "assets" / "requeteur" / "catalogue.json"


class ChoixRefuse(ValueError):
    """Choix impossible : le message est montré tel quel."""


# ---------------------------------------------------------------- axes
@dataclass(frozen=True)
class Axe:
    cle: str                           # colonne de la vue
    libelle: str
    temps: bool = False
    ordre: tuple[str, ...] = ()        # ordre naturel, quand l'ordre alphabétique est faux


AXES = {a.cle: a for a in (
    Axe("annee", "Année", True), Axe("trimestre", "Trimestre", True), Axe("mois", "Mois", True),
    Axe("canal", "Canal"), Axe("appareil", "Appareil"), Axe("gouvernorat", "Gouvernorat"), Axe("statut", "Statut"),
    Axe("segment", "Segment de fidélité", ordre=("aucun", "bronze", "argent", "or")),
    Axe("entrepot", "Entrepôt"), Axe("mode_paiement", "Mode de paiement"),
    Axe("univers", "Univers"), Axe("sous_categorie", "Sous-catégorie"), Axe("produit", "Produit"),
    Axe("fournisseur", "Fournisseur"), Axe("pays", "Pays"), Axe("transporteur", "Transporteur"), Axe("zone", "Zone"),
    Axe("tranche_poids", "Tranche de poids", ordre=("Jusqu'à 1 kg", "De 1 à 2 kg", "De 2 à 5 kg", "De 5 à 10 kg", "De 10 à 20 kg", "Plus de 20 kg")),
    Axe("tranche_panier", "Tranche de panier", ordre=("Jusqu'à 100 DT", "De 100 à 200 DT", "De 200 à 400 DT", "Plus de 400 DT")),
    Axe("premiere_commande", "Première commande", ordre=("Oui", "Non")),
    Axe("canal_media", "Canal média"), Axe("campagne", "Campagne"), Axe("motif", "Motif"))}
TEMPS = tuple(a.cle for a in AXES.values() if a.temps)


# ---------------------------------------------------------------- indicateurs et sujets
@dataclass(frozen=True)
class Indicateur:
    code: str
    expression: str                    # agrégat T-SQL sur les colonnes de la vue
    axes: tuple[str, ...]              # axes hors temps
    cube: tuple[str, str] | None = None    # (cube, mesure) : la même valeur dans SSAS
    facteur_cube: float = 1.0
    nom_court: str | None = None

    @property
    def fiche(self) -> dict:
        return catalogue()[self.code]

    @property
    def colonne(self) -> str:
        """Nom de la colonne dans le résultat : kpi_01. Le même dans SQL Server et PostgreSQL."""
        return self.code.lower().replace("-", "_")

    @property
    def nom(self) -> str:
        return self.nom_court or self.fiche["nom"]

    @property
    def cumul(self) -> str:
        return self.fiche["cumul"]


@dataclass(frozen=True)
class Sujet:
    cle: str
    libelle: str
    grain: str
    vue: str
    date: str
    indicateurs: tuple[Indicateur, ...]
    calculs: dict = field(default_factory=dict)       # colonne : fonction de fenêtre, {axes} = axes choisis

    def indicateur(self, code: str) -> Indicateur:
        for i in self.indicateurs:
            if i.code == code:
                return i
        raise ChoixRefuse(f"{code} n'est pas dans le sujet « {self.libelle} ».")


@lru_cache(maxsize=1)
def catalogue() -> dict[str, dict]:
    """Les indicateurs du catalogue, dans l'ordre de leur code."""
    return {k["code"]: k for k in json.loads(CATALOGUE.read_text(encoding="utf-8"))}


def _part(haut: str, bas: str = "COUNT(*)") -> str:
    return f"CAST({haut} AS FLOAT) / NULLIF({bas}, 0)"


_CLIENTS = "COUNT(DISTINCT CASE WHEN est_valide = 1 THEN client_id END)"
_CA = "SUM(CASE WHEN est_reconnue = 1 THEN montant_total_ttc ELSE 0 END)"
_CA_HT = "SUM(CASE WHEN est_reconnue = 1 THEN montant_ht ELSE 0 END)"
_MARGE = "SUM(CASE WHEN est_reconnue = 1 THEN marge_brute_ht ELSE 0 END)"
_CIBLE = "SUM(CASE WHEN est_reconnue = 1 THEN taux_retour_cible ELSE 0 END)"
_RETOURS = "SUM(CASE WHEN est_reconnue = 1 THEN est_retournee ELSE 0 END)"
_LIEUX = ("transporteur", "entrepot", "gouvernorat")
I = Indicateur

SUJETS = {s.cle: s for s in (
    Sujet("commandes", "Commandes et chiffre d'affaires", "une ligne par commande", "v_commandes", "date_commande", (
        I("KPI-01", "COUNT(*)", ("canal", "appareil", "gouvernorat", "statut"), ("Ventes", "Commandes Passees")),
        I("KPI-04", _CA, ("canal", "gouvernorat"), ("Ventes", "CA Reconnu TTC"), nom_court="CA reconnu TTC"),
        I("KPI-10", _part(_CA, "SUM(est_reconnue)"), ("canal", "segment"), ("Ventes", "Panier Moyen TTC")),
        I("KPI-34", "SUM(est_reconnue)", ("canal", "gouvernorat"), ("Ventes", "Commandes Reconnues")),
        I("KPI-02", "SUM(est_valide)", ("canal", "gouvernorat"), ("Marketing Clients", "Commandes Hors Echec Paiement")),
        I("KPI-03", "SUM(montant_total_ttc)", ("canal",), ("Ventes", "CA Commande TTC")),
        I("KPI-06", "SUM(CASE WHEN est_reconnue = 1 THEN montant_total_ttc - montant_retours_ttc ELSE 0 END)", ("canal",),
          ("Ventes", "CA Net TTC"), nom_court="CA net TTC"),
        I("KPI-49", _part("SUM(CASE WHEN est_reconnue = 1 THEN nb_articles ELSE 0 END)", "SUM(est_reconnue)"), ("canal", "gouvernorat"),
          ("Ventes", "Articles Par Commande")),
        I("KPI-11", _part("SUM(est_application_mobile)"), ("gouvernorat",), ("Ventes", "Part Application Mobile")),
        I("KPI-12", _part("SUM(est_payable_livraison)"), ("gouvernorat", "canal"), ("Ventes", "Part Paiement A La Livraison")),
        I("KPI-13", _part("SUM(est_echec_en_ligne)", "SUM(est_en_ligne)"), ("mode_paiement",), ("Ventes", "Taux Echec Paiement En Ligne")),
        I("KPI-35", _part("SUM(est_annulee)"), ("canal", "gouvernorat"), ("Ventes", "Taux Annulation")),
        I("KPI-21", _part("SUM(est_annulee_rupture)"), ("entrepot",), ("Ventes", "Taux Annulation Rupture")),
        I("KPI-36", _part("SUM(est_refusee)", "SUM(est_refusee) + SUM(est_reconnue)"), ("canal", "gouvernorat"),
          ("Ventes", "Taux Refus Tous Modes")),
    )),
    Sujet("clients", "Clients", "une ligne par commande ; un client compte une fois", "v_commandes", "date_commande", (
        I("KPI-30", _CLIENTS, ("segment", "gouvernorat"), ("Marketing Clients", "Clients Actifs")),
        I("KPI-51", "SUM(est_premiere_commande)", ("canal", "gouvernorat"), ("Marketing Clients", "Nouveaux Clients")),
        I("KPI-31", _part("SUM(CASE WHEN est_valide = 1 AND rang_client = 2 THEN 1 ELSE 0 END)", _CLIENTS), ("segment",),
          ("Marketing Clients", "Taux Reachat")),
        I("KPI-52", _part(_CA, _CLIENTS), ("canal", "gouvernorat"), ("Marketing Clients", "CA Par Client Actif")),
    ), {"rang_client": "ROW_NUMBER() OVER (PARTITION BY {axes}client_id, est_valide ORDER BY commande_id)"}),
    Sujet("ventes", "Produits et marge", "une ligne par article commandé", "v_ventes", "date_commande", (
        I("KPI-07", _CA_HT, ("univers", "sous_categorie", "produit"), ("Ventes", "CA HT Reconnu"), nom_court="CA reconnu HT"),
        I("KPI-08", _MARGE, ("univers", "sous_categorie", "produit", "fournisseur"), ("Ventes", "Marge Brute Reconnue HT")),
        I("KPI-09", _part(_MARGE, _CA_HT), ("univers", "sous_categorie"), ("Ventes", "Taux Marge Brute")),
        I("KPI-50", _part("SUM(CASE WHEN est_reconnue = 1 THEN montant_remise_promo_ttc ELSE 0 END)",
                          "SUM(CASE WHEN est_reconnue = 1 THEN montant_brut_ttc ELSE 0 END)"), ("univers",), ("Ventes", "Taux Remise Produit")),
    )),
    Sujet("retours", "Retours face à la cible", "une ligne par article commandé", "v_ventes", "date_commande", (
        I("KPI-18", _part(_RETOURS, "SUM(est_reconnue)"), ("univers", "sous_categorie", "produit"), ("Livraisons", "Taux Retour Lignes")),
        I("KPI-37", _part(_CIBLE, "SUM(est_reconnue)"), ("univers", "sous_categorie"), ("Livraisons", "Taux Retour Cible")),
        I("KPI-38", f"{_part(_RETOURS, 'SUM(est_reconnue)')} - {_part(_CIBLE, 'SUM(est_reconnue)')}", ("univers", "sous_categorie"),
          ("Livraisons", "Ecart Retour Cible"), 100.0),
    )),
    Sujet("remboursements", "Remboursements", "une ligne par demande, à la date de la demande", "v_remboursements", "date_demande", (
        I("KPI-56", "SUM(montant_verse_ttc)", ("motif",), ("Livraisons", "Montant Rembourse TTC")),
        I("KPI-55", _part("SUM(jours_traitement)", "COUNT(jours_traitement)"), ("motif",), ("Livraisons", "Delai Moyen Remboursement J")),
    )),
    Sujet("livraisons", "Livraisons", "une ligne par colis, à la date d'expédition", "v_livraisons", "date_expedition", (
        I("KPI-14", _part("SUM(est_livree_a_temps)", "SUM(est_livree)"), (*_LIEUX, "zone"), ("Livraisons", "OTD")),
        I("KPI-42", _part("SUM(est_en_retard)", "SUM(est_livree)"), _LIEUX, ("Livraisons", "Taux Retard")),
        I("KPI-43", _part("SUM(jours_retard)", "SUM(est_en_retard)"), _LIEUX, ("Livraisons", "Retard Moyen J")),
        I("KPI-15", _part("SUM(jours_transport)", "COUNT(jours_transport)"), ("transporteur", "zone", "entrepot")),
        I("KPI-41", _part("SUM(CASE WHEN est_livree = 1 THEN delai_livraison_j ELSE 0 END)", "SUM(est_livree)"), _LIEUX,
          ("Livraisons", "Delai Commande Livraison J")),
        I("KPI-44", _part("SUM(est_livree_premier_passage)", "SUM(est_livree)"), _LIEUX, ("Livraisons", "Taux Livraison 1er Passage")),
        I("KPI-17", _part("SUM(cout_transport_ht)"), ("transporteur", "zone", "tranche_poids"), ("Livraisons", "Cout Transport Moyen HT")),
        I("KPI-16", _part("SUM(est_payable_refusee)", "SUM(est_payable_close)"), ("transporteur", "premiere_commande", "tranche_panier"),
          ("Livraisons", "Taux Refus A La Livraison"), nom_court="Taux de refus à la livraison"),
    )),
    Sujet("stock", "Stock", "une ligne par produit, entrepôt et fin de mois", "v_stock", "date_inventaire", (
        I("KPI-22", "SUM(CASE WHEN date_inventaire = dernier_inventaire THEN valeur_stock_ht ELSE 0 END)", ("entrepot", "univers", "produit"),
          ("Stock", "Valeur Stock HT")),
        I("KPI-48", _part("SUM(est_rupture)"), ("entrepot", "univers", "produit"), ("Stock", "Taux Rupture Stock")),
    ), {"dernier_inventaire": "MAX(date_inventaire) OVER ({temps})"}),
    Sujet("achats", "Achats fournisseurs", "une ligne par produit commandé, à la date de la commande", "v_achats", "date_commande", (
        I("KPI-24", _part("SUM(quantite_recue)", "SUM(quantite_commandee_recue)"), ("fournisseur",), ("Achats", "Taux Service Fournisseur")),
        I("KPI-25", _part("SUM(ecart_date_prevue)", "COUNT(ecart_date_prevue)"), ("fournisseur", "pays")),
        I("KPI-45", _part("SUM(jours_retard)", "COUNT(jours_retard)"), ("fournisseur",), ("Achats", "Retard Appro Par Ligne J")),
        I("KPI-46", _part("SUM(jours_appro)", "COUNT(jours_appro)"), ("fournisseur",), ("Achats", "Delai Moyen Appro J")),
        I("KPI-47", _part("SUM(est_partielle)", "SUM(est_recue)"), ("fournisseur",), ("Achats", "Taux Rupture Fournisseur")),
    )),
    Sujet("marketing", "Marketing", "une ligne par campagne et par jour", "v_marketing", "date_depense", (
        I("KPI-26", "SUM(depense_ht)", ("canal_media", "campagne"), ("Marketing Clients", "Depense HT")),
        I("KPI-27", _part("SUM(ca_attribue_ttc)", "SUM(depense_ht)"), ("canal_media", "campagne"), ("Marketing Clients", "ROAS")),
        I("KPI-28", _part("SUM(depense_ht)", "SUM(clics)"), ("canal_media", "campagne"), ("Marketing Clients", "CPC")),
        I("KPI-29", _part("SUM(depense_ht)", "SUM(nouveaux_clients_attribues)"), ("canal_media", "campagne"), ("Marketing Clients", "CAC")),
        I("KPI-53", _part("SUM(commandes_attribuees)", "SUM(clics)"), ("canal_media", "campagne"), ("Marketing Clients", "Taux Conversion")),
    )),
    Sujet("paiements", "Paiements", "une ligne par tentative de paiement", "v_paiements", "date_paiement", (
        I("KPI-40", _part("SUM(1 - est_reussi)"), ("mode_paiement",), ("Ventes", "Taux Echec Par Tentative")),
        I("KPI-33", _part("SUM(jours_reversement)", "COUNT(jours_reversement)"), ("transporteur",)),
    )),
    Sujet("avis", "Avis clients", "une ligne par avis, à la date de l'avis", "v_avis", "date_avis", (
        I("KPI-20", _part("SUM(note)", "COUNT(note)"), ("produit", "transporteur"), ("Livraisons", "Note Moyenne")),
        I("KPI-54", _part("SUM(est_negatif)"), ("produit", "transporteur"), ("Livraisons", "Part Avis Negatifs")),
    )),
)}

# indicateurs du catalogue que le requêteur ne sait pas encore lire, et pourquoi
ABSENTS = {
    "KPI-05": "Remboursements datés de la commande : croise deux sujets",
    "KPI-19": "Compte des sous-catégories : lire KPI-38 par sous-catégorie",
    "KPI-23": "Croise le stock et les ventes",
    "KPI-32": "Fiche client à une date d'arrêté, sans période",
    "KPI-39": "Croise les retours et les livraisons",
    "KPI-57": "Parcours de navigation : lire l'écran Marketing, onglet Entonnoir",
}
# axes du catalogue écartés par le grain de la vue
AXES_ECARTES = {
    ("KPI-03", "univers"): "une commande peut contenir plusieurs univers",
    ("KPI-04", "univers"): "une commande peut contenir plusieurs univers : prendre KPI-07",
    ("KPI-21", "univers"): "une commande peut contenir plusieurs univers",
    ("KPI-06", "univers"): "une commande peut contenir plusieurs univers",
    ("KPI-16", "retard"): "un colis refusé n'a pas de date de livraison",
    ("KPI-18", "motif"): "le motif est porté par la demande, pas par l'article vendu",
    ("KPI-20", "retard"): "pas encore dans la vue des avis",
    ("KPI-31", "cohorte"): "pas encore dans la vue des commandes",
}


def sujet_de(code: str) -> Sujet | None:
    return next((s for s in SUJETS.values() if any(i.code == code for i in s.indicateurs)), None)


# ---------------------------------------------------------------- choix de l'utilisateur
VISUELS = {"tableau": "Tableau", "barres": "Barres", "courbe": "Courbe", "anneau": "Anneau", "secteurs": "Secteurs", "carte": "Carte"}
TAILLES = {"petit": "Petit", "moyen": "Moyen", "grand": "Grand"}


@dataclass
class Choix:
    sujet: str = "commandes"
    indicateurs: list[str] = field(default_factory=list)
    axes: list[str] = field(default_factory=list)
    filtres: dict[str, list] = field(default_factory=dict)
    periode: str = "a-date"            # a-date, une année (2025), ou perso
    debut: str | None = None           # période perso, AAAA-MM-JJ
    fin: str | None = None
    visuel: str = "tableau"
    taille: str = "moyen"
    valeurs: bool = True               # afficher les valeurs sur le graphique
    comparer: bool = False             # comparer à l'année précédente
    annees: list[str] = field(default_factory=list)    # période « annees » : une couleur par année

    def __post_init__(self) -> None:
        if self.periode != "annees":
            self.annees = []
        elif isinstance(self.annees, list) and all(isinstance(a, str) for a in self.annees):
            self.annees = sorted(set(self.annees))
            self.axes = [a for a in self.axes if a != "annee"]         # l'année est déjà la série
            if len(self.annees) == 1:                          # une seule année cochée : une année, tout simplement
                self.periode, self.annees = self.annees[0], []

    @property
    def axes_lus(self) -> list[str]:
        """Axes de la requête : ceux qui sont choisis, et l'année quand plusieurs années sont comparées."""
        return [*self.axes, "annee"] if self.periode == "annees" else self.axes

    @property
    def par_annee(self) -> bool:
        """Une série par année, sur un autre axe. Sans autre axe, l'année est l'axe du graphique."""
        return self.periode == "annees" and bool(self.axes)

    def en_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def depuis_json(cls, texte: str) -> "Choix":
        """Une requête enregistrée est relue avec les mêmes contrôles qu'un choix fait à l'écran."""
        try:
            d = json.loads(texte)
            c = cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})
        except (TypeError, ValueError, AttributeError) as exc:
            raise ChoixRefuse("Requête enregistrée illisible.") from exc
        valider(c)
        return c


def axes_permis(sujet: str, indicateurs: list[str]) -> list[str]:
    """Axes communs à tous les indicateurs choisis : le temps, puis les autres."""
    s = SUJETS[sujet]
    choisis = [s.indicateur(c) for c in indicateurs] or list(s.indicateurs)
    communs = [a for a in AXES if not AXES[a].temps and all(a in i.axes for i in choisis)]
    return [*TEMPS, *(communs if indicateurs else [a for a in AXES if any(a in i.axes for i in choisis)])]


def valider(c: Choix) -> None:
    if c.sujet not in SUJETS:
        raise ChoixRefuse("Sujet inconnu.")
    if not c.indicateurs:
        raise ChoixRefuse("Choisir au moins un indicateur.")
    if len(c.indicateurs) > INDICATEURS_MAX or len(set(c.indicateurs)) != len(c.indicateurs):
        raise ChoixRefuse(f"{INDICATEURS_MAX} indicateurs différents au plus.")
    permis = axes_permis(c.sujet, c.indicateurs)
    if len(c.axes) > 2 or len(set(c.axes)) != len(c.axes):
        raise ChoixRefuse("Deux axes différents au plus.")
    for a in [*c.axes, *c.filtres]:
        if a not in permis:
            raise ChoixRefuse(f"L'axe « {AXES[a].libelle if a in AXES else a} » n'existe pas pour tous les indicateurs choisis.")
    if any(AXES[a].temps for a in c.filtres):
        raise ChoixRefuse("Le temps se filtre par la période.")
    if any(not isinstance(v, list) or not all(isinstance(x, str) for x in v) for v in c.filtres.values()):
        raise ChoixRefuse("Filtre illisible.")
    if c.taille not in TAILLES or c.visuel not in VISUELS:
        raise ChoixRefuse("Visuel ou taille inconnus.")
    if raison := raisons(c)[c.visuel]:
        raise ChoixRefuse(f"{VISUELS[c.visuel]} : {raison}.")
    if c.periode == "perso":
        try:
            if date.fromisoformat(c.debut) > date.fromisoformat(c.fin):
                raise ChoixRefuse("La date de début est après la date de fin.")
        except TypeError as exc:
            raise ChoixRefuse("Dates de la période manquantes.") from exc
    elif c.periode == "annees":
        if not isinstance(c.annees, list) or not 2 <= len(c.annees) <= ANNEES_MAX or not all(re.fullmatch(r"20\d\d", str(a)) for a in c.annees):
            raise ChoixRefuse(f"Cocher de 2 à {ANNEES_MAX} années.")
        if c.comparer:
            raise ChoixRefuse("Les années sont déjà côte à côte : pas de comparaison en plus.")
    elif c.periode != "a-date" and not re.fullmatch(r"20\d\d", c.periode):
        raise ChoixRefuse("Période inconnue.")


def raisons(c: Choix) -> dict[str, str | None]:
    """Pour chaque visuel : None s'il est permis, sinon la raison."""
    s = SUJETS[c.sujet]
    axes = c.axes or c.axes_lus                                # plusieurs années sans autre axe : l'année est l'axe
    un, n_axes = len(c.indicateurs) == 1, len(axes)
    temps = n_axes == 1 and AXES[axes[0]].temps
    plusieurs = "un graphique porte un seul indicateur"
    deux = "deux axes ne se lisent que dans un tableau"
    r: dict[str, str | None] = dict.fromkeys(VISUELS)
    r["carte"] = plusieurs if not un else ("une carte montre une seule période" if c.periode == "annees" else "une carte n'a pas d'axe : décocher les axes" if n_axes else None)
    r["barres"] = plusieurs if not un else (deux if n_axes == 2 else ("choisir un axe" if not n_axes else None))
    r["courbe"] = plusieurs if not un else (deux if n_axes == 2 else (None if temps else "il faut un axe de temps (année, trimestre ou mois)"))
    if not un:
        rond = plusieurs
    elif not s.indicateur(c.indicateurs[0]).cumul.startswith("Oui"):
        rond = "cet indicateur ne s'additionne pas"
    elif n_axes == 2:
        rond = deux
    elif c.periode == "annees":
        rond = "un anneau montre une seule période"
    elif not n_axes:
        rond = "choisir un axe"
    else:
        rond = "le temps se lit en courbe ou en barres" if temps else None
    r["anneau"] = r["secteurs"] = rond
    return r


# ---------------------------------------------------------------- période
def bornes(c: Choix, date_donnees: date) -> tuple[date, date]:
    if c.periode == "perso":
        return date.fromisoformat(c.debut), date.fromisoformat(c.fin)
    if c.periode == "annees":                                  # la dernière année donne le jour d'arrêt de toutes
        derniere = int(c.annees[-1])
        return date(int(c.annees[0]), 1, 1), date_donnees if derniere == date_donnees.year else date(derniere, 12, 31)
    if c.periode == "a-date":
        return date(date_donnees.year, 1, 1), date_donnees
    return date(int(c.periode), 1, 1), date(int(c.periode), 12, 31)


def plages(c: Choix, debut: date, fin: date) -> list[tuple[date, date]]:
    """Une plage, ou une par année comparée. Toutes s'arrêtent au même jour : une année en cours ne se compare pas à des années entières."""
    if c.periode != "annees":
        return [(debut, fin)]
    return [(date(a, 1, 1), date(a, fin.month, min(fin.day, calendar.monthrange(a, fin.month)[1]))) for a in map(int, c.annees)]


def annee_precedente(debut: date, fin: date) -> tuple[date, date]:
    """Même période, un an plus tôt. Le 28 février d'une année simple devient le 29 si le mois entier était choisi."""
    d, f = meme_jour_annee_precedente(debut), meme_jour_annee_precedente(fin)
    if (fin.month, fin.day) == (2, 28) and f.year % 4 == 0:
        f = date(f.year, 2, 29)
    return d, f


def a_date(date_donnees: date) -> str:
    return f"{date_donnees.year}" + ("" if (date_donnees.month, date_donnees.day) == (12, 31) else " à date")


def libelle_periode(c: Choix, date_donnees: date) -> str:
    if c.periode == "a-date":
        return a_date(date_donnees)
    if c.periode == "annees":
        fin = bornes(c, date_donnees)[1]
        entieres = (fin.month, fin.day) == (12, 31)
        return ", ".join(c.annees[:-1]) + f" et {c.annees[-1]}" + ("" if entieres else f", du 01/01 au {fin:%d/%m} de chaque année")
    if c.periode == "perso":
        return "du {:%d/%m/%Y} au {:%d/%m/%Y}".format(*bornes(c, date_donnees))
    return c.periode


def periodes(date_donnees: date) -> dict[str, str]:
    p = {"a-date": f"Année {a_date(date_donnees)}"}
    p |= {str(a): f"Année {a}" for a in range(date_donnees.year - 1, PREMIERE_ANNEE - 1, -1)}
    return p | {"annees": "Comparer plusieurs années", "perso": "Autres dates"}


def titre(c: Choix, date_donnees: date | None = None) -> str:
    """Titre de l'aperçu. Sans date : nom proposé à l'enregistrement, qui reste vrai quand la période avance."""
    s = SUJETS[c.sujet]
    noms = [s.indicateur(i).nom for i in c.indicateurs]
    t = noms[0] if len(noms) == 1 else f"{len(noms)} indicateurs"
    if axes := c.axes or c.axes_lus:
        t += " par " + " et ".join(AXES[a].libelle.lower() for a in axes)
    return f"{t} · {libelle_periode(c, date_donnees)}" if date_donnees else t


# ---------------------------------------------------------------- SQL
def construire(c: Choix, debut: date, fin: date, schema: str = "requeteur") -> tuple[str, tuple]:
    """(requête T-SQL, paramètres). Une ligne par combinaison d'axes, une colonne par indicateur (kpi_01)."""
    valider(c)
    s = SUJETS[c.sujet]
    indicateurs = [s.indicateur(i) for i in c.indicateurs]
    axes, dates = c.axes_lus, plages(c, debut, fin)
    ou, params = [" OR ".join([f"{s.date} BETWEEN ? AND ?"] * len(dates))], [d for p in dates for d in p]
    if len(dates) > 1:
        ou = [f"({ou[0]})"]
    for axe, valeurs in c.filtres.items():
        if valeurs:
            ou.append(f"{axe} IN ({', '.join('?' * len(valeurs))})")
            params += valeurs
    condition = "\n   AND ".join(ou)
    source = f"{schema}.{s.vue}"
    calculs = {n: x for n, x in s.calculs.items() if any(n in i.expression for i in indicateurs)}
    if calculs:
        temps = ", ".join(a for a in axes if AXES[a].temps)
        mots = {"axes": "".join(a + ", " for a in axes), "temps": f"PARTITION BY {temps}" if temps else ""}
        fenetres = "".join(f",\n               {x.format(**mots)} AS {n}" for n, x in calculs.items())
        dedans = condition.replace("\n   AND", "\n           AND")
        source = f"(SELECT v.*{fenetres}\n          FROM {source} AS v\n         WHERE {dedans}) AS x"
        condition = ""
    colonnes = [*axes, *(f"{i.expression} AS {i.colonne}" for i in indicateurs)]
    requete = f"SELECT TOP ({LIGNES_MAX + 1})\n       " + ",\n       ".join(colonnes) + f"\n  FROM {source}"
    if condition:
        requete += f"\n WHERE {condition}"
    if axes:
        requete += f"\n GROUP BY {', '.join(axes)}\n ORDER BY {', '.join(axes)}"
    return requete, tuple(params)


def litterale(requete: str, params: tuple) -> str:
    """La même requête, avec ses valeurs, pour la lire ou la rejouer dans SSMS."""
    valeurs = iter(params)

    def ecrire(m):
        if m[0] != "?":
            return m[0]
        v = next(valeurs)
        return f"'{v:%Y%m%d}'" if isinstance(v, date) else "N'" + str(v).replace("'", "''") + "'"
    return re.sub(r"'[^']*'|\?", ecrire, requete)


def valeurs_axe(c_sujet: str, axe: str, schema: str = "requeteur") -> str:
    """Requête des valeurs proposées par un filtre."""
    if axe not in axes_permis(c_sujet, []):
        raise ChoixRefuse("Axe inconnu pour ce sujet.")
    return f"SELECT DISTINCT {axe} AS valeur FROM {schema}.{SUJETS[c_sujet].vue} ORDER BY valeur"


# ---------------------------------------------------------------- résultat
def annee_suivante(axe: str, valeur):
    """La clé d'un axe de temps, un an plus tard : pour mettre l'année précédente en face."""
    if axe == "annee":
        return int(valeur) + 1
    return f"{int(str(valeur)[:4]) + 1}{str(valeur)[4:]}"


def cle_tri(axe: str, valeur) -> tuple:
    a = AXES[axe]
    if a.ordre:
        return (a.ordre.index(valeur), "") if valeur in a.ordre else (len(a.ordre), str(valeur))
    return (0, valeur if isinstance(valeur, (int, float)) else str(valeur))


def en_tete_csv(c: Choix, date_donnees: date, nuit: datetime | None, auteur: str | None, debut: date, fin: date) -> list[tuple[str, str]]:
    """Ce qu'il faut pour relire un export plus tard : source, filtres, date des données, auteur."""
    s = SUJETS[c.sujet]
    filtres = " ; ".join(f"{AXES[a].libelle} = {', '.join(v)}" for a, v in c.filtres.items() if v)
    return [("Titre", titre(c, date_donnees)), ("Source", f"requeteur.{s.vue} ({s.grain})"),
            ("Période", " ; ".join(f"{d:%d/%m/%Y} au {f:%d/%m/%Y}" for d, f in plages(c, debut, fin))), ("Filtres", filtres or "aucun"),
            ("Données au", f"{nuit:%d/%m/%Y %H:%M}" if nuit else f"{date_donnees:%d/%m/%Y}"), ("Auteur", auteur or "lecture sans compte")]
