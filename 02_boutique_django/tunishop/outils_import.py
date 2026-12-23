"""
Outils partagés par les commandes d'import de l'historique TuniShop.

Les grandes tables (commandes, lignes, paiements, livraisons, stocks...)
sont de l'historique : une commande de 2024 ne change plus. On applique
donc la règle « on ajoute ce qui manque » : les lignes déjà en base sont
laissées telles quelles, les absentes sont insérées par lots.
La commande reste relançable sans doublon, et rapide.
"""
import csv
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.management.base import CommandError

# Données de référence du dépôt de l'historique
DOSSIER_REFERENCE = Path(__file__).resolve().parents[2] / "01_donnees_reference" / "reference"

# Dernière commande de l'historique : au-delà, la base a reçu de l'activité (boutique ou simulation)
DERNIERE_COMMANDE_HISTORIQUE = "CMD0066268"


def refuser_base_active(ecrire):
    """
    Affiche la base visée et arrête l'import si elle contient déjà des commandes
    postérieures à l'historique : l'import y remettrait les anciennes valeurs du
    référentiel, du catalogue et du marketing.
    """
    from commandes.models import Commande
    base = settings.DATABASES["default"]["NAME"]
    ecrire(f"Base : {base}")
    if Commande.objects.filter(commande_id__gt=DERNIERE_COMMANDE_HISTORIQUE).exists():
        raise CommandError(f"Import refusé : la base {base} contient déjà des commandes après l'historique. "
                           "Rien n'a été écrit. Vérifier TUNISHOP_BASE dans .env.")


# SQL Server accepte au plus 2 100 paramètres par requête
PARAMETRES_MAX = 2000


def lire_csv(chemin):
    """Renvoie les lignes d'un CSV sous forme de dictionnaires {colonne: valeur}."""
    with open(chemin, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def en_date(texte):
    return date.fromisoformat(texte) if texte else None


def en_datetime(texte):
    return datetime.fromisoformat(texte) if texte else None


def en_decimal(texte):
    return Decimal(texte) if texte else None


def en_entier(texte):
    return int(texte) if texte else None


def en_booleen(texte):
    return texte == "True"


def ou_none(texte):
    """Une valeur vide (clé étrangère, texte facultatif) devient None, donc NULL."""
    return texte or None


def inserer_manquants(modele, objets):
    """
    Insère les objets absents de la table, par lots, et renvoie
    (nombre insérés, nombre déjà présents).
    La taille du lot dépend du nombre de colonnes, pour rester sous
    la limite de paramètres de SQL Server.
    """
    cle = modele._meta.pk.attname
    presents = set(modele.objects.values_list(cle, flat=True))
    a_inserer = [o for o in objets if getattr(o, cle) not in presents]
    nb_colonnes = len(modele._meta.concrete_fields)
    taille_lot = max(1, PARAMETRES_MAX // nb_colonnes)
    modele.objects.bulk_create(a_inserer, batch_size=taille_lot)
    return len(a_inserer), len(objets) - len(a_inserer)
