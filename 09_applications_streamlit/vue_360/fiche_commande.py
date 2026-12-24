"""
Fiche commande. Ouverte par ?id=CMD... depuis Commandes, la fiche client ou la recherche du haut.
Données : app.fn_commande_* et app.fn_transporteurs_region.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from commun import actions
from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import francais, habituel

commande_id = (st.query_params.get("id") or "").strip().upper()
if not commande_id:
    C.entete("Fiche commande", "Choisis une commande dans la liste, ou tape son numéro dans la recherche.")
    st.page_link("back_office/commandes.py", label="Commandes", icon=":material/arrow_back:")
    st.stop()

ent = donnees.fonction_id("fn_commande_entete", commande_id)
if ent.empty:
    C.entete(f"Commande {commande_id}")
    st.warning(f"Aucune commande {commande_id} dans le DWH (données de la dernière nuit).")
    st.stop()
c = ent.iloc[0]


def _risque_depart(x) -> str:
    """décile de churn du client à la date de la photo (courant.v_client_identite)."""
    try:
        r = donnees.lire("SELECT decile_risque FROM courant.v_client_identite WHERE client_id = ?",
                         (str(c.client_id),), base="ANALYTICS")
    except Exception:  # noqa: BLE001
        return "–"
    if r.empty or "decile_risque" not in r or pd.isna(r["decile_risque"].iloc[0]):
        return f"non noté au {P.date_fr()}"
    d = int(r["decile_risque"].iloc[0])
    return f"décile {d}{' (alerte)' if d <= 2 else ''} au {P.date_fr()}"


def _risque_retard(l) -> str:
    """risque prédit d'un colis en cours (courant.v_ml_scores_retard) ; les colis livrés n'ont pas de score."""
    try:
        r = donnees.lire("SELECT proba_retard, alerte_retard FROM courant.v_ml_scores_retard WHERE livraison_id = ?",
                         (str(l.livraison_id),), base="ANALYTICS")
    except Exception:  # noqa: BLE001
        return "–"
    if r.empty or "proba_retard" not in r:
        return "pas de score (colis non en cours à la photo)"
    alerte = int(r["alerte_retard"].iloc[0] or 0) == 1
    return f"{F.pct(float(r['proba_retard'].iloc[0]))}{' · alerte' if alerte else ''} ({P.date_fr()})"



@st.dialog("Prévenir le client")
def fenetre_prevenir():
    st.markdown(f"Commande **{commande_id}** · {c.nom_client}")
    texte = st.text_area("Message", value=f"Bonjour {c.nom_client}, votre commande {commande_id} est "
                         f"« {str(c.libelle_statut).lower()} ». Nous restons à votre disposition.", height=120)
    st.caption("Aucun e-mail n'est envoyé : le message est inscrit au journal des actions, avec votre nom.")
    if st.button("Inscrire le message au journal", type="primary", disabled=not texte.strip()):
        st.session_state["resultat_action"] = actions.prevenir_client(commande_id, texte)
        st.rerun()


st.caption(f"Commandes / {commande_id}")

MIN_LIVRAISONS_COMPARAISON = 30      # en dessous, un taux de retard ne dit rien (ex. 0 % sur 2 colis)
haut, droite = st.columns([1.4, 2.6], vertical_alignment="bottom")
with haut:
    C.entete(f"Commande {commande_id}",
             f"Passée le {F.date_fr(c.date_commande)} par {c.nom_client} · {F.nombre(c.nb_articles)} articles · "
             f"{F.montant(c.montant_total_ttc, 3)}")
with droite:
    d0, d4, d1, d2, d3 = st.columns([0.9, 1.1, 1.1, 1.4, 1.1], vertical_alignment="center")
    d0.markdown(C.pastille(c.libelle_statut), unsafe_allow_html=True)
    with d4:
        C.bouton_action("Agir", "fc_agir", fenetre=lambda: W.fenetre_commande(commande_id), type="primary",
                        help_ok="Expédier, livrer, retours, remboursements… selon l'état réel dans la base des actions")
    with d1:
        C.bouton_action("Prévenir le client", "fc_prevenir", fenetre=fenetre_prevenir, droit="agir_ventes")
    with d2:
        C.bouton_action("Changer de transporteur", "fc_transporteur",
                        fenetre=lambda: W.fenetre_transporteur([commande_id]), droit="agir_logistique")
    with d3:
        C.bouton_action("Imprimer le bon", "fc_imprimer", fenetre=lambda: W.fenetre_bons([commande_id]),
                        droit="agir_logistique")

gauche, cote = st.columns([1.9, 1])

# --- articles
with gauche:
    with st.container(border=True):
        st.markdown("**Articles**")
        lignes = donnees.fonction_id("fn_commande_lignes", commande_id)
        date_stock = F.date_fr(lignes["date_stock"].iloc[0]) if len(lignes) else "–"
        st.dataframe(pd.DataFrame({
            "Produit": lignes["nom_produit"] + " · " + lignes["produit_id"],
            "Catégorie": lignes["categorie"],
            "Qté": lignes["quantite"],
            "Prix unitaire": lignes["prix_unitaire_ttc"].map(lambda x: F.montant(x, 3)),
            "Total": lignes["montant_ttc"].map(lambda x: F.montant(x, 3)),
            f"Stock au {date_stock}": lignes["stock"].map(F.nombre),
        }), hide_index=True, width="stretch")
        totaux = [("Sous-total", c.sous_total_ttc), ("Remise coupon", c.remise_coupon_ttc),
                  ("Frais de livraison", c.frais_livraison_ttc), ("Total TTC", c.montant_total_ttc)]
        if c.montant_rembourse_ttc and float(c.montant_rembourse_ttc) > 0:
            totaux.append(("Remboursé", c.montant_rembourse_ttc))
        st.markdown("".join(
            f'<div style="display:flex;justify-content:flex-end;gap:2rem;margin:.15rem 0">'
            f'<span style="color:#52606D">{lib}</span><span style="min-width:9rem;text-align:right">'
            f'{"<b>" if lib == "Total TTC" else ""}{F.montant(v, 3)}{"</b>" if lib == "Total TTC" else ""}</span></div>'
            for lib, v in totaux), unsafe_allow_html=True)

# --- historique : événements réels (2026) ou dates de la commande (avant 2026)
livraisons = donnees.fonction_id("fn_commande_livraisons", commande_id)
evenements = donnees.fonction_id("fn_commande_evenements", commande_id)
with gauche:
    with st.container(border=True):
        st.markdown("**Historique**")
        etapes = []
        if len(evenements):
            for e in evenements.sort_values("horodatage", kind="stable").itertuples():
                detail = f" · {e.code_erreur}" if isinstance(e.code_erreur, str) and e.code_erreur else ""
                etapes.append((F.date_heure_fr(e.horodatage), f"{e.libelle_type_evenement}{detail}", "#1E7B45"))
            source = "événements de la boutique (fact_evenements)"
        else:
            etapes.append((F.date_fr(c.date_commande), f"Commande passée ({c.canal})", "#1E7B45"))
            source = "dates de la commande (pas d'événements avant 2026)"
        for col in ("date_expedition", "date_livraison"):      # date technique 02/01/1900 = pas encore de date
            if col in livraisons:
                livraisons[col] = livraisons[col].map(
                    lambda d: pd.NaT if d is None or pd.isna(d) or pd.Timestamp(d).year <= 1900 else d)
        for l in livraisons.itertuples():
            if pd.notna(l.date_expedition):
                etapes.append((F.date_fr(l.date_expedition), f"Expédiée · {l.nom_transporteur} · {l.livraison_id}", "#1E7B45"))
            if pd.notna(l.date_livraison):
                couleur = "#B42318" if (l.retard_j or 0) > 0 else "#1E7B45"
                retard = f" · {F.nombre(l.retard_j)} j de retard" if (l.retard_j or 0) > 0 else " · à temps"
                etapes.append((F.date_fr(l.date_livraison), f"Livrée{retard}", couleur))
            elif pd.notna(l.date_prevue):
                etapes.append((F.date_fr(l.date_prevue), f"Livraison prévue ({francais(l.statut_livraison).lower()})", "#8D99A6"))
        st.markdown("".join(
            f'<div style="display:flex;gap:.8rem;margin:.35rem 0"><span style="color:{coul};font-size:1.1rem">●</span>'
            f'<div><b>{html.escape(txt)}</b><br><span style="color:#52606D">{date}</span></div></div>'
            for date, txt, coul in etapes), unsafe_allow_html=True)
        st.markdown(C.source(source), unsafe_allow_html=True)

# --- demandes au service client : lues dans la base des actions
with gauche:
    W.bloc_demandes("fc_dem", commande_id=commande_id, client_fiche=str(c.client_id))

# --- 360 de la commande : retours de la commande et lien vers le client
with gauche:
    with st.container(border=True):
        st.markdown(f"**Retours et remboursements** {C.source('app.v_client_remboursements (TuniShop_ANALYTICS)')}",
                    unsafe_allow_html=True)
        try:
            rmb = donnees.lire("SELECT remboursement_id, nom_produit, date_demande, libelle_motif, responsabilite, statut, "
                               "quantite, montant_rembourse_ttc FROM app.v_client_remboursements WHERE commande_id = ?",
                               (commande_id,), base="ANALYTICS")
        except Exception as exc:
            rmb = None
            st.caption(f"Lecture impossible ({type(exc).__name__}).")
        if rmb is not None and rmb.empty:
            st.caption("Aucun retour ni remboursement sur cette commande.")
        elif rmb is not None:
            st.dataframe(pd.DataFrame({
                "Remboursement": rmb["remboursement_id"], "Date": rmb["date_demande"].map(F.date_fr),
                "Produit": rmb["nom_produit"], "Motif": rmb["libelle_motif"],
                "Responsabilité": rmb["responsabilite"].fillna("–"), "Statut": rmb["statut"].map(francais),
                "Qté": rmb["quantite"], "Remboursé": rmb["montant_rembourse_ttc"].map(lambda v: F.montant(v, 3))}),
                hide_index=True, width="stretch")
        st.page_link("vue_360/fiche_client.py", label=f"Vue 360 de {c.nom_client}",
                     query_params={"id": str(c.client_id)}, icon=":material/person:")

# --- client
with cote:
    with st.container(border=True):
        cl = donnees.fonction_id("fn_client_entete", c.client_id)
        cmd_client = donnees.fonction_id("fn_client_commandes", c.client_id)
        st.markdown("**Client**")
        st.markdown(f"### {c.nom_client}\n{c.client_id} · {str(c.type_client).capitalize()} · {c.ville}")
        if len(cl):
            x = cl.iloc[0]
            mode, n, tot = habituel(cmd_client["mode_paiement"])
            infos = [("Segment RFM (dernière photo)", x.segment_rfm or "–"),
                     ("Commandes", F.nombre(x.commandes)),
                     ("CA reconnu", F.montant(x.ca_reconnu_ttc, 3)),
                     ("Risque de départ", _risque_depart(x)),
                     ("Paiement habituel", f"{mode} ({n} sur {tot})" if mode else "–")]
            st.markdown("".join(f'<div style="display:flex;justify-content:space-between;margin:.2rem 0">'
                                f'<span style="color:#52606D">{html.escape(a)}</span><span>{html.escape(str(b))}</span></div>'
                                for a, b in infos), unsafe_allow_html=True)
        C.lien_fiche("Fiche client", "fiche_client", c.client_id)

# --- livraison
with cote:
    with st.container(border=True):
        st.markdown("**Livraison**")
        if livraisons.empty:
            st.caption("Pas de livraison pour cette commande.")
        else:
            l = livraisons.sort_values("date_expedition", kind="stable").iloc[-1]
            infos = [("Transporteur", l.nom_transporteur), ("N° de livraison", l.livraison_id),
                     ("Région", l.region or "–"), ("Statut", francais(l.statut_livraison)),
                     ("Expédiée le", F.date_fr(l.date_expedition) if pd.notna(l.date_expedition) else "non expédié"), ("Prévue le", F.date_fr(l.date_prevue)),
                     ("Livrée le", F.date_fr(l.date_livraison) if pd.notna(l.date_livraison) else "–"), ("Risque de retard", _risque_retard(l))]
            st.markdown("".join(f'<div style="display:flex;justify-content:space-between;margin:.2rem 0">'
                                f'<span style="color:#52606D">{html.escape(a)}</span><span>{html.escape(str(b))}</span></div>'
                                for a, b in infos), unsafe_allow_html=True)
            if isinstance(l.nom_transporteur, str) and l.nom_transporteur:
                C.lien_fiche(f"Fiche {l.nom_transporteur}", "fiche_transporteur", l.nom_transporteur)
            if l.region and pd.notna(l.annee_expedition):
                tr = donnees.lire("SELECT * FROM app.fn_transporteurs_region(?, ?)", (l.region, int(l.annee_expedition)))
                tr = tr.dropna(subset=["taux_retard"])
                if len(tr) and l.nom_transporteur in set(tr["nom_transporteur"]):
                    le_sien = tr.loc[tr["nom_transporteur"] == l.nom_transporteur].iloc[0]
                    # comparaison seulement avec un transporteur qui a assez de livraisons dans la région
                    fiables = tr[tr["livrees"].fillna(0) >= MIN_LIVRAISONS_COMPARAISON]
                    meilleur = (fiables if len(fiables) else tr.loc[tr["nom_transporteur"] == l.nom_transporteur]) \
                        .sort_values("taux_retard", kind="stable").iloc[0]
                    texte = (f"{l.nom_transporteur} : {F.pct(le_sien.taux_retard)} de retards en "
                             f"{int(l.annee_expedition)} dans la région {l.region} "
                             f"({F.nombre(le_sien.livrees)} colis livrés).")
                    if meilleur.nom_transporteur != l.nom_transporteur:
                        texte += (f" {meilleur.nom_transporteur} : {F.pct(meilleur.taux_retard)} "
                                  f"({F.nombre(meilleur.livrees)} colis livrés).")
                    couleur = "rouge" if float(le_sien.taux_retard) > float(meilleur.taux_retard) + 0.05 else "bleu"
                    C.ligne_a_traiter("", texte, couleur)
            st.markdown(C.source("app.fn_commande_livraisons · app.fn_transporteurs_region"), unsafe_allow_html=True)

# --- paiement
with cote:
    with st.container(border=True):
        st.markdown("**Paiement**")
        pay = donnees.fonction_id("fn_commande_paiements", commande_id).sort_values("num_tentative", kind="stable")
        dernier = pay.iloc[-1] if len(pay) else None
        statut = (dernier.statut_paiement if dernier is not None else
                  {"annulee": "rien à encaisser (annulée)", "livraison_echouee": "non encaissé (livraison échouée)"}
                  .get(str(c.statut_commande), "à encaisser" if "livraison" in str(c.mode_paiement).lower() else "–"))
        infos = [("Mode", c.mode_paiement), ("Statut", statut),
                 ("Tentatives", F.nombre(len(pay)) if len(pay) else "–"),
                 ("Montant", F.montant(c.montant_total_ttc, 3)), ("Canal", c.canal)]
        st.markdown("".join(f'<div style="display:flex;justify-content:space-between;margin:.2rem 0">'
                            f'<span style="color:#52606D">{html.escape(a)}</span><span>{html.escape(str(b))}</span></div>'
                            for a, b in infos), unsafe_allow_html=True)
