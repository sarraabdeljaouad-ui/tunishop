"""
Le passage obligé de toute action du back-office : droit, transaction, journal.

executer(utilisateur, permission, action, objet_type, objet_id, resume, operation, avant=None)
    - refuse si l'utilisateur n'a pas le droit (journalisé « refusee ») ;
    - appelle operation() dans une transaction ; une exception métier (classe dont le nom finit par
      « Impossible ») est un refus, toute autre exception une erreur : dans les deux cas rien n'est écrit
      par l'opération, seul le journal garde la trace ;
    - renvoie (statut, message, resultat).
"""
import json

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from .models import JournalAction


def _json(x):
    if x is None:
        return ""
    return json.dumps(x, ensure_ascii=False, default=str, sort_keys=True)


def _ecrire(utilisateur, action, objet_type, objet_id, resume, statut, message="", avant=None, apres=None):
    return JournalAction.objects.create(
        horodatage=timezone.now(), utilisateur=utilisateur if getattr(utilisateur, "pk", None) else None,
        nom_utilisateur=getattr(utilisateur, "username", "") or "inconnu", action=action[:40],
        objet_type=objet_type[:30], objet_id=str(objet_id)[:30], resume=resume[:300], statut=statut,
        message=message, avant=_json(avant), apres=_json(apres), base=settings.DATABASES["default"]["NAME"])


def executer(utilisateur, permission, action, objet_type, objet_id, resume, operation, avant=None):
    if utilisateur is None or not utilisateur.is_active or not utilisateur.has_perm(f"backoffice.{permission}"):
        _ecrire(utilisateur, action, objet_type, objet_id, resume, "refusee", f"Droit « {permission} » absent.",
                avant=avant)
        return "refusee", f"Droit insuffisant : « {permission} ».", None
    try:
        with transaction.atomic():
            from . import services
            if services.mois_clos(timezone.now().date()):      # règle du 19/12/2026 : rien de daté dans un mois clos
                raise services.ActionImpossible("Le mois en cours est clos : aucune action datée dans un mois clos.")
            resultat = operation()
            apres = resultat if isinstance(resultat, (dict, list, str, int, float)) or resultat is None \
                else {"resultat": str(resultat)}
            _ecrire(utilisateur, action, objet_type, objet_id, resume, "reussie", avant=avant, apres=apres)
        return "reussie", resume, resultat
    except Exception as exc:                                  # noqa: BLE001 (tout est voulu) : tout est journalisé
        statut = "refusee" if type(exc).__name__.endswith("Impossible") else "erreur"
        _ecrire(utilisateur, action, objet_type, objet_id, resume, statut, f"{type(exc).__name__} : {exc}",
                avant=avant)
        return statut, str(exc), None
