"""
Écran Marketing, avec l'onglet « Entonnoir » (commun/entonnoir.py).
Données : app.fn_marketing_* et app.fn_dashboard_kpi ; dernière photo des analyses : groupes K-means, règles
d'association par catégorie, thèmes des avis.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import churn360
from commun import donnees
from commun import photo as P
from commun import entonnoir as entonnoir_5_5
from commun import fenetres as W
from commun import format_fr as F

p = st.session_state.get("periode")
haut, boutons = st.columns([2.6, 1.8], vertical_alignment="bottom")
with haut:
    C.entete("Marketing", "Canaux, coupons, campagnes et voix du client · " + C.sous_titre_periode())
C.bouton_power_bi("marketing", cle="pbi_marketing")
if p is None:
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()
with boutons:
    b1, b2 = st.columns(2)
    with b2:
        C.bouton_action("Nouvelle campagne", "mkt_nouvelle", fenetre=W.fenetre_campagne, droit="agir_marketing")

# seul l'onglet ouvert est calculé : l'entonnoir lit tous les événements de la période
vue, entonnoir = st.tabs(["Vue d'ensemble", "Entonnoir"], key="mkt_onglet", on_change="rerun")

if entonnoir.open:
    with entonnoir:
        entonnoir_5_5.afficher(p)
    st.stop()

with vue:
    donnees.precharger(["fn_marketing_canaux", "fn_marketing_coupons", "fn_marketing_themes", "fn_dashboard_kpi"],
                       p.debut, p.fin)
    can = donnees.fonction_app("fn_marketing_canaux", p.debut, p.fin)
    can["ca_reconnu_ttc"] = pd.to_numeric(can["ca_reconnu_ttc"]).astype(float)
    total_ca = can["ca_reconnu_ttc"].sum()
    cou = donnees.fonction_app("fn_marketing_coupons", p.debut, p.fin)
    k = donnees.fonction_app("fn_dashboard_kpi", p.debut, p.fin).iloc[0]
    grp = donnees.lire("SELECT cluster, clients FROM courant.v_dm02_profil_clusters", base="ANALYTICS")
    chasseurs = grp[grp["cluster"].astype(str).str.lower().str.contains("coupon")]

    part_app = (can.loc[can["canal"] == "Application mobile", "ca_reconnu_ttc"].sum() / total_ca) if total_ca else None
    cmd_coupon = int(cou["commandes"].sum()) if len(cou) else 0
    remise = float(pd.to_numeric(cou["remise_ttc"]).sum()) if len(cou) else 0.0
    cartes = st.columns(5)
    with cartes[0]:
        C.carte_kpi("Part de l'application mobile", F.pct(part_app), None, "neutre", "du CA reconnu")
    with cartes[1]:
        C.carte_kpi("Commandes avec coupon", F.nombre(cmd_coupon), None, "neutre",
                    f"{F.pct(cmd_coupon / k.commandes_reconnues if k.commandes_reconnues else None)} des commandes reconnues")
    with cartes[2]:
        C.carte_kpi("Remises coupons", F.montant(remise), None, "neutre",
                    f"{F.pct(remise / float(k.ca_reconnu_ttc) if k.ca_reconnu_ttc else None)} du CA")
    with cartes[3]:
        C.carte_kpi("Chasseurs de coupons", F.nombre(int(chasseurs["clients"].sum())) if len(chasseurs) else "–",
                    None, "neutre", f"groupe K-means · {P.libelle()}")
    with cartes[4]:
        try:
            n_risque, n_revenus = churn360.comptes()
            C.carte_kpi("Clients à reconquérir", F.nombre(n_risque - n_revenus), None, "neutre",
                        f"déciles 1 et 2 sans commande depuis · {P.libelle()}")
        except Exception:  # noqa: BLE001 : la carte reste lisible si ANALYTICS ne répond pas
            C.carte_kpi("Clients à reconquérir", "–", None, "neutre", "score illisible")
    st.write("")

    with st.container(border=True):
        st.markdown(f"**Canaux de vente {p.annee}** {C.source('app.fn_marketing_canaux')}", unsafe_allow_html=True)
        can = can.sort_values("ca_reconnu_ttc", ascending=False, kind="stable")
        tableau = pd.DataFrame({
            "Canal": can["canal"], "Commandes": can["commandes"].map(F.nombre),
            "Reconnues": can["reconnues"].map(F.nombre),
            "Taux de reconnaissance": (can["reconnues"] / can["commandes"]).map(F.pct),
            "CA reconnu TTC": can["ca_reconnu_ttc"].map(lambda v: F.montant(v, 3)),
            "Panier moyen": (can["ca_reconnu_ttc"] / can["reconnues"].replace(0, pd.NA)).map(lambda v: F.montant(v, 3)),
            "Part du CA": (can["ca_reconnu_ttc"] / total_ca).map(F.pct),
        })
        st.dataframe(tableau, hide_index=True, width="stretch")
    with b1:
        st.download_button("Exporter", tableau.to_csv(index=False, sep=";").encode("utf-8-sig"),
                           file_name=f"canaux_{p.cle}.csv", mime="text/csv", icon=":material/download:", key="mkt_csv")

    gauche, droite = st.columns([1.5, 1])
    with gauche:
        with st.container(border=True):
            st.markdown("**Campagnes proposées à partir des modèles**")
            C.bandeau_limite("Les cibles (clients à risque, Champions, Hibernants, chasseurs de coupons) viennent des "
                            f"scores de la {P.libelle()} et des segments RFM au {P.date_rfm_fr()}.")
    with droite:
        with st.container(border=True):
            st.markdown(f"**Coupons utilisés · {F.nombre(cmd_coupon)} commandes reconnues** "
                        f"{C.source('app.fn_marketing_coupons')}", unsafe_allow_html=True)
            if len(cou):
                def libelle(r):
                    t = str(r.type_remise).lower()
                    v = float(r.valeur)
                    if "pour" in t or "%" in t or "pct" in t:
                        return f"{F.MOINS}{F.nombre(v)}{F.ESPACE}%"
                    return f"{F.MOINS}{F.montant(v)}"
                cou = cou.assign(libelle=[libelle(r) for r in cou.itertuples()])
                par = cou.groupby("libelle", as_index=False).agg(commandes=("commandes", "sum"))
                par = par.sort_values("commandes", ascending=False, kind="stable")
                tete, reste = par.head(3), par.iloc[3:]
                if len(reste):
                    tete = pd.concat([tete, pd.DataFrame([{"libelle": "Autres", "commandes": reste["commandes"].sum()}])])
                C.barres([(r.libelle, r.commandes / cmd_coupon, f"{F.nombre(r.commandes)} · {F.pct(r.commandes / cmd_coupon)}")
                          for r in tete.itertuples()])
                st.caption(f"Remise totale accordée : {F.montant(remise)}")
            else:
                st.caption("Aucun coupon sur la période.")

    gauche, droite = st.columns([1.5, 1])
    with gauche:
        with st.container(border=True):
            regles = donnees.lire("SELECT niveau, antecedents, consequents, confidence, lift, stable FROM courant.v_dm_regles",
                                  base="ANALYTICS")
            cat = regles[regles["niveau"].astype(str).str.lower().str.startswith("cat")]
            regles = (cat if len(cat) else regles).sort_values("lift", ascending=False, kind="stable").head(6)
            st.markdown(f"**Règles d'association à exploiter (niveau catégorie)** "
                        f"{C.source('courant.v_dm_regles · ' + P.libelle())}", unsafe_allow_html=True)
            st.dataframe(pd.DataFrame({
                "Si le panier contient": regles["antecedents"], "Alors souvent aussi": regles["consequents"],
                "Confiance": regles["confidence"].map(lambda v: F.pct(float(v))),
                "Lift": regles["lift"].map(lambda v: F.nombre(float(v), 2)),
            }), hide_index=True, width="stretch")
    with droite:
        with st.container(border=True):
            th = donnees.fonction_app("fn_marketing_themes", p.debut, p.fin).sort_values("mentions", ascending=False, kind="stable")
            st.markdown(f"**Voix du client {p.annee}** {C.source('courant.v_tm_avis_themes · text mining · ' + P.libelle())}",
                        unsafe_allow_html=True)
            if th.empty:
                C.bandeau_limite(f"Le text mining couvre les avis jusqu'à {P.lire()['annee_tm']}. Les avis de cette période "
                                "ne sont pas encore analysés.")
            else:
                maxi = int(th["mentions"].max())
                C.barres([(str(r.theme), r.mentions / maxi, f"{F.nombre(r.mentions)} mentions") for r in th.itertuples()])
                neg = th.sort_values("negatives", ascending=False, kind="stable").iloc[0]
                st.caption(f"Thème le plus cité en négatif : {neg.theme} ({F.nombre(neg.negatives)} mentions négatives).")
