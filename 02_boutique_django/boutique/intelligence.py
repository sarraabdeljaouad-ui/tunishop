"""
Résultats des analyses affichés dans la boutique.

La boutique lit TuniShop_ANALYTICS (vues du schéma courant) par une 2e connexion Django, « analytics »,
en lecture seule : seules des requêtes SELECT ou WITH passent, et rien n'est écrit dans l'OLTP.

- « Les clients achètent aussi » : courant.v_boutique_recos (07_analyses_ml) ;
- niveau de fidélité : courant.v_boutique_fidelite, tiré du segment RFM du jour (notebook 01 du data mining).

Si la connexion manque ou si une vue est absente, la zone est simplement masquée : la boutique ne tombe
jamais à cause des analyses. Les résultats sont gardés DUREE_CACHE secondes.
"""
import logging
import re

from django.conf import settings
from django.core.cache import cache
from django.db import connections

log = logging.getLogger(__name__)

ALIAS = "analytics"
DUREE_CACHE = 600
_LECTURE = re.compile(r"^\s*(SELECT|WITH)\b", re.IGNORECASE)

# Segment RFM du jour -> niveau montré au client (règle d'affichage). Le client ne voit jamais
# le nom du segment, ni sa probabilité de churn : seulement son niveau.
NIVEAUX = {
    "Champions": "or", "Fidèles": "or",
    "Fidèles potentiels": "argent", "À surveiller": "argent",
    "Nouveaux": "bronze", "À risque": "bronze", "Hibernants": "bronze", "Perdus": "bronze",
}
LIBELLES = {"or": "Or", "argent": "Argent", "bronze": "Bronze", "aucun": "Pas encore de niveau"}


def disponible():
    return ALIAS in settings.DATABASES


def lire(sql, params=()):
    """Lignes d'une requête de lecture sur TuniShop_ANALYTICS ; [] si la base ou la vue manque."""
    if not _LECTURE.match(sql):
        raise ValueError("Lecture seule : seules les requêtes SELECT ou WITH sont permises sur analytics.")
    if not disponible():
        return []
    try:
        with connections[ALIAS].cursor() as cur:
            cur.execute(sql, list(params))
            return [tuple(r) for r in cur.fetchall()]
    except Exception as e:          # vue absente, base arrêtée, droits : la zone est masquée
        log.warning("Lecture de TuniShop_ANALYTICS impossible : %s", e)
        return []


# ------------------------------------------------------------------ « Les clients achètent aussi »
def _toutes_les_recos():
    def calcul():
        recos = {}
        for produit_id, rang, reco in lire(
                "SELECT produit_id, rang, produit_reco_id FROM courant.v_boutique_recos ORDER BY produit_id, rang"):
            recos.setdefault(produit_id, []).append(reco)
        return recos
    return cache.get_or_set("boutique:recos_achetent_aussi", calcul, DUREE_CACHE)


def recos_pour(produit_id):
    """Identifiants proposés pour ce produit, dans l'ordre (rang 1 d'abord) ; [] si aucun."""
    return list(_toutes_les_recos().get(produit_id, []))


# ------------------------------------------------------------------ niveau de fidélité
def niveau_fidelite(client_id):
    """{"niveau": "or" | "argent" | "bronze" | "aucun", "libelle": ..., "date_photo": date ou None}."""
    def calcul():
        lignes = lire("SELECT TOP (1) segment_rfm, date_photo FROM courant.v_boutique_fidelite "
                      "WHERE client_id = %s ORDER BY segment_rfm", [client_id])
        if not lignes:
            return {"niveau": "aucun", "libelle": LIBELLES["aucun"], "date_photo": None}
        segment, date_photo = lignes[0]
        niveau = NIVEAUX.get(segment, "aucun")
        return {"niveau": niveau, "libelle": LIBELLES[niveau], "date_photo": date_photo}
    return cache.get_or_set(f"boutique:fidelite:{client_id}", calcul, DUREE_CACHE)
