"""
Fiche transporteur. Ouverte par ?id=TR… ou ?id=<nom> depuis Livraisons, la fiche commande, Alertes 360 ou la recherche.
Données, avec les définitions de l'écran Livraisons : bi.v_dim_transporteur, app.fn_livraisons_transporteurs,
app.v_livraison_en_cours. Retard : colis livré avec un retard_j > 0. Échec : statut echec_retour_expediteur.
"""
from __future__ import annotations

from datetime import date

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import format_fr as F
from commun.metier import numerique, sens
from commun.periode import PREMIERE_ANNEE

COLS = ["expediees", "livrees", "en_retard", "jours_retard", "echecs"]


def lire(fonction, *args, **kwargs):
    try:
        return fonction(*args, **kwargs), None
    except Exception as exc:  # noqa: BLE001
        return None, type(exc).__name__


def taux(a, b):
    return float(a) / float(b) if b and pd.notna(b) and float(b) else None


def agreger(df: pd.DataFrame) -> pd.DataFrame:
    """Une ligne par transporteur (toutes régions), avec les taux."""
    g = numerique(df, COLS).groupby("nom_transporteur")[COLS].sum()
    g["taux_retard"] = g["en_retard"] / g["livrees"].where(g["livrees"] > 0)
    g["retard_moyen_j"] = g["jours_retard"] / g["en_retard"].where(g["en_retard"] > 0)
    g["taux_echec"] = g["echecs"] / g["expediees"].where(g["expediees"] > 0)
    return g


ref, err_ref = lire(donnees.lire, "SELECT transporteur_id, nom_transporteur, couverture, cout_base_ht "
                    "FROM bi.v_dim_transporteur WHERE transporteur_sk > 0 AND est_supprime = 0")
ident = (st.query_params.get("id") or "").strip()

if err_ref or ref is None:
    C.entete("Fiche transporteur")
    st.info(f"Aucune donnée : le référentiel des transporteurs ne se lit pas ({err_ref}).")
    st.stop()

if not ident:
    C.entete("Fiche transporteur", "Choisis un transporteur.")
    for r in ref.sort_values("nom_transporteur", kind="stable").itertuples():
        C.lien_fiche(f"{r.nom_transporteur} · {r.transporteur_id}", "fiche_transporteur", r.transporteur_id)
    st.stop()

trouve = ref[(ref["transporteur_id"].astype(str).str.upper() == ident.upper())
             | (ref["nom_transporteur"].astype(str).str.lower() == ident.lower())]
if trouve.empty:
    C.entete(f"Transporteur {ident}")
    st.warning(f"Aucun transporteur « {ident} » dans le DWH.")
    st.page_link("back_office/livraisons.py", label="Livraisons", icon=":material/arrow_back:")
    st.stop()

t = trouve.iloc[0]
nom = str(t.nom_transporteur)
p = st.session_state.get("periode")
if p is None:
    C.entete(nom)
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande") or p.fin
brut = donnees.fonction_app("fn_livraisons_transporteurs", p.debut, p.fin)
brut1 = donnees.fonction_app("fn_livraisons_transporteurs", p.debut_n1, p.fin_n1)
tous, tous1 = agreger(brut), agreger(brut1)
x = tous.loc[nom] if nom in tous.index else None
x1 = tous1.loc[nom] if nom in tous1.index else None
ens = agreger(brut.assign(nom_transporteur="ensemble")).iloc[0] if len(brut) else None

cours, err_cours = lire(donnees.lire, "SELECT * FROM app.v_livraison_en_cours")
if cours is not None:
    cours = cours[cours["nom_transporteur"] == nom].copy()
    cours["date_prevue"] = cours["date_prevue"].map(
        lambda d: None if d is None or pd.isna(d) or pd.Timestamp(d).year <= 1900 else d)
    cours["jours_apres_prevue"] = cours["date_prevue"].map(
        lambda d: (pd.Timestamp(date_donnees) - pd.Timestamp(d)).days if d is not None else None)
    en_retard_cours = cours[pd.to_numeric(cours["jours_apres_prevue"], errors="coerce") > 0]
else:
    en_retard_cours = None

# ------------------------------------------------------------------ en-tête et cartes
st.caption(f"Livraisons / {t.transporteur_id}")
C.entete(nom, f"{t.transporteur_id} · couverture {str(t.couverture or '–').lower()} · coût de base "
              f"{F.montant(t.cout_base_ht, 3)} HT · {C.sous_titre_periode()}")

cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi(f"Colis expédiés {p.annee}", F.nombre(x.expediees) if x is not None else "–", None, "neutre",
                f"{F.nombre(x1.expediees) if x1 is not None else '–'} en {p.annee_n1}")
with cartes[1]:
    e = None if x is None or x1 is None or pd.isna(x.taux_retard) or pd.isna(x1.taux_retard) \
        else x.taux_retard - x1.taux_retard
    C.carte_kpi("Taux de retard", F.pct(x.taux_retard) if x is not None else "–",
                F.ecart_points(e) if e is not None else None, sens(e, bon_si_hausse=False),
                f"moyenne des transporteurs {F.pct(ens.taux_retard) if ens is not None else '–'}")
with cartes[2]:
    C.carte_kpi("Retard moyen", f"{F.nombre(x.retard_moyen_j, 1)} j" if x is not None and pd.notna(x.retard_moyen_j)
                else "–", None, "neutre", "colis livrés en retard")
with cartes[3]:
    C.carte_kpi("Échecs de livraison", F.nombre(x.echecs) if x is not None else "–", None, "neutre",
                f"{F.pct(x.taux_echec) if x is not None else '–'} des colis expédiés")
with cartes[4]:
    C.carte_kpi("Colis après la date prévue", F.nombre(len(en_retard_cours)) if en_retard_cours is not None else "–",
                None, "neutre", f"sur {F.nombre(len(cours)) if cours is not None else '–'} colis en cours")
st.write("")

onglets = st.tabs(["Vue d'ensemble", "Régions", "Colis en cours"])

# ================================================================ 1. vue d'ensemble
with onglets[0]:
    with st.container(border=True):
        st.markdown(f"**Historique annuel** {C.source('app.fn_livraisons_transporteurs par année')}",
                    unsafe_allow_html=True)
        lignes = []
        for annee in range(PREMIERE_ANNEE, date_donnees.year + 1):
            fin = min(date(annee, 12, 31), date_donnees)
            a = agreger(donnees.fonction_app("fn_livraisons_transporteurs", date(annee, 1, 1), fin))
            if nom not in a.index:
                continue
            r = a.loc[nom]
            lignes.append({"Année": str(annee) + (" à date" if fin < date(annee, 12, 31) else ""),
                           "Expédiés": F.nombre(r.expediees), "Livrés": F.nombre(r.livrees),
                           "Taux de retard": F.pct(r.taux_retard),
                           "Retard moyen": f"{F.nombre(r.retard_moyen_j, 1)} j" if pd.notna(r.retard_moyen_j) else "–",
                           "Échecs": F.nombre(r.echecs), "Taux d'échec": F.pct(r.taux_echec)})
        st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
        C.note("Année de la date d'expédition. Retard : colis livré après la date prévue.")
    with st.container(border=True):
        st.markdown(f"**Comparaison des transporteurs, {p.annee}** {C.source('app.fn_livraisons_transporteurs')}",
                    unsafe_allow_html=True)
        comp = tous.sort_values("taux_retard", kind="stable")
        ids = dict(zip(ref["nom_transporteur"], ref["transporteur_id"]))
        C.tableau_cliquable(pd.DataFrame({
            "Transporteur": [f"{n} ◀" if n == nom else n for n in comp.index],
            "Expédiés": comp["expediees"].map(F.nombre), "Taux de retard": comp["taux_retard"].map(F.pct),
            "Retard moyen": comp["retard_moyen_j"].map(lambda v: f"{F.nombre(v, 1)} j" if pd.notna(v) else "–"),
            "Taux d'échec": comp["taux_echec"].map(F.pct)}),
            [ids.get(n, n) for n in comp.index], "fiche_transporteur", "ft_comparaison")

# ================================================================ 2. régions
with onglets[1]:
    with st.container(border=True):
        st.markdown(f"**Taux de retard par région, {p.annee}** {C.source('app.fn_livraisons_transporteurs (colis livrés)')}",
                    unsafe_allow_html=True)
        reg = numerique(brut, COLS)
        sien = reg[reg["nom_transporteur"] == nom].groupby("region")[COLS].sum()
        tous_reg = reg.groupby("region")[COLS].sum()
        if sien.empty:
            st.caption(f"Aucun colis expédié en {p.annee}.")
        else:
            sien["taux"] = sien["en_retard"] / sien["livrees"].where(sien["livrees"] > 0)
            sien["moyenne"] = (tous_reg["en_retard"] / tous_reg["livrees"].where(tous_reg["livrees"] > 0)).reindex(sien.index)
            sien = sien.sort_values("taux", ascending=False, kind="stable")
            st.dataframe(pd.DataFrame({
                "Région": sien.index, "Colis livrés": sien["livrees"].map(F.nombre),
                "Taux de retard": sien["taux"].map(F.pct),
                "Tous transporteurs": sien["moyenne"].map(F.pct),
                "Écart": [F.ecart_points(a - b) if pd.notna(a) and pd.notna(b) else "–"
                          for a, b in zip(sien["taux"], sien["moyenne"])]}), hide_index=True, width="stretch")
            C.note("Écart positif : plus de retard que la moyenne de la région. Une région de moins de 30 colis "
                   "livrés reste à lire avec prudence.")

# ================================================================ 3. colis en cours
with onglets[2]:
    with st.container(border=True):
        st.markdown(f"**Colis en cours au {F.date_fr(date_donnees)} · {F.nombre(len(cours)) if cours is not None else '–'}** "
                    f"{C.source('app.v_livraison_en_cours')}", unsafe_allow_html=True)
        if err_cours:
            st.caption(f"Lecture impossible ({err_cours}).")
        elif cours.empty:
            st.caption("Aucun colis en cours.")
        else:
            vue = cours.sort_values(["jours_apres_prevue", "date_expedition"], ascending=[False, True], na_position="last")
            C.tableau_cliquable(pd.DataFrame({
                "Commande": vue["commande_id"], "Client": vue["nom_client"], "Région": vue["region"].fillna("–"),
                "Statut": vue["statut_livraison"].map(lambda s_: str(s_).replace("_", " ")),
                "Expédié le": vue["date_expedition"].map(F.date_fr), "Prévu le": vue["date_prevue"].map(F.date_fr),
                "Jours après la date prévue": vue["jours_apres_prevue"].map(
                    lambda v: F.nombre(v) if pd.notna(v) and v > 0 else "–")}),
                list(vue["commande_id"]), "fiche_commande", "ft_cours")
            st.caption(f"Réel. Le risque de retard prédit ({P.libelle()}) est dans la fiche de chaque commande en cours "
                       "et dans « Suivi des modèles ».")
