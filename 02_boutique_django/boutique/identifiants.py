"""Attribution des identifiants au format du jeu de données."""
from django.db import transaction

from .models import CompteurIdentifiant

# Préfixe : (application, modèle, nombre de chiffres)
FORMATS = {
    "CLI": ("clients", "Client", 6),
    "CMD": ("commandes", "Commande", 7),
    "LIG": ("commandes", "LigneCommande", 8),
    "PAY": ("commandes", "Paiement", 7),
    "LIV": ("logistique", "Livraison", 7),
    "MVT": ("stocks", "MouvementStock", 7),
    "RMB": ("sav", "Remboursement", 6),     # Remboursement d'une annulation payée en ligne
    "AVI": ("sav", "Avis", 6),              # Avis des clients
    "CF": ("achats", "CommandeFournisseur", 6),          # Commandes fournisseurs
    "LCF": ("achats", "LigneCommandeFournisseur", 7),
    "INV": ("stocks", "InventaireMensuel", 7),           # Photo du stock en fin de mois
    "CMP": ("marketing", "Campagne", 4),                  # Campagnes 2026
    "MKT": ("marketing", "DepenseMarketing", 6),          # Dépenses quotidiennes
    "PRM": ("marketing", "Promotion", 6),                 # Prix promotionnels
    "DEM": ("sav", "DemandeClient", 6),                   # Demandes au service client
}


def prochain_identifiant(prefixe: str) -> str:
    """
    Réserve et renvoie le prochain identifiant, par exemple « CMD0066269 ».

    À appeler à l'intérieur de la transaction qui crée l'enregistrement :
    si la transaction échoue, le numéro n'est pas consommé.
    """
    with transaction.atomic():
        compteur = CompteurIdentifiant.objects.select_for_update().get(prefixe=prefixe)
        compteur.dernier_numero += 1
        compteur.save(update_fields=["dernier_numero"])
        return f"{prefixe}{compteur.dernier_numero:0{compteur.largeur}d}"


def reserver_identifiants(prefixe: str, n: int) -> list:
    """Réserve n identifiants d'un coup (les 1 788 lignes d'un inventaire mensuel)."""
    with transaction.atomic():
        compteur = CompteurIdentifiant.objects.select_for_update().get(prefixe=prefixe)
        premier = compteur.dernier_numero + 1
        compteur.dernier_numero += n
        compteur.save(update_fields=["dernier_numero"])
        return [f"{prefixe}{k:0{compteur.largeur}d}" for k in range(premier, premier + n)]
