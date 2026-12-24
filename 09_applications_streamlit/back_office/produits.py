"""
Écran Produits.
Données : app.fn_produits et app.fn_stock. L'état du stock vient de la règle de réapprovisionnement.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import (ETATS_STOCK, PLURIEL_STATUT, SOUS_SEUIL, est_actif, evolution, francais, numerique, produits_indicateurs, sens, taux)

p = st.session_state.get("periode")
if p is None:
    C.entete("Produits")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

prod = donnees.fonction_app("fn_produits", p.debut, p.fin)
prod1 = donnees.fonction_app("fn_produits", p.debut_n1, p.fin_n1)
stock = donnees.lire("SELECT * FROM app.fn_stock(?)", (p.fin,))
i, i1 = produits_indicateurs(prod), produits_indicateurs(prod1)

df = numerique(prod, ["ca_ttc", "quantite", "ca_ht", "marge_ht", "lignes_vendues", "lignes_retour", "note_moyenne",
                      "prix_catalogue_ttc"])
df = df.merge(numerique(stock, ["stock_estime"])[["produit_id", "stock_estime", "etat"]], on="produit_id", how="left")
df["taux_marge"] = df["marge_ht"] / df["ca_ht"].where(df["ca_ht"] != 0)
df["taux_retour"] = df["lignes_retour"] / df["lignes_vendues"].where(df["lignes_vendues"] != 0)
df["actif"] = df["statut_produit"].map(est_actif)

actifs = int(df["actif"].sum())
statuts = df["statut_produit"].astype(str).str.strip().str.lower().value_counts()
detail_statuts = ", ".join(f"{F.nombre(n)} {PLURIEL_STATUT.get(s, francais(s).lower()) if n > 1 else francais(s).lower()}"
                           for s, n in statuts.items())

haut, boutons = st.columns([2.6, 1.8], vertical_alignment="bottom")
with haut:
    C.entete("Produits", f"{F.nombre(len(df))} références · {detail_statuts} · ventes {p.annee} · "
                         + C.sous_titre_periode())
C.bouton_power_bi("ventes", cle="pbi_produits")
with boutons:
    b1, b2, b3 = st.columns(3)
    with b1:
        C.bouton_action("Importer", "prd_importer", raison="Import de fichier non prévu : "
                        "« Nouveau produit » crée un produit à la fois.")
    with b3:
        C.bouton_action("Nouveau produit", "prd_nouveau", fenetre=W.fenetre_nouveau_produit, droit="agir_catalogue")

# --- cartes
a_commander = pd.to_numeric(stock["quantite_proposee"], errors="coerce").fillna(0) > 0
sous_seuil = stock["etat"].isin(SOUS_SEUIL)
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("Références actives", F.nombre(actifs), None, "neutre", f"sur {F.nombre(len(df))}")
with cartes[1]:
    e = evolution(i["ca_ttc"], i1["ca_ttc"])
    C.carte_kpi(f"CA produits TTC {p.annee}", F.montant(i["ca_ttc"]), F.variation(e) if e is not None else None,
                sens(e), f"{F.nombre(i['quantite'])} unités vendues")
with cartes[2]:
    e = None if i["taux_marge"] is None or i1["taux_marge"] is None else i["taux_marge"] - i1["taux_marge"]
    C.carte_kpi("Taux de marge brute", F.pct(i["taux_marge"]), F.ecart_points(e) if e is not None else None,
                sens(e), f"{F.montant(i['marge_ht'])} HT")
with cartes[3]:
    e = None if i["taux_retour"] is None or i1["taux_retour"] is None else i["taux_retour"] - i1["taux_retour"]
    C.carte_kpi("Taux de retour", F.pct(i["taux_retour"]), F.ecart_points(e) if e is not None else None,
                sens(e, bon_si_hausse=False), "retours ÷ lignes vendues")
with cartes[4]:
    C.carte_kpi("À commander", F.nombre(int(a_commander.sum())), None, "neutre",
                f"{F.nombre(int(sous_seuil.sum()))} sous le point de commande, dont "
                f"{F.nombre(int((stock['etat'] == 'rupture').sum()))} en rupture · au {F.date_fr(p.fin)}")
st.write("")

# --- onglets de catégorie
comptes = df["categorie"].value_counts()
libelles = [f"Toutes · {F.nombre(len(df))}"] + [f"{c} · {F.nombre(n)}" for c, n in comptes.items()]
onglet = st.radio("Catégorie", libelles, horizontal=True, label_visibility="collapsed", key="prd_onglet")
categorie = None if onglet == libelles[0] else list(comptes.index)[libelles.index(onglet) - 1]

# --- filtres
with st.container(border=True):
    f1, f2, f3, f4, f5, f6 = st.columns([2.2, 1, 1, 1.2, 1, 1])
    recherche = f1.text_input("Recherche", placeholder="Nom, SKU, marque, PRD…", key="prd_recherche")
    marque = f2.selectbox("Marque", ["Toutes"] + sorted(df["marque"].dropna().unique()), key="prd_marque")
    statut = f3.selectbox("Statut", ["Tous"] + sorted(df["statut_produit"].dropna().map(francais).unique()),
                          key="prd_statut")
    fournisseur = f4.selectbox("Fournisseur", ["Tous"] + sorted(df["nom_fournisseur"].dropna().unique()),
                               key="prd_fournisseur")
    etat = f5.selectbox("Stock", ["Tous"] + list(ETATS_STOCK.values()), key="prd_etat")
    marge = f6.selectbox("Marge", ["Toutes", "Moins de 15 %", "15 à 30 %", "Plus de 30 %"], key="prd_marge")

vue = df
if categorie:
    vue = vue[vue["categorie"] == categorie]
if recherche:
    t = recherche.strip().lower()
    vue = vue[vue[["produit_id", "sku", "nom_produit", "marque"]].astype(str)
              .apply(lambda col: col.str.lower().str.contains(t, regex=False)).any(axis=1)]
if marque != "Toutes":
    vue = vue[vue["marque"] == marque]
if statut != "Tous":
    vue = vue[vue["statut_produit"].map(francais) == statut]
if fournisseur != "Tous":
    vue = vue[vue["nom_fournisseur"] == fournisseur]
if etat != "Tous":
    vue = vue[vue["etat"].map(ETATS_STOCK) == etat]
if marge == "Moins de 15 %":
    vue = vue[vue["taux_marge"] < 0.15]
elif marge == "15 à 30 %":
    vue = vue[(vue["taux_marge"] >= 0.15) & (vue["taux_marge"] <= 0.30)]
elif marge == "Plus de 30 %":
    vue = vue[vue["taux_marge"] > 0.30]
vue = vue.sort_values(["ca_ttc", "produit_id"], ascending=[False, True])

# --- liste
with st.container(border=True):
    t1, t2 = st.columns([3, 1], vertical_alignment="center")
    t1.markdown(f"Tri : **CA {p.annee} décroissant** · cliquer une ligne ouvre la fiche produit "
                f"{C.source('app.fn_produits · app.fn_stock')}", unsafe_allow_html=True)
    with t2:
        C.export_csv(vue.drop(columns=["actif"]), f"produits_{p.cle}", "prd_csv")
    page = C.page_de(vue, "prd_page")
    affiche = pd.DataFrame({
        "Produit": page["nom_produit"] + " · " + page["produit_id"],
        "Catégorie": page["categorie"],
        "Marque": page["marque"],
        "Prix TTC": page["prix_catalogue_ttc"].map(lambda x: F.montant(x, 3)),
        f"CA TTC {p.annee}": page["ca_ttc"].map(lambda x: F.montant(x, 3)),
        "Qté": page["quantite"].map(F.nombre),
        "Marge": page["taux_marge"].map(F.pct),
        "Retours": page["taux_retour"].map(F.pct),
        "Note": page["note_moyenne"].map(lambda x: F.nombre(x, 1)),
        f"Stock au {F.date_fr(p.fin)}": page["stock_estime"].map(F.nombre),
        "État du stock": page["etat"].map(lambda e: ETATS_STOCK.get(e, "–")),
        "Fournisseur": page["nom_fournisseur"].fillna("–"),
    })
    C.tableau_cliquable(affiche, list(page["produit_id"]), "fiche_produit", "prd_tableau")
    C.pagination(len(vue), "prd_page")
    C.note("Stock estimé : stock de fin du dernier mois du DWH, plus tous les mouvements depuis. "
           "État du stock : règle de réapprovisionnement (90 jours de consommation, délai réel du fournisseur). "
           "La prévision de demande (ruptures prévues sans réapprovisionnement) est dans le Dashboard et la fiche produit.")
