"""
Chaîne de nuit, en lecture seule : historique du job (msdb), journal des lots et contrôles (TuniShop_ADMIN).
Les boutons « Lancer maintenant » et « Désactiver la planification » restent désactivés à dessein.
Bloc « Alertes » : contrôles du dernier lot qui ne sont pas OK. Un contrôle bloquant en échec arrête la chaîne avant les
cubes.
"""
from __future__ import annotations

from datetime import datetime

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import config
from commun import format_fr as F
from commun import supervision as S
from commun.metier import alertes_controles, passages_job, statut_lot, valeur_controle

RAISON = "Désactivé à dessein : la chaîne ne se lance et ne se planifie que dans SQL Server Agent."
COULEUR = {"Réussi": "hausse", "Échec": "baisse", "Annulé": "baisse", "En cours": "neutre",
           "Nouvelle tentative": "orange", "Réussi avec avertissements": "orange", "Interrompu": "baisse"}

try:
    histo, etapes, jobs = S.job_historique(), S.job_etapes(), S.jobs()
    lots = S.lots(30)
except Exception as exc:                                   # msdb ou TuniShop_ADMIN injoignable
    C.entete("Chaîne de nuit")
    st.info(f"Historique de la chaîne illisible : {type(exc).__name__}. Vérifier l'accès en lecture à msdb "
            "et à TuniShop_ADMIN.")
    st.stop()

# contrôles du dernier lot (lecture séparée : l'écran reste lisible si elle échoue)
lot_ctrl = int(lots.iloc[0]["id_chargement"]) if len(lots) else None
try:
    controles = S.controles_lot(lot_ctrl) if lot_ctrl is not None else None
except Exception:
    controles = None

passages = passages_job(histo)
job = jobs[jobs["job"] == config.JOB_NUIT]
plan = job.iloc[0] if len(job) else None
heure = (f"{int(plan.active_start_time) // 10000} h" if plan is not None and pd.notna(plan.active_start_time) else "–")
etat_plan = ("planification active" if plan is not None and plan.planification_active == 1 else "planification inactive")

date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande")
C.entete("Chaîne de nuit", f"Job SQL Server Agent « {config.JOB_NUIT} » · {etat_plan}, chaque jour à {heure}"
         + (f" · données de la boutique au {F.date_fr(date_donnees)}" if date_donnees else ""),
         ["msdb (historique du job)", "TuniShop_ADMIN (lots)"])

# --- dernier passage
dernier = passages[0] if passages else None
with st.container(border=True):
    g, d1, d2 = st.columns([3, 1.2, 1], vertical_alignment="center")
    if dernier:
        ok = dernier["statut"] == "Réussi"
        g.markdown(f'<div style="font-size:1.25rem;font-weight:700;color:{"#1E7B45" if ok else "#B42318"}">'
                   f'{"✓ Dernier passage réussi" if ok else "✗ Dernier passage : " + dernier["statut"].lower()}</div>'
                   f'{F.date_heure_fr(dernier["debut"])} · {len(dernier["etapes"])} étapes · durée totale '
                   f'{F.duree(dernier["duree_s"])}', unsafe_allow_html=True)
    else:
        g.markdown("Aucun passage dans l'historique de SQL Server Agent.")
    with d1:
        C.bouton_action("Désactiver la planification", "cn_desactiver", raison=RAISON)
    with d2:
        C.bouton_action("Lancer maintenant", "cn_lancer", raison=RAISON)

# --- étapes du dernier passage
if dernier:
    with st.container(border=True):
        st.markdown(f"**Étapes du passage du {F.date_heure_fr(dernier['debut'])}**")
        defs = etapes.set_index("step_id") if len(etapes) else pd.DataFrame()
        total = sum(e["duree_s"] or 0 for e in dernier["etapes"]) or None
        lignes = []
        for e in dernier["etapes"]:
            dfn = defs.loc[e["step_id"]] if e["step_id"] in defs.index else None
            outil = "SSIS (dtexec)" if "SSIS" in e["nom"] else {"CmdExec": "Python (ligne de commande)", "TSQL": "T-SQL", "ANALYSISCOMMAND": "SSAS (XMLA)"}.get(
                str(dfn.subsystem) if dfn is not None else "", str(dfn.subsystem) if dfn is not None else "–")
            lignes.append({"N°": e["step_id"], "Étape": e["nom"], "Outil": outil, "Statut": e["statut"],
                           "Durée": F.duree(e["duree_s"]),
                           "Part": F.pct(e["duree_s"] / total if total and e["duree_s"] is not None else None),
                           "Journal": (dfn.output_file_name if dfn is not None and pd.notna(dfn.output_file_name) else "–")})
        st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
        if lignes and total:
            plus = max(dernier["etapes"], key=lambda e: e["duree_s"] or 0)
            C.note(f"À retenir : « {plus['nom']} » représente {F.pct((plus['duree_s'] or 0) / total, 0)} "
                   "de la durée des étapes.")

gauche, droite = st.columns([1.6, 1])
with gauche:
    with st.container(border=True):
        st.markdown("**Derniers passages**")
        st.dataframe(pd.DataFrame([{
            "Date": F.date_heure_fr(ps["debut"]),
            "Lancement": "Planifié" if "Schedule" in str(ps["message"]) else "Manuel",
            "Résultat": ps["statut"] if ps["statut"] != "Échec" else
            "Échec à l'étape " + next((str(e["step_id"]) for e in ps["etapes"] if e["statut"] == "Échec"), "?"),
            "Durée": F.duree(ps["duree_s"]),
        } for ps in passages[:15]]), hide_index=True, width="stretch")
with droite:
    with st.container(border=True):
        st.markdown("**Journaux**")
        st.caption("Un fichier par étape, sur le serveur :")
        for e in etapes.itertuples():
            st.code(e.output_file_name if pd.notna(e.output_file_name) else "–", language=None)
    with st.container(border=True):
        st.markdown(f"**Alertes** {C.source('audit.controle_resultat')}", unsafe_allow_html=True)
        if controles is None or lot_ctrl is None:
            C.note("Contrôles du dernier lot illisibles : vérifier l'accès en lecture à TuniShop_ADMIN.")
        elif controles.empty:
            C.note(f"Aucun contrôle enregistré sur le lot {lot_ctrl}.")
        else:
            alertes = alertes_controles(controles)
            if alertes.empty:
                st.markdown(f'<span style="color:#1E7B45;font-weight:600">✓ Aucune alerte</span> · lot {lot_ctrl} · '
                            f'{len(controles)} contrôles OK', unsafe_allow_html=True)
            for a in alertes.itertuples():
                couleur = "#B42318" if a.niveau == "Bloquant" else "#B54708"
                st.markdown(f'<div style="margin:.25rem 0"><span style="color:{couleur};font-weight:700">{a.niveau}</span> · '
                            f'<b>{a.code_controle}</b> {a.description} · mesuré {a.mesure} pour un seuil de {a.seuil_txt}</div>',
                            unsafe_allow_html=True)
            if (alertes["niveau"] == "Bloquant").any():
                C.note("Un contrôle bloquant en échec arrête la chaîne avant les cubes : ils gardent les données de la veille.")

# --- lots de chargement
maintenant = datetime.now()
with st.container(border=True):
    st.markdown(f"**Lots de chargement (journal d'audit)** {C.source('audit.v_supervision_lots')}",
                unsafe_allow_html=True)
    vue = lots.copy()
    vue["etat"] = [statut_lot(s, d, maintenant) for s, d in zip(vue["statut"], vue["date_debut"])]
    st.dataframe(pd.DataFrame({
        "Lot": vue["id_chargement"], "Déclencheur": vue["declencheur"],
        "Début": vue["date_debut"].map(F.date_heure_fr), "Durée": vue["duree_s"].map(F.duree),
        "État": vue["etat"], "Tâches": vue["nb_taches"], "Lignes DWH": vue["nb_lignes_dwh"].map(F.nombre),
        "Erreurs": vue["nb_erreurs"], "Contrôles KO": vue["nb_controles_ko"],
    }), hide_index=True, width="stretch")
    C.note("Un lot resté « en cours » depuis plus de 24 heures est affiché « Interrompu » : il n'a pas fini, "
           "mais aucune donnée n'est modifiée.")
    if controles is not None and not controles.empty:
        with st.expander(f"Contrôles du lot {lot_ctrl} ({len(controles)})"):
            st.dataframe(pd.DataFrame({
                "Code": controles["code_controle"], "Catégorie": controles["categorie"],
                "Contrôle": controles["description"], "Mesure": controles["valeur_mesuree"].map(valeur_controle),
                "Seuil": controles["seuil"].map(valeur_controle), "Résultat": controles["resultat"],
                "Bloquant": controles["bloquant"].map(lambda b: "oui" if b == 1 else "non"),
            }), hide_index=True, width="stretch")
