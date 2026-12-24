"""
Fiche client 360, en 5 onglets. Ouverte par ?id=CLI...
Données : app.fn_client_* et bi.v_fact_evenements (TuniShop_DWH), app.v_client_* (TuniShop_ANALYTICS).
Modèles : dernière photo des vues courant, toujours à côté du comportement réel (churn360.py).
Masquage : ni e-mail, ni téléphone, ni rue, ni donnée bancaire.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from commun import churn360
from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import (debut_version, fraction, habituel, jours_depuis, libelle, texte_lisible,
                    variable_modele)

client_id = (st.query_params.get("id") or "").strip().upper()
if not client_id:
    C.entete("Fiche client", "Choisis un client dans la liste, ou tape son nom dans la recherche.")
    st.page_link("back_office/clients.py", label="Clients", icon=":material/arrow_back:")
    st.stop()

ent = donnees.fonction_id("fn_client_entete", client_id)
if ent.empty:
    C.entete(f"Client {client_id}")
    st.warning(f"Aucun client {client_id} dans le DWH (données de la dernière nuit).")
    st.stop()
x = ent.iloc[0]
p = st.session_state.get("periode")
etat = st.session_state.get("etat_donnees") or {}
date_donnees = etat.get("date_derniere_commande")


def lire(fonction, *args, **kwargs):
    """Une zone qui ne se lit pas n'empêche pas les autres de s'afficher (bases DWH et ANALYTICS)."""
    try:
        return fonction(*args, **kwargs), None
    except Exception as exc:
        return None, type(exc).__name__


def analytics(requete: str) -> pd.DataFrame:
    return donnees.lire(requete, (client_id,), base="ANALYTICS")


def lignes_infos(infos: list[tuple[str, str]]) -> None:
    st.markdown("".join(f'<div style="display:flex;justify-content:space-between;gap:1rem;margin:.2rem 0">'
                        f'<span style="color:#52606D">{html.escape(a)}</span><span style="text-align:right">'
                        f'{html.escape(str(b))}</span></div>' for a, b in infos), unsafe_allow_html=True)


commandes = donnees.fonction_id("fn_client_commandes", client_id).sort_values("date_commande", ascending=False, kind="stable")
produits = donnees.fonction_id("fn_client_produits", client_id).sort_values("dernier_achat", ascending=False, kind="stable")
exp = donnees.fonction_id("fn_client_experience", client_id).iloc[0]
avis = donnees.fonction_id("fn_client_avis", client_id).sort_values("date_avis", ascending=False, kind="stable")
versions = donnees.fonction_id("fn_client_versions", client_id).sort_values("date_debut_validite", kind="stable")
parcours = donnees.fonction_id("fn_client_parcours_rfm", client_id).sort_values("date_observation", kind="stable")
score, err_score = lire(churn360.client, client_id)
revenu = churn360.revenu_depuis(x.derniere_commande)

# ================================================================ en-tête
st.caption(f"Clients / {client_id}")
haut, droite = st.columns([2.2, 1.8], vertical_alignment="bottom")
with haut:
    C.entete(x.nom_complet, f"{client_id} · {str(x.type_client).capitalize()} · {x.ville} · client depuis le "
                            f"{F.date_fr(x.date_inscription)} · e-mail et téléphone masqués")
    pastilles = []
    if isinstance(x.segment_rfm, str):
        pastilles.append(C.pastille(f"{x.segment_rfm} (RFM)", "neutre"))
    if score and int(score["decile_risque"]) <= 2:
        pastilles.append(C.pastille("Revenu depuis la photo" if revenu else "À risque (photo du " + P.date_fr() + ")",
                                    "hausse" if revenu else "baisse"))
    if isinstance(x.groupe, str):
        pastilles.append(C.pastille(x.groupe, "neutre"))
    if pastilles:
        st.markdown(" ".join(pastilles), unsafe_allow_html=True)
with droite:
    b1, b2, b3 = st.columns([1.3, 0.8, 1.2], vertical_alignment="center")
    with b1:
        C.bouton_action("Lancer la reconquête", "fcl_reconquete", droit="agir_marketing", type="primary",
                        fenetre=lambda: W.fenetre_note(f"Reconquête du client {client_id}", "agir_marketing",
                                                       "offre_fidelite", "client", client_id,
                                                       "Bonjour, vous nous manquez : -10 % sur votre prochaine "
                                                       "commande."),
                        help_ok="Offre inscrite au journal ; rien n'est envoyé au client.")
    with b2:
        C.bouton_action("Écrire", "fcl_message", droit="agir_ventes",
                        fenetre=lambda: W.fenetre_note(f"Message au client {client_id}", "agir_ventes",
                                                       "message_client", "client", client_id, "Bonjour, "),
                        help_ok="Message inscrit au journal ; rien n'est envoyé au client.")
    with b3:
        st.page_link("back_office/clients.py", label="Retour aux clients", icon=":material/arrow_back:")

# --- cartes
reconnues = commandes[commandes["est_ca_reconnu"] == 1]
def panier_annee(annee):
    sel = reconnues[pd.to_datetime(reconnues["date_commande"]).dt.year == annee]
    return float(sel["montant_total_ttc"].astype(float).mean()) if len(sel) else None
annee = p.annee if p else (date_donnees.year if date_donnees else None)
pa, pa1 = (panier_annee(annee), panier_annee(annee - 1)) if annee else (None, None)
sans = jours_depuis(x.derniere_commande, date_donnees) if date_donnees else None
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("CA reconnu TTC", F.montant(x.ca_reconnu_ttc, 3), None, "neutre", "toutes années")
with cartes[1]:
    C.carte_kpi("Commandes", F.nombre(x.commandes), None, "neutre", f"{F.nombre(x.commandes_reconnues)} reconnues")
with cartes[2]:
    C.carte_kpi("Sans commande depuis", f"{F.nombre(sans)} jours" if sans is not None else "–", None, "neutre",
                f"au {F.date_fr(date_donnees)}" if date_donnees else "")
with cartes[3]:
    C.carte_kpi(f"Panier moyen {annee}", F.montant(pa, 2), None, "neutre", f"{F.montant(pa1, 2)} en {annee - 1}" if annee else "")
with cartes[4]:
    if score:
        C.carte_kpi("Risque de départ", F.pct(float(score["proba_churn"])), None,
                    "hausse" if revenu else "baisse",
                    f"décile {int(score['decile_risque'])} au {P.date_fr()} · "
                    + ("a commandé depuis" if revenu else "aucune commande depuis"))
    else:
        C.carte_kpi("Risque de départ", "–", None, "neutre", f"client non noté au {P.date_fr()}")
st.write("")

onglets = st.tabs(["Vue d'ensemble", "Transactions, paiements et livraisons", "Interactions et réclamations",
                   "Comportement, RFM et segmentation", "Prédictions et recommandations"])

# ================================================================ 1. vue d'ensemble
with onglets[0]:
    gauche, droite = st.columns([1, 1.6])
    with gauche:
        with st.container(border=True):
            st.markdown("**Profil**")
            app_hab, n_app, tot_app = habituel(commandes["canal"])
            pay_hab, n_pay, tot_pay = habituel(commandes["mode_paiement"])
            lignes_infos([("Type", str(x.type_client).capitalize()), ("Ville", x.ville), ("Gouvernorat", x.gouvernorat),
                          ("Inscrit le", F.date_fr(x.date_inscription)),
                          ("Canal d'inscription", libelle(x.canal_inscription)),
                          ("Segment de fidélité", libelle(x.segment_fidelite)),
                          ("Dernière commande", F.date_fr(x.derniere_commande)),
                          ("Canal habituel", f"{app_hab} ({n_app} sur {tot_app})" if app_hab else "–"),
                          ("Paiement habituel", f"{pay_hab} ({n_pay} sur {tot_pay})" if pay_hab else "–"),
                          ("E-mail, téléphone, rue", "masqués")])
            st.markdown(C.source("app.fn_client_entete · app.fn_client_commandes"), unsafe_allow_html=True)
        with st.container(border=True):
            st.markdown("**Historique de résidence (SCD de type 2)**")
            st.dataframe(pd.DataFrame({
                "Du": versions["date_debut_validite"].map(lambda d: F.date_fr(debut_version(d, x.date_inscription))),
                "Au": versions["date_fin_validite"].map(lambda d: "aujourd'hui" if pd.isna(d) or str(d).startswith("9999")
                                                        else F.date_fr(d)),
                "Gouvernorat": versions["gouvernorat"], "Ville": versions["ville"],
                "Fidélité": versions["segment_fidelite"].map(libelle),
            }), hide_index=True, width="stretch")
            st.markdown(C.source("app.fn_client_versions (bi.v_dim_client)"), unsafe_allow_html=True)
    with droite:
        with st.container(border=True):
            st.markdown("**Action recommandée**")
            if score and isinstance(score.get("action_recommandee"), str):
                st.markdown(f"Segment **{score.get('segment_rfm') or '–'}** : {score['action_recommandee']}")
                if revenu:
                    st.caption(f"Le client a commandé le {F.date_fr(x.derniere_commande)}, après la photo : l'action "
                               "vient du segment à la date de la photo.")
            else:
                st.caption("Pas d'action recommandée pour ce client.")
            C.bandeau_photo()
        with st.container(border=True):
            st.markdown("**Dernières commandes**")
            der = commandes.head(5)
            C.tableau_cliquable(pd.DataFrame({
                "Commande": der["commande_id"], "Date": der["date_commande"].map(F.date_fr),
                "Statut": der["libelle_statut"], "Montant": der["montant_total_ttc"].map(lambda v: F.montant(v, 3))}),
                list(der["commande_id"]), "fiche_commande", "fcl_dernieres")
            st.caption("Toutes les commandes : onglet « Transactions ». Retours, avis et demandes : « Interactions ».")

# ================================================================ 2. transactions
with onglets[1]:
    an, err_an = lire(analytics, "SELECT * FROM app.v_client_annee WHERE client_id = ? ORDER BY annee")
    hab, err_hab = lire(analytics, "SELECT dimension, valeur, nb_commandes, montant_ttc FROM app.v_client_habitudes "
                                   "WHERE client_id = ?")
    gauche, droite = st.columns([1.5, 1])
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Par année** {C.source('app.v_client_annee (TuniShop_ANALYTICS)')}", unsafe_allow_html=True)
            if err_an or an is None or an.empty:
                st.caption(f"Lecture impossible ({err_an})." if err_an else "Aucune commande.")
            else:
                st.dataframe(pd.DataFrame({
                    "Année": an["annee"].astype(int).astype(str),
                    "Commandes": an["nb_commandes"].map(F.nombre),
                    "Reconnues": an["nb_commandes_reconnues"].map(F.nombre),
                    "CA reconnu": an["ca_reconnu_ttc"].map(lambda v: F.montant(v, 3)),
                    "Panier moyen": an["panier_moyen_ttc"].map(lambda v: F.montant(v, 2)),
                    "Taux de retour": an["taux_retour"].map(F.pct),
                    "Avis": an["nb_avis"].map(F.nombre)}), hide_index=True, width="stretch")
                if date_donnees:
                    st.caption(f"{date_donnees.year} : jusqu'au {F.date_fr(date_donnees)}.")
    with droite:
        with st.container(border=True):
            st.markdown("**Dépenses par catégorie (lignes produits)**")
            cat = hab[hab["dimension"] == "catégorie"].sort_values("montant_ttc", ascending=False, kind="stable") if hab is not None else None
            if cat is None or cat.empty:
                st.caption("Aucune dépense reconnue." if err_hab is None else f"Lecture impossible ({err_hab}).")
            else:
                maxi = float(cat["montant_ttc"].astype(float).max()) or 1.0
                C.barres([(str(r.valeur), float(r.montant_ttc) / maxi, F.montant(r.montant_ttc))
                          for r in cat.itertuples()])
                # rapprochement avec le CA reconnu
                tot, _ = lire(donnees.lire, "SELECT SUM(f.frais_livraison_ttc) AS frais, SUM(f.remise_coupon_ttc) AS remises, "
                              "SUM(f.montant_total_ttc) AS total FROM bi.v_fact_commandes AS f "
                              "JOIN bi.v_dim_client AS d ON d.client_sk = f.client_sk "
                              "WHERE d.client_id = ? AND f.est_ca_reconnu = 1", (client_id,))
                lignes_ttc = float(cat["montant_ttc"].astype(float).sum())
                if tot is not None and len(tot) and pd.notna(tot.iloc[0]["total"]):
                    frais, remises, total = (float(tot.iloc[0][k] or 0) for k in ("frais", "remises", "total"))
                    reste = total - (lignes_ttc + frais - remises)
                    st.caption(f"Lignes produits {F.montant(lignes_ttc, 3)} + frais de livraison {F.montant(frais, 3)} "
                               f"− remises {F.montant(remises, 3)} = CA reconnu {F.montant(total, 3)}"
                               + (f" (reste {F.montant(reste, 3)} non expliqué)." if abs(reste) >= 0.001 else "."))
    with st.container(border=True):
        st.markdown(f"**Historique des commandes · {F.nombre(len(commandes))}**")
        C.tableau_cliquable(pd.DataFrame({
            "Commande": commandes["commande_id"], "Date": commandes["date_commande"].map(F.date_fr),
            "Statut": commandes["libelle_statut"], "Canal": commandes["canal"],
            "Paiement": commandes["mode_paiement"], "Transporteur": commandes["transporteur"].fillna("–"),
            "Montant": commandes["montant_total_ttc"].map(lambda v: F.montant(v, 3))}),
            list(commandes["commande_id"]), "fiche_commande", "fcl_commandes",
            hauteur=min(420, 38 + 35 * max(1, len(commandes))))
    g2, d2 = st.columns(2)
    with g2:
        with st.container(border=True):
            st.markdown("**Paiements et livraisons**")
            e = st.columns(4)
            for col, (lib, val) in zip(e, [("Livrées", exp.livrees), ("En retard", exp.en_retard),
                                           ("Remboursements", exp.remboursements),
                                           ("Paiements échoués", exp.paiements_echoues)]):
                with col:
                    C.carte_kpi(lib, F.nombre(val or 0))
            st.markdown(C.source("app.fn_client_experience"), unsafe_allow_html=True)
    with d2:
        with st.container(border=True):
            st.markdown("**Produits achetés (commandes reconnues)**")
            st.dataframe(pd.DataFrame({
                "Produit": produits["nom_produit"] + " · " + produits["produit_id"],
                "Catégorie": produits["categorie"], "Qté": produits["quantite"],
                "Montant": produits["montant_ttc"].map(lambda v: F.montant(v, 3)),
                "Dernier achat": produits["dernier_achat"].map(F.date_fr)}), hide_index=True, width="stretch",
                height=min(320, 38 + 35 * max(1, len(produits))))

# ================================================================ 3. interactions
with onglets[2]:
    rmb, err_rmb = lire(analytics, "SELECT remboursement_id, commande_id, nom_produit, date_demande, libelle_motif, "
                                   "statut, montant_rembourse_ttc FROM app.v_client_remboursements WHERE client_id = ?")
    evt, err_evt = lire(donnees.lire,
        "SELECT e.horodatage, t.type_evenement, t.libelle_type_evenement, e.commande_id, e.code_erreur "
        "FROM bi.v_fact_evenements AS e JOIN bi.v_dim_type_evenement AS t ON t.type_evenement_sk = e.type_evenement_sk "
        "JOIN bi.v_dim_client AS c ON c.client_sk = e.client_sk WHERE c.client_id = ? "
        "AND t.type_evenement IN ('paiement_refuse', 'commande_annulee', 'demande_client')", (client_id,))
    frise = [(pd.Timestamp(r.date_commande), "Commande", f"{r.commande_id} · {r.libelle_statut} · "
              f"{F.montant(r.montant_total_ttc, 3)}", r.commande_id) for r in commandes.itertuples()]
    if rmb is not None:
        frise += [(pd.Timestamp(r.date_demande), "Retour", f"{r.nom_produit} · {texte_lisible(r.libelle_motif)} · {texte_lisible(r.statut)}",
                   r.commande_id) for r in rmb.itertuples()]
    frise += [(pd.Timestamp(r.date_avis), "Avis", f"{int(r.note)}/5 · {r.nom_produit or ''}", r.commande_id)
              for r in avis.itertuples()]
    if evt is not None:
        frise += [(pd.Timestamp(r.horodatage), str(r.libelle_type_evenement),
                   (f"code {r.code_erreur}" if isinstance(r.code_erreur, str) and r.code_erreur else ""), r.commande_id)
                  for r in evt.itertuples()]
    frise.sort(key=lambda t: t[0], reverse=True)
    gauche, droite = st.columns([1.6, 1])
    with gauche:
        with st.container(border=True):
            types = ["Tout", "Commande", "Retour", "Avis"] + sorted({t[1] for t in frise} - {"Commande", "Retour", "Avis"})
            choix = st.segmented_control("Type", types, default="Tout", key="fcl_frise", label_visibility="collapsed") or "Tout"
            vue = [t for t in frise if choix == "Tout" or t[1] == choix]
            st.markdown(f"**Frise des interactions · {F.nombre(len(vue))}**")
            couleur = {"Commande": "#1E7B45", "Retour": "#B35C00", "Avis": "#1F7A8C"}
            st.markdown("".join(
                f'<div style="display:flex;gap:.8rem;margin:.3rem 0"><span style="color:{couleur.get(k, "#B42318")}">●</span>'
                f'<div><b>{html.escape(k)}</b>{" · " + html.escape(txt) if txt else ""}<br><span style="color:#52606D;font-size:.85rem">'
                f'{F.date_fr(d)}{" · " + html.escape(str(cid)) if isinstance(cid, str) and cid else ""}</span></div></div>'
                for d, k, txt, cid in vue[:60]), unsafe_allow_html=True)
            if len(vue) > 60:
                st.caption(f"60 interactions affichées sur {len(vue)}.")
            st.caption("Commandes, retours et avis : toutes années. Paiements refusés, annulations et demandes au service "
                       "client : événements de la boutique, depuis 2026. Aucun appel ni e-mail n'est enregistré.")
            st.markdown(C.source("app.fn_client_* · app.v_client_remboursements · bi.v_fact_evenements"),
                        unsafe_allow_html=True)
    with droite:
        with st.container(border=True):
            st.markdown("**Réclamations et retours**")
            if rmb is None or rmb.empty:
                st.caption("Aucun retour." if err_rmb is None else f"Lecture impossible ({err_rmb}).")
            else:
                tri = rmb.assign(_d=pd.to_datetime(rmb["date_demande"])).sort_values("_d", ascending=False, kind="stable")
                st.dataframe(pd.DataFrame({
                    "Date": tri["date_demande"].map(F.date_fr), "Produit": tri["nom_produit"],
                    "Motif": tri["libelle_motif"].map(texte_lisible),
                    "Remboursé": tri["montant_rembourse_ttc"].map(lambda v: F.montant(v, 3))}),
                    hide_index=True, width="stretch",
                    column_config={"Date": st.column_config.TextColumn(width=72),
                                   "Produit": st.column_config.TextColumn(width=88),
                                   "Motif": st.column_config.TextColumn(width=112),
                                   "Remboursé": st.column_config.TextColumn(width=80)})
        with st.container(border=True):
            st.markdown("**Avis laissés**")
            if avis.empty:
                st.caption("Aucun avis.")
            else:
                a = avis.iloc[0]
                texte = f"« {a.commentaire} »" if isinstance(a.commentaire, str) and a.commentaire.strip() else "(sans commentaire)"
                st.markdown(f"{F.nombre(len(avis))} avis · note moyenne "
                            f"{F.nombre(float(avis['note'].astype(float).mean()), 1)} / 5  \n"
                            f"Dernier, le {F.date_fr(a.date_avis)} ({int(a.note)}/5) : {html.escape(texte)}",
                            unsafe_allow_html=True)
    W.bloc_demandes("fcl_dem", client_id=client_id)

# ================================================================ 4. comportement
with onglets[3]:
    gauche, droite = st.columns(2)
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Parcours RFM** {C.source(f'courant.v_dm_clients · photos trimestrielles, la dernière au {P.date_rfm_fr()}')}",
                        unsafe_allow_html=True)
            if parcours.empty:
                st.caption("Pas de photo RFM pour ce client.")
            else:
                st.markdown(" → ".join(f"{html.escape(str(r.segment_rfm))} <small style='color:#7B8794'>"
                                       f"{pd.Timestamp(r.date_observation):%m/%Y}</small>"
                                       for r in parcours.itertuples()), unsafe_allow_html=True)
                st.caption("Photos RFM trimestrielles, plus la photo du jour. Pas de photo au 31/12/2025 ni au 30/09/2026 : "
                           "l'horizon de 90 jours du churn déborderait sur le test 2026 ou après la photo.")
            C.bandeau_photo(P.date_rfm_fr())
        with st.container(border=True):
            st.markdown("**Segmentation K-means**")
            if isinstance(x.groupe, str):
                prof, _ = lire(donnees.lire, "SELECT cluster, clients, part_clients FROM courant.v_dm02_profil_clusters",
                               base="ANALYTICS")
                ligne = prof[prof["cluster"] == x.groupe] if prof is not None else pd.DataFrame()
                st.markdown(f"Groupe **{x.groupe}**"
                            + (f" : {F.nombre(int(ligne.iloc[0]['clients']))} clients, "
                               f"{F.pct(fraction(ligne.iloc[0]['part_clients']))} de la base notée."
                               if not ligne.empty else "."))
            else:
                st.caption("Client sans groupe K-means (inscrit après la photo ou trop peu de commandes).")
            C.bandeau_photo()
    with droite:
        with st.container(border=True):
            st.markdown(f"**Appareils, canaux et paiements** {C.source('app.v_client_habitudes')}", unsafe_allow_html=True)
            hab2, err2 = lire(analytics, "SELECT dimension, valeur, nb_commandes FROM app.v_client_habitudes "
                                         "WHERE client_id = ?")
            if hab2 is None or hab2.empty:
                st.caption("Aucune habitude." if err2 is None else f"Lecture impossible ({err2}).")
            else:
                for dim in ("appareil", "canal", "mode de paiement", "transporteur"):
                    sous = hab2[hab2["dimension"] == dim].sort_values("nb_commandes", ascending=False, kind="stable")
                    if sous.empty:
                        continue
                    tot = float(sous["nb_commandes"].sum()) or 1.0
                    st.markdown(f"*{dim.capitalize()}*")
                    lignes = [(str(r.valeur), float(r.nb_commandes)) for r in sous.head(4).itertuples()]
                    reste = float(sous["nb_commandes"].iloc[4:].sum())
                    if reste:
                        lignes.append((f"Autres ({len(sous) - 4})", reste))
                    C.barres([(lib, n / tot, f"{F.pct(n / tot)} · {F.nombre(n)}") for lib, n in lignes])
        with st.container(border=True):
            st.markdown("**Rythme d'achat (réel, commandes reconnues)**")
            dates = pd.to_datetime(reconnues["date_commande"]).sort_values(kind="stable")
            if len(dates) < 2:
                st.caption("Moins de deux commandes reconnues : pas de rythme.")
            else:
                ecarts = dates.diff().dropna().dt.days
                r1, r2, r3 = st.columns(3)
                with r1:
                    C.carte_kpi("Intervalle moyen", f"{F.nombre(float(ecarts.mean()))} j")
                with r2:
                    C.carte_kpi("Intervalle médian", f"{F.nombre(float(ecarts.median()))} j")
                with r3:
                    C.carte_kpi("Sans commande depuis", f"{F.nombre(sans)} j" if sans is not None else "–")
                if sans is not None and sans > 2 * float(ecarts.median()):
                    st.caption("Plus de deux fois l'intervalle habituel sans commande : un signal de départ, "
                               "calculé sur les dates réelles.")

# ================================================================ 5. prédictions
with onglets[4]:
    gauche, droite = st.columns(2)
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Risque de départ** {C.source('courant.v_client_identite (courant.v_ml_scores_churn)')}",
                        unsafe_allow_html=True)
            if err_score:
                st.caption(f"Score illisible ({err_score}).")
            elif not score:
                st.caption(f"Client non noté au {P.date_fr()} (inscrit après, ou sans commande avant).")
            else:
                lignes_infos([("Probabilité de départ", F.pct(float(score["proba_churn"]))),
                              ("Décile de risque", f"{int(score['decile_risque'])} sur 10 (1 = le plus à risque)"),
                              ("Alerte (déciles 1 et 2)", "oui" if int(score["decile_risque"]) <= 2 else "non"),
                              ("Date du score", F.date_fr(score["date_scoring"])),
                              ("Commandes depuis la photo", F.nombre(int(
                                  (pd.to_datetime(commandes["date_commande"]).dt.date > churn360.date_photo()).sum()))),
                              ("Dernière commande (réelle)", F.date_fr(x.derniere_commande))])
                if revenu and int(score["decile_risque"]) <= 2:
                    st.info("Le modèle le voyait partir, et il a commandé depuis : il n'est pas à relancer.")
            C.bandeau_photo()
        with st.container(border=True):
            st.markdown(f"**Ce qui pèse dans le modèle** {C.source('courant.v_ml03_importance (perte d’AUC)')}",
                        unsafe_allow_html=True)
            imp, err_imp = lire(donnees.lire, "SELECT TOP (5) cle, perte_AUC FROM courant.v_ml03_importance "
                                               "ORDER BY perte_AUC DESC", base="ANALYTICS")
            if imp is None or imp.empty:
                st.caption("Importances illisibles." if err_imp else "Aucune importance.")
            else:
                maxi = float(imp["perte_AUC"].astype(float).max()) or 1.0
                C.barres([(variable_modele(r.cle), float(r.perte_AUC) / maxi, F.nombre(float(r.perte_AUC), 3))
                          for r in imp.itertuples()])
                st.caption("Importance des variables pour le modèle entier (année de test), pas l'explication de ce client.")
    with droite:
        with st.container(border=True):
            st.markdown(f"**« Les clients achètent aussi » (par catégorie)** {C.source('courant.v_dm_regles · ' + P.libelle())}",
                        unsafe_allow_html=True)
            cats = []
            hab3, _ = lire(analytics, "SELECT dimension, valeur, montant_ttc FROM app.v_client_habitudes "
                                      "WHERE client_id = ?")
            if hab3 is not None:
                cats = list(hab3[hab3["dimension"] == "catégorie"].sort_values("montant_ttc", ascending=False, kind="stable")["valeur"][:2])
            regles, err_r = lire(donnees.lire, "SELECT niveau, antecedents, consequents, confidence, lift, stable "
                                               "FROM courant.v_dm_regles", base="ANALYTICS")
            if regles is None or not cats:
                st.caption("Pas de catégorie achetée ou règles illisibles.")
            else:
                r = regles[regles["niveau"].astype(str).str.lower().str.startswith("cat")
                           & regles["antecedents"].astype(str).isin(cats)
                           & ~regles["consequents"].astype(str).isin(cats)]
                if r.empty:
                    st.caption(f"Aucune règle qui part de {', '.join(cats)}.")
                for l in r.sort_values("lift", ascending=False, kind="stable").head(3).itertuples():
                    st.markdown(f"Achète **{l.antecedents}** → propose **{l.consequents}** "
                                f"(lift {F.nombre(float(l.lift), 2)}, confiance {F.pct(float(l.confidence))}).")
            C.bandeau_photo()
        with st.container(border=True):
            # la valeur classe bien les clients mais sous-estime le montant → décile, montant plancher ;
            # la date du prochain achat ne bat pas la référence : seul le rythme habituel est montré.
            st.markdown(f"**Valeur client et rythme d'achat** {C.source('courant.v_ml_valeur_clients')}",
                        unsafe_allow_html=True)
            val, err_val = lire(analytics, "SELECT * FROM courant.v_ml_valeur_clients WHERE client_id = ?")
            if err_val:
                st.caption(f"Valeur illisible ({err_val}).")
            elif val is None or val.empty:
                st.caption(f"Client sans valeur calculée au {P.date_fr()} (pas de score de départ).")
            else:
                v = val.iloc[0]
                infos_v = []
                if pd.notna(v.get("decile_valeur")):
                    infos_v.append(("Décile de valeur", f"{int(v['decile_valeur'])} sur 10 (1 = la plus forte)"))
                if pd.notna(v.get("valeur_12m_ttc")):
                    infos_v.append(("Valeur sur 12 mois (plancher)", F.montant(float(v["valeur_12m_ttc"]), 0)))
                if pd.notna(v.get("delai_retenu_j")):
                    infos_v.append(("Rythme habituel", f"une commande tous les {F.nombre(float(v['delai_retenu_j']))} jours"
                                    + (f" (délai {v['source_delai']})" if isinstance(v.get("source_delai"), str) else "")))
                lignes_infos(infos_v)
                if score and pd.notna(v.get("decile_valeur")) and int(v["decile_valeur"]) <= 3 \
                        and int(score["decile_risque"]) <= 2 and not revenu:
                    st.info("Forte valeur et risque de départ élevé : client à relancer en priorité.")
                st.caption("Le montant sous-estime la valeur réelle : il sert à classer, pas à prévoir. "
                           "La date du prochain achat n'est pas affichée : elle ne fait pas mieux que la référence.")
            C.bandeau_photo()
        with st.container(border=True):
            st.markdown("**Voir sur la boutique**")
            # pas de lien. La boutique n'a pas de page publique pour un client, et ouvrir
            # son espace demanderait de se connecter à sa place.
            st.caption("Pas de lien vers la boutique : un client n'y a pas de page publique, et son espace demande sa "
                       "propre connexion. Ses commandes, retours, avis et demandes sont dans les onglets de cette fiche.")
