"""
Écran Livraisons.
Données : app.fn_livraisons_kpi, app.fn_livraisons_transporteurs, app.fn_livraisons_jour, app.v_livraison_en_cours,
app.fn_commandes_kpi. La liste des colis en cours est la liste réelle, date prévue dépassée ou proche. Le risque prédit
par le modèle est dans la fiche commande et le Dashboard.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import JOURS, evolution, numerique, sens, statut_livraison

p = st.session_state.get("periode")
if p is None:
    C.entete("Livraisons")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande") or p.fin
k = donnees.fonction_app("fn_livraisons_kpi", p.debut, p.fin).iloc[0]
k1 = donnees.fonction_app("fn_livraisons_kpi", p.debut_n1, p.fin_n1).iloc[0]
cmd = donnees.fonction_app("fn_commandes_kpi", p.debut, p.fin).iloc[0]
tr = numerique(donnees.fonction_app("fn_livraisons_transporteurs", p.debut, p.fin),
               ["expediees", "livrees", "en_retard", "jours_retard", "echecs"])
tr1 = numerique(donnees.fonction_app("fn_livraisons_transporteurs", p.debut_n1, p.fin_n1), ["livrees", "en_retard"])
cours = donnees.lire("SELECT * FROM app.v_livraison_en_cours")


def taux(a, b):
    return float(a) / float(b) if b else None


haut, boutons = st.columns([3, 1.4], vertical_alignment="bottom")
with haut:
    C.entete("Livraisons", f"Performance des transporteurs, colis expédiés en {p.annee}, et colis en cours au "
                           f"{F.date_fr(date_donnees)} · " + C.sous_titre_periode())
C.bouton_power_bi("livraisons", cle="pbi_livraisons")
with boutons:
    b1, b2 = st.columns(2)
    with b2:
        C.bouton_action("Contrats transporteurs", "liv_contrats")

retard, retard1 = taux(k.en_retard, k.livrees), taux(k1.en_retard, k1.livrees)
cartes = st.columns(6)
with cartes[0]:
    e = evolution(k.livrees, k1.livrees)
    C.carte_kpi(f"Colis livrés {p.annee}", F.nombre(k.livrees), F.variation(e) if e is not None else None, "neutre",
                f"sur {F.nombre(k.expediees)} expédiés")
with cartes[1]:
    e = None if retard is None or retard1 is None else retard - retard1
    C.carte_kpi("Taux de retard", F.pct(retard), F.ecart_points(e) if e is not None else None,
                sens(e, bon_si_hausse=False), f"vs {F.pct(retard1)}")
with cartes[2]:
    C.carte_kpi("Retard moyen", f"{F.nombre(k.retard_moyen_j, 1)} j", None, "neutre", "colis en retard")
with cartes[3]:
    C.carte_kpi("Délai moyen", f"{F.nombre(cmd.delai_moyen_livraison_j, 1)} jours", None, "neutre",
                "commande → livraison")
with cartes[4]:
    C.carte_kpi("Livraisons échouées", F.nombre(k.echecs), None, "neutre",
                f"{F.pct(taux(k.echecs, k.expediees))} des colis expédiés")
cours = cours.copy()
for c in ("date_expedition", "date_prevue"):           # date technique 02/01/1900 = pas encore de date
    cours[c] = cours[c].map(lambda d: None if d is None or pd.isna(d) or pd.Timestamp(d).year <= 1900 else d)
# Dernière journée d'expéditions « normale » (au moins 10 colis) et colis expédiés après elle (tests à la main)
fin_exp = donnees.lire(
    "WITH j AS (SELECT date_expedition AS d, COUNT(*) AS nb FROM app.v_livraison WHERE date_expedition > '19010101' "
    "GROUP BY date_expedition) SELECT (SELECT MAX(d) FROM j WHERE nb >= 10) AS d, "
    "(SELECT SUM(nb) FROM j WHERE d > (SELECT MAX(d) FROM j WHERE nb >= 10)) AS apres")
derniere_exp = fin_exp["d"].iloc[0] if len(fin_exp) else None
apres_exp = int(fin_exp["apres"].iloc[0]) if len(fin_exp) and pd.notna(fin_exp["apres"].iloc[0]) else 0
cours["jours_apres_prevue"] = cours["date_prevue"].map(
    lambda d: (pd.Timestamp(date_donnees) - pd.Timestamp(d)).days if pd.notna(d) else None)
en_retard_cours = cours[cours["jours_apres_prevue"] > 0]
with cartes[5]:
    C.carte_kpi("Colis en cours", F.nombre(len(cours)), None, "neutre",
                f"dont {F.nombre(len(en_retard_cours))} après la date prévue")
st.write("")

# --- une carte par transporteur
par_tr = tr.groupby("nom_transporteur")[["livrees", "en_retard", "jours_retard", "expediees"]].sum()
par_tr1 = tr1.groupby("nom_transporteur")[["livrees", "en_retard"]].sum()
par_tr["taux"] = par_tr["en_retard"] / par_tr["livrees"].where(par_tr["livrees"] > 0)
par_tr["taux_n1"] = par_tr1["en_retard"] / par_tr1["livrees"].where(par_tr1["livrees"] > 0)
par_tr = par_tr.sort_values("taux", ascending=False, kind="stable")
colonnes = st.columns(max(1, len(par_tr)))
for col, (nom, r) in zip(colonnes, par_tr.iterrows()):
    couleur = "#B42318" if r.taux > 0.20 else ("#B35C00" if r.taux > 0.10 else "#1E7B45")
    fond = "#FDF3F2" if r.taux > 0.20 else "#FFFFFF"
    ecart = F.ecart_points(r.taux - r.taux_n1) if pd.notna(r.taux_n1) else "–"
    with col:
        st.markdown(
            f'<div class="ts-carte" style="background:{fond}"><b>{html.escape(str(nom))}</b>'
            f'<div class="ts-kpi-label">Taux de retard {p.annee}</div>'
            f'<div class="ts-kpi-valeur" style="color:{couleur}">{F.pct(r.taux)}</div>'
            f'<div class="fond" style="background:#EEF2F5;border-radius:4px;height:.5rem">'
            f'<div style="background:{couleur};width:{min(1, r.taux or 0) * 100:.0f}%;height:.5rem;border-radius:4px">'
            f'</div></div><div class="ts-kpi-label">{F.nombre(r.livrees)} colis · retard moyen '
            f'{F.nombre(r.jours_retard / r.en_retard if r.en_retard else None, 1)} j · {ecart} vs {p.annee_n1}</div></div>',
            unsafe_allow_html=True)
        C.lien_fiche("Voir la fiche", "fiche_transporteur", str(nom))
st.write("")

# --- colis en cours
with st.container(border=True):
    t1, t2, t3 = st.columns([3, 1, 1.4], vertical_alignment="center")
    t1.markdown(f"**Colis en cours au {F.date_fr(date_donnees)} · {F.nombre(len(cours))}** "
                f"{C.source('app.v_livraison_en_cours')}", unsafe_allow_html=True)
    with t2:
        C.export_csv(cours, f"colis_en_cours_{date_donnees}", "liv_csv")
    with t3:
        n = len(en_retard_cours)
        ids_retard = list(en_retard_cours["commande_id"])
        C.bouton_action(f"Prévenir {'les ' + F.nombre(n) + ' clients' if n > 1 else 'le client' if n else 'les clients'}",
                        "liv_prevenir", droit="agir_ventes", disabled=not n,
                        fenetre=lambda: W.fenetre_prevenir(ids_retard, "Bonjour, votre colis de la commande "
                                                           "{commande} a pris du retard. Nous suivons sa livraison."))
    vue = cours.sort_values(["jours_apres_prevue", "date_expedition"], ascending=[False, True], na_position="last")
    page = C.page_de(vue, "liv_page")

    def etat(j):
        if j is None or pd.isna(j):
            return "–"
        if j > 0:
            return f"{F.nombre(j)} j après la date prévue"
        return "prévu aujourd'hui" if j == 0 else f"prévu dans {F.nombre(-j)} j"
    affiche = pd.DataFrame({
        "Commande": page["commande_id"], "Livraison": page["livraison_id"], "Client": page["nom_client"],
        "Transporteur": page["nom_transporteur"], "Région": page["region"].fillna("–"),
        "Statut": page["statut_livraison"].map(statut_livraison),
        "Expédiée le": page["date_expedition"].map(lambda d: F.date_fr(d) if d is not None and pd.notna(d) else "non expédié"), "Prévue le": page["date_prevue"].map(F.date_fr),
        "Situation": page["jours_apres_prevue"].map(etat),
    })
    C.tableau_cliquable(affiche, list(page["commande_id"]), "fiche_commande", "liv_tableau")
    C.pagination(len(vue), "liv_page")
    C.note("Colis en préparation ou en transit, triés du plus en retard au moins en retard. Le score de risque "
           "prédit des colis en cours (photo des vues courant) est dans leur fiche commande et le Dashboard.")
    if derniere_exp is not None and pd.notna(derniere_exp) and \
            (pd.Timestamp(date_donnees) - pd.Timestamp(derniere_exp)).days >= 3:
        apres = (f"ensuite, {F.nombre(apres_exp)} colis seulement jusqu'au {F.date_fr(date_donnees)}"
                 if apres_exp else f"aucun ensuite jusqu'au {F.date_fr(date_donnees)}")
        C.ligne_a_traiter("!", f"Dernière journée d'expéditions normale le {F.date_fr(derniere_exp)} ; {apres}. "
                          "La simulation s'est arrêtée avant de livrer ces colis : leurs jours après la date prévue "
                          "ne sont pas de vrais retards.", "orange")

gauche, droite = st.columns([1.7, 1])
# --- région × transporteur
with gauche:
    with st.container(border=True):
        st.markdown(f"**Taux de retard par région et transporteur, {p.annee}** "
                    f"{C.source('app.fn_livraisons_transporteurs (colis livrés)')}", unsafe_allow_html=True)
        reg = tr[tr["livrees"] > 0].copy()
        reg["taux"] = reg["en_retard"] / reg["livrees"]
        piv = reg.pivot_table(index="region", columns="nom_transporteur", values="taux")
        conseil = reg[reg["livrees"] >= 30].sort_values("taux", kind="stable").groupby("region")["nom_transporteur"].first()
        affiche = piv.map(F.pct)
        affiche["Conseillé"] = conseil.reindex(piv.index).fillna("–")
        affiche = affiche.reset_index().rename(columns={"region": "Région"})

        def couleur(v):
            if not isinstance(v, str) or "%" not in v:
                return ""
            x = float(v.replace(F.ESPACE, "").replace("%", "").replace(",", ".").replace(F.MOINS, "-")) / 100
            return ("background-color:#FDECEC;color:#B42318" if x > 0.20 else
                    "background-color:#FFF6E5;color:#B35C00" if x > 0.10 else "background-color:#E3F4EA;color:#1E7B45")
        st.dataframe(affiche.style.map(couleur), hide_index=True, width="stretch")
        C.note("Conseillé : le plus bas taux de retard de la région, parmi les transporteurs d'au moins 30 colis livrés.")
# --- jour d'expédition
with droite:
    with st.container(border=True):
        st.markdown(f"**Taux de retard selon le jour d'expédition, {p.annee}** "
                    f"{C.source('app.fn_livraisons_jour')}", unsafe_allow_html=True)
        j = numerique(donnees.fonction_app("fn_livraisons_jour", p.debut, p.fin), ["livrees", "en_retard"])
        j = j[j["livrees"] > 0].sort_values("jour_expedition", kind="stable")
        j["taux"] = j["en_retard"] / j["livrees"]
        maxi = j["taux"].max() if len(j) else 0
        C.barres([(JOURS[int(r.jour_expedition) - 1], r.taux / maxi if maxi else 0,
                   f"{F.pct(r.taux)} · {F.nombre(r.livrees)} colis") for r in j.itertuples()])
        C.note("Calculé sur les colis livrés.")
