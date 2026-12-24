"""
Écran Commandes.
Données : app.v_commande_liste, app.fn_commandes_kpi, app.fn_commandes_motifs, app.fn_commandes_produits_retournes,
app.fn_dashboard_statuts.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import config
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import evolution, francais, sens

ONGLETS = {
    "Toutes": None,
    "En préparation": ["en_preparation"],
    "Expédiées": ["expediee"],
    "Livrées": ["livree"],
    "Retours": ["retournee", "partiellement_retournee"],
    "Échecs": ["livraison_echouee", "paiement_echoue"],
    "Annulées": ["annulee"],
}

p = st.session_state.get("periode")
if p is None:
    C.entete("Commandes")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

k = donnees.fonction_app("fn_commandes_kpi", p.debut, p.fin).iloc[0]
k1 = donnees.fonction_app("fn_commandes_kpi", p.debut_n1, p.fin_n1).iloc[0]

haut, boutons = st.columns([2.6, 1.8], vertical_alignment="bottom")
with haut:
    C.entete("Commandes", f"{F.nombre(k.commandes)} commandes passées · CA reconnu {F.montant(k.ca_reconnu_ttc)} · "
                          + C.sous_titre_periode())
C.bouton_power_bi("ventes", cle="pbi_commandes")

# --- cartes
panier, panier1 = (float(k.ca_reconnu_ttc) / k.commandes_reconnues if k.commandes_reconnues else None,
                   float(k1.ca_reconnu_ttc) / k1.commandes_reconnues if k1.commandes_reconnues else None)
e_cmd, e_panier = evolution(k.commandes, k1.commandes), evolution(panier, panier1)
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi(f"Commandes {p.annee}", F.nombre(k.commandes), F.variation(e_cmd) if e_cmd is not None else None,
                sens(e_cmd), f"vs {F.nombre(k1.commandes)}")
with cartes[1]:
    C.carte_kpi("Commandes reconnues", F.nombre(k.commandes_reconnues),
                F.pct(k.commandes_reconnues / k.commandes if k.commandes else None), "neutre",
                "livrées, retours compris")
with cartes[2]:
    C.carte_kpi("Panier moyen", F.montant(panier, 2), F.variation(e_panier) if e_panier is not None else None,
                sens(e_panier), f"vs {F.montant(panier1, 2)}")
with cartes[3]:
    C.carte_kpi("Délai moyen de livraison", f"{F.nombre(k.delai_moyen_livraison_j, 1)} jours", None, "neutre",
                "commandes livrées")
with cartes[4]:
    part = k.annulees_ou_echouees / k.commandes if k.commandes else None
    C.carte_kpi("Annulées ou échouées", F.nombre(k.annulees_ou_echouees), F.pct(part), "baisse", "annulation, livraison, paiement")
st.write("")

# --- onglets de statut (comptes de la période)
statuts = donnees.fonction_app("fn_dashboard_statuts", p.debut, p.fin).set_index("statut_commande")["commandes"]
libelles = [f"{nom} · {F.nombre(k.commandes if codes is None else int(statuts.reindex(codes).fillna(0).sum()))}"
            for nom, codes in ONGLETS.items()]
choix_onglet = st.radio("Statut", libelles, horizontal=True, label_visibility="collapsed", key="cmd_onglet")
codes = list(ONGLETS.values())[libelles.index(choix_onglet)]

# --- filtres
with st.container(border=True):
    f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1])
    recherche = f1.text_input("Recherche", placeholder="N° de commande, client", key="cmd_recherche")
    paiement = f2.selectbox("Paiement", ["Tous"] + donnees.valeurs("v_commande_liste", "mode_paiement"), key="cmd_paiement")
    transporteur = f3.selectbox("Transporteur", ["Tous"] + donnees.valeurs("v_commande_liste", "transporteur"),
                                key="cmd_transporteur")
    canal = f4.selectbox("Canal", ["Tous"] + donnees.valeurs("v_commande_liste", "canal"), key="cmd_canal")
    g1, g2, _ = st.columns([1, 1, 2.2])
    gouvernorat = g1.selectbox("Gouvernorat", ["Tous"] + donnees.valeurs("v_commande_liste", "gouvernorat"),
                               key="cmd_gouvernorat")
    g2.selectbox("Risque de retard", ["Voir la fiche commande"], disabled=True, key="cmd_risque",
                 help="Le risque prédit des colis en cours est dans la fiche commande (modèle de retard, photo des vues courant).")

filtres = dict(
    egal={"statut_commande": codes,
          "mode_paiement": None if paiement == "Tous" else paiement,
          "transporteur": None if transporteur == "Tous" else transporteur,
          "canal": None if canal == "Tous" else canal,
          "gouvernorat": None if gouvernorat == "Tous" else gouvernorat},
    entre=("date_commande", p.debut, p.fin),
    recherche=recherche, colonnes_recherche=("commande_id", "nom_client", "client_id"),
)

# --- actions groupées et export
with boutons:
    b1, b2 = st.columns(2)
    with b2:
        st.link_button("Nouvelle commande", config.URL_BOUTIQUE, disabled=config.BOUTIQUE_ABSENTE, icon=":material/open_in_new:",
                       help="Ouvre la boutique (python manage.py runserver) : une commande passe par le parcours "
                            "client, avec son stock, son paiement et ses événements.")
with st.container(border=True):
    a1, a2, a3, a4 = st.columns([1, 1.2, 1.2, 2])
    a4.caption("Tri : date décroissante · cliquer une ligne ouvre la fiche commande · les actions groupées "
               "portent sur les commandes de la page")

    page = st.session_state.get("cmd_page", 1)
    lignes, total = donnees.liste("v_commande_liste", ordre="date_commande DESC, commande_id DESC", page=page, **filtres)
    affiche = pd.DataFrame({
        "Commande": lignes["commande_id"],
        "Date": lignes["date_commande"].map(F.date_fr),
        "Client": lignes["nom_client"],
        "Gouvernorat": lignes["gouvernorat"],
        "Canal": lignes["canal"],
        "Paiement": lignes["mode_paiement"],
        "Art.": lignes["nb_articles"],
        "Montant TTC": lignes["montant_total_ttc"].map(lambda x: F.montant(x, 3)),
        "Transporteur": lignes["transporteur"].fillna("–"),
        "Statut": lignes["libelle_statut"],
    })
    C.tableau_cliquable(affiche, list(lignes["commande_id"]), "fiche_commande", "cmd_tableau")
    ids_page = list(lignes["commande_id"])
    with a1:
        C.bouton_action("Imprimer les bons", "cmd_imprimer", fenetre=lambda: W.fenetre_bons(ids_page),
                        droit="agir_logistique")
    with a2:
        C.bouton_action("Changer de transporteur", "cmd_transporteur_action",
                        fenetre=lambda: W.fenetre_transporteur(ids_page), droit="agir_logistique")
    with a3:
        C.bouton_action("Prévenir les clients", "cmd_prevenir", droit="agir_ventes",
                        fenetre=lambda: W.fenetre_prevenir(ids_page, "Bonjour, des nouvelles de votre commande "
                                                           "{commande} : nous la suivons de près."))
    C.pagination(total, "cmd_page")

with b1:
    if st.button("Préparer l'export CSV", key="cmd_preparer", icon=":material/download:"):
        st.session_state["cmd_export"] = donnees.tout("v_commande_liste", ordre="date_commande DESC, commande_id DESC",
                                                      **filtres)
    if "cmd_export" in st.session_state:
        st.download_button("Télécharger", st.session_state["cmd_export"].to_csv(index=False, sep=";", decimal=",")
                           .encode("utf-8-sig"), file_name=f"commandes_{p.cle}.csv", mime="text/csv", key="cmd_csv")

# --- retours
gauche, droite = st.columns([1.2, 1])
with gauche:
    with st.container(border=True):
        motifs = donnees.fonction_app("fn_commandes_motifs", p.debut, p.fin).sort_values("lignes", ascending=False, kind="stable")
        total_m = int(motifs["lignes"].sum()) if len(motifs) else 0
        st.markdown(f"**Motifs de retour {p.annee} · {F.nombre(total_m)} lignes** "
                    f"{C.source('app.fn_commandes_motifs (demandes de remboursement d’articles)')}", unsafe_allow_html=True)
        C.barres([(francais(r.motif), r.lignes / total_m if total_m else 0, f"{F.nombre(r.lignes)} · {F.pct(r.lignes / total_m)}")
                  for r in motifs.itertuples()])
with droite:
    with st.container(border=True):
        st.markdown("**Produits les plus retournés**")
        pr = donnees.fonction_app("fn_commandes_produits_retournes", p.debut, p.fin).sort_values(
            "retours", ascending=False, kind="stable")
        st.dataframe(pd.DataFrame({
            "Produit": pr["nom_produit"] + " · " + pr["produit_id"],
            "Retours": pr["retours"],
            "1er motif": pr["premier_motif"].map(francais) + " (" + pr["premier_motif_n"].astype(str) + ")",
        }), hide_index=True, width="stretch")
