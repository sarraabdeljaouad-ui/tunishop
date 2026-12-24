"""
Dashboard.
Données : fonctions app.fn_dashboard_*, appelées pour la période et pour la même période de l'année précédente ; zones
des modèles lues dans TuniShop_ANALYTICS (vues courant).
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from commun import churn360
from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import format_fr as F
from commun.metier import kpi_lignes, parts

COULEUR_N, COULEUR_N1 = "#134E5E", "#8FB8C2"
# axes au format français : espace pour les milliers, virgule décimale
AXE_ENTIER = "replace(format(datum.value, ',.0f'), /,/g, '\u202f')"
AXE_DECIMAL = "replace(format(datum.value, '.1f'), '.', ',')"
MOIS_LETTRES = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
ORDRE_STATUTS = ["livree", "partiellement_retournee", "annulee", "livraison_echouee", "retournee",
                 "paiement_echoue", "expediee", "en_preparation"]


def _donut(df: pd.DataFrame, libelle: str, valeur: str, couleurs: list[str]) -> None:
    df = parts(df, valeur)
    gauche, droite = st.columns([1, 1.6], vertical_alignment="center")
    with gauche:
        graphe = alt.Chart(df).mark_arc(innerRadius=48, outerRadius=80).encode(
            theta=alt.Theta(f"{valeur}:Q", stack=True),
            color=alt.Color(f"{libelle}:N", sort=list(df[libelle]), legend=None,
                            scale=alt.Scale(domain=list(df[libelle]), range=couleurs[:len(df)])),
            tooltip=[alt.Tooltip(f"{libelle}:N", title=""), alt.Tooltip("part:Q", format=".1%", title="Part")],
        ).properties(height=180)
        st.altair_chart(graphe, width="stretch")
    with droite:
        lignes = "".join(
            f'<div style="display:flex;justify-content:space-between;margin:.25rem 0">'
            f'<span><span style="display:inline-block;width:.7rem;height:.7rem;background:{c};margin-right:.5rem"></span>'
            f'{r[libelle]}</span><b>{F.pct(r.part)}</b></div>'
            for (_, r), c in zip(df.iterrows(), couleurs))
        st.markdown(lignes, unsafe_allow_html=True)


# ====================================================================== écran
periode = st.session_state.get("periode")
haut_gauche, haut_droite = st.columns([3, 1.2], vertical_alignment="bottom")
with haut_gauche:
    C.entete("Dashboard", C.sous_titre_periode())
if periode is None:
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

p = periode
k = donnees.fonction_app("fn_dashboard_kpi", p.debut, p.fin).iloc[0]
k1 = donnees.fonction_app("fn_dashboard_kpi", p.debut_n1, p.fin_n1).iloc[0]
lignes = kpi_lignes(k, k1, p.annee_n1)

with haut_droite:
    b1, b2 = st.columns(2)
    with b1:
        export = pd.DataFrame([{"Indicateur": l["libelle"], f"Période {p.libelle}": l["valeur"],
                                f"Même période {p.annee_n1}": l["valeur_n1"]} for l in lignes])
        st.download_button("Exporter", export.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                           file_name=f"dashboard_{p.cle}.csv", mime="text/csv", icon=":material/download:")
    with b2:
        C.bouton_power_bi("direction", cle="pbi_dashboard")

# --- 11 cartes KPI
for rang in (lignes[:6], lignes[6:]):
    for col, l in zip(st.columns(len(rang)), rang):
        with col:
            C.carte_kpi(l["libelle"], l["texte"], l["evolution"], l["sens"], l["complement"])
    st.write("")

# --- CA par mois et À traiter
gauche, droite = st.columns([2.1, 1])
with gauche:
    with st.container(border=True):
        st.markdown(f"**CA reconnu TTC par mois** {C.source('app.fn_dashboard_ca_mensuel (commandes reconnues)')}",
                    unsafe_allow_html=True)
        m = donnees.fonction_app("fn_dashboard_ca_mensuel", p.debut, p.fin).assign(serie=str(p.annee))
        m1 = donnees.fonction_app("fn_dashboard_ca_mensuel", p.debut_n1, p.fin_n1).assign(serie=str(p.annee_n1))
        serie = pd.concat([m, m1]).assign(lettre=lambda d: d["mois"].map(lambda x: MOIS_LETTRES[int(x) - 1]),
                                         ca_k=lambda d: d["ca_reconnu_ttc"].astype(float) / 1000,
                                         ca_texte=lambda d: d["ca_reconnu_ttc"].map(F.montant))
        graphe = alt.Chart(serie).mark_line(point=True).encode(
            x=alt.X("mois:O", title=None, axis=alt.Axis(labelExpr=f"{MOIS_LETTRES}[datum.value - 1]", labelAngle=0)),
            y=alt.Y("ca_k:Q", title="milliers de DT", axis=alt.Axis(labelExpr=AXE_ENTIER)),
            color=alt.Color("serie:N", title=None, scale=alt.Scale(domain=[str(p.annee), str(p.annee_n1)],
                                                                  range=[COULEUR_N, COULEUR_N1])),
            strokeDash=alt.StrokeDash("serie:N", legend=None, scale=alt.Scale(domain=[str(p.annee), str(p.annee_n1)],
                                                                             range=[[1, 0], [5, 4]])),
            tooltip=[alt.Tooltip("serie:N", title="Année"), alt.Tooltip("mois:O", title="Mois"),
                     alt.Tooltip("ca_texte:N", title="CA")],
        ).properties(height=300)
        st.altair_chart(graphe, width="stretch")
        if p.a_date and p.fin.day < 28:
            st.caption(f"{F.MOIS[p.fin.month - 1].capitalize()} partiel : du 1er au {p.fin.day}, "
                       f"pour {p.annee} comme pour {p.annee_n1}.")

with droite:
    with st.container(border=True):
        st.markdown(f"**À traiter** {C.source('app.fn_dashboard_a_traiter')}",
                    unsafe_allow_html=True)
        t = donnees.fonction_app("fn_dashboard_a_traiter", p.debut, p.fin).iloc[0]
        # seuls les clients sans commande depuis la photo
        # sont à relancer
        try:
            n_churn, n_revenus = churn360.comptes()
            C.ligne_a_traiter(F.nombre(n_churn - n_revenus), "clients à risque élevé à relancer", "orange",
                              f"déciles 1 et 2 de la {P.libelle()}, sans commande depuis · "
                              f"{F.nombre(n_revenus)} revenus depuis · détail dans Alertes 360")
        except Exception:
            C.ligne_a_traiter("–", "clients à risque élevé à relancer", "gris", "score illisible")
        # ruptures prévues sans réapprovisionnement (prévision de demande) et colis à risque (modèle de retard)
        try:
            ru = donnees.lire("SELECT COUNT(DISTINCT produit_id) AS n, MIN(mois) AS premier FROM courant.v_ml_scores_demande "
                              "WHERE rupture_sans_reappro = 1 AND mois < DATEADD(MONTH, 3, (SELECT MIN(mois) "
                              "FROM courant.v_ml_scores_demande))", base="ANALYTICS")
            C.ligne_a_traiter(F.nombre(int(ru["n"].iloc[0])), "produits en rupture prévue sous 3 mois", "orange",
                              f"sans réapprovisionnement, prévision de demande · {P.libelle()}")
        except Exception:  # noqa: BLE001
            C.ligne_a_traiter("–", "produits en rupture prévue", "gris", "prévision illisible")
        try:
            cr = donnees.lire("SELECT COUNT(*) AS n, SUM(CASE WHEN alerte_retard = 1 THEN 1 ELSE 0 END) AS alertes "
                              "FROM courant.v_ml_scores_retard", base="ANALYTICS")
            C.ligne_a_traiter(F.nombre(int(cr["alertes"].iloc[0] or 0)), "colis en cours à fort risque de retard", "orange",
                              f"sur {F.nombre(int(cr['n'].iloc[0]))} colis notés · {P.libelle()}")
        except Exception:  # noqa: BLE001
            C.ligne_a_traiter("–", "colis en cours à fort risque de retard", "gris", "score illisible")
        C.ligne_a_traiter(F.nombre(t.fournisseurs_degrades),
                          f"fournisseurs dont la ponctualité a baissé de plus de 5 pts depuis {p.annee_n1}", "orange",
                          f"sur {F.nombre(t.fournisseurs_mesures)} fournisseurs, commandes d'au moins 60 jours")
        C.ligne_a_traiter(F.nombre(t.commandes_en_cours), "commandes en préparation ou expédiées", "bleu")

# --- Statuts et catégories
gauche, droite = st.columns([1, 1.3])
with gauche:
    with st.container(border=True):
        st.markdown(f"**Statut des commandes {p.annee}**")
        s = donnees.fonction_app("fn_dashboard_statuts", p.debut, p.fin)
        s = s[s["statut_commande"].isin(ORDRE_STATUTS)].sort_values("commandes", ascending=False, kind="stable")
        total = s["commandes"].sum()
        C.barres([(r.libelle_statut, r.commandes / total if total else 0,
                   f"{F.nombre(r.commandes)} · {F.pct(r.commandes / total if total else None)}")
                  for r in s.itertuples()])
        st.page_link("back_office/commandes.py", label="Voir les commandes", icon=":material/arrow_forward:")

with droite:
    with st.container(border=True):
        cat = donnees.fonction_app("fn_dashboard_categories", p.debut, p.fin)
        nb_mois = int(cat["nb_mois"].max()) if len(cat) else 0
        st.markdown(f"**Ventes par catégorie : réel {p.annee} contre prévu** "
                    f"{C.source('app.fn_dashboard_categories, courant.v_ml_ventes')}", unsafe_allow_html=True)
        st.caption(f"{nb_mois} mois complets de la période · prévision du modèle de ventes ({P.libelle()})")
        if nb_mois == 0 or cat["ca_prevu_ttc"].isna().all():
            st.info("Pas de prévision du modèle de ventes pour ces mois.")
        else:
            longue = cat.melt(id_vars="categorie", value_vars=["ca_reel_ttc", "ca_prevu_ttc"],
                              var_name="serie", value_name="ca").dropna()
            longue["serie"] = longue["serie"].map({"ca_reel_ttc": f"Réel {p.annee}", "ca_prevu_ttc": "Prévu (modèle)"})
            longue["ca"] = pd.to_numeric(longue["ca"], errors="coerce")       # Decimal → float pour Arrow
            longue["ca_m"] = longue["ca"] / 1e6
            longue["ca_texte"] = longue["ca"].map(F.montant)
            ordre = list(cat.sort_values("ca_reel_ttc", ascending=False, kind="stable")["categorie"])
            graphe = alt.Chart(longue).mark_bar(height=9).encode(
                y=alt.Y("categorie:N", sort=ordre, title=None, axis=alt.Axis(labelLimit=220)),
                yOffset=alt.YOffset("serie:N"),
                x=alt.X("ca_m:Q", title="millions de DT TTC", axis=alt.Axis(labelExpr=AXE_DECIMAL)),
                color=alt.Color("serie:N", title=None, scale=alt.Scale(
                    domain=[f"Réel {p.annee}", "Prévu (modèle)"], range=[COULEUR_N, COULEUR_N1])),
                tooltip=[alt.Tooltip("categorie:N", title="Catégorie"), alt.Tooltip("serie:N", title=""),
                         alt.Tooltip("ca_texte:N", title="CA TTC")],
            ).properties(height=320)
            st.altair_chart(graphe, width="stretch")

# --- Top 5 produits et modes de paiement
gauche, droite = st.columns([1.4, 1])
with gauche:
    with st.container(border=True):
        st.markdown(f"**Top 5 produits par CA {p.annee}**")
        top = donnees.fonction_app("fn_dashboard_top_produits", p.debut, p.fin).sort_values(
            "ca_ttc", ascending=False, kind="stable")
        tableau = pd.DataFrame({
            "Produit": top["nom_produit"] + " · " + top["produit_id"],
            "Catégorie": top["categorie"],
            "CA TTC": top["ca_ttc"].map(lambda x: F.montant(x, 3)),
            "Qté": top["quantite"].map(F.nombre),
            "Marge": top["taux_marge"].map(F.pct),
        })
        st.dataframe(tableau, hide_index=True, width="stretch")
        st.page_link("back_office/produits.py", label="Tous les produits", icon=":material/arrow_forward:")
with droite:
    with st.container(border=True):
        st.markdown("**Modes de paiement (CA reconnu)**")
        _donut(donnees.fonction_app("fn_dashboard_paiements", p.debut, p.fin), "mode_paiement", "ca_reconnu_ttc",
               [COULEUR_N, "#1F7A8C", "#9FC5CC", "#D97706", "#8D99A6", "#C9D2DA"])

with st.container(border=True):
    st.markdown("**Canaux de vente (CA reconnu)**")
    _donut(donnees.fonction_app("fn_dashboard_canaux", p.debut, p.fin), "groupe_canal", "ca_reconnu_ttc",
           [COULEUR_N, "#1F7A8C", "#9FC5CC", "#D97706", "#8D99A6"])
    st.page_link("back_office/marketing.py", label="Marketing", icon=":material/arrow_forward:")

# --- tendance sur toutes les années, indépendante de la période choisie
date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande") or p.fin
with st.container(border=True):
    st.markdown(f"**Tendance depuis 2023 · CA reconnu TTC par mois** "
                f"{C.source('bi.v_fact_commandes · bi.v_dim_date (commandes reconnues)')}", unsafe_allow_html=True)
    t = donnees.lire(
        "SELECT YEAR(d.[date]) AS annee, MONTH(d.[date]) AS mois, SUM(f.montant_total_ttc) AS ca_reconnu_ttc, "
        "COUNT(*) AS commandes FROM bi.v_fact_commandes AS f JOIN bi.v_dim_date AS d ON d.date_sk = f.date_commande_sk "
        "WHERE f.est_ca_reconnu = 1 AND d.[date] <= ? GROUP BY YEAR(d.[date]), MONTH(d.[date])", (date_donnees,))
    if t.empty:
        st.caption("Aucune commande reconnue.")
    else:
        t = t.assign(ca_k=lambda d: d["ca_reconnu_ttc"].astype(float) / 1000,
                     debut_mois=lambda d: pd.to_datetime(dict(year=d["annee"], month=d["mois"], day=1)),
                     ca_texte=lambda d: d["ca_reconnu_ttc"].map(F.montant),
                     libelle=lambda d: d.apply(lambda r: f"{F.MOIS[int(r.mois) - 1]} {int(r.annee)}", axis=1))
        courbe = alt.Chart(t).mark_line(point=True, color=COULEUR_N).encode(
            x=alt.X("debut_mois:T", title=None, axis=alt.Axis(format="%Y", tickCount="year", labelAngle=0)),
            y=alt.Y("ca_k:Q", title="milliers de DT", axis=alt.Axis(labelExpr=AXE_ENTIER)),
            tooltip=[alt.Tooltip("libelle:N", title="Mois"), alt.Tooltip("ca_texte:N", title="CA"),
                     alt.Tooltip("commandes:Q", title="Commandes")],
        ).properties(height=260)
        st.altair_chart(courbe, width="stretch")
        an = t.groupby("annee")[["ca_reconnu_ttc", "commandes"]].sum().sort_index()
        lignes = []
        for annee, r in an.iterrows():
            precedent = an["ca_reconnu_ttc"].get(annee - 1)
            a_date = annee == pd.Timestamp(date_donnees).year and pd.Timestamp(date_donnees).strftime("%m%d") != "1231"
            lignes.append({"Année": f"{int(annee)}{' à date (' + F.date_fr(date_donnees) + ')' if a_date else ''}",
                           "CA reconnu TTC": F.montant(float(r.ca_reconnu_ttc)),
                           "Commandes reconnues": F.nombre(int(r.commandes)),
                           "Évolution": "–" if precedent is None or a_date else
                                        F.variation(float(r.ca_reconnu_ttc) / float(precedent) - 1)})
        st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
        dd = pd.Timestamp(date_donnees)
        partiel = f" {F.MOIS[dd.month - 1].capitalize()} {dd.year} est partiel (jusqu'au {dd.day}) : la courbe chute." \
            if dd.day < 28 else ""
        st.caption("Ce bloc ignore la période choisie en haut. L'année en cours est partielle : son évolution "
                   "se lit dans les cartes du haut, à période égale." + partiel)
