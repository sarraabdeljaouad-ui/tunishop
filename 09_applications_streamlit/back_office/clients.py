"""
Écran Clients.
Données : app.v_client_liste, app.fn_clients_kpi, app.fn_dashboard_kpi ; dernière photo des analyses : segments RFM,
groupes K-means, modèle de churn. « À risque de départ » et « À relancer » donnent les déciles 1 et 2 de la photo sans
commande depuis, comme Alertes 360 et le Dashboard.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import churn360
from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import evolution, fraction, libelle, sens, variable

p = st.session_state.get("periode")
if p is None:
    C.entete("Clients")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

k = donnees.fonction_app("fn_clients_kpi", p.debut, p.fin).iloc[0]
d = donnees.fonction_app("fn_dashboard_kpi", p.debut, p.fin).iloc[0]
d1 = donnees.fonction_app("fn_dashboard_kpi", p.debut_n1, p.fin_n1).iloc[0]
auc = donnees.lire("SELECT modele, valeur_test AS AUC, cas FROM courant.v_ml_modeles "
                   "WHERE cas = N'Churn' AND retenu = 1", base="ANALYTICS")

haut, boutons = st.columns([2.6, 1.8], vertical_alignment="bottom")
with haut:
    C.entete("Clients", f"{F.nombre(k.clients)} clients · {F.nombre(d.clients_actifs)} actifs · " + C.sous_titre_periode())
C.bouton_power_bi("marketing", cle="pbi_clients")
with boutons:
    b1, b2 = st.columns(2)
    with b2:
        C.bouton_action("Créer un segment", "cli_segment", droit="agir_marketing",
                        fenetre=lambda: W.fenetre_note("Nouveau segment", "agir_marketing", "creer_segment", "segment",
                                                       "nouveau", "Nom :\nRègle (ex. : clients actifs, 3 commandes "
                                                       "et plus en 2026, panier moyen > 150 DT) :"))

try:
    n_risque, revenus = churn360.comptes()
except Exception:  # noqa: BLE001 : la carte reste lisible si ANALYTICS ne répond pas
    n_risque, revenus = 0, 0
a_relancer = n_risque - revenus
panier = float(d.ca_reconnu_ttc) / d.commandes_reconnues if d.commandes_reconnues else None
panier1 = float(d1.ca_reconnu_ttc) / d1.commandes_reconnues if d1.commandes_reconnues else None
e_act, e_pan = evolution(d.clients_actifs, d1.clients_actifs), evolution(panier, panier1)
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("Clients", F.nombre(k.clients), None, "neutre", f"dont {F.nombre(k.professionnels)} professionnels")
with cartes[1]:
    C.carte_kpi(f"Clients actifs {p.annee}", F.nombre(d.clients_actifs),
                F.variation(e_act) if e_act is not None else None, sens(e_act), "au moins une commande, hors paiement échoué")
with cartes[2]:
    C.carte_kpi("Panier moyen", F.montant(panier, 2), F.variation(e_pan) if e_pan is not None else None,
                sens(e_pan), f"vs {F.montant(panier1, 2)}")
with cartes[3]:
    C.carte_kpi("À risque de départ", F.nombre(a_relancer), None, "neutre",
                f"déciles 1 et 2 · {P.libelle()} · {F.nombre(revenus)} revenus depuis")
with cartes[4]:
    valeur_auc = F.nombre(float(auc["AUC"].iloc[0]), 3) if len(auc) and pd.notna(auc["AUC"].iloc[0]) else "–"
    C.carte_kpi("Modèle de churn", f"AUC {valeur_auc}", None, "neutre", f"année de test · {P.libelle()}")
st.write("")

# --- onglets
segments_rfm = donnees.valeurs("v_client_liste", "segment_rfm")
nb_champions = donnees.liste("v_client_liste", egal={"segment_rfm": "Champions"}, par_page=1)[1] \
    if "Champions" in segments_rfm else 0
onglets = {f"Tous · {F.nombre(k.clients)}": {},
           f"Champions (RFM) · {F.nombre(nb_champions)}": {"segment_rfm": "Champions"},
           f"Professionnels · {F.nombre(k.professionnels)}": {"pro": True},
           f"Nouveaux {p.annee} · {F.nombre(k.nouveaux)}": {"nouveaux": True},
           f"À relancer · {F.nombre(a_relancer)}": {"relancer": True}}
choix = st.radio("Vue", list(onglets), horizontal=True, label_visibility="collapsed", key="cli_onglet")
regle = onglets[choix]

if regle.get("relancer"):
    with st.container(border=True):
        st.markdown(f"**Clients à relancer · classés par CA en jeu** "
                    f"{C.source('courant.v_ml_scores_churn · app.v_client_kpi (TuniShop_ANALYTICS)')}", unsafe_allow_html=True)
        C.bandeau_photo()
        r = churn360.alertes_page(st.session_state.get("cli_rel_page", 1))
        if r.empty:
            st.caption("Aucun client à relancer.")
        else:
            C.tableau_cliquable(pd.DataFrame({
                "Client": r["nom_complet"] + " · " + r["client_id"], "Ville": r["ville"],
                "Segment RFM": r["segment_rfm"].fillna("–"), "Décile": r["decile_risque"],
                "Risque": r["proba_churn"].map(lambda v: F.pct(float(v))),
                "CA en jeu": r["ca_en_jeu"].map(lambda v: F.montant(float(v))),
                "Dernière commande (réelle)": r["derniere_commande"].map(F.date_fr)}),
                list(r["client_id"]), "fiche_client", "cli_relancer")
        C.pagination(a_relancer, "cli_rel_page")
        st.caption(f"Déciles 1 et 2 du modèle de churn, sans commande depuis la {P.libelle()}. {F.nombre(revenus)} "
                   "clients de ces déciles ont commandé depuis : ils sont exclus, leur fiche les montre « revenus "
                   "depuis ». Même liste qu'Alertes 360.")
else:
    with st.container(border=True):
        f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1])
        recherche = f1.text_input("Recherche", placeholder="Nom, identifiant, ville", key="cli_recherche")
        seg = f2.selectbox("Segment RFM", ["Tous"] + segments_rfm, key="cli_seg")
        typ = f3.selectbox("Type", ["Tous"] + donnees.valeurs("v_client_liste", "type_client"), key="cli_type")
        gouv = f4.selectbox("Gouvernorat", ["Tous"] + donnees.valeurs("v_client_liste", "gouvernorat"), key="cli_gouv")

    egal = {"segment_rfm": regle.get("segment_rfm") or (None if seg == "Tous" else seg),
            "type_client": None if typ == "Tous" else typ,
            "gouvernorat": None if gouv == "Tous" else gouv}
    if regle.get("pro"):
        pros = [t for t in donnees.valeurs("v_client_liste", "type_client") if not str(t).lower().startswith("particulier")]
        egal["type_client"] = pros
    filtres = dict(egal=egal, recherche=recherche, colonnes_recherche=("nom_complet", "client_id", "ville"),
                   entre=("date_inscription", p.debut, p.fin) if regle.get("nouveaux") else None)

    with st.container(border=True):
        st.markdown(f"**Clients · classés par CA reconnu (toutes années)** "
                    f"{C.source('app.v_client_liste · segment RFM : dernière photo')}", unsafe_allow_html=True)
        lignes, total = donnees.liste("v_client_liste", ordre="ca_reconnu_ttc DESC, client_id",
                                      page=st.session_state.get("cli_page", 1), **filtres)
        affiche = pd.DataFrame({
            "Client": lignes["nom_complet"] + " · " + lignes["client_id"],
            "Type": lignes["type_client"].map(libelle),
            "Ville": lignes["ville"],
            "Segment RFM": lignes["segment_rfm"].fillna("–"),
            "Dernière commande": lignes["derniere_commande"].map(F.date_fr),
            "Commandes": lignes["commandes"],
            "CA reconnu": lignes["ca_reconnu_ttc"].map(lambda x: F.montant(x, 3)),
        })
        C.tableau_cliquable(affiche, list(lignes["client_id"]), "fiche_client", "cli_tableau")
        C.pagination(total, "cli_page")
    with b1:
        if st.button("Préparer l'export CSV", key="cli_preparer", icon=":material/download:"):
            st.session_state["cli_export"] = donnees.tout("v_client_liste", ordre="ca_reconnu_ttc DESC, client_id", **filtres)
        if "cli_export" in st.session_state:
            st.download_button("Télécharger", st.session_state["cli_export"].to_csv(index=False, sep=";", decimal=",")
                               .encode("utf-8-sig"), file_name="clients.csv", mime="text/csv", key="cli_csv")

# --- photo des vues courant : segments, groupes, facteurs de départ
gauche, droite = st.columns(2)
with gauche:
    with st.container(border=True):
        seg_df = donnees.lire("SELECT segment_rfm, COUNT(*) AS clients FROM courant.v_dm_clients "
                              "WHERE est_derniere_observation = 1 GROUP BY segment_rfm", base="ANALYTICS")
        seg_df = seg_df.sort_values("clients", ascending=False, kind="stable")
        tot = int(seg_df["clients"].sum()) if len(seg_df) else 0
        st.markdown(f"**Segments RFM · {F.nombre(tot)} clients** {C.source(f'courant.v_dm_clients · photo RFM du {P.date_rfm_fr()}')}",
                    unsafe_allow_html=True)
        C.barres([(r.segment_rfm, r.clients / tot if tot else 0, f"{F.nombre(r.clients)} · {F.pct(r.clients / tot)}")
                  for r in seg_df.itertuples()])
with droite:
    with st.container(border=True):
        grp = donnees.lire("SELECT cluster, clients, part_clients FROM courant.v_dm02_profil_clusters", base="ANALYTICS")
        grp = grp.sort_values("clients", ascending=False, kind="stable")
        st.markdown(f"**Groupes de clients (K-means)** {C.source('courant.v_dm02_profil_clusters · ' + P.libelle())}",
                    unsafe_allow_html=True)
        C.barres([(str(r.cluster), fraction(r.part_clients) or 0,
                   f"{F.nombre(r.clients)} · {F.pct(fraction(r.part_clients))}") for r in grp.itertuples()])

with st.container(border=True):
    imp = donnees.lire("SELECT TOP (5) cle, perte_AUC FROM courant.v_ml03_importance ORDER BY perte_AUC DESC", base="ANALYTICS")
    st.markdown(f"**Ce qui fait partir un client (modèle de churn)** "
                f"{C.source('courant.v_ml03_importance (perte d’AUC) · ' + P.libelle())}", unsafe_allow_html=True)
    maxi = float(imp["perte_AUC"].max()) if len(imp) else 0
    C.barres([(variable(r.cle), float(r.perte_AUC) / maxi if maxi else 0, f"{F.nombre(r.perte_AUC, 3)} AUC")
              for r in imp.itertuples()])
