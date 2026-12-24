"""
Écran Fournisseurs.
Données : app.fn_fournisseurs, pour la période et la même période de l'année précédente.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import evolution, fournisseurs_compares

p = st.session_state.get("periode")
if p is None:
    C.entete("Fournisseurs")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

f = fournisseurs_compares(donnees.fonction_app("fn_fournisseurs", p.debut, p.fin),
                          donnees.fonction_app("fn_fournisseurs", p.debut_n1, p.fin_n1))
locaux = int(f["est_local"].astype(bool).sum())
mesures = f.dropna(subset=["ponctualite", "ponctualite_n1"])

haut, boutons = st.columns([3, 1.2], vertical_alignment="bottom")
with haut:
    C.entete("Fournisseurs", f"{F.nombre(len(f))} fournisseurs · {F.nombre(locaux)} locaux, "
                             f"{F.nombre(len(f) - locaux)} importés · achats et ponctualité {p.annee} · "
                             + C.sous_titre_periode())
C.bouton_power_bi("achats", cle="pbi_fournisseurs")
with boutons:
    b1, b2 = st.columns(2)
    with b1:
        C.export_csv(f, f"fournisseurs_{p.cle}", "frn_csv")
    with b2:
        C.bouton_action("Nouveau fournisseur", "frn_nouveau", fenetre=W.fenetre_nouveau_fournisseur,
                        droit="agir_achats")

achats, achats1 = f["achats_ht"].sum(), f["achats_ht_n1"].sum()
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("Fournisseurs", F.nombre(len(f)), None, "neutre",
                f"{F.nombre(locaux)} locaux · {F.nombre(len(f) - locaux)} importés")
with cartes[1]:
    e = evolution(achats, achats1)
    C.carte_kpi(f"Achats HT {p.annee}", F.montant(achats), F.variation(e) if e is not None else None, "neutre",
                f"{F.nombre(f['commandes'].sum())} commandes")
with cartes[2]:
    C.carte_kpi("Délai réel moyen", f"{F.nombre(f['delai_reel_j'].mean(), 1)} jours", None, "neutre",
                f"annoncé {F.nombre(f['delai_annonce_j'].mean(), 1)} jours")
with cartes[3]:
    C.carte_kpi("Taux de réception moyen", F.pct(f["taux_reception"].mean()), None, "neutre",
                "quantités reçues ÷ commandées")
with cartes[4]:
    C.carte_kpi("Ponctualité en baisse", F.nombre(int(f["en_baisse"].sum())), None, "neutre",
                f"de plus de 5 pts · sur {F.nombre(len(mesures))} mesurés")
st.write("")

# --- filtres
with st.container(border=True):
    f1, f2, f3, f4 = st.columns([2.2, 1, 1, 1.4])
    recherche = f1.text_input("Recherche", placeholder="Nom, FRN…", key="frn_recherche")
    pays = f2.selectbox("Pays", ["Tous"] + sorted(f["pays"].dropna().unique()), key="frn_pays")
    type_f = f3.selectbox("Type", ["Tous", "Local", "Importé"], key="frn_type")
    ecart = f4.selectbox("Ponctualité vs N-1", ["Tous", "En baisse de plus de 5 pts", "En baisse", "Stable ou en hausse"],
                         key="frn_ecart")

vue = f
if recherche:
    t = recherche.strip().lower()
    vue = vue[vue["nom_fournisseur"].str.lower().str.contains(t, regex=False)
              | vue["fournisseur_id"].str.lower().str.contains(t, regex=False)]
if pays != "Tous":
    vue = vue[vue["pays"] == pays]
if type_f != "Tous":
    vue = vue[vue["est_local"].astype(bool) == (type_f == "Local")]
if ecart == "En baisse de plus de 5 pts":
    vue = vue[vue["en_baisse"]]
elif ecart == "En baisse":
    vue = vue[vue["ecart_ponctualite"] < 0]
elif ecart == "Stable ou en hausse":
    vue = vue[vue["ecart_ponctualite"] >= 0]
vue = vue.sort_values(["achats_ht", "fournisseur_id"], ascending=[False, True])

with st.container(border=True):
    st.markdown(f"Tri : **achats {p.annee} décroissants** · cliquer une ligne ouvre la fiche fournisseur "
                f"{C.source('app.fn_fournisseurs')}", unsafe_allow_html=True)
    page = C.page_de(vue, "frn_page")
    affiche = pd.DataFrame({
        "Fournisseur": page["nom_fournisseur"] + " · " + page["fournisseur_id"],
        "Pays": page["pays"].astype(str) + page["est_local"].astype(bool).map({True: " · local", False: " · import"}).astype(str),
        "Produits": page["produits"].map(F.nombre),
        f"Achats HT {p.annee}": page["achats_ht"].map(lambda x: F.montant(x, 3)),
        "Commandes": page["commandes"].map(F.nombre),
        "Fiabilité annoncée": page["fiabilite_annoncee"].map(lambda x: F.pct(x, 0)),
        f"Ponctualité {p.annee}": page["ponctualite"].map(F.pct),
        f"Ponctualité {p.annee_n1}": page["ponctualite_n1"].map(F.pct),
        "Écart": page["ecart_ponctualite"].map(F.ecart_points),
        "Délai annoncé → réel": page["delai_annonce_j"].map(lambda x: F.nombre(x)).astype(str) + " j → "
                                 + page["delai_reel_j"].map(lambda x: F.nombre(x, 1)).astype(str) + " j",
        "Taux de réception": page["taux_reception"].map(F.pct),
    })
    C.tableau_cliquable(affiche, list(page["fournisseur_id"]), "fiche_fournisseur", "frn_tableau")
    C.pagination(len(vue), "frn_page")
    C.note("Ponctualité, délai réel et taux de réception : lignes commandées au moins 60 jours avant la fin de la "
           "période, pour ne pas compter comme absentes les livraisons encore en route. Une ligne est à l'heure "
           "si elle est reçue sans jour de retard sur la date prévue. La fiabilité annoncée est celle du "
           "référentiel fournisseur : elle n'est pas mesurée sur les mêmes règles.")

gauche, droite = st.columns(2)
with gauche:
    with st.container(border=True):
        baisse = f.dropna(subset=["ecart_ponctualite"]).sort_values("ecart_ponctualite", kind="stable").head(5)
        baisse = baisse[baisse["ecart_ponctualite"] < 0]
        st.markdown(f"**Plus fortes baisses de ponctualité, {p.annee} vs {p.annee_n1}**")
        st.caption(f"{F.nombre(int((f['ecart_ponctualite'] < 0).sum()))} sur {F.nombre(len(mesures))} en baisse · "
                   f"{F.nombre(int(f['en_baisse'].sum()))} de plus de 5 pts")
        pire = abs(baisse["ecart_ponctualite"].min()) if len(baisse) else 0
        C.barres([(r.nom_fournisseur, abs(r.ecart_ponctualite) / pire if pire else 0, F.ecart_points(r.ecart_ponctualite))
                  for r in baisse.itertuples()])
with droite:
    with st.container(border=True):
        st.markdown(f"**Achats HT {p.annee} par pays**")
        pays_df = f.groupby("pays")["achats_ht"].sum().sort_values(ascending=False, kind="stable")
        total = pays_df.sum()
        C.barres([(pa, v / pays_df.max() if pays_df.max() else 0, f"{F.montant(v)} · {F.pct(v / total if total else None)}")
                  for pa, v in pays_df.items()])
