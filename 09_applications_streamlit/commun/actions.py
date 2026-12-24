"""
SEULE porte d'écriture du back-office : les actions passent par les opérations métier de la boutique Django
(logistique, achats, stocks, marketing...) et par backoffice.journal.executer (droit, transaction, journal).
Les lectures restent dans donnees.py, en lecture seule.

- Django est chargé une fois, sur la base config.BASE_ACTIONS (TuniShop_OLTP_TEST par défaut) ;
- se connecter : compte Django de la boutique ; la session Streamlit ne garde que l'identifiant, jamais le
  mot de passe ;
- sans Django (tests, poste sans la boutique), disponible() est faux : les boutons restent désactivés.
"""
from __future__ import annotations

import os
import sys

import pandas as pd
import streamlit as st

from commun import config

CLE_AGENT = "agent_backoffice"


@st.cache_resource(show_spinner=False)
def _demarrer() -> tuple[bool, str | None]:
    if os.environ.get("TUNISHOP_SANS_ACTIONS"):                # tests sans boutique
        return False, "désactivé pour les tests"
    if config.DEMO:
        return False, "démo en lecture seule"
    try:
        dossier = str(config.DOSSIER_DJANGO)
        if dossier not in sys.path:
            sys.path.insert(0, dossier)
        os.environ["TUNISHOP_BASE"] = config.BASE_ACTIONS      # lu par tunishop/settings.py (Django seul)
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tunishop.settings")
        import django
        django.setup()
        from backoffice.models import JournalAction
        from django.db import connection
        if JournalAction._meta.db_table not in connection.introspection.table_names():
            return False, (f"table du journal absente dans {config.BASE_ACTIONS} : lancer "
                           f"« python manage.py migrate backoffice » sur cette base, puis relancer l'application")
        return True, None
    except Exception as exc:                                   # boutique absente, .env absent, pilote...
        return False, f"{type(exc).__name__} : {exc}"


def disponible() -> bool:
    return _demarrer()[0]


def raison_indisponible() -> str | None:
    return _demarrer()[1]


def _connexions():
    from django.db import close_old_connections
    close_old_connections()


# ---------------------------------------------------------------- connexion
def agent() -> dict | None:
    return st.session_state.get(CLE_AGENT)


def connecter(nom: str, mot_de_passe: str) -> str | None:
    """Rend None si la connexion réussit, sinon un message."""
    if not disponible():
        return "Actions indisponibles : " + (raison_indisponible() or "")
    _connexions()
    from django.contrib.auth import authenticate
    u = authenticate(username=nom.strip(), password=mot_de_passe)
    if u is None or not u.is_active:
        return "Nom d'utilisateur ou mot de passe incorrect."
    droits = sorted(p.split(".", 1)[1] for p in u.get_all_permissions() if p.startswith("backoffice."))
    st.session_state[CLE_AGENT] = {"id": u.pk, "nom": u.get_username(), "superutilisateur": u.is_superuser,
                                   "roles": sorted(u.groups.values_list("name", flat=True)), "droits": droits}
    return None


def deconnecter() -> None:
    st.session_state.pop(CLE_AGENT, None)


def peut(permission: str) -> bool:
    a = agent()
    return bool(a) and (a["superutilisateur"] or permission in a["droits"])


def _utilisateur():
    from django.contrib.auth import get_user_model
    a = agent()
    return get_user_model().objects.filter(pk=a["id"]).first() if a else None


# ---------------------------------------------------------------- exécution
def executer(permission: str, action: str, objet_type: str, objet_id: str, resume: str, operation,
             avant=None) -> tuple[str, str]:
    """Lance une opération par le journal ; vide le cache des lectures si elle a réussi."""
    if not disponible():
        return "erreur", "Actions indisponibles."
    _connexions()
    from backoffice.journal import executer as executer_django
    statut, message, _ = executer_django(_utilisateur(), permission, action, objet_type, objet_id, resume,
                                         operation, avant=avant)
    if statut == "reussie":
        from commun import donnees
        donnees.vider_cache()
    return statut, message


def journal(n: int = 50) -> pd.DataFrame:
    if not disponible():
        return pd.DataFrame()
    _connexions()
    from backoffice.models import JournalAction
    lignes = JournalAction.objects.order_by("-horodatage", "-id").values(
        "horodatage", "nom_utilisateur", "action", "objet_type", "objet_id", "resume", "statut", "message",
        "base")[:n]
    return pd.DataFrame(list(lignes))


# ---------------------------------------------------------------- actions du lot 1
def prevenir_client(commande_id: str, message: str) -> tuple[str, str]:
    """Aucun e-mail n'est envoyé : le message est inscrit au journal seulement."""
    texte = message.strip()
    return executer("agir_ventes", "prevenir_client", "commande", commande_id,
                    f"Message au client de la commande {commande_id} (non envoyé)",
                    lambda: {"message": texte, "envoi": "aucun, journal seulement"})


# ================================================================ lot 2 : lectures dans la base des actions
def _maintenant():
    from tunishop.horloge import maintenant
    return maintenant()


def lire(fonction, *args, **kwargs):
    """Lecture par Django dans la base des actions (état réel, pas le DWH). None si Django est indisponible."""
    if not disponible():
        return None
    _connexions()
    from backoffice import services
    return getattr(services, fonction)(*args, **kwargs)


def etat_commande(commande_id: str) -> dict | None:
    return lire("etat_commande", commande_id)


def referentiel() -> dict:
    """Listes des fenêtres : transporteurs, entrepôts, catégories, fournisseurs, choix des modèles, rôles."""
    if not disponible():
        return {}
    _connexions()
    from catalogue.models import Categorie
    from django.contrib.auth.models import Group
    from marketing.models import Campagne, Coupon
    from referentiel.models import Entrepot, Fournisseur, Transporteur
    from sav.models import Remboursement
    return {
        "transporteurs": dict(Transporteur.objects.order_by("nom_transporteur")
                              .values_list("transporteur_id", "nom_transporteur")),
        "entrepots": dict(Entrepot.objects.order_by("entrepot_id").values_list("entrepot_id", "nom_entrepot")),
        "categories": {c.categorie_id: f"{c.categorie} · {c.sous_categorie}" for c in Categorie.objects.all()},
        "fournisseurs": dict(Fournisseur.objects.order_by("nom_fournisseur")
                             .values_list("fournisseur_id", "nom_fournisseur")),
        "motifs": dict(Remboursement.MOTIFS), "modes": dict(Remboursement.MODES),
        "canaux": dict(Campagne._meta.get_field("canal").choices),
        "objectifs": dict(Campagne.OBJECTIFS), "themes": dict(Campagne.THEMES), "types_coupon": dict(Coupon.TYPES),
        "roles": sorted(Group.objects.values_list("name", flat=True)),
    }


def produits_du_fournisseur(fournisseur_id: str) -> list[dict]:
    if not disponible():
        return []
    _connexions()
    from catalogue.models import Produit
    return list(Produit.objects.filter(fournisseur_id=fournisseur_id, statut_produit="actif").order_by("produit_id")
                .values("produit_id", "nom_produit", "cout_achat_unitaire_ht_actuel"))


def produit(produit_id: str) -> dict | None:
    if not disponible():
        return None
    _connexions()
    from catalogue.models import Produit
    return Produit.objects.filter(produit_id=produit_id).values(
        "produit_id", "nom_produit", "prix_catalogue_ttc_actuel", "cout_achat_unitaire_ht_actuel", "taux_tva",
        "statut_produit", "fournisseur_id").first()


# ================================================================ lot 2 : actions
def _sur_commande(permission, action, commande_id, resume, operation):
    """Vérifie l'état réel (services.exiger) avant l'opération, dans la même transaction."""
    from backoffice import services

    def faire():
        e = services.exiger(commande_id, action)
        res = operation()
        return res if res is not None else {"statut_avant": e["statut"]}
    return executer(permission, action, "commande", commande_id, resume, faire)


def expedier(cid):
    from logistique import operations as OP
    return _sur_commande("agir_logistique", "expedier", cid, f"Expédition de {cid}",
                         lambda: OP.expedier(cid, _maintenant()))


def livrer(cid, tentatives=1):
    from logistique import operations as OP
    return _sur_commande("agir_logistique", "livrer", cid, f"Livraison de {cid} ({tentatives} tentative(s))",
                         lambda: OP.livrer(cid, _maintenant(), tentatives=int(tentatives)))


def echouer(cid, tentatives):
    from logistique import operations as OP
    return _sur_commande("agir_logistique", "echouer", cid, f"Échec de livraison de {cid}",
                         lambda: OP.echouer(cid, _maintenant(), int(tentatives)))


def colis_retourne(cid):
    from logistique import operations as OP
    return _sur_commande("agir_logistique", "colis_retourne", cid, f"Colis de {cid} revenu à l'entrepôt",
                         lambda: OP.recevoir_colis_retourne(cid, _maintenant()))


def changer_transporteur(cid, transporteur_id):
    from backoffice import services
    return executer("agir_logistique", "changer_transporteur", "commande", cid,
                    f"Changement de transporteur de {cid}",
                    lambda: services.changer_transporteur(cid, transporteur_id))


def demander_retour(cid, ligne_id, quantite, motif, mode):
    from logistique import operations as OP
    return _sur_commande("agir_ventes", "demander_retour", cid, f"Retour de {quantite} article(s), ligne {ligne_id}",
                         lambda: {"remboursement_id": OP.demander_retour(cid, ligne_id, int(quantite), motif,
                                                                         _maintenant(), mode).remboursement_id})


def _remboursement_de(cid, rmb_id):
    from backoffice import services
    from sav.models import Remboursement
    if not Remboursement.objects.filter(remboursement_id=rmb_id, commande_id=cid).exists():
        raise services.ActionImpossible(f"{rmb_id} n'appartient pas à {cid}.")


def recevoir_retour(cid, rmb_id, revendable, refuse=False):
    from logistique import operations as OP

    def op():
        _remboursement_de(cid, rmb_id)
        OP.recevoir_retour(rmb_id, _maintenant(), bool(revendable), refuse=bool(refuse))
        return {"remboursement_id": rmb_id, "revendable": bool(revendable), "refuse": bool(refuse)}
    return _sur_commande("agir_ventes", "recevoir_retour", cid, f"Réception du retour {rmb_id}", op)


def rembourser(cid, rmb_id):
    from logistique import operations as OP

    def op():
        _remboursement_de(cid, rmb_id)
        OP.rembourser(rmb_id, _maintenant())
        return {"remboursement_id": rmb_id}
    return _sur_commande("agir_finance", "rembourser", cid, f"Remboursement {rmb_id} versé", op)


def geste_commercial(cid, montant):
    from logistique import operations as OP
    return _sur_commande("agir_ventes", "geste_commercial", cid, f"Bon d'achat de {montant} DT pour {cid}",
                         lambda: {"remboursement_id": OP.geste_commercial(cid, montant, _maintenant()).remboursement_id})


def recevoir_virement(cid):
    from logistique import operations as OP
    return _sur_commande("agir_finance", "recevoir_virement", cid, f"Virement reçu pour {cid}",
                         lambda: OP.recevoir_virement(cid, _maintenant()))


def reverser_encaissement(cid):
    from logistique import operations as OP
    return _sur_commande("agir_finance", "reverser_encaissement", cid, f"Encaissement de {cid} reversé",
                         lambda: OP.reverser_encaissement(cid, _maintenant().date()))


def imprimer_bons(commande_ids: list[str]):
    """Rien n'est modifié : le journal garde la trace de l'impression."""
    ids = list(commande_ids)
    return executer("agir_logistique", "imprimer_bons", "commande", ids[0] if ids else "-",
                    f"Impression de {len(ids)} bon(s) de livraison", lambda: {"commandes": ids})


def prevenir_clients(commande_ids: list[str], message: str) -> tuple[int, int]:
    """Une ligne de journal par commande ; aucun e-mail. Rend (réussies, autres)."""
    ok = 0
    for cid in commande_ids:
        ok += prevenir_client(cid, message.replace("{commande}", cid))[0] == "reussie"
    return ok, len(commande_ids) - ok


def commande_achat(fournisseur_id, entrepot_id, quantites: dict):
    from backoffice import services
    n = sum(1 for q in quantites.values() if q)
    return executer("agir_achats", "commande_achat", "fournisseur", fournisseur_id,
                    f"Commande d'achat à {fournisseur_id} ({n} produit(s))",
                    lambda: services.commande_achat(fournisseur_id, entrepot_id, quantites, _maintenant()))


def receptionner(cf_id, quantites: dict | None):
    from achats.operations import receptionner as recevoir

    def op():
        cf = recevoir(cf_id, _maintenant(), quantites or None)
        return {"statut": cf.statut, "quantites": quantites or "tout"}
    return executer("agir_achats", "receptionner", "commande_fournisseur", cf_id, f"Réception de {cf_id}", op)


def inventaire(produit_id, entrepot_id, compte, motif):
    from backoffice import services
    return executer("agir_stocks", "inventaire", "produit", produit_id,
                    f"Inventaire de {produit_id} à {entrepot_id} : {compte} compté(s)",
                    lambda: services.inventaire(produit_id, entrepot_id, int(compte), motif, _maintenant()))


def creer_produit(**champs):
    from backoffice import services
    return executer("agir_catalogue", "creer_produit", "produit", champs.get("sku", ""),
                    f"Nouveau produit {champs.get('nom', '')}",
                    lambda: services.creer_produit(lancement=_maintenant().date(), **champs))


def modifier_produit(produit_id, prix_ttc, cout_ht, statut):
    from backoffice import services
    return executer("agir_catalogue", "modifier_produit", "produit", produit_id, f"Modification de {produit_id}",
                    lambda: services.modifier_produit(produit_id, prix_ttc, cout_ht, statut, _maintenant().date()))


def creer_fournisseur(**champs):
    from backoffice import services
    return executer("agir_achats", "creer_fournisseur", "fournisseur", champs.get("nom", ""),
                    f"Nouveau fournisseur {champs.get('nom', '')}", lambda: services.creer_fournisseur(**champs))


def creer_campagne(campagne: dict, coupon: dict | None):
    from marketing.operations import creer_campagne as creer, creer_coupon

    def op():
        from backoffice.services import ActionImpossible
        if not campagne.get("nom"):
            raise ActionImpossible("Une campagne a un nom.")
        c = creer(**campagne)
        res = {"campagne_id": c.campagne_id}
        if coupon:
            res["coupon"] = creer_coupon(c, **coupon).code_coupon
        return res
    return executer("agir_marketing", "creer_campagne", "campagne", campagne.get("nom", ""),
                    f"Nouvelle campagne {campagne.get('nom', '')}", op)


def note_au_journal(permission, action, objet_type, objet_id, resume, contenu: dict):
    """Segment, offre fidélité, message : rien n'est envoyé ni modifié, le journal garde la demande."""
    return executer(permission, action, objet_type, objet_id, resume,
                    lambda: dict(contenu, envoi="aucun, journal seulement"))


def inviter_utilisateur(nom, role) -> tuple[str, str, str | None]:
    """Rend (statut, message, mot de passe provisoire à afficher une fois)."""
    import secrets
    from backoffice import services
    mot = secrets.token_urlsafe(9)
    statut, message = executer("administrer", "inviter_utilisateur", "utilisateur", nom,
                               f"Compte {nom} créé dans le rôle {role}",
                               lambda: services.inviter_utilisateur(nom, role, mot))
    return statut, message, mot if statut == "reussie" else None


# ================================================================ lot 3 : clôture du mois
def etat_clotures() -> dict | None:
    return lire("etat_clotures", _maintenant().date())


def cloturer_mois(premier):
    from backoffice import services
    nom = (agent() or {}).get("nom", "")
    return executer("agir_finance", "cloturer_mois", "mois", f"{premier:%Y-%m}", f"Clôture de {premier:%m/%Y}",
                    lambda: services.cloturer_mois(premier, _maintenant().date(), _maintenant(), nom,
                                                   config.BASE_ACTIONS))


# ================================================================ demandes au service client
def demandes(commande_id: str | None = None, client_id: str | None = None) -> list[dict] | None:
    """Demandes lues dans la base des actions (le DWH n'a que l'événement, sans le message)."""
    return lire("demandes", commande_id=commande_id, client_id=client_id)


def repondre_demande(demande_id: str, commande_id: str, reponse: str) -> tuple[str, str]:
    """La réponse s'affiche au client dans « Mes demandes » ; aucun e-mail. Le journal ne garde pas son texte."""
    from sav import operations as SAV
    nom = (agent() or {}).get("nom", "")
    return executer("agir_ventes", "repondre_demande", "demande", demande_id,
                    f"Réponse à {demande_id} (commande {commande_id})",
                    lambda: {"demande": SAV.repondre_demande(demande_id, reponse, nom, _maintenant()).demande_id,
                             "statut": "repondue", "envoi": "aucun, réponse lisible dans Mes demandes"})


def clore_demande(demande_id: str, commande_id: str) -> tuple[str, str]:
    from sav import operations as SAV
    return executer("agir_ventes", "clore_demande", "demande", demande_id,
                    f"Demande {demande_id} close (commande {commande_id})",
                    lambda: {"demande": SAV.clore_demande(demande_id).demande_id, "statut": "close"})
