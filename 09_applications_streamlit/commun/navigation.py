"""
Liste des écrans : l'ordre et les groupes de la barre latérale.
Les fiches ne sont pas dans la barre : on les ouvre depuis une liste ou depuis la recherche.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Ecran:
    cle: str             # nom du fichier et chemin de l'URL
    titre: str
    section: str
    icone: str
    visible: bool = True
    dossier: str = "back_office"     # dossier de l'écran
    periode: bool = True             # le sélecteur de période n'est montré que s'il sert à l'écran

    @property
    def chemin(self) -> str:
        return f"{self.dossier}/{self.cle}.py"


BACK_OFFICE: list[Ecran] = [
    Ecran("dashboard", "Dashboard", "Pilotage", ":material/dashboard:"),
    Ecran("requeteur", "Requêteur", "Pilotage", ":material/filter_alt:", periode=False),
    Ecran("commandes", "Commandes", "Ventes", ":material/shopping_bag:"),
    Ecran("clients", "Clients", "Ventes", ":material/group:"),
    Ecran("marketing", "Marketing", "Ventes", ":material/campaign:"),
    Ecran("produits", "Produits", "Catalogue", ":material/sell:"),
    Ecran("stocks", "Stocks", "Catalogue", ":material/inventory_2:"),
    Ecran("fournisseurs", "Fournisseurs", "Approvisionnement", ":material/factory:"),
    Ecran("achats", "Achats", "Approvisionnement", ":material/shopping_cart:"),
    Ecran("livraisons", "Livraisons", "Logistique", ":material/local_shipping:"),
    Ecran("finance", "Finance", "Finance", ":material/payments:"),
    Ecran("administration", "Administration", "Administration", ":material/settings:", periode=False),
    Ecran("chaine_de_nuit", "Chaîne de nuit", "Administration", ":material/schedule:", periode=False),
    Ecran("suivi_modeles", "Suivi des modèles", "Administration", ":material/monitoring:", periode=False),
    Ecran("fiche_commande", "Fiche commande", "Ventes", ":material/receipt_long:", visible=False, dossier="vue_360", periode=False),
    Ecran("fiche_client", "Fiche client", "Ventes", ":material/person:", visible=False, dossier="vue_360"),
    Ecran("fiche_produit", "Fiche produit", "Catalogue", ":material/package_2:", visible=False, dossier="vue_360"),
    Ecran("fiche_fournisseur", "Fiche fournisseur", "Approvisionnement", ":material/store:", visible=False, dossier="vue_360"),
]

VUE_360: list[Ecran] = [
    Ecran("recherche", "Recherche", "Vue 360", ":material/search:", dossier="vue_360", periode=False),
    Ecran("alertes_360", "Alertes 360", "Vue 360", ":material/notifications:", dossier="vue_360", periode=False),
    Ecran("voix_client", "Voix du client", "Vue 360", ":material/forum:", dossier="vue_360", periode=False),
    Ecran("fiche_transporteur", "Fiche transporteur", "Logistique", ":material/local_shipping:", visible=False, dossier="vue_360"),
]

ECRANS: list[Ecran] = BACK_OFFICE + VUE_360

SECTIONS = ["Pilotage", "Vue 360", "Ventes", "Catalogue", "Approvisionnement", "Logistique", "Finance",
            "Administration"]


def par_url(url_path: str) -> Ecran | None:
    """Écran d'une page de st.navigation (le Dashboard a une URL vide)."""
    for e in ECRANS:
        if (e.cle == "dashboard" and url_path in ("", "dashboard")) or e.cle == url_path:
            return e
    return None


def par_cle(cle: str) -> Ecran:
    for e in ECRANS:
        if e.cle == cle:
            return e
    raise KeyError(cle)
