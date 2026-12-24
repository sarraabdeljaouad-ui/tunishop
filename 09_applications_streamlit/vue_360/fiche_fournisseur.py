"""
Fiche fournisseur 360, en 3 onglets. Ouverte par ?id=FRN... depuis Fournisseurs, Achats, la fiche produit ou la recherche.
Données : app.fn_fournisseurs (par période et par année), app.fn_achats_mois, app.fn_produits, app.fn_stock,
app.v_fournisseur_annee (TuniShop_ANALYTICS). Points d'attention calculés sur la ponctualité réelle, le taux de réception
et le délai réel. Contact du fournisseur masqué.
"""
from __future__ import annotations

from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import ETATS_STOCK, evolution, fournisseurs_compares, numerique, points_attention, sens, taux
from commun.periode import PREMIERE_ANNEE

MOIS_LETTRES = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
AXE_ENTIER = "replace(format(datum.value, ',.0f'), /,/g, '\u202f')"

fournisseur_id = (st.query_params.get("id") or "").strip().upper()
if not fournisseur_id:
    C.entete("Fiche fournisseur", "Choisis un fournisseur dans la liste, ou tape son identifiant dans la recherche.")
    st.page_link("back_office/fournisseurs.py", label="Fournisseurs", icon=":material/arrow_back:")
    st.stop()

p = st.session_state.get("periode")
if p is None:
    C.entete(f"Fournisseur {fournisseur_id}")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

f = fournisseurs_compares(donnees.fonction_app("fn_fournisseurs", p.debut, p.fin),
                          donnees.fonction_app("fn_fournisseurs", p.debut_n1, p.fin_n1))
if fournisseur_id not in set(f["fournisseur_id"]):
    C.entete(f"Fournisseur {fournisseur_id}")
    st.warning(f"Aucun fournisseur {fournisseur_id} dans le DWH.")
    st.stop()
x = f.set_index("fournisseur_id").loc[fournisseur_id]
local = bool(x.est_local)

st.caption(f"Fournisseurs / {fournisseur_id}")
haut, droite = st.columns([2.6, 1.8], vertical_alignment="bottom")
with haut:
    C.entete(x.nom_fournisseur, f"{fournisseur_id} · {x.pays} · {F.nombre(x.produits)} produits · conditions "
                                f"{x.conditions_paiement or '–'} · {C.sous_titre_periode()}")
with droite:
    d0, d1, d2 = st.columns([1.3, 1, 1.5], vertical_alignment="center")
    if x.en_baisse:
        d0.markdown(C.pastille("Ponctualité en baisse", "baisse"), unsafe_allow_html=True)
    elif pd.notna(x.ecart_ponctualite):
        d0.markdown(C.pastille("Ponctualité stable" if x.ecart_ponctualite >= -0.005 else "Léger recul",
                               "hausse" if x.ecart_ponctualite >= -0.005 else "orange"), unsafe_allow_html=True)
    with d1:
        C.bouton_action("Contacter", "ff_contacter", raison="Contact du fournisseur masqué ; aucun e-mail n'est "
                        "envoyé depuis le back-office.")
    with d2:
        C.bouton_action("Nouvelle commande d'achat", "ff_commande", droit="agir_achats",
                        fenetre=lambda: W.fenetre_achat(fournisseur_id))

cartes = st.columns(5)
with cartes[0]:
    e = evolution(x.achats_ht, x.achats_ht_n1)
    C.carte_kpi(f"Achats HT {p.annee}", F.montant(x.achats_ht), F.variation(e) if e is not None else None, "neutre",
                f"{F.nombre(x.commandes)} commandes")
with cartes[1]:
    e = evolution(x.ca_genere_ttc, x.ca_genere_ttc_n1)
    C.carte_kpi("CA généré TTC", F.montant(x.ca_genere_ttc), F.variation(e) if e is not None else None, sens(e),
                "ventes reconnues de ses produits")
with cartes[2]:
    C.carte_kpi("Ponctualité réelle", F.pct(x.ponctualite),
                F.ecart_points(x.ecart_ponctualite) if pd.notna(x.ecart_ponctualite) else None,
                sens(x.ecart_ponctualite if pd.notna(x.ecart_ponctualite) else None),
                f"fiabilité annoncée {F.pct(x.fiabilite_annoncee, 0)}")
with cartes[3]:
    C.carte_kpi(f"Délai réel {p.annee}", f"{F.nombre(x.delai_reel_j, 1)} jours", None, "neutre",
                f"annoncé {F.nombre(x.delai_annonce_j)} jours")
with cartes[4]:
    e = (x.taux_reception - x.taux_reception_n1
         if pd.notna(x.taux_reception) and pd.notna(x.taux_reception_n1) else None)
    C.carte_kpi("Taux de réception", F.pct(x.taux_reception), F.ecart_points(e) if e is not None else None, sens(e),
                f"{F.pct(x.taux_reception_n1)} en {p.annee_n1}")
st.write("")

def lire(fonction, *args, **kwargs):
    """Une zone qui ne se lit pas n'empêche pas les autres de s'afficher (bases DWH et ANALYTICS)."""
    try:
        return fonction(*args, **kwargs), None
    except Exception as exc:  # noqa: BLE001
        return None, type(exc).__name__


onglets = st.tabs(["Vue d'ensemble", "Historique et commandes d'achat", "Produits et qualité"])

# ================================================================ 1. vue d'ensemble
with onglets[0]:
    gauche, cote = st.columns([1.9, 1])

    # --- achats par mois
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Achats HT par mois, {p.annee}** {C.source('app.fn_achats_mois')}", unsafe_allow_html=True)
            m = numerique(donnees.fonction_app("fn_achats_mois", p.debut, p.fin), ["achats_ht"])
            m = m[m["fournisseur_id"] == fournisseur_id].groupby("mois")["achats_ht"].sum()
            g = pd.DataFrame({"mois": range(1, p.fin.month + 1)})
            g["achats_ht"] = g["mois"].map(m).fillna(0.0)
            g["lettre"] = g["mois"].map(lambda k: f"{k:02d} {MOIS_LETTRES[k - 1]}")
            st.altair_chart(alt.Chart(g).mark_bar(color="#1F7A8C").encode(
                x=alt.X("lettre:N", title=None, axis=alt.Axis(labelExpr="slice(datum.value, 3)", labelAngle=0)),
                y=alt.Y("achats_ht:Q", title=None, axis=alt.Axis(labelExpr=AXE_ENTIER)),
                tooltip=[alt.Tooltip("achats_ht:Q", format=",.0f", title="Achats HT")],
            ).properties(height=220), width="stretch")
            complets = p.fin.month if not p.a_date else p.fin.month - 1        # le mois en cours n'est pas fini
            sans = [F.MOIS[k - 1] for k, v in zip(g["mois"], g["achats_ht"]) if v == 0 and k <= complets]
            if sans:
                C.note("Aucun achat en " + ", ".join(sans) + f" {p.annee}.")

    # --- fiche
    with cote:
        with st.container(border=True):
            st.markdown("**Fiche**")
            C.infos([("Identifiant", fournisseur_id), ("Pays", f"{x.pays} · {'local' if local else 'importé'}"),
                     ("Conditions de paiement", x.conditions_paiement or "–"),
                     ("Délai annoncé", f"{F.nombre(x.delai_annonce_j)} jours"),
                     ("Fiabilité annoncée", F.pct(x.fiabilite_annoncee, 0)),
                     ("Contact", "masqué")])

    # --- points d'attention
    with cote:
        with st.container(border=True):
            st.markdown("**Points d'attention**")
            for couleur, titre, texte in points_attention(x, p.annee):
                C.ligne_a_traiter("", f"{titre} : {texte}", couleur)


# ================================================================ 2. historique et commandes d'achat
with onglets[1]:
    gauche = st.container()
    # --- historique annuel
    date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande") or p.fin
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Historique annuel** {C.source('app.fn_fournisseurs par année')}", unsafe_allow_html=True)
            lignes = []
            for annee in range(PREMIERE_ANNEE, date_donnees.year + 1):
                fin = min(date(annee, 12, 31), date_donnees)
                a = numerique(donnees.fonction_app("fn_fournisseurs", date(annee, 1, 1), fin),
                              ["achats_ht", "ca_genere_ttc", "ponctualite", "delai_reel_j", "taux_reception"])
                a = a[a["fournisseur_id"] == fournisseur_id]
                if a.empty:
                    continue
                r = a.iloc[0]
                lignes.append({"Année": str(annee) + (" à date" if fin < date(annee, 12, 31) else ""),
                               "Commandes": F.nombre(r.commandes), "Achats HT": F.montant(r.achats_ht),
                               "Délai réel": f"{F.nombre(r.delai_reel_j, 1)} j", "Réception": F.pct(r.taux_reception),
                               "Ponctualité": F.pct(r.ponctualite), "CA généré TTC": F.montant(r.ca_genere_ttc)})
            st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
            C.note("Délai, réception et ponctualité : lignes commandées au moins 60 jours avant la fin de l'année "
                   "(ou de la date des données).")


    with st.container(border=True):
        st.markdown(f"**Commandes d'achat récentes** {C.source('bi.v_fact_achats_fournisseur')}", unsafe_allow_html=True)
        ca, err_ca = lire(donnees.lire, """
            SELECT TOP (15) a.commande_fournisseur_id, MIN(dt.[date]) AS date_commande, SUM(a.montant_ht) AS montant_ht,
                   SUM(a.quantite_commandee) AS quantite_commandee, SUM(a.quantite_recue) AS quantite_recue,
                   AVG(CAST(a.delai_appro_reel_j AS float)) AS delai_reel_j, MAX(a.retard_appro_j) AS retard_max_j
            FROM bi.v_fact_achats_fournisseur AS a
            JOIN bi.v_dim_fournisseur AS f  ON f.fournisseur_sk = a.fournisseur_sk
            JOIN bi.v_dim_date        AS dt ON dt.date_sk = a.date_commande_sk
            WHERE f.fournisseur_id = ?
            GROUP BY a.commande_fournisseur_id
            ORDER BY MIN(dt.[date]) DESC, a.commande_fournisseur_id DESC""", (fournisseur_id,))
        if err_ca:
            st.caption(f"Lecture impossible ({err_ca}).")
        elif ca.empty:
            st.caption("Aucune commande d'achat dans le DWH.")
        else:
            st.dataframe(pd.DataFrame({
                "Commande d'achat": ca["commande_fournisseur_id"], "Date": ca["date_commande"].map(F.date_fr),
                "Montant HT": ca["montant_ht"].map(lambda v: F.montant(v, 3)),
                "Commandé": ca["quantite_commandee"].map(F.nombre), "Reçu": ca["quantite_recue"].map(F.nombre),
                "Délai réel": ca["delai_reel_j"].map(lambda v: f"{F.nombre(v, 1)} j" if pd.notna(v) else "pas encore reçu"),
                "Retard": ca["retard_max_j"].map(lambda v: f"{F.nombre(v)} j" if pd.notna(v) and float(v) > 0 else "–")}),
                hide_index=True, width="stretch")
            st.caption("Les 15 plus récentes du DWH. Les commandes créées par le back-office vont dans "
                       "TuniShop_OLTP_TEST : elles ne sont pas ici.")

# ================================================================ 3. produits et qualité
with onglets[2]:
    # --- produits fournis
    prod = numerique(donnees.fonction_app("fn_produits", p.debut, p.fin), ["ca_ttc", "ca_ht", "marge_ht"])
    prod["rang_categorie"] = prod.groupby("categorie")["ca_ttc"].rank(ascending=False, method="min")
    stock = donnees.lire("SELECT * FROM app.fn_stock(?)", (p.fin,))[["produit_id", "etat", "quantite_proposee"]]
    pf = (prod[prod["fournisseur_id"] == fournisseur_id].merge(stock, on="produit_id", how="left")
          .sort_values("ca_ttc", ascending=False, kind="stable"))
    a_cmd = int((pd.to_numeric(pf["quantite_proposee"], errors="coerce").fillna(0) > 0).sum())
    with st.container(border=True):
        t1, t2 = st.columns([3, 1.2])
        t1.markdown(f"**Produits fournis · {F.nombre(len(pf))}**")
        if a_cmd:
            t2.markdown(C.pastille(f"{F.nombre(a_cmd)} à commander au {F.date_fr(p.fin)}", "orange"), unsafe_allow_html=True)
        affiche = pd.DataFrame({
            "Produit": pf["nom_produit"] + " · " + pf["produit_id"],
            f"CA TTC {p.annee}": pf["ca_ttc"].map(lambda v: F.montant(v, 3)),
            "Rang catégorie": pf["rang_categorie"].map(lambda v: F.nombre(v) if v and v > 0 else "–")
                                .where(pf["ca_ttc"] > 0, "–"),
            "Marge": [F.pct(taux(m, c)) for m, c in zip(pf["marge_ht"], pf["ca_ht"])],
            "État du stock": pf["etat"].map(lambda e: ETATS_STOCK.get(e, "–")),
            "À commander": pf["quantite_proposee"].map(lambda v: F.nombre(v) if pd.notna(v) and float(v) > 0 else "–"),
        })
        C.tableau_cliquable(affiche, list(pf["produit_id"]), "fiche_produit", "ff_produits")

    with st.container(border=True):
        st.markdown(f"**Ventes et retours de ses produits, par année** "
                    f"{C.source('app.v_fournisseur_annee (TuniShop_ANALYTICS)')}", unsafe_allow_html=True)
        fa, err_fa = lire(donnees.lire, "SELECT annee, ca_aval_ttc, quantite_vendue, quantite_retournee, taux_retour "
                          "FROM app.v_fournisseur_annee WHERE fournisseur_id = ? ORDER BY annee", (fournisseur_id,),
                          base="ANALYTICS")
        if err_fa:
            st.caption(f"Lecture impossible ({err_fa}).")
        elif fa.empty:
            st.caption("Aucune vente de ses produits.")
        else:
            st.dataframe(pd.DataFrame({
                "Année": fa["annee"].astype(int).astype(str),
                "CA de ses produits TTC": fa["ca_aval_ttc"].map(lambda v: F.montant(v, 3)),
                "Unités vendues": fa["quantite_vendue"].map(F.nombre),
                "Unités retournées": fa["quantite_retournee"].map(F.nombre),
                "Taux de retour": fa["taux_retour"].map(lambda v: F.pct(float(v)) if pd.notna(v) else "–")}),
                hide_index=True, width="stretch")
            st.caption(f"{date_donnees.year} : jusqu'au {F.date_fr(date_donnees)}. Taux de retour en unités, "
                       "année de la demande de remboursement.")
