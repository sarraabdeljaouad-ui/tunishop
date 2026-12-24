"""
Suivi des modèles.
Dernière photo des vues courant : v_ml_modeles, v_ml_registre, v_ml_suivi, v_ml_suivi_historique, v_ml03_importance.
Les vues sont lues en entier : l'écran s'adapte aux colonnes présentes.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import format_fr as F
from commun import supervision as S
from commun.metier import dates_fr, francais, modeles_production, texte_mesure, variable_modele
from commun import donnees
from commun import photo as P

# Écrans nourris par chaque modèle
ALIMENTE = {"vente": "Dashboard (ventes par catégorie)", "churn": "Alertes 360, Dashboard, Clients, fiche client",
            "demande": "fiche produit (prévision face au réel), Dashboard (ruptures prévues)", "retard": "Suivi des modèles, Dashboard et fiche commande (colis à risque)",
            "segment": "Clients, fiche client"}


def alimente(cas) -> str:
    c = str(cas).lower()
    return next((v for k, v in ALIMENTE.items() if k in c), "–")

try:
    m = S.modeles()
except Exception as exc:
    C.entete("Suivi des modèles")
    st.info(f"Vues des modèles illisibles : {type(exc).__name__}.")
    st.stop()

date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande")
C.entete("Suivi des modèles", f"Modèles, performance et alertes · {P.libelle()}"
         + (f" · boutique au {F.date_fr(date_donnees)}" if date_donnees else ""),
         ["courant.v_ml_modeles · v_ml_registre · v_ml_suivi"])
C.bouton_power_bi("analyses", cle="pbi_suivi_modeles")
C.bandeau_photo()
st.write("")


# --- une carte par modèle en production (registre), avec sa mesure de validation et sa référence
prod = modeles_production(m["registre"], m["modeles"])
avec_mesure = prod[prod["mesure"].notna()]
cartes = st.columns(max(1, min(4, len(avec_mesure))))
for col, (_, r) in zip(cartes, avec_mesure.head(4).iterrows()):
    lignes = [f'<div class="ts-kpi-label">{html.escape(str(r.cas))}</div>',
              f'<b>{html.escape(str(r.modele or "–"))}</b>',
              f'<div class="ts-kpi-valeur" style="color:#134E5E">{html.escape(texte_mesure(r.mesure, r.valeur))}</div>',
              '<div class="ts-kpi-label">mesure de validation (choix du modèle)</div>']
    if r.reference is not None and pd.notna(r.valeur_reference):
        lignes.append(f'<div class="ts-kpi-label">référence {html.escape(texte_mesure("", r.valeur_reference).strip())}'
                      f' · {html.escape(str(r.reference))}</div>')
    if pd.notna(r.seuil):
        lignes.append(f'<div class="ts-kpi-label">seuil {html.escape(F.nombre(float(str(r.seuil).replace(",", ".")), 2))}</div>')
    lignes.append(f'<div class="ts-kpi-label" style="color:#7B8794">version {html.escape(str(r.version or "–"))}'
                  f'{" · " + html.escape(dates_fr(r.periode)) if pd.notna(r.periode) else ""}</div>')
    lignes.append(f'<div class="ts-kpi-label">Alimente : {html.escape(alimente(r.cas))}</div>')
    with col:
        st.markdown(f'<div class="ts-carte">{"".join(lignes)}</div>', unsafe_allow_html=True)
sans = prod[prod["mesure"].isna()]
if len(sans):
    C.note("Aussi en production, sans mesure de validation : " + ", ".join(
        f"{r.nom} ({francais(r.cas)})" for r in sans.itertuples()) + ".")
st.write("")

gauche, droite = st.columns([1.7, 1])
# --- écart prévu − réel du modèle de retard, par transporteur et par mois (historique du suivi)
with gauche:
    with st.container(border=True):
        st.markdown("**Modèle de retard en production : écart taux prévu − réel par transporteur, en points**")
        h = m["historique"]
        ok = {"cas", "objet", "periode", "valeur"} <= set(h.columns)
        piv = None
        if ok:
            r = h[h["cas"].astype(str).str.lower().str.contains("retard")]
            prod_r = r[r["cas"].astype(str).str.lower().str.contains("prod")]
            r = prod_r if len(prod_r) else r          # modèle en production, réappris chaque mois
            if "indicateur" in r.columns:
                ecart = r[r["indicateur"].astype(str).str.lower().str.contains("ecart|écart", regex=True)]
                r = ecart if len(ecart) else r
            if len(r):
                r = r.assign(valeur=pd.to_numeric(r["valeur"], errors="coerce"))
                if "date_donnees" in r.columns:
                    r = r.sort_values("date_donnees", kind="stable").drop_duplicates(["objet", "periode"], keep="last")
                piv = r.pivot_table(index="objet", columns="periode", values="valeur", aggfunc="last")
        if piv is not None and not piv.empty:
            pts = piv.map(lambda v: v * 100 if pd.notna(v) and abs(v) <= 1 else v)

            def mois(c):
                t = str(c)
                return F.MOIS_COURT[int(t[5:7]) - 1] if len(t) >= 7 and t[5:7].isdigit() and 1 <= int(t[5:7]) <= 12 else t
            annees = sorted({str(c)[:4] for c in pts.columns})
            # un mois par ligne, le plus récent en haut : tous les mois se lisent sans défilement horizontal
            pts = pts[sorted(pts.columns, key=str, reverse=True)].T
            pts.index = [f"{mois(c)} {str(c)[:4]}" for c in pts.index]
            pts.index.name = "Mois"
            pts.columns.name = None
            seuil = 5.0

            def style(v):
                if pd.isna(v):
                    return ""
                return "background-color:#FDECEC;color:#B42318" if abs(v) > seuil else \
                    "background-color:#E3F4EA;color:#1E7B45"
            st.dataframe(pts.style.map(style).format(lambda v: "–" if pd.isna(v) else
                                                     ("+" if round(v) > 0 else "") + F.nombre(v, 0)),
                         width="stretch")
            C.note(f"Alerte au-delà de 5 points d'écart. Écarts calculés par le suivi des modèles, sur les colis de "
                   f"{' et '.join(annees)}, du mois le plus récent au plus ancien.")
        else:
            st.caption("Historique du suivi sans écart mensuel par transporteur : voir le tableau des contrôles.")
            if len(h):
                st.dataframe(h.head(50), hide_index=True, width="stretch")
# --- alertes du dernier contrôle
with droite:
    with st.container(border=True):
        st.markdown("**Alertes du dernier contrôle**")
        s = m["suivi"]
        if {"cas", "statut"} <= set(s.columns):
            s = s.assign(alerte=s["statut"].astype(str).str.lower().str.contains("alerte"))
            t = s.groupby("cas").agg(indicateurs=("statut", "size"), alertes=("alerte", "sum")).reset_index()
            st.dataframe(pd.DataFrame({"Cas": t["cas"].map(francais), "Indicateurs": t["indicateurs"],
                                       "Alertes": t["alertes"].astype(int)}), hide_index=True, width="stretch")
            with st.expander("Détail des alertes"):
                colonnes = [c for c in ("cas", "objet", "periode", "indicateur", "valeur", "seuil", "statut")
                            if c in s.columns]
                detail = s[s["alerte"]][colonnes].copy()
                # dates et nombres à la française
                for c in ("cas", "statut"):
                    if c in detail:
                        detail[c] = detail[c].map(francais)
                if "periode" in detail:
                    detail["periode"] = detail["periode"].map(dates_fr)
                for c in ("valeur", "seuil"):
                    if c in detail:
                        detail[c] = detail[c].map(lambda v: F.nombre(float(v), 3) if pd.notna(pd.to_numeric(v, errors="coerce"))
                                                  else ("–" if pd.isna(v) else str(v)))
                st.dataframe(detail.rename(columns={"cas": "Cas", "objet": "Objet", "periode": "Période",
                                                    "indicateur": "Indicateur", "valeur": "Valeur", "seuil": "Seuil",
                                                    "statut": "Statut"}), hide_index=True, width="stretch")
        else:
            st.dataframe(s, hide_index=True, width="stretch")

# --- variables du churn | registre des versions
g2, d2 = st.columns([1, 1.7])
with g2:
    with st.container(border=True):
        st.markdown(f"**Variables les plus importantes · churn** {C.source('courant.v_ml03_importance')}",
                    unsafe_allow_html=True)
        try:
            imp = donnees.lire("SELECT TOP (8) cle, perte_AUC FROM courant.v_ml03_importance ORDER BY perte_AUC DESC",
                               base="ANALYTICS")
        except Exception as exc:  # noqa: BLE001
            imp = None
            st.caption(f"Lecture impossible ({type(exc).__name__}).")
        if imp is not None and len(imp):
            maxi = float(imp["perte_AUC"].astype(float).max()) or 1.0
            C.barres([(variable_modele(r.cle), float(r.perte_AUC) / maxi, F.nombre(float(r.perte_AUC), 3))
                      for r in imp.itertuples()])
            st.caption("Perte d'AUC quand on mélange la variable (permutation, année de test), pour le modèle entier.")
with d2:
    with st.container(border=True):
        st.markdown(f"**Registre des versions** {C.source('courant.v_ml_registre')}", unsafe_allow_html=True)
        reg = m["registre"]
        if reg.empty:
            st.caption("Registre non publié.")
        else:
            noms = {"nom": "Modèle", "cas": "Cas", "version": "Version", "appris_le": "Appris le",
                    "periode_apprentissage": "Période d'apprentissage", "lignes_apprentissage": "Lignes",
                    "nb_variables": "Variables", "seuil": "Seuil", "role": "Rôle"}
            cols = [c for c in noms if c in reg.columns]
            vue = reg[cols].copy()
            if "cas" in vue:
                vue["cas"] = vue["cas"].map(francais)
            if "role" in vue:
                vue["role"] = vue["role"].map(francais)
            for c in ("appris_le", "periode_apprentissage"):
                if c in vue:
                    vue[c] = vue[c].map(dates_fr)
            for c in ("lignes_apprentissage", "nb_variables"):
                if c in vue:
                    vue[c] = vue[c].map(F.nombre)
            if "seuil" in vue:
                vue["seuil"] = vue["seuil"].map(lambda v: F.nombre(float(str(v).replace(",", ".")), 2)
                                                if pd.notna(v) and str(v).strip() else "–")
            st.dataframe(vue.rename(columns=noms), hide_index=True, width="stretch")

C.bandeau_limite(f"Évaluation : modèles appris sur 2023 à 2025, testés sur 2026 ({P.libelle()}). En production : "
                "réappris sur la période indiquée au registre. Les alertes de "
                "dérive sont suivies chaque nuit (contrôle D-10).")
