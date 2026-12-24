"""
Écran Achats.
Données : app.fn_dashboard_kpi (achats et CA HT), app.fn_fournisseurs, app.fn_achats_mois et app.fn_stock (propositions
de la règle de réapprovisionnement, regroupées par fournisseur).
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import evolution, fournisseurs_compares, numerique

COULEUR_N, COULEUR_N1 = "#1F7A8C", "#BCD5DB"
AXE_ENTIER = "replace(format(datum.value, ',.0f'), /,/g, '\u202f')"
MOIS_LETTRES = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
COULEURS_PAYS = ["#134E5E", "#1F7A8C", "#8FB8C2", "#D97A1E", "#7B5EA7", "#8D99A6", "#C5CED6", "#E7B45A"]

p = st.session_state.get("periode")
if p is None:
    C.entete("Achats")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

k = donnees.fonction_app("fn_dashboard_kpi", p.debut, p.fin).iloc[0]
k1 = donnees.fonction_app("fn_dashboard_kpi", p.debut_n1, p.fin_n1).iloc[0]
f = fournisseurs_compares(donnees.fonction_app("fn_fournisseurs", p.debut, p.fin),
                          donnees.fonction_app("fn_fournisseurs", p.debut_n1, p.fin_n1))
stock = numerique(donnees.lire("SELECT * FROM app.fn_stock(?)", (p.fin,)),
                  ["quantite_proposee", "delai_j", "couverture_j"])
prop = stock[stock["quantite_proposee"] > 0]

haut, boutons = st.columns([3, 1.4], vertical_alignment="bottom")
with haut:
    C.entete("Achats", f"Commandes fournisseurs {p.annee} et réapprovisionnement proposé au {F.date_fr(p.fin)} · "
                       + C.sous_titre_periode())
C.bouton_power_bi("achats", cle="pbi_achats")
with boutons:
    n1, n2 = st.columns(2)
    with n1:
        C.bouton_action("Réceptionner", "ach_receptionner", fenetre=W.fenetre_reception, droit="agir_achats",
                        help_ok="Commandes d'achat en cours dans la base des actions")
    with n2:
        C.bouton_action("Nouvelle commande d'achat", "ach_nouvelle", fenetre=W.fenetre_achat, droit="agir_achats")

achats, achats1 = float(k.achats_ht or 0), float(k1.achats_ht or 0)
cartes = st.columns(5)
with cartes[0]:
    e = evolution(achats, achats1)
    C.carte_kpi(f"Achats HT {p.annee}", F.montant(achats), F.variation(e) if e is not None else None, "neutre",
                f"vs {F.montant(achats1)}")
with cartes[1]:
    e = evolution(k.commandes_fournisseur, k1.commandes_fournisseur)
    C.carte_kpi("Commandes fournisseurs", F.nombre(k.commandes_fournisseur), F.variation(e) if e is not None else None,
                "neutre", f"vs {F.nombre(k1.commandes_fournisseur)}")
with cartes[2]:
    ratio = achats / float(k.ca_ht_reconnu) if k.ca_ht_reconnu else None
    C.carte_kpi("Achats / CA HT", F.pct(ratio), None, "neutre", f"CA HT reconnu {F.montant(k.ca_ht_reconnu)}")
with cartes[3]:
    C.carte_kpi("Taux de réception moyen", F.pct(f["taux_reception"].mean()), None, "neutre", "par fournisseur")
with cartes[4]:
    C.carte_kpi("Propositions", F.nombre(prop["fournisseur_id"].nunique()), None, "neutre",
                f"fournisseurs · {F.nombre(len(prop))} produits")
st.write("")

# --- commandes d'achat proposées, une ligne par fournisseur
bons = (prop.groupby(["fournisseur_id", "nom_fournisseur", "pays"], dropna=False)
        .agg(produits=("nom_produit", lambda s: ", ".join(s.head(3)) + (f" et {len(s) - 3} autres" if len(s) > 3 else "")),
             nb_produits=("produit_id", "count"), quantite=("quantite_proposee", "sum"), delai_j=("delai_j", "max"),
             couverture_min=("couverture_j", "min"), ruptures=("etat", lambda s: int((s == "rupture").sum())))
        .reset_index().sort_values(["ruptures", "couverture_min"], ascending=[False, True], na_position="first"))
with st.container(border=True):
    t1, t2, t3 = st.columns([3, 1, 1.3], vertical_alignment="center")
    t1.markdown(f"**Commandes d'achat proposées · {F.nombre(len(bons))} fournisseurs** "
                f"{C.source('app.fn_stock')}", unsafe_allow_html=True)
    with t2:
        C.export_csv(prop, f"propositions_{p.cle}", "ach_csv")
    with t3:
        C.bouton_action("Valider la sélection", "ach_valider", fenetre=lambda: W.fenetre_propositions(prop),
                        droit="agir_achats", disabled=prop.empty)
    affiche = pd.DataFrame({
        "Fournisseur": bons["nom_fournisseur"].fillna("–").astype(str) + " · " + bons["pays"].fillna("–").astype(str),
        "Produits": bons["produits"],
        "Quantité": bons["nb_produits"].map(F.nombre).astype(str) + " produits · " + bons["quantite"].map(F.nombre).astype(str) + " unités",
        "Délai": bons["delai_j"].map(lambda x: F.nombre(x, 1)).astype(str) + " j",
        "Couverture la plus courte": bons["couverture_min"].map(lambda x: f"{F.nombre(x)} j" if pd.notna(x) else "–"),
        "En rupture": bons["ruptures"].map(F.nombre),
        "Statut": "Proposition",
    })
    if len(bons):
        C.tableau_cliquable(affiche, list(bons["fournisseur_id"]), "fiche_fournisseur", "ach_tableau")
    else:
        sous = stock[stock["etat"].isin(["rupture", "a_commander", "en_reception"])]
        en_cmd = pd.to_numeric(sous["en_commande"], errors="coerce").sum()
        C.ligne_a_traiter("0", f"proposition au {F.date_fr(p.fin)} : les {F.nombre(len(sous))} produits sous leur "
                          f"point de commande sont couverts par les commandes en cours "
                          f"({F.nombre(en_cmd)} unités attendues). Détail dans l'écran Stocks.", "bleu")
    C.note("Propositions calculées par la règle de réapprovisionnement de l'écran Stocks. « Valider la sélection » "
           "crée un bon par fournisseur, quantités modifiables, dans la base des actions.")

# --- graphiques
mois = numerique(donnees.fonction_app("fn_achats_mois", p.debut, p.fin), ["achats_ht"])
mois1 = numerique(donnees.fonction_app("fn_achats_mois", p.debut_n1, p.fin_n1), ["achats_ht"])
gauche, droite = st.columns([1.5, 1])
with gauche:
    with st.container(border=True):
        st.markdown(f"**Achats HT par mois, {p.annee} et {p.annee_n1}** {C.source('app.fn_achats_mois')}",
                    unsafe_allow_html=True)
        g = pd.concat([mois.groupby("mois")["achats_ht"].sum().rename(str(p.annee)),
                       mois1.groupby("mois")["achats_ht"].sum().rename(str(p.annee_n1))], axis=1).fillna(0)
        g = g.reindex(range(1, 13)).fillna(0).reset_index(names="mois").melt("mois", var_name="annee",
                                                                             value_name="achats_ht")
        g["lettre"] = g["mois"].map(lambda m: f"{m:02d} {MOIS_LETTRES[m - 1]}")
        st.altair_chart(alt.Chart(g).mark_bar().encode(
            x=alt.X("lettre:N", title=None, axis=alt.Axis(labelExpr="slice(datum.value, 3)", labelAngle=0)),
            xOffset=alt.XOffset("annee:N", sort=[str(p.annee_n1), str(p.annee)]),
            y=alt.Y("achats_ht:Q", title=None, axis=alt.Axis(labelExpr=AXE_ENTIER)),
            color=alt.Color("annee:N", sort=[str(p.annee), str(p.annee_n1)], title=None,
                            scale=alt.Scale(range=[COULEUR_N, COULEUR_N1]), legend=alt.Legend(orient="top")),
            tooltip=[alt.Tooltip("annee:N", title="Année"), alt.Tooltip("achats_ht:Q", format=",.0f", title="Achats HT")],
        ).properties(height=260), width="stretch")
with droite:
    with st.container(border=True):
        st.markdown(f"**Top fournisseurs par achats {p.annee}**")
        top = f.sort_values("achats_ht", ascending=False, kind="stable").head(6)
        maxi = top["achats_ht"].max() if len(top) else 0
        C.barres([(r.nom_fournisseur, r.achats_ht / maxi if maxi else 0, F.montant(r.achats_ht))
                  for r in top.itertuples()])
        st.page_link("back_office/fournisseurs.py", label="Tous les fournisseurs",
                     icon=":material/arrow_forward:")

with st.container(border=True):
    st.markdown(f"**Achats HT {p.annee} par pays**")
    pays_df = f.groupby("pays", as_index=False)["achats_ht"].sum()
    pays_df = pays_df[pays_df["achats_ht"] > 0]
    if len(pays_df):
        C.donut(pays_df, "pays", "achats_ht", COULEURS_PAYS)
