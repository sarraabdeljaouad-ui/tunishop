"""
Administration, en lecture seule (supervision.py) : job de nuit (msdb), lots (TuniShop_ADMIN), état des bases, comptes
Django (des nombres, aucun nom ni adresse), modèles, journal des actions.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from commun import actions
from commun import composants as C
from commun import config
from commun import fenetres as W
from commun import format_fr as F
from commun import photo as P
from commun import supervision as S
from commun.metier import francais, modeles_production, passages_job, statut_lot, texte_mesure, sans_chemin

LIBELLES_ACTIONS = {
    "prevenir_client": "Prévenir le client", "expedier": "Expédier", "livrer": "Livrer",
    "echouer": "Échec de livraison", "colis_retourne": "Colis revenu", "changer_transporteur": "Changer de transporteur",
    "demander_retour": "Demande de retour", "recevoir_retour": "Retour reçu", "rembourser": "Remboursement versé",
    "geste_commercial": "Geste commercial", "recevoir_virement": "Virement reçu",
    "reverser_encaissement": "Encaissement reversé", "imprimer_bons": "Impression des bons",
    "commande_achat": "Commande d'achat", "receptionner": "Réception d'achat", "inventaire": "Inventaire",
    "creer_produit": "Nouveau produit", "modifier_produit": "Modification produit",
    "creer_fournisseur": "Nouveau fournisseur", "creer_campagne": "Nouvelle campagne",
    "creer_segment": "Nouveau segment", "offre_fidelite": "Offre fidélité", "message_client": "Message au client",
    "inviter_utilisateur": "Invitation d'un utilisateur", "cloturer_mois": "Clôture du mois",
    "repondre_demande": "Réponse à une demande", "clore_demande": "Demande close",
}

ROLES = [("Direction", "Tous les écrans, en lecture"), ("Ventes et marketing", "Commandes, Clients, Marketing"),
         ("Catalogue et stocks", "Produits, Stocks"), ("Achats", "Fournisseurs, Achats"),
         ("Logistique", "Livraisons, Commandes"), ("Finance", "Finance, Commandes (lecture)"),
         ("Analyste", "Éditeur SQL du requêteur, tous les écrans en lecture"), ("Administrateur", "Administration")]


def lire(fonction, *args):
    """Une zone qui ne se lit pas n'empêche pas les autres de s'afficher."""
    try:
        return fonction(*args), None
    except Exception as exc:
        return None, f"{type(exc).__name__}"


haut, droite = st.columns([3, 1], vertical_alignment="bottom")
with haut:
    date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande")
    C.entete("Administration", "État de la plateforme, chaîne de nuit, modèles, données, utilisateurs et paramètres"
             + (f" · données de la boutique au {F.date_fr(date_donnees)}" if date_donnees else ""))

histo, err_h = lire(S.job_historique)
passages = passages_job(histo) if histo is not None else []
dernier = passages[0] if passages else None
bases, err_b = lire(S.bases)
modeles, err_m = lire(S.modeles)
comptes, err_c = lire(S.comptes_django)
lots, err_l = lire(S.lots, 15)
jobs, err_j = lire(S.jobs)

suivi = modeles["suivi"] if modeles else pd.DataFrame()
alertes = (suivi["statut"].astype(str).str.lower().str.contains("alerte").sum()
           if "statut" in suivi.columns else None)

cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("Chaîne de nuit", dernier["statut"] if dernier else "–", None, "neutre",
                F.date_heure_fr(dernier["debut"]) if dernier else (err_h or "aucun passage"))
with cartes[1]:
    plus = max(dernier["etapes"], key=lambda e: e["duree_s"] or 0) if dernier and dernier["etapes"] else None
    C.carte_kpi("Durée du dernier passage", F.duree(dernier["duree_s"]) if dernier else "–", None, "neutre",
                f"étape la plus longue : {plus['nom']}" if plus else "")
with cartes[2]:
    reg = modeles["registre"] if modeles else pd.DataFrame()
    C.carte_kpi("Modèles en production", F.nombre(len(reg)) if modeles else "–", None, "neutre", P.libelle())
with cartes[3]:
    C.carte_kpi("Alertes de suivi", F.nombre(alertes) if alertes is not None else "–", None, "neutre",
                f"au dernier contrôle · {P.libelle()}")
with cartes[4]:
    en_ligne = int((bases["etat"] == "ONLINE").sum()) if bases is not None else None
    C.carte_kpi("Bases SQL Server", f"{F.nombre(en_ligne)} / {F.nombre(len(bases))}" if bases is not None else "–",
                None, "neutre", "en ligne")
st.write("")

gauche, cote = st.columns([1.3, 1])
with gauche:
    with st.container(border=True):
        t1, t2 = st.columns([2, 1])
        t1.markdown("**Chaîne de nuit**")
        with t2:
            st.page_link("back_office/chaine_de_nuit.py", label="Détail et historique",
                         icon=":material/arrow_forward:")
        if dernier:
            ok = dernier["statut"] == "Réussi"
            C.ligne_a_traiter("✓" if ok else "✗", f"Dernier passage {dernier['statut'].lower()} · "
                              f"{F.date_heure_fr(dernier['debut'])} · {len(dernier['etapes'])} étapes · "
                              f"{F.duree(dernier['duree_s'])}", "bleu" if ok else "rouge")
            st.dataframe(pd.DataFrame([{"Étape": e["nom"], "Statut": e["statut"], "Durée": F.duree(e["duree_s"])}
                                       for e in dernier["etapes"]]), hide_index=True, width="stretch")
        else:
            st.caption(f"Historique du job illisible ({err_h})." if err_h else "Aucun passage.")
with cote:
    with st.container(border=True):
        t1, t2 = st.columns([2, 1])
        t1.markdown(f"**Modèles en production** {C.source('courant.v_ml_registre')}", unsafe_allow_html=True)
        with t2:
            st.page_link("back_office/suivi_modeles.py", label="Suivi des modèles",
                         icon=":material/arrow_forward:")
        if modeles and len(modeles["registre"]):
            prod = modeles_production(modeles["registre"], modeles["modeles"])
            st.dataframe(pd.DataFrame({
                "Cas": prod["cas"].map(francais), "Modèle": prod["modele"].fillna(prod["nom"]),
                "Mesure": [texte_mesure(m_, v) if m_ is not None else "–" for m_, v in zip(prod["mesure"], prod["valeur"])],
                "Version": prod["version"],
            }), hide_index=True, width="stretch")
        else:
            st.caption(f"Vues des modèles illisibles ({err_m})." if err_m else "Aucun modèle.")
        C.bandeau_photo()

# --- journal d'activité : passages du job et lots
maintenant = datetime.now()
with st.container(border=True):
    t1, t2 = st.columns([3, 1])
    t1.markdown(f"**Journal d'activité** {C.source('msdb · TuniShop_ADMIN')}", unsafe_allow_html=True)
    journal = [{"Date": ps["debut"], "Événement": f"Passage de la chaîne de nuit : {ps['statut'].lower()} "
                f"({len(ps['etapes'])} étapes, {F.duree(ps['duree_s'])})", "Source": "SQL Server Agent"}
               for ps in passages[:10]]
    if lots is not None:
        journal += [{"Date": pd.Timestamp(r.date_debut).to_pydatetime(),
                     "Événement": f"Lot {r.id_chargement} : {statut_lot(r.statut, r.date_debut, maintenant).lower()}, "
                                  f"{F.nombre(r.nb_lignes_dwh)} lignes DWH",
                     "Source": f"Journal d'audit ({r.declencheur})"} for r in lots.itertuples()]
    journal = sorted(journal, key=lambda x: x["Date"], reverse=True)
    complet = t2.toggle("Journal complet", key="adm_journal")
    vue = pd.DataFrame(journal if complet else journal[:8])
    if len(vue):
        vue["Date"] = vue["Date"].map(F.date_heure_fr)
    st.dataframe(vue, hide_index=True, width="stretch")
    anomalies, _ = lire(S.lots_non_reussis)
    if anomalies is not None and len(anomalies):
        st.markdown("**Lots non réussis, sur tout l'historique**")
        st.dataframe(pd.DataFrame({
            "Lot": anomalies["id_chargement"], "Début": anomalies["date_debut"].map(F.date_heure_fr),
            "Statut enregistré": anomalies["statut"],
            "Affiché": [statut_lot(s, d, maintenant) for s, d in zip(anomalies["statut"], anomalies["date_debut"])],
            "Commentaire": anomalies["commentaire"].map(sans_chemin),
        }), hide_index=True, width="stretch")

with st.container(border=True):
    st.markdown(f"**Actions du back-office** {C.source('backoffice_journal_action · ' + config.BASE_ACTIONS)}",
                unsafe_allow_html=True)
    if not actions.disponible():
        st.caption("Les actions ne sont pas disponibles dans la démo." if config.DEMO else
                   "Journal des actions illisible : la boutique Django ne répond pas.")
    else:
        ja = actions.journal(30)
        if ja.empty:
            st.caption(f"Aucune action pour l'instant dans {config.BASE_ACTIONS}.")
        else:
            st.dataframe(pd.DataFrame({
                "Date": ja["horodatage"].map(F.date_heure_fr), "Utilisateur": ja["nom_utilisateur"],
                "Action": ja["action"].map(lambda x: LIBELLES_ACTIONS.get(x, francais(x))), "Objet": ja["objet_id"], "Résumé": ja["resume"],
                "Statut": ja["statut"].map({"reussie": "Réussie", "refusee": "Refusée", "erreur": "Erreur"}),
            }), hide_index=True, width="stretch")
    C.note("Chaque bouton d'action passe par le journal : qui, quoi, quand, avant et après, réussie ou refusée. "
           "Le journal ne se modifie pas.")

gauche, droite = st.columns([1.2, 1])
with gauche:
    with st.container(border=True):
        st.markdown("**Bases et jobs**")
        roles = {"TuniShop_OLTP": "Boutique Django (source)", "TuniShop_STG_RAW": "Données brutes",
                 "TuniShop_STG_CLEAN": "Données nettoyées", "TuniShop_STG_INTEGRATED": "Données intégrées",
                 "TuniShop_DWH": "Entrepôt de données", "TuniShop_ADMIN": "Journalisation (schéma audit)",
                 "TuniShop_ANALYTICS": "Résultats des analyses et des modèles",
                 "TuniShop_OLTP_TEST": "Base d'essai : actions du back-office"}
        if bases is not None:
            st.dataframe(pd.DataFrame({"Base": bases["base"], "Rôle": bases["base"].map(roles).fillna("–"),
                                       "État": bases["etat"].map(lambda e: "En ligne" if e == "ONLINE" else e)}),
                         hide_index=True, width="stretch")
        st.caption(("État au jour de la copie" if config.DEMO else f"Serveur {config.SERVEUR}") + " · 6 cubes SSAS dans TuniShop_OLAP, traités après les contrôles de nuit.")
        if jobs is not None:
            st.dataframe(pd.DataFrame({
                "Job": jobs["job"], "Actif": jobs["actif"].map({1: "Oui", 0: "Non"}),
                "Attendu": jobs["job"].map(lambda j: "Oui" if j in config.JOBS_ATTENDUS else "Non"),
            }), hide_index=True, width="stretch")
            imprevus = jobs[~jobs["job"].isin(config.JOBS_ATTENDUS) & (jobs["actif"] == 1)]
            if len(imprevus):
                C.ligne_a_traiter("!", "Un job non attendu est actif.", "rouge")
with droite:
    with st.container(border=True):
        t1, t2 = st.columns([2, 1.2])
        t1.markdown(f"**Utilisateurs et rôles** {C.source('auth_user · auth_group')}", unsafe_allow_html=True)
        with t2:
            C.bouton_action("Inviter un utilisateur", "adm_inviter", fenetre=W.fenetre_inviter, droit="administrer")
        if comptes is not None:
            c = comptes.iloc[0]
            C.infos([("Comptes de la boutique", F.nombre(c.comptes)), ("Comptes actifs", F.nombre(c.actifs)),
                     ("Équipe (accès à l'administration)", F.nombre(c.equipe)),
                     ("Administrateurs", F.nombre(c.administrateurs))])
            groupes, _ = lire(S.groupes_django)
            st.caption(f"Comptes : {config.BASES['OLTP']}. Rôles du back-office : {config.BASE_ACTIONS}, "
                       "la base où écrivent les actions.")
            n_groupe = dict(zip(groupes["groupe"], groupes["utilisateurs"])) if groupes is not None else {}
            st.dataframe(pd.DataFrame({
                "Rôle": [r for r, _ in ROLES], "Écrans": [m for _, m in ROLES],
                "Utilisateurs": [F.nombre(n_groupe[r]) if r in n_groupe else "groupe à créer : manage.py creer_roles" for r, _ in ROLES],
            }), hide_index=True, width="stretch")
        else:
            st.caption(f"Comptes Django illisibles ({err_c}).")

with st.container(border=True):
    t1, t2 = st.columns([4, 1])
    t1.markdown("**Paramètres**")
    with t2:
        C.bouton_action("Modifier", "adm_modifier", raison="Paramètres fixés ; "
                        "audit.parametre (TuniShop_ADMIN) reste en lecture seule.")
    lignes = [("Devise", "Dinar tunisien (DT), 3 décimales"), ("TVA appliquée au calcul des marges", "taux du produit, selon sa catégorie : 7 %, 13 % ou 19 % (19 % pour 509 produits sur 596)"),
              ("Période par défaut", "année en cours à la date des données, contre la même période N-1"),
              ("Modèles et prévisions", P.libelle()),
              ("Réapprovisionnement", "ventes des 90 derniers jours, délai réel du fournisseur, 30 jours de couverture"),
              ("Fournisseurs", "lignes commandées au moins 60 jours avant la fin de la période"),
              ("Masquage", "e-mails, mots de passe, données bancaires, contact des fournisseurs"),
              ("Connexion de l'application", ("copie PostgreSQL, " if config.DEMO else "") + "lecture seule"
               + ("" if config.DEMO else " (ApplicationIntent=ReadOnly)") + ", cache d'une heure")]
    st.dataframe(pd.DataFrame(lignes, columns=["Paramètre", "Valeur"]), hide_index=True, width="stretch")
    params, _ = lire(S.parametres)
    if params is not None and len(params):
        with st.expander(f"Paramètres de la chaîne (audit.parametre) · {len(params)}"):
            st.dataframe(params.rename(columns={"cle": "Clé", "valeur": "Valeur", "description": "Description"}),
                         hide_index=True, width="stretch")

# --- état de l'index de la recherche floue
with st.container(border=True):
    st.markdown("**Index de la recherche floue**")
    from commun import recherche as R
    idx, err = lire(R.charger_index)
    if err:
        st.caption(f"Index illisible ({err}) : la recherche par nom ne répond pas.")
    else:
        compte = idx["type"].value_counts()
        st.dataframe(pd.DataFrame({"Type": ["Clients", "Produits", "Fournisseurs", "Transporteurs"],
                                   "Entités indexées": [F.nombre(int(compte.get(t, 0)))
                                                        for t in ("Client", "Produit", "Fournisseur", "Transporteur")]}),
                     hide_index=True, width="stretch")
        st.caption("Index relu au plus une fois par heure. Les commandes ne sont pas indexées : "
                   "leur numéro ouvre directement la fiche. Transporteurs : ajoutés depuis bi.v_dim_transporteur.")
    st.markdown(C.source("app.v_index_recherche (TuniShop_ANALYTICS)"), unsafe_allow_html=True)
