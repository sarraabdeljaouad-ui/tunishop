"""
Opérations du service client.

La boutique crée les demandes ; le back-office y répondra (lot C).
Chaque opération vérifie l'état réel et lève DemandeImpossible sinon : rien n'est écrit.
"""
from django.db import transaction

from boutique.identifiants import prochain_identifiant

from .models import DemandeClient

LONGUEUR_MAX_MESSAGE = 1000


class DemandeImpossible(Exception):
    """Refus métier : le message est montré tel quel au client."""


@transaction.atomic
def creer_demande(client, commande_id, motif, message, moment):
    """Crée une demande ouverte sur une commande du client."""
    commande = client.commandes.filter(commande_id=commande_id).first()
    if commande is None:
        raise DemandeImpossible("Cette commande n'est pas dans ton historique.")
    if motif not in dict(DemandeClient.MOTIFS):
        raise DemandeImpossible("Choisis un motif dans la liste.")
    message = (message or "").strip()
    if not message:
        raise DemandeImpossible("Écris ta demande avant de l'envoyer.")
    if len(message) > LONGUEUR_MAX_MESSAGE:
        raise DemandeImpossible(f"Ta demande dépasse {LONGUEUR_MAX_MESSAGE} caractères.")
    if commande.demandes.filter(statut="ouverte").exists():
        raise DemandeImpossible(f"Une demande est déjà ouverte pour la commande {commande_id} : "
                                "le service client te répond dans « Mes demandes ».")
    return DemandeClient.objects.create(
        demande_id=prochain_identifiant("DEM"), client=client, commande=commande,
        motif=motif, message=message, statut="ouverte", date_demande=moment)


# ------------------------------------------------------------------ back-office
LONGUEUR_MAX_REPONSE = 2000


@transaction.atomic
def repondre_demande(demande_id, reponse, nom_repondant, moment):
    """Enregistre la réponse ; le client la lit dans « Mes demandes ». Aucun e-mail n'est envoyé."""
    d = DemandeClient.objects.select_for_update().filter(demande_id=demande_id).first()
    if d is None:
        raise DemandeImpossible(f"{demande_id} n'existe pas.")
    if d.statut == "close":
        raise DemandeImpossible(f"{demande_id} est close : elle ne reçoit plus de réponse.")
    reponse = (reponse or "").strip()
    if not reponse:
        raise DemandeImpossible("La réponse est vide.")
    if len(reponse) > LONGUEUR_MAX_REPONSE:
        raise DemandeImpossible(f"La réponse dépasse {LONGUEUR_MAX_REPONSE} caractères.")
    d.reponse, d.date_reponse, d.nom_repondant, d.statut = reponse, moment, nom_repondant, "repondue"
    d.save(update_fields=["reponse", "date_reponse", "nom_repondant", "statut"])
    return d


@transaction.atomic
def clore_demande(demande_id):
    d = DemandeClient.objects.select_for_update().filter(demande_id=demande_id).first()
    if d is None:
        raise DemandeImpossible(f"{demande_id} n'existe pas.")
    if d.statut == "close":
        raise DemandeImpossible(f"{demande_id} est déjà close.")
    d.statut = "close"
    d.save(update_fields=["statut"])
    return d
