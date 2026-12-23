"""
La campagne d'origine d'une visite.

Un clic sur une publicité, un email ou un SMS ouvre la boutique avec ?campagne=CMP0153.
La boutique garde la dernière campagne cliquée dans la session (attribution « dernier clic »,
comme l'historique), si elle est en cours ce jour-là :
- la commande passée dans la session lui est attribuée ;
- un compte créé dans la session la reçoit comme campagne d'acquisition, et le canal
  d'inscription suit le canal de la campagne.
"""
from marketing.operations import campagne_active
from tunishop.horloge import maintenant

PARAMETRE = "campagne"

CANAL_INSCRIPTION = {
    "facebook_ads": "reseaux_sociaux", "instagram_ads": "reseaux_sociaux", "tiktok_ads": "reseaux_sociaux",
    "influence": "reseaux_sociaux", "google_ads": "moteur_recherche_payant", "emailing": "emailing", "sms": "sms",
}


def noter_arrivee(request):
    """Lit ?campagne= ; renvoie l'identifiant retenu, ou None (absente, inconnue ou terminée)."""
    code = (request.GET.get(PARAMETRE) or "").strip().upper()
    if not code or not hasattr(request, "session"):
        return None
    c = campagne_active(code, maintenant().date())
    if c is None:
        return None
    request.session[PARAMETRE] = c.campagne_id
    return c.campagne_id


def campagne_de_la_session(request):
    """La dernière campagne cliquée, si elle est encore en cours aujourd'hui."""
    if not hasattr(request, "session"):
        return None
    return campagne_active(request.session.get(PARAMETRE), maintenant().date())
