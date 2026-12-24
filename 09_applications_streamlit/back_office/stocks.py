"""
Écran Stocks.
Règle de réapprovisionnement calculée sur les données réelles, à la fin de la période (app.fn_stock) : consommation des
90 derniers jours, délai réel du fournisseur, 30 jours de couverture.
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import ETATS_STOCK, SOUS_SEUIL, numerique

p = st.session_state.get("periode")
if p is None:
    C.entete("Stocks")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

s = numerique(donnees.lire("SELECT * FROM app.fn_stock(?)", (p.fin,)),
              ["stock_estime", "stock_mois", "conso_j", "delai_j", "point_commande", "en_commande",
               "quantite_proposee", "couverture_j", "vendu_90j"])
date_stock = s["date_stock"].dropna().iloc[0] if s["date_stock"].notna().any() else None

haut, boutons = st.columns([3, 1.2], vertical_alignment="bottom")
with haut:
    C.entete("Stocks", f"Stock estimé au {F.date_fr(p.fin)} et réapprovisionnement proposé · "
                       + C.sous_titre_periode())
C.bouton_power_bi("stock", cle="pbi_stocks")
with boutons:
    b1, b2 = st.columns(2)
    with b1:
        C.bouton_action("Inventaire", "stk_inventaire", fenetre=W.fenetre_inventaire, droit="agir_stocks")
    with b2:
        C.export_csv(s, f"stocks_{p.cle}", "stk_csv_tout")

a_cmd = s[s["quantite_proposee"] > 0]
sous = s[s["etat"].isin(SOUS_SEUIL)]
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("Unités en stock", F.nombre(s["stock_estime"].clip(lower=0).sum()), None, "neutre",
                f"{F.nombre(len(s))} produits")
with cartes[1]:
    C.carte_kpi("À commander", F.nombre(len(a_cmd)), None, "neutre",
                f"{F.nombre(a_cmd['quantite_proposee'].sum())} unités proposées")
with cartes[2]:
    C.carte_kpi("Sous le point de commande", F.nombre(len(sous)), None, "neutre",
                f"{F.nombre(int((s['etat'] == 'rupture').sum()))} en rupture · "
                f"{F.nombre(int((s['etat'] == 'en_reception').sum()))} réception attendue")
with cartes[3]:
    C.carte_kpi("Déjà en commande", F.nombre(s["en_commande"].sum()), None, "neutre",
                "unités chez les fournisseurs")
with cartes[4]:
    C.carte_kpi("Fournisseurs concernés", F.nombre(a_cmd["fournisseur_id"].nunique()), None, "neutre",
                "au moins un produit à commander")
st.write("")

# --- filtres
with st.container(border=True):
    f1, f2, f3, f4, f5 = st.columns([2.2, 1.2, 1.2, 1.2, 1])
    recherche = f1.text_input("Recherche", placeholder="Produit, SKU, PRD…", key="stk_recherche")
    categorie = f2.selectbox("Catégorie", ["Toutes"] + sorted(s["categorie"].dropna().unique()), key="stk_categorie")
    etat = f3.selectbox("État du stock", ["Sous le point de commande", "Tous"] + list(ETATS_STOCK.values()),
                        key="stk_etat")
    fournisseur = f4.selectbox("Fournisseur", ["Tous"] + sorted(s["nom_fournisseur"].dropna().unique()),
                               key="stk_fournisseur")
    pays = f5.selectbox("Pays fournisseur", ["Tous"] + sorted(s["pays"].dropna().unique()), key="stk_pays")

vue = s
if recherche:
    t = recherche.strip().lower()
    vue = vue[vue[["produit_id", "sku", "nom_produit"]].astype(str)
              .apply(lambda col: col.str.lower().str.contains(t, regex=False)).any(axis=1)]
if categorie != "Toutes":
    vue = vue[vue["categorie"] == categorie]
if etat == "Sous le point de commande":
    vue = vue[vue["etat"].isin(SOUS_SEUIL)]
elif etat != "Tous":
    vue = vue[vue["etat"].map(ETATS_STOCK) == etat]
if fournisseur != "Tous":
    vue = vue[vue["nom_fournisseur"] == fournisseur]
if pays != "Tous":
    vue = vue[vue["pays"] == pays]
vue = vue.sort_values(["couverture_j", "quantite_proposee"], ascending=[True, False], na_position="last")

# --- proposition
with st.container(border=True):
    t1, t2, t3 = st.columns([3, 1, 1.4], vertical_alignment="center")
    n_bons = vue.loc[vue["quantite_proposee"] > 0, "fournisseur_id"].nunique()
    t1.markdown(f"**Produits à réapprovisionner · bons de commande proposés** "
                f"{C.source('app.fn_stock')}", unsafe_allow_html=True)
    with t2:
        C.export_csv(vue, f"reappro_{p.cle}", "stk_csv")
    with t3:
        C.bouton_action(f"Générer {n_bons} bon{'s' if n_bons > 1 else ''} de commande", "stk_generer",
                        fenetre=lambda: W.fenetre_propositions(vue), droit="agir_achats", disabled=not n_bons)
    page = C.page_de(vue, "stk_page")
    affiche = pd.DataFrame({
        "Produit": page["nom_produit"] + " · " + page["produit_id"],
        "Catégorie": page["categorie"],
        "État": page["etat"].map(lambda e: ETATS_STOCK.get(e, "–")),
        "Stock estimé": page["stock_estime"].map(F.nombre),
        "Ventes / jour": page["conso_j"].map(lambda x: F.nombre(x, 2)),
        "Couverture": page["couverture_j"].map(lambda x: f"{F.nombre(x)} j" if pd.notna(x) else "–"),
        "Délai fournisseur": page["delai_j"].map(lambda x: F.nombre(x, 1)).astype(str) + " j (" + page["source_delai"].astype(str) + ")",
        "Point de commande": page["point_commande"].map(lambda x: F.nombre(x, 1)),
        "En commande": page["en_commande"].map(F.nombre),
        "À commander": page["quantite_proposee"].map(F.nombre),
        "Fournisseur": page["nom_fournisseur"].fillna("–"),
    })
    C.tableau_cliquable(affiche, list(page["produit_id"]), "fiche_produit", "stk_tableau")
    C.pagination(len(vue), "stk_page")
    C.note("Règle : un produit est à commander quand son stock estimé, plus les quantités déjà en commande, passe "
           "sous ventes par jour × délai du fournisseur. « Réception attendue » : stock sous ce seuil, mais les "
           "commandes en cours suffisent. Quantité proposée = ventes par jour × (délai + 30 jours) − stock − "
           "quantités déjà en commande, arrondie au supérieur. Ventes par jour = unités vendues sur les 90 derniers jours ÷ 90. "
           f"Stock estimé = stock du DWH au {F.date_fr(date_stock)} + tous les mouvements depuis (ventes, réceptions, retours, ajustements). "
           "Valider avec les achats : stock de sécurité, minimum de commande.")

# --- répartition
gauche, droite = st.columns([1.5, 1])
with gauche:
    with st.container(border=True):
        st.markdown("**Couverture du stock, en jours de ventes**")
        tranches = ["Rupture", "Sous le délai", "Réception attendue", "Délai à +30 j", "+30 à +90 j", "Plus de 90 j",
                    "Sans vente"]

        def tranche(r) -> str:
            if r.etat == "sans_vente":
                return "Sans vente"
            if r.etat == "rupture":
                return "Rupture"
            if r.etat == "a_commander":
                return "Sous le délai"
            if r.etat == "en_reception":
                return "Réception attendue"
            marge = r.couverture_j - r.delai_j
            return "Délai à +30 j" if marge <= 30 else ("+30 à +90 j" if marge <= 90 else "Plus de 90 j")
        rep = s.apply(tranche, axis=1).value_counts().reindex(tranches).fillna(0).astype(int).reset_index()
        rep.columns = ["tranche", "produits"]
        couleurs = ["#B42318", "#B35C00", "#9FB3C8", "#E7B45A", "#8FB8C2", "#1F7A8C", "#C5CED6"]
        base = alt.Chart(rep).encode(x=alt.X("tranche:N", sort=tranches, title=None, axis=alt.Axis(labelAngle=0)),
                                     y=alt.Y("produits:Q", title=None, axis=None))
        st.altair_chart((base.mark_bar().encode(color=alt.Color("tranche:N", sort=tranches, legend=None,
                                                               scale=alt.Scale(domain=tranches, range=couleurs)))
                        + base.mark_text(dy=-8).encode(text="produits:Q")).properties(height=230), width="stretch")
        C.note("Couverture = stock estimé ÷ ventes par jour, comparée au délai du fournisseur. "
               "La règle ne compte pas les retours remis en stock.")
with droite:
    with st.container(border=True):
        st.markdown("**Sous le point de commande, par catégorie**")
        cat = sous["categorie"].value_counts()
        total = int(cat.sum())
        C.barres([(c, n / total if total else 0, f"{F.nombre(n)} · {F.pct(n / total)}") for c, n in cat.items()])

C.bandeau_limite("Règle de réapprovisionnement : ventes moyennes sur 90 jours. Les ruptures prévues par le modèle de "
                f"demande ({P.libelle()}) sont dans le Dashboard et la fiche produit.")
