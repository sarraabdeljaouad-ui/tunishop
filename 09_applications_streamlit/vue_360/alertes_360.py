"""
Alertes 360 : ce qui demande une action aujourd'hui.
    - Churn : déciles 1 et 2 de la dernière photo, sans les clients qui ont commandé depuis (churn360.py).
    - Ruptures : règle de réapprovisionnement (app.fn_stock), à la fin de la période.
    - Fournisseurs : ponctualité en baisse de plus de 5 points (app.fn_fournisseurs).
    - Colis : colis en cours après leur date prévue (app.v_livraison_en_cours), comme l'écran Livraisons.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import churn360
from commun import donnees
from commun import photo as P
from commun import format_fr as F
from commun.metier import ETATS_STOCK, fournisseurs_compares, numerique

TOP = 10
# Les alertes portent toujours sur la situation actuelle : période par défaut (année à la date des données),
# quel que soit le choix fait sur un autre écran ; le sélecteur n'est pas affiché ici.
_periodes = st.session_state.get("periodes") or []
p = _periodes[0] if _periodes else None
etat = st.session_state.get("etat_donnees") or {}
if p is None:
    C.entete("Alertes 360")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

C.entete("Alertes 360", "Ce qui demande une action, toutes équipes confondues · situation au "
         f"{F.date_fr(p.fin)} ; fournisseurs comparés à la même période de {p.annee_n1}")


def lire(fonction):
    """Une liste qui ne se lit pas n'empêche pas les autres de s'afficher."""
    try:
        return fonction(), None
    except Exception as exc:
        return None, type(exc).__name__


# ------------------------------------------------------------------ lectures
def churn():
    n, revenus = churn360.comptes()
    return n, revenus, churn360.alertes(TOP)


def stock():
    s = numerique(donnees.lire("SELECT * FROM app.fn_stock(?)", (p.fin,)),
                  ["stock_estime", "conso_j", "point_commande", "en_commande", "quantite_proposee", "couverture_j"])
    return s


def fournisseurs():
    return fournisseurs_compares(donnees.fonction_app("fn_fournisseurs", p.debut, p.fin),
                                 donnees.fonction_app("fn_fournisseurs", p.debut_n1, p.fin_n1))


def colis():
    c = donnees.lire("SELECT * FROM app.v_livraison_en_cours").copy()
    c["date_prevue"] = c["date_prevue"].map(
        lambda d: None if d is None or pd.isna(d) or pd.Timestamp(d).year <= 1900 else d)
    ref = etat.get("date_derniere_commande") or p.fin
    c["jours_apres_prevue"] = c["date_prevue"].map(
        lambda d: (pd.Timestamp(ref) - pd.Timestamp(d)).days if d is not None and pd.notna(d) else None)
    return c[c["jours_apres_prevue"] > 0].sort_values("jours_apres_prevue", ascending=False, kind="stable")


(ch, err_ch), (st_, err_st), (fo, err_fo), (co, err_co) = lire(churn), lire(stock), lire(fournisseurs), lire(colis)

# ------------------------------------------------------------------ cartes
cartes = st.columns(4)
with cartes[0]:
    C.carte_kpi("Clients à relancer", F.nombre(ch[0] - ch[1]) if ch else "–", None, "neutre",
                (f"déciles 1 et 2 sans commande depuis la {P.libelle()} · {F.nombre(ch[1])} revenus depuis, "
                 f"sur {F.nombre(ch[0])}") if ch else "")
with cartes[1]:
    rupt = st_[st_["etat"].isin(["rupture", "a_commander"])] if st_ is not None else None
    C.carte_kpi("Produits à traiter", F.nombre(len(rupt)) if rupt is not None else "–", None, "neutre",
                (f"{F.nombre(int((st_['etat'] == 'rupture').sum()))} en rupture · "
                 f"{F.nombre(int((st_['etat'] == 'en_reception').sum()))} réception attendue") if st_ is not None else "")
with cartes[2]:
    baisse = fo[fo["en_baisse"]] if fo is not None else None
    C.carte_kpi("Fournisseurs en baisse", F.nombre(len(baisse)) if baisse is not None else "–", None, "neutre",
                f"ponctualité, plus de 5 pts sous {p.annee_n1}")
with cartes[3]:
    C.carte_kpi("Colis après la date prévue", F.nombre(len(co)) if co is not None else "–", None, "neutre",
                "colis en cours, réel")
st.write("")

gauche, droite = st.columns(2)
with gauche:
    with st.container(border=True):
        st.markdown("**Clients à risque élevé, sans commande depuis la photo**")
        C.bandeau_photo()
        if err_ch:
            st.caption(f"Lecture impossible ({err_ch}).")
        elif ch[2].empty:
            st.caption("Aucun client en déciles 1 et 2.")
        else:
            d = ch[2]
            affiche = pd.DataFrame({
                "Client": d["nom_complet"] + " · " + d["client_id"], "Ville": d["ville"],
                "Décile": d["decile_risque"], "Risque": d["proba_churn"].map(lambda v: F.pct(float(v))),
                "CA en jeu": d["ca_en_jeu"].map(lambda v: F.montant(float(v))),
                "Dernière commande (réelle)": d["derniere_commande"].map(F.date_fr)})
            C.tableau_cliquable(affiche, d["client_id"].tolist(), "fiche_client", "a360_churn")
            st.caption("Tri : risque × CA reconnu. Les clients qui ont commandé après la photo sont exclus : leur "
                       "fiche les montre « revenus depuis ».")
        st.markdown(C.source(f"courant.v_ml_scores_churn · app.v_client_kpi (TuniShop_ANALYTICS) · {P.libelle()}"), unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("**Fournisseurs en baisse**")
        if err_fo:
            st.caption(f"Lecture impossible ({err_fo}).")
        elif baisse.empty:
            st.caption("Aucun fournisseur en baisse.")
        else:
            b = baisse.sort_values("ecart_ponctualite", kind="stable").head(TOP)
            affiche = pd.DataFrame({
                "Fournisseur": b["nom_fournisseur"] + " · " + b["fournisseur_id"],
                f"Ponctualité {p.annee}": b["ponctualite"].map(F.pct),
                f"{p.annee_n1}": b["ponctualite_n1"].map(F.pct),
                "Écart": b["ecart_ponctualite"].map(F.ecart_points)})
            C.tableau_cliquable(affiche, b["fournisseur_id"].tolist(), "fiche_fournisseur", "a360_frn")
        st.markdown(C.source("app.fn_fournisseurs "), unsafe_allow_html=True)

with droite:
    with st.container(border=True):
        st.markdown("**Produits en rupture ou à commander**")
        if err_st:
            st.caption(f"Lecture impossible ({err_st}).")
        elif rupt.empty:
            st.caption(f"Aucun produit à traiter au {F.date_fr(p.fin)} : "
                       f"{F.nombre(int((st_['etat'] == 'en_reception').sum()))} attendent une réception déjà commandée.")
        else:
            r = rupt.sort_values(["etat", "couverture_j"]).head(TOP)
            affiche = pd.DataFrame({
                "Produit": r["nom_produit"] + " · " + r["produit_id"], "État": r["etat"].map(ETATS_STOCK),
                "Stock estimé": r["stock_estime"].map(F.nombre), "En commande": r["en_commande"].map(F.nombre),
                "À commander": r["quantite_proposee"].map(F.nombre)})
            C.tableau_cliquable(affiche, r["produit_id"].tolist(), "fiche_produit", "a360_stock")
        st.markdown(C.source("app.fn_stock (règle de réapprovisionnement)"), unsafe_allow_html=True)

    with st.container(border=True):
        st.markdown("**Colis après la date prévue**")
        if err_co:
            st.caption(f"Lecture impossible ({err_co}).")
        elif co.empty:
            st.caption("Aucun colis en cours après sa date prévue.")
        else:
            c = co.head(TOP)
            affiche = pd.DataFrame({
                "Commande": c["commande_id"], "Client": c["nom_client"], "Transporteur": c["nom_transporteur"],
                "Prévue le": c["date_prevue"].map(F.date_fr), "Jours après": c["jours_apres_prevue"].map(F.nombre)})
            C.tableau_cliquable(affiche, c["commande_id"].tolist(), "fiche_commande", "a360_colis")
            st.caption("Jours comptés jusqu'à la date des données. L'écran Livraisons dit si ces colis sont de vrais "
                       "retards ou des colis figés par l'arrêt de la simulation.")
        st.markdown(C.source("app.v_livraison_en_cours"), unsafe_allow_html=True)
