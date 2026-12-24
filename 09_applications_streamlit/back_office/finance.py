"""
Écran Finance, avec la clôture du mois.
Données : app.fn_finance_kpi, app.fn_finance_mensuel, app.fn_finance_categories, app.fn_finance_paiements,
app.fn_dashboard_kpi.
"""
from __future__ import annotations

import altair as alt
import pandas as pd
import streamlit as st

from commun import actions
from commun import composants as C
from commun import config
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import evolution, numerique, sens

COULEUR_N, COULEUR_NET = "#134E5E", "#8FB8C2"
AXE_ENTIER = "replace(format(datum.value, ',.0f'), /,/g, '\u202f')"
MOIS_LETTRES = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
COLS = ["commandes_reconnues", "ca_reconnu_ttc", "rembourse_ttc", "sous_total_ttc", "remise_coupon_ttc",
        "frais_livraison_ttc", "lignes_ttc", "ca_ht", "marge_ht", "achats_ht"]

p = st.session_state.get("periode")
if p is None:
    C.entete("Finance")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

k = numerique(donnees.fonction_app("fn_finance_kpi", p.debut, p.fin), COLS).iloc[0]
k1 = numerique(donnees.fonction_app("fn_finance_kpi", p.debut_n1, p.fin_n1), COLS).iloc[0]
dash = donnees.fonction_app("fn_dashboard_kpi", p.debut, p.fin).iloc[0]
mois = numerique(donnees.fonction_app("fn_finance_mensuel", p.debut, p.fin), ["ca_reconnu_ttc", "rembourse_ttc"])
net, net1 = k.ca_reconnu_ttc - k.rembourse_ttc, k1.ca_reconnu_ttc - k1.rembourse_ttc

haut, boutons = st.columns([2.6, 1.8], vertical_alignment="bottom")
with haut:
    C.entete("Finance", f"Chiffre d'affaires, remboursements, marges et encaissements · {p.annee} · "
                        + C.sous_titre_periode())
with boutons:
    b1, b2 = st.columns([1.3, 1])
    with b1:
        export = mois.assign(ca_net_ttc=mois["ca_reconnu_ttc"] - mois["rembourse_ttc"]).sort_values(["annee", "mois"])
        st.download_button("Exporter pour la comptabilité", export.to_csv(index=False, sep=";", decimal=",")
                           .encode("utf-8-sig"), file_name=f"finance_mensuel_{p.cle}.csv", mime="text/csv",
                           key="fin_csv", icon=":material/download:")
    with b2:
        C.bouton_action("Clôturer le mois", "fin_cloturer", fenetre=W.fenetre_cloture, droit="agir_finance")


def carte(col, label, valeur, n, n1, complement, bon_si_hausse=True):
    e = evolution(n, n1)
    with col:
        C.carte_kpi(label, valeur, F.variation(e) if e is not None else None,
                    sens(e, bon_si_hausse=bon_si_hausse), complement)


cartes = st.columns(6)
carte(cartes[0], "CA reconnu TTC", F.montant(k.ca_reconnu_ttc), k.ca_reconnu_ttc, k1.ca_reconnu_ttc,
      f"{F.nombre(k.commandes_reconnues)} commandes")
carte(cartes[1], "Remboursements", F.montant(k.rembourse_ttc), k.rembourse_ttc, k1.rembourse_ttc,
      f"{F.pct(k.rembourse_ttc / k.ca_reconnu_ttc if k.ca_reconnu_ttc else None)} du CA", bon_si_hausse=False)
carte(cartes[2], "CA net TTC", F.montant(net), net, net1, "après remboursements")
carte(cartes[3], "Marge brute HT", F.montant(k.marge_ht), k.marge_ht, k1.marge_ht,
      f"{F.pct(k.marge_ht / k.ca_ht if k.ca_ht else None)} du CA HT")
with cartes[4]:
    e = evolution(k.achats_ht, k1.achats_ht)
    C.carte_kpi("Achats HT", F.montant(k.achats_ht), F.variation(e) if e is not None else None, "neutre",
                f"vs {F.montant(k1.achats_ht)}")
carte(cartes[5], "Frais de livraison", F.montant(k.frais_livraison_ttc), k.frais_livraison_ttc,
      k1.frais_livraison_ttc, "facturés, commandes reconnues")
st.write("")

gauche, droite = st.columns([1.7, 1])
with gauche:
    with st.container(border=True):
        st.markdown(f"**CA reconnu et CA net de remboursements, {p.annee}** {C.source('app.fn_finance_mensuel')}",
                    unsafe_allow_html=True)
        g = mois.groupby("mois")[["ca_reconnu_ttc", "rembourse_ttc"]].sum().reset_index()
        g["CA reconnu TTC"] = g["ca_reconnu_ttc"]
        g["Net de remboursements"] = g["ca_reconnu_ttc"] - g["rembourse_ttc"]
        g = g.melt("mois", ["CA reconnu TTC", "Net de remboursements"], var_name="serie", value_name="montant")
        g["lettre"] = g["mois"].map(lambda m: f"{int(m):02d} {MOIS_LETTRES[int(m) - 1]}")
        ordre = ["CA reconnu TTC", "Net de remboursements"]
        st.altair_chart(alt.Chart(g).mark_line(point=True).encode(
            x=alt.X("lettre:N", title=None, axis=alt.Axis(labelExpr="slice(datum.value, 3)", labelAngle=0)),
            y=alt.Y("montant:Q", title=None, axis=alt.Axis(labelExpr=AXE_ENTIER)),
            color=alt.Color("serie:N", sort=ordre, title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=ordre, range=[COULEUR_N, COULEUR_NET])),
            strokeDash=alt.condition(alt.datum.serie == "Net de remboursements", alt.value([5, 4]), alt.value([1, 0])),
            tooltip=[alt.Tooltip("serie:N", title=""), alt.Tooltip("montant:Q", format=",.0f", title="DT")],
        ).properties(height=260), width="stretch")
        if p.a_date:
            C.note(f"{F.MOIS[p.fin.month - 1].capitalize()} {p.annee} est en cours : le dernier point ne couvre "
                   f"que jusqu'au {F.date_fr(p.fin)}.")
with droite:
    with st.container(border=True):
        st.markdown(f"**Du CA reconnu au CA net, {p.annee}**")
        lignes = [("CA reconnu TTC", F.montant(k.ca_reconnu_ttc), "#134E5E"),
                  ("Remboursements", F.montant(-k.rembourse_ttc), "#B42318"),
                  ("CA net TTC", F.montant(net), "#134E5E"),
                  ("dont frais de livraison", F.montant(k.frais_livraison_ttc), "#8D99A6"),
                  ("Remises coupons accordées", F.montant(k.remise_coupon_ttc), "#D97A1E"),
                  ("Lignes de produits TTC", F.montant(k.lignes_ttc), "#8FB8C2")]
        st.markdown("".join(
            f'<div style="display:flex;justify-content:space-between;border-bottom:1px solid #EEF2F5;padding:.4rem 0">'
            f'<span><span style="display:inline-block;width:.7rem;height:.7rem;background:{c};margin-right:.5rem"></span>'
            f'{lib}</span><b>{val}</b></div>' for lib, val, c in lignes), unsafe_allow_html=True)
        C.note("Le CA reconnu compte les commandes livrées, retours compris, avant remboursement. "
               "Lignes de produits = CA reconnu − frais de livraison + remises : c'est la base des marges.")

gauche, droite = st.columns([1.4, 1])
with gauche:
    with st.container(border=True):
        st.markdown(f"**Marge brute par catégorie, {p.annee}** {C.source('app.fn_finance_categories')}",
                    unsafe_allow_html=True)
        cat = numerique(donnees.fonction_app("fn_finance_categories", p.debut, p.fin), ["ca_ttc", "ca_ht", "marge_ht"])
        cat = cat.sort_values("ca_ttc", ascending=False, kind="stable")
        total = pd.DataFrame([{"categorie": "Total", "ca_ttc": cat["ca_ttc"].sum(), "ca_ht": cat["ca_ht"].sum(),
                               "marge_ht": cat["marge_ht"].sum()}])
        tout = pd.concat([cat, total], ignore_index=True)
        st.dataframe(pd.DataFrame({
            "Catégorie": tout["categorie"], "CA TTC": tout["ca_ttc"].map(F.montant),
            "Marge brute HT": tout["marge_ht"].map(F.montant),
            "Taux de marge": (tout["marge_ht"] / tout["ca_ht"].where(tout["ca_ht"] != 0)).map(F.pct),
            "Part du CA": (tout["ca_ttc"] / (total["ca_ttc"].iloc[0] or float("nan"))).map(F.pct),
            "Part de la marge": (tout["marge_ht"] / (total["marge_ht"].iloc[0] or float("nan"))).map(F.pct),
        }), hide_index=True, width="stretch")
        C.note("Taux de marge = marge brute HT ÷ CA HT.")
with droite:
    with st.container(border=True):
        st.markdown(f"**Encaissements par mode de paiement (CA reconnu), {p.annee}**")
        st.markdown(C.pastille(f"{F.nombre(dash.paiements_echoues)} commandes en paiement échoué", "baisse"),
                    unsafe_allow_html=True)
        pay = numerique(donnees.fonction_app("fn_finance_paiements", p.debut, p.fin), ["commandes", "ca_ttc"])
        pay = pay.sort_values("ca_ttc", ascending=False, kind="stable")
        st.dataframe(pd.DataFrame({
            "Mode": pay["mode_paiement"], "Commandes": pay["commandes"].map(F.nombre),
            "CA TTC": pay["ca_ttc"].map(F.montant),
            "Part": (pay["ca_ttc"] / (pay["ca_ttc"].sum() or float("nan"))).map(F.pct),
        }), hide_index=True, width="stretch")


# --- clôtures du mois (base des actions)
with st.container(border=True):
    st.markdown(f"**Clôtures du mois 2026** {C.source('backoffice_cloture_mois · ' + config.BASE_ACTIONS)}",
                unsafe_allow_html=True)
    etat = actions.etat_clotures() if actions.disponible() else None
    if etat is None:
        st.caption("Les clôtures ne sont pas disponibles dans la démo." if config.DEMO else
                   "Clôtures illisibles : la boutique Django ne répond pas.")
    else:
        clos = [m for m in etat["mois"] if m["statut"] == "clos"]
        st.caption(f"{len(clos)} mois clos sur {len(etat['mois'])} terminés en 2026 · prochain à clôturer : "
                   + (F.mois_annee(etat["prochain"]) if etat["prochain"] else "aucun")
                   + " · 2023 à 2025 : historique du dataset, clos d'office.")
        if clos:
            table = pd.DataFrame([{
                "Mois": F.mois_annee(m["mois"]), "Clôturé le": F.date_heure_fr(m["cloture_le"]), "Par": m["par"],
                "CA reconnu figé": F.montant(float(m["releve"]["ca_reconnu_ttc"]), 3),
                "Écarts depuis": "aucun" if not m["ecarts"] else f"{len(m['ecarts'])} chiffre(s)"} for m in clos])
            st.dataframe(table, hide_index=True, width="stretch")
            choix = st.selectbox("Relevé figé et calcul d'aujourd'hui", clos, key="fin_cloture_choix",
                                 format_func=lambda m: F.mois_annee(m["mois"]))
            st.dataframe(W.releve_en_table(choix["releve"], choix["actuel"]), hide_index=True, width="stretch")
            export = pd.DataFrame([dict(mois=f"{m['mois']:%Y-%m}", cloture_le=m["cloture_le"], par=m["par"],
                                        **m["releve"]) for m in clos])
            st.download_button("Exporter les relevés figés", export.to_csv(index=False, sep=";").encode("utf-8-sig"),
                               file_name="releves_mois_clos.csv", mime="text/csv", key="fin_clotures_csv",
                               icon=":material/download:")
        C.note("Un mois clos ne se rouvre pas. Une action faite ensuite sur une commande du mois (retour tardif, "
               "remboursement) est datée d'aujourd'hui : elle apparaît comme un écart entre le relevé figé et le "
               "calcul d'aujourd'hui, sans modifier le relevé.")
