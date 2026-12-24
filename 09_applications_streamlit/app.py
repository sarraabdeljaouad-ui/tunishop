"""
Point d'entrée de l'application : back-office et vue 360.

Lancement, depuis ce dossier :
    streamlit run app.py
"""
from __future__ import annotations

import streamlit as st

from commun import actions

from commun import composants as C
from commun import config
from commun import donnees
from commun import navigation
from commun import periode as P

st.set_page_config(page_title="TuniShop · Administration", page_icon=":material/storefront:", layout="wide")
C.style()

# ------------------------------------------------------------------ état des données et période
etat = donnees.etat_donnees()
st.session_state["etat_donnees"] = etat

if etat and etat.get("date_derniere_commande"):
    choix = P.periodes(etat["date_derniere_commande"])
    st.session_state["periodes"] = choix
    libelles = [p.libelle for p in choix]
    if st.session_state.get("choix_periode") not in libelles:
        st.session_state["choix_periode"] = libelles[0]          # défaut : année en cours à date
else:
    st.session_state["periodes"] = []
    st.session_state.pop("periode", None)

# ------------------------------------------------------------------ barre latérale et navigation
st.logo(str(config.DOSSIER_APP / "assets" / "logo.svg"), size="large")

pages = {}
for section in navigation.SECTIONS:
    pages[section] = [
        st.Page(e.chemin, title=e.titre, icon=e.icone,
                url_path=None if e.cle == "dashboard" else e.cle,       # la page par défaut n'a pas d'URL
                default=(e.cle == "dashboard"),
                visibility="visible" if e.visible else "hidden")
        for e in navigation.ECRANS if e.section == section
    ]
page = st.navigation(pages, expanded=True)

# ------------------------------------------------------------------ barre du haut
PREFIXES = {"CMD": "fiche_commande", "CLI": "fiche_client", "PRD": "fiche_produit", "FRN": "fiche_fournisseur",
            "TR": "fiche_transporteur"}


def _rechercher() -> None:
    """Un identifiant (CMD, CLI, PRD, FRN, TR suivi de chiffres) ouvre la fiche ; tout le reste va à la recherche
    floue, qui comprend aussi les SKU."""
    brut = st.session_state.get("recherche", "").strip()
    st.session_state["recherche"] = ""
    texte = brut.upper()
    for prefixe, fiche in PREFIXES.items():
        if texte.startswith(prefixe) and texte[len(prefixe):].isdigit():
            st.session_state["aller_vers"] = (f"vue_360/{fiche}.py", {"id": texte})
            return
    if brut:
        st.session_state["r360_demande"] = brut                # lu une fois par la page Recherche
        st.session_state["aller_vers"] = ("vue_360/recherche.py", {})


if "aller_vers" in st.session_state:
    chemin, parametres = st.session_state.pop("aller_vers")
    st.switch_page(chemin, query_params=parametres)

recherche, choix_periode, utilisateur = st.columns([3, 1.3, 0.6], vertical_alignment="center")
with recherche:
    st.text_input("Recherche", placeholder="Client, produit, fournisseur, transporteur ou n° (CMD…, CLI…, PRD…, FRN…, TR…), même avec des fautes",
                  label_visibility="collapsed", key="recherche", on_change=_rechercher,
                  help="Un identifiant ouvre sa fiche ; un nom, même mal écrit, ouvre la recherche floue.")
ecran = navigation.par_url(getattr(page, "url_path", "") or "")
with choix_periode:
    if st.session_state["periodes"] and (ecran is None or ecran.periode):
        st.selectbox("Période", [p.libelle for p in st.session_state["periodes"]], key="choix_periode",
                     label_visibility="collapsed")
        st.session_state["periode"] = next(p for p in st.session_state["periodes"]
                                           if p.libelle == st.session_state["choix_periode"])
with utilisateur:
    a = actions.agent()
    st.markdown(f"**{a['nom']}**" if a else "**SA**", help="Connecté pour agir" if a else "Lecture seule")

if config.DEMO:                                            # en haut de chaque écran : le visiteur le voit sans défiler
    copie = donnees.date_publication() if etat else None
    st.caption(":material/visibility: **Démo en lecture seule** · entreprise fictive, données synthétiques"
               + (f" · copie du {copie:%d/%m/%Y}" if copie else ""))

# --- se connecter pour agir (lecture libre, écriture par compte Django de la boutique)
with st.sidebar:
    with st.expander("Agir" + (f" · {actions.agent()['nom']}" if actions.agent() else ""), icon=":material/key:"):
        if not actions.disponible():
            st.caption("Actions indisponibles : " + (actions.raison_indisponible() or "la boutique Django ne répond pas."))
        elif actions.agent():
            a = actions.agent()
            st.caption(f"Connecté : {a['nom']} · {', '.join(a['roles']) or ('superutilisateur' if a['superutilisateur'] else 'aucun rôle')}"
                       f" · écrit dans {config.BASE_ACTIONS}")
            if st.button("Se déconnecter", key="se_deconnecter"):
                actions.deconnecter()
                st.rerun()
        else:
            with st.form("connexion", clear_on_submit=True):
                nom = st.text_input("Utilisateur")
                mdp = st.text_input("Mot de passe", type="password")
                if st.form_submit_button("Se connecter"):
                    erreur = actions.connecter(nom, mdp)
                    if erreur:
                        st.caption(erreur)
                    else:
                        st.rerun()
            st.caption(f"Les actions écrivent dans {config.BASE_ACTIONS}.")

if etat is None:
    st.warning("La base de la démo ne répond pas. Recharger la page dans une minute." if config.DEMO else
               "Base de données injoignable : les écrans s'ouvrent sans données. "
               "Vérifier que SQL Server tourne et que les vues sont installées (python installer.py deployer).",
               icon=":material/database_off:")
    if st.session_state.get("erreur_base") and not config.DEMO:       # l'erreur peut citer l'adresse de la base
        with st.expander("Détail technique"):
            st.code(st.session_state["erreur_base"])

# --- résultat de la dernière action (posé par une fenêtre de confirmation, affiché une fois)
if "resultat_action" in st.session_state:
    C.resultat_action(*st.session_state.pop("resultat_action"))
if "mot_provisoire" in st.session_state:
    nom_u, mot = st.session_state.pop("mot_provisoire")
    st.info(f"Mot de passe provisoire de {nom_u} : `{mot}`. Affiché une seule fois : à transmettre de vive voix, "
            "puis à changer à la première connexion (admin Django).", icon=":material/key:")

page.run()
