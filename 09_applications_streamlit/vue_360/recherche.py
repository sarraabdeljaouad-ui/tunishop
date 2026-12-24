"""
Recherche floue de clients, produits, fournisseurs et transporteurs, même avec des fautes.
Un numéro de commande ou un identifiant ouvre directement la fiche.
"""
from __future__ import annotations

import html

import streamlit as st

from commun import composants as C
from commun import recherche as R

FICHES = {"Client": "fiche_client", "Produit": "fiche_produit", "Fournisseur": "fiche_fournisseur",
          "Transporteur": "fiche_transporteur"}
ORDRE = ["Fournisseur", "Transporteur", "Produit", "Client"]    # colonnes, de gauche à droite
PLURIEL = {"Client": "Clients", "Produit": "Produits", "Fournisseur": "Fournisseurs", "Transporteur": "Transporteurs"}
LIMITE = 200                                                    # résultats gardés au plus
PAR_COLONNE = 10

C.entete("Que cherches-tu ?", "Un client, un produit, un fournisseur ou un transporteur. Les fautes de frappe sont "
         "tolérées.",
         sources=["app.v_index_recherche (TuniShop_ANALYTICS) · recherche floue rapidfuzz"])

# La saisie vit dans l'état de la session, pas dans l'adresse : une recherche refaite sur cette page ne doit jamais
# être écrasée par l'ancienne valeur de ?q=.
# ?q= ne sert qu'à l'arrivée directe par un lien ; la barre du haut passe par r360_demande.
demande = st.session_state.pop("r360_demande", None)
if demande is not None:
    st.session_state["r360_saisie"] = demande
elif "r360_saisie" not in st.session_state:
    st.session_state["r360_saisie"] = (st.query_params.get("q") or "").strip()
saisie = st.text_input("Recherche", placeholder="ex. carthage, riadh belhaj, nexra evasion",
                       label_visibility="collapsed", key="r360_saisie").strip()
if "q" in st.query_params and st.query_params.get("q") != saisie:
    del st.query_params["q"]                                    # l'adresse ne garde pas une recherche périmée

if not saisie:
    st.caption("Tape au moins deux lettres. Un numéro de commande (CMD…) ou un identifiant (CLI…, PRD…, FRN…, TR…, SKU) "
               "ouvre directement la fiche.")
    st.stop()

commande = R.commande_exacte(saisie)
if commande:
    st.switch_page("vue_360/fiche_commande.py", query_params={"id": commande})

try:
    index = R.charger_index()
except Exception as exc:                                        # base injoignable : on le dit, sans planter
    st.warning(f"Index de recherche illisible ({type(exc).__name__}) : la base TuniShop_ANALYTICS ne répond pas.")
    st.stop()

res = R.rechercher(saisie, index, limite=LIMITE)
if len(res) == 1 and res.loc[0, "score"] == 100.0:              # identifiant ou SKU exact
    r = res.iloc[0]
    st.switch_page(f"vue_360/{FICHES[r['type']]}.py", query_params={"id": r["id"]})

if res.empty:
    st.info(f"Aucun résultat pour « {saisie} ».")
    propose = R.suggestion(saisie, R.vocabulaire(index))
    if propose and st.button(f"Vouliez-vous dire « {propose} » ?", icon=":material/spellcheck:"):
        st.session_state["r360_demande"] = propose
        st.rerun()
    st.stop()

comptes = res["type"].value_counts()
options = [f"Tout · {len(res)}"] + [f"{PLURIEL[t]} · {comptes[t]}" for t in ORDRE if t in comptes]
choix = st.segmented_control("Filtrer", options, default=options[0], label_visibility="collapsed",
                             key="r360_filtre") or options[0]
types = ORDRE if choix.startswith("Tout") else [t for t in ORDRE if choix.startswith(PLURIEL[t])]
if len(res) == LIMITE:
    st.caption(f"Les {LIMITE} résultats les plus proches sont affichés : précise la recherche pour en voir d'autres.")

if choix.startswith("Tout") and "Transporteur" not in comptes:
    types = [t for t in types if t != "Transporteur"]
colonnes = st.columns(len(types))
for col, t in zip(colonnes, types):
    sous = res[res["type"] == t]
    with col, st.container(border=True):
        st.markdown(f"**{PLURIEL[t].upper()}**")
        if sous.empty:
            st.caption("Aucun résultat.")
        for k, r in enumerate(sous.head(PAR_COLONNE if len(types) > 1 else LIMITE).itertuples()):
            st.markdown(f"{R.surligner(r.libelle, saisie)}  \n"
                        f"<span style='color:#52606D;font-size:.85rem'>{html.escape(str(r.id))} · "
                        f"{html.escape(str(r.detail))}</span>", unsafe_allow_html=True)
            st.page_link(f"vue_360/{FICHES[t]}.py", label="Ouvrir la fiche", query_params={"id": r.id},
                         icon=":material/arrow_forward:")
        if len(types) > 1 and len(sous) > PAR_COLONNE:
            st.caption(f"{len(sous) - PAR_COLONNE} autres : filtre sur « {PLURIEL[t]} » pour tout voir.")
