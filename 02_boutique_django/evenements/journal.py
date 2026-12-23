"""Enregistrement des événements du parcours client."""
from tunishop.horloge import maintenant

from .models import Evenement

TYPES_VALIDES = {code for code, _ in Evenement.TYPES}


def cle_session(request) -> str:
    """Clé de la session du visiteur ; la crée si elle n'existe pas encore.
    Une session de la simulation garde sa clé SIM-…, posée côté serveur."""
    sim = request.session.get("sim")
    if sim:
        return sim["cle"]
    if not request.session.session_key:
        request.session.save()
    return request.session.session_key


def enregistrer(type_evenement, request=None, *, session_cle=None, client=None,
                produit=None, commande=None, valeur=None, **details):
    """
    Ajoute une ligne au journal.

    Depuis une vue : enregistrer("vue_produit", request, produit=p)
    Depuis la simulation (pas de requête) : enregistrer(..., session_cle="SIM-...", client=c)
    """
    if type_evenement not in TYPES_VALIDES:
        raise ValueError(f"Type d'événement inconnu : {type_evenement}")
    if request is not None:
        session_cle = session_cle or cle_session(request)
        if client is None and request.user.is_authenticated:
            client = getattr(request.user, "client", None)
    if not session_cle:
        raise ValueError("Un événement doit avoir une session.")
    return Evenement.objects.create(
        horodatage=maintenant(), session_cle=session_cle, client=client,
        type_evenement=type_evenement, produit=produit, commande=commande,
        valeur=valeur, details=details or None,
    )
