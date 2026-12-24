"""
Onglet « Entonnoir » de l'écran Marketing.
Données : app.fn_entonnoir, app.fn_entonnoir_detail, app.fn_entonnoir_paiements, app.fn_entonnoir_recherches.
Calcul par session. Pas de comparaison avec 2025 : aucun événement avant 2026. La limite de la marche « vue produit » est
écrite à l'écran.
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import format_fr as F
from commun.metier import francais, numerique

AXE_POURCENT = "replace(format(datum.value, '.0%'), '%', '\u202f%')"
MOIS_COURT = F.MOIS_COURT
CODES_PAIEMENT = {"delai_depasse": "Délai dépassé", "fonds_insuffisants": "Fonds insuffisants",
                  "authentification_3ds_echouee": "Authentification 3-D Secure échouée",
                  "carte_expiree": "Carte expirée", "refus_banque": "Refus de la banque"}


def afficher(p) -> None:
    donnees.precharger(["fn_entonnoir", "fn_entonnoir_detail", "fn_entonnoir_paiements", "fn_entonnoir_recherches"],
                       p.debut, p.fin)
    e = numerique(donnees.fonction_app("fn_entonnoir", p.debut, p.fin), ["sessions"]).sort_values("marche", kind="stable")
    if e.empty or not e["sessions"].iloc[0]:
        st.info(f"Aucune session sur la période ({p.libelle}) : les événements de la boutique commencent le "
                "01/01/2026. L'entonnoir n'a donc pas de comparaison avec 2025.")
        return
    d = numerique(donnees.fonction_app("fn_entonnoir_detail", p.debut, p.fin),
                  ["sessions", "paniers", "debuts_commande", "commandes", "retraits_panier"])
    pay = numerique(donnees.fonction_app("fn_entonnoir_paiements", p.debut, p.fin), ["evenements"])
    rech = numerique(donnees.fonction_app("fn_entonnoir_recherches", p.debut, p.fin),
                     ["recherches", "sans_resultat", "total", "total_sans_resultat"]).sort_values(
                         "recherches", ascending=False, kind="stable")

    n = dict(zip(e["code"], e["sessions"]))
    sessions, paniers, commandes = n.get("session", 0), n.get("ajout_panier", 0), n.get("commande_confirmee", 0)
    abandons = paniers - commandes
    tentes = pay.loc[pay["type_evenement"] == "paiement_tente", "evenements"].sum()
    refuses = pay.loc[pay["type_evenement"] == "paiement_refuse", "evenements"].sum()

    st.caption(f"Sessions du {F.date_fr(p.debut)} au {F.date_fr(p.fin)} · une session compte à une marche si "
               "elle a atteint cette marche ou une suivante · pas de comparaison avec 2025 : aucun événement avant 2026")
    cartes = st.columns(5)
    with cartes[0]:
        C.carte_kpi("Sessions", F.nombre(sessions), None, "neutre", "date du premier événement")
    with cartes[1]:
        C.carte_kpi("Conversion", F.pct(commandes / sessions if sessions else None, 2), None, "neutre",
                    f"{F.nombre(commandes)} sessions avec commande confirmée")
    with cartes[2]:
        C.carte_kpi("Sessions avec panier", F.pct(paniers / sessions if sessions else None), None, "neutre",
                    f"{F.nombre(paniers)} sessions")
    with cartes[3]:
        C.carte_kpi("Paniers abandonnés", F.pct(abandons / paniers if paniers else None), None, "neutre",
                    f"{F.nombre(abandons)} sessions avec panier, sans commande")
    with cartes[4]:
        C.carte_kpi("Paiements refusés", F.pct(refuses / tentes if tentes else None), None, "neutre",
                    f"{F.nombre(refuses)} sur {F.nombre(tentes)} paiements en ligne tentés")
    st.write("")

    gauche, droite = st.columns([1.5, 1])
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Entonnoir de conversion, par session** {C.source('app.fn_entonnoir')}",
                        unsafe_allow_html=True)
            g = e.copy()
            g["part"] = g["sessions"] / sessions
            g["precedente"] = g["sessions"].shift(1)
            g["passage"] = g["sessions"] / g["precedente"]
            g["limite"] = g["code"].isin(["vue_produit", "ajout_panier"])
            g["etiquette"] = [f"{F.nombre(s)} · {F.pct(pt)}" for s, pt in zip(g["sessions"], g["part"])]
            ordre = list(g["libelle"])
            base = alt.Chart(g).encode(y=alt.Y("libelle:N", sort=ordre, title=None, axis=alt.Axis(labelLimit=220)))
            barres = base.mark_bar().encode(
                x=alt.X("sessions:Q", title=None, axis=None),
                color=alt.condition(alt.datum.code == "vue_produit", alt.value("#C5CED6"), alt.value("#1F7A8C")),
                tooltip=[alt.Tooltip("libelle:N", title=""), alt.Tooltip("sessions:Q", format=",.0f", title="Sessions")])
            texte = base.mark_text(align="left", dx=4).encode(x="sessions:Q", text="etiquette:N")
            st.altair_chart((barres + texte).properties(height=260), width="stretch")
            lignes = []
            libelles = list(g["libelle"])
            for i, r in enumerate(g.itertuples()):
                if i == 0:
                    continue
                lignes.append({"Passage": f"{libelles[i - 1]} → {r.libelle}", "Taux de passage": F.pct(r.passage),
                               "Sessions perdues": F.nombre(r.precedente - r.sessions)})
            st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
            C.ligne_a_traiter("!", "Limite de la marche « vue produit » : la simulation ne crée une vue que pour un "
                              "produit mis au panier (138 192 vues pour 138 163 ajouts en 2026). Le passage vue → "
                              "panier, proche de 100 %, n'a pas de sens métier : lire plutôt session → panier.",
                              "orange")
    with droite:
        with st.container(border=True):
            st.markdown("**Paiements refusés, par code d'erreur**")
            r = pay[pay["type_evenement"] == "paiement_refuse"].sort_values("evenements", ascending=False, kind="stable").head(6)
            maxi = r["evenements"].max() if len(r) else 0
            C.barres([(CODES_PAIEMENT.get(str(x.code_erreur), francais(x.code_erreur)), x.evenements / maxi if maxi else 0,
                       f"{F.nombre(x.evenements)} · {F.pct(x.evenements / refuses if refuses else None)}")
                      for x in r.itertuples()])
            C.note("Paiements en ligne seulement : le paiement à la livraison n'a pas de « paiement tenté ».")
        with st.container(border=True):
            total = int(rech["total"].iloc[0]) if len(rech) else 0
            sans = int(rech["total_sans_resultat"].iloc[0]) if len(rech) else 0
            corr = int(rech["total_corrigees"].iloc[0]) if len(rech) else 0
            st.markdown(f"**Recherches les plus fréquentes · {F.nombre(total)} recherches**")
            if len(rech):
                st.dataframe(pd.DataFrame({"Terme cherché": rech["terme"], "Recherches": rech["recherches"].map(F.nombre),
                                           "Résultats moyens": rech["resultats_moyens"].map(lambda v: F.nombre(v, 1))}),
                             hide_index=True, width="stretch")
            C.note(f"{F.nombre(sans)} recherches sans résultat ({F.pct(sans / total if total else None)}) · "
                   f"{F.nombre(corr)} corrigées automatiquement ({F.pct(corr / total if total else None)}).")

    with st.container(border=True):
        st.markdown(f"**Conversion par mois** {C.source('app.fn_entonnoir_detail')}", unsafe_allow_html=True)
        m = d.groupby(["annee", "mois"])[["sessions", "paniers", "commandes"]].sum().reset_index()
        m["Sessions avec panier"] = m["paniers"] / m["sessions"]
        m["Conversion"] = m["commandes"] / m["sessions"]
        m["lettre"] = m["mois"].map(lambda k: f"{int(k):02d} {MOIS_COURT[int(k) - 1]}")
        longue = m.melt(["lettre", "sessions"], ["Sessions avec panier", "Conversion"], var_name="taux",
                        value_name="valeur")
        st.altair_chart(alt.Chart(longue).mark_line(point=True).encode(
            x=alt.X("lettre:N", title=None, axis=alt.Axis(labelExpr="slice(datum.value, 3)", labelAngle=0)),
            y=alt.Y("valeur:Q", title=None, axis=alt.Axis(labelExpr=AXE_POURCENT)),
            color=alt.Color("taux:N", title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=["Conversion", "Sessions avec panier"],
                                            range=["#134E5E", "#8FB8C2"])),
            tooltip=[alt.Tooltip("taux:N", title=""), alt.Tooltip("valeur:Q", format=".2%", title="Taux"),
                     alt.Tooltip("sessions:Q", format=",.0f", title="Sessions")],
        ).properties(height=240), width="stretch")
        if p.a_date:
            C.note(f"{MOIS_COURT[p.fin.month - 1].capitalize()} {p.annee} est en cours, jusqu'au {F.date_fr(p.fin)}.")
