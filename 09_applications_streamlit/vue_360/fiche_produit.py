"""
Fiche produit 360, en 4 onglets. Ouverte par ?id=PRD... depuis Produits, Stocks, la fiche fournisseur ou la recherche.
Données : app.fn_produits, app.fn_stock, app.fn_produit_ventes_mois, app.fn_produit_prevision, app.fn_produit_themes ;
dans TuniShop_ANALYTICS : courant.v_dm_regles, courant.v_tm_avis, app.v_client_remboursements.
Graphique : réel de l'année, réel de l'année précédente et prévision, sur les mêmes mois.
"""
from __future__ import annotations

import html
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st

from commun import composants as C
from commun import config
from commun import donnees
from commun import photo as P
from commun import fenetres as W
from commun import format_fr as F
from commun.metier import texte_lisible
from commun.metier import COULEUR_ETAT, ETATS_STOCK, est_actif, evolution, francais, mois_prevision, numerique, sens, taux
from commun.periode import PREMIERE_ANNEE

MOIS_LETTRES = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"]
COULEURS = {"réel N": "#134E5E", "réel N-1": "#8FB8C2", "prévision": "#D97A1E"}

produit_id = (st.query_params.get("id") or "").strip().upper()
if not produit_id:
    C.entete("Fiche produit", "Choisis un produit dans la liste, ou tape son identifiant dans la recherche.")
    st.page_link("back_office/produits.py", label="Produits", icon=":material/arrow_back:")
    st.stop()

p = st.session_state.get("periode")
if p is None:
    C.entete(f"Produit {produit_id}")
    st.info("Aucune donnée : la base n'est pas joignable.")
    st.stop()

COLS = ["ca_ttc", "quantite", "ca_ht", "marge_ht", "lignes_vendues", "lignes_retour", "note_moyenne", "prix_catalogue_ttc"]
tous = numerique(donnees.fonction_app("fn_produits", p.debut, p.fin), COLS)
tous1 = numerique(donnees.fonction_app("fn_produits", p.debut_n1, p.fin_n1), COLS)
if produit_id not in set(tous["produit_id"]):
    C.entete(f"Produit {produit_id}")
    st.warning(f"Aucun produit {produit_id} dans le DWH.")
    st.stop()
x = tous.set_index("produit_id").loc[produit_id]
x1 = tous1.set_index("produit_id").loc[produit_id] if produit_id in set(tous1["produit_id"]) else None
marge, retour = taux(x.marge_ht, x.ca_ht), taux(x.lignes_retour, x.lignes_vendues)
marge1 = taux(x1.marge_ht, x1.ca_ht) if x1 is not None else None
retour1 = taux(x1.lignes_retour, x1.lignes_vendues) if x1 is not None else None

st.caption(f"Produits / {produit_id}")
haut, droite = st.columns([3, 1.4], vertical_alignment="bottom")
with haut:
    C.entete(x.nom_produit, f"{produit_id} · {x.categorie} · {x.sous_categorie or '–'} · fournisseur "
                            f"{x.nom_fournisseur or '–'} · {C.sous_titre_periode()}")
with droite:
    d1, d2 = st.columns(2)
    with d1:
        C.bouton_action("Modifier", "fp_modifier", fenetre=lambda: W.fenetre_modifier_produit(produit_id),
                        droit="agir_catalogue")
    with d2:
        # page publique du produit dans la boutique Django (adresse TUNISHOP_URL_BOUTIQUE du .env)
        st.link_button("Voir sur la boutique", f"{config.URL_BOUTIQUE.rstrip('/')}/produit/{produit_id}/",
                       icon=":material/open_in_new:", width="stretch", disabled=config.BOUTIQUE_ABSENTE,
                       help="Ouvre la fiche du produit dans la boutique. La boutique doit tourner (runserver).")

cartes = st.columns(5)
with cartes[0]:
    e = evolution(x.ca_ttc, x1.ca_ttc if x1 is not None else None)
    C.carte_kpi(f"CA TTC {p.annee}", F.montant(x.ca_ttc, 3), F.variation(e) if e is not None else None, sens(e),
                f"vs {p.annee_n1}")
with cartes[1]:
    e = evolution(x.quantite, x1.quantite if x1 is not None else None)
    C.carte_kpi(f"Quantités {p.annee}", F.nombre(x.quantite), F.variation(e) if e is not None else None, sens(e),
                f"vs {F.nombre(x1.quantite) if x1 is not None else '–'}")
with cartes[2]:
    e = None if marge is None or marge1 is None else marge - marge1
    C.carte_kpi("Taux de marge", F.pct(marge), F.ecart_points(e) if e is not None else None, sens(e),
                f"vs {F.pct(marge1)}")
with cartes[3]:
    e = None if retour is None or retour1 is None else retour - retour1
    C.carte_kpi("Taux de retour", F.pct(retour), F.ecart_points(e) if e is not None else None,
                sens(e, bon_si_hausse=False), f"vs {F.pct(retour1)}")
with cartes[4]:
    C.carte_kpi(f"Note {p.annee}", f"{F.nombre(x.note_moyenne, 1)} / 5" if pd.notna(x.note_moyenne) else "–",
                None, "neutre", f"{F.nombre(x.nb_avis)} avis")
st.write("")

def lire(fonction, *args, **kwargs):
    """Une zone qui ne se lit pas n'empêche pas les autres de s'afficher (bases DWH et ANALYTICS)."""
    try:
        return fonction(*args, **kwargs), None
    except Exception as exc:  # noqa: BLE001
        return None, type(exc).__name__


onglets = st.tabs(["Vue d'ensemble", "Ventes et clients", "Retours et avis", "Prévisions et ventes associées"])
date_donnees = (st.session_state.get("etat_donnees") or {}).get("date_derniere_commande") or p.fin
vm = numerique(donnees.fonction_id("fn_produit_ventes_mois", produit_id), ["quantite"])
prev = donnees.fonction_id("fn_produit_prevision", produit_id)

# ================================================================ 1. vue d'ensemble
with onglets[0]:
    gauche, cote = st.columns([1.9, 1])
    with gauche:
        with st.container(border=True):
            st.markdown(f"**Ventes mensuelles (unités) · {p.annee}, {p.annee_n1} et prévision** "
                        f"{C.source('app.fn_produit_ventes_mois · courant.v_ml_scores_demande')}", unsafe_allow_html=True)
            series = []
            for annee, nom in ((p.annee, f"Réel {p.annee}"), (p.annee_n1, f"Réel {p.annee_n1}")):
                s_ = vm[vm["annee"] == annee].set_index("mois")["quantite"]
                dernier_mois = p.fin.month if annee == p.annee else 12
                for m in range(1, dernier_mois + 1):
                    series.append({"mois": m, "serie": nom, "quantite": float(s_.get(m, 0))})
            n_prev = 0
            for r in prev.itertuples():
                am = mois_prevision(r.mois)
                if am and am[0] == p.annee:
                    series.append({"mois": am[1], "serie": "Prévision", "quantite": float(r.quantite_prevue)})
                    n_prev += 1
            g = pd.DataFrame(series)
            ordre = [f"Réel {p.annee}", f"Réel {p.annee_n1}", "Prévision"]
            g["lettre"] = g["mois"].map(lambda m: f"{m:02d} {MOIS_LETTRES[m - 1]}")
            st.altair_chart(alt.Chart(g).mark_line(point=True).encode(
                x=alt.X("lettre:N", title=None, axis=alt.Axis(labelExpr="slice(datum.value, 3)", labelAngle=0)),
                y=alt.Y("quantite:Q", title=None),
                color=alt.Color("serie:N", sort=ordre, title=None, legend=alt.Legend(orient="top"),
                                scale=alt.Scale(domain=ordre, range=list(COULEURS.values()))),
                strokeDash=alt.condition(alt.datum.serie == "Prévision", alt.value([5, 4]), alt.value([1, 0])),
                tooltip=[alt.Tooltip("serie:N", title=""), alt.Tooltip("quantite:Q", format=".1f", title="Unités")],
            ).properties(height=260), width="stretch")
            if n_prev:
                C.note(f"Prévision du modèle de demande ({P.libelle()}) : sur l'année de test, calculée sans ses ventes, "
                       "elle se compare au réel ; ensuite, c'est la prévision de l'année suivante. Détail : onglet « Prévisions ».")
            else:
                C.note(f"Pas de prévision pour {p.annee} : le modèle couvre l'année de test et la suivante.")

    # --- réapprovisionnement (règle)
    stock = numerique(donnees.lire("SELECT * FROM app.fn_stock(?)", (p.fin,)),
                      ["stock_estime", "conso_j", "delai_j", "point_commande", "en_commande", "quantite_proposee",
                       "couverture_j"])
    s = stock[stock["produit_id"] == produit_id]
    with cote:
        with st.container(border=True):
            st.markdown(f"**Réapprovisionnement au {F.date_fr(p.fin)}**")
            if s.empty:
                st.caption("Pas de stock suivi pour ce produit.")
            else:
                s = s.iloc[0]
                c1, c2, c3 = st.columns(3)
                c1.metric("Stock estimé", F.nombre(s.stock_estime))
                c2.metric("Ventes / jour", F.nombre(s.conso_j, 2))
                c3.metric("Délai", f"{F.nombre(s.delai_j, 1)} j")
                st.markdown(C.pastille(ETATS_STOCK.get(s.etat, "–"), COULEUR_ETAT.get(s.etat, "neutre")),
                            unsafe_allow_html=True)
                if s.quantite_proposee > 0:
                    C.ligne_a_traiter(F.nombre(s.quantite_proposee),
                                      f"unités à commander chez {s.nom_fournisseur}. Point de commande "
                                      f"{F.nombre(s.point_commande, 1)} unités (ventes par jour × délai "
                                      f"{s.source_delai}), {F.nombre(s.en_commande)} déjà en commande.", "orange")
                elif s.etat in ("rupture", "en_reception"):
                    C.ligne_a_traiter(F.nombre(s.en_commande), f"unités déjà en commande chez {s.nom_fournisseur} : elles "
                                      f"couvrent le point de commande ({F.nombre(s.point_commande, 1)} unités). "
                                      "Pas de nouvelle proposition.", "bleu")
                elif s.etat == "ok":
                    C.ligne_a_traiter(f"{F.nombre(s.couverture_j)} j", "de ventes couverts par le stock, au-delà du "
                                      f"délai du fournisseur ({F.nombre(s.delai_j, 1)} j).", "bleu")
                else:
                    C.ligne_a_traiter("–", "Aucune vente sur les 90 derniers jours : pas de proposition.", "gris")
                b1, b2 = st.columns(2)
                with b1:
                    C.bouton_action("Créer le bon de commande", "fp_bon", droit="agir_achats",
                                    disabled=not isinstance(x.fournisseur_id, str),
                                    fenetre=lambda: W.fenetre_achat(x.fournisseur_id,
                                                                    {produit_id: max(int(s.quantite_proposee or 0), 0)}))
                with b2:
                    if isinstance(x.fournisseur_id, str):
                        C.lien_fiche("Voir le fournisseur", "fiche_fournisseur", x.fournisseur_id)

    # --- informations
    vendus = tous[tous["ca_ttc"] > 0].sort_values("ca_ttc", ascending=False, kind="stable").reset_index(drop=True)
    rang = vendus.index[vendus["produit_id"] == produit_id]
    cat = vendus[vendus["categorie"] == x.categorie].reset_index(drop=True)
    rang_cat = cat.index[cat["produit_id"] == produit_id]
    with cote:
        with st.container(border=True):
            st.markdown("**Informations**")
            C.infos([("Référence", f"{produit_id} · {x.sku}"), ("Catégorie", f"{x.categorie} › {x.sous_categorie or '–'}"),
                     ("Marque", x.marque or "–"), ("Prix TTC", F.montant(x.prix_catalogue_ttc, 3)),
                     ("Statut", francais(x.statut_produit)),
                     ("Fournisseur", f"{x.nom_fournisseur or '–'} · {x.fournisseur_id or '–'}"),
                     (f"Rang CA {p.annee}", (f"{rang[0] + 1} sur {len(vendus)} · rang {rang_cat[0] + 1} dans sa catégorie"
                                             if len(rang) else "pas de vente"))])

# ================================================================ 2. ventes et clients
with onglets[1]:
    with st.container(border=True):
        st.markdown(f"**Historique annuel** {C.source('app.fn_produits par année')}", unsafe_allow_html=True)
        lignes = []
        for annee in range(PREMIERE_ANNEE, date_donnees.year + 1):
            fin = min(date(annee, 12, 31), date_donnees)
            a = numerique(donnees.fonction_app("fn_produits", date(annee, 1, 1), fin), COLS)
            a = a[a["produit_id"] == produit_id]
            if a.empty:
                continue
            r = a.iloc[0]
            lignes.append({"Année": str(annee) + (" à date" if fin < date(annee, 12, 31) else ""),
                           "CA TTC": F.montant(r.ca_ttc, 3), "Qté": F.nombre(r.quantite),
                           "Marge": F.pct(taux(r.marge_ht, r.ca_ht)), "Retours": F.pct(taux(r.lignes_retour, r.lignes_vendues)),
                           "Note": F.nombre(r.note_moyenne, 1), "Avis": F.nombre(r.nb_avis)})
        st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
    with st.container(border=True):
        st.markdown(f"**Meilleurs clients du produit (toutes années)** "
                    f"{C.source('bi.v_fact_ventes · commandes reconnues')}", unsafe_allow_html=True)
        top, err_top = lire(donnees.lire, """
            SELECT TOP (10) d.client_id, MAX(d.nom_complet) AS nom_complet, SUM(v.montant_ttc) AS montant_ttc,
                   SUM(v.quantite) AS quantite, COUNT(DISTINCT v.commande_id) AS commandes, MAX(dt.[date]) AS dernier_achat
            FROM bi.v_fact_ventes AS v
            JOIN bi.v_dim_produit AS pr ON pr.produit_sk = v.produit_sk
            JOIN bi.v_dim_client  AS d  ON d.client_sk = v.client_sk
            JOIN bi.v_dim_date    AS dt ON dt.date_sk = v.date_commande_sk
            WHERE pr.produit_id = ? AND v.est_ca_reconnu = 1
            GROUP BY d.client_id
            ORDER BY SUM(v.montant_ttc) DESC, d.client_id""", (produit_id,))
        if err_top:
            st.caption(f"Lecture impossible ({err_top}).")
        elif top.empty:
            st.caption("Aucune vente reconnue.")
        else:
            C.tableau_cliquable(pd.DataFrame({
                "Client": top["nom_complet"].fillna("") + " · " + top["client_id"],
                "Commandes": top["commandes"].map(F.nombre), "Qté": top["quantite"].map(F.nombre),
                "Montant TTC": top["montant_ttc"].map(lambda v: F.montant(v, 3)),
                "Dernier achat": top["dernier_achat"].map(F.date_fr)}),
                list(top["client_id"]), "fiche_client", "fp_clients")

# ================================================================ 3. retours et avis
with onglets[2]:
    g3, d3 = st.columns(2)
    with g3:
        with st.container(border=True):
            st.markdown(f"**Retours (toutes années)** {C.source('app.v_client_remboursements (TuniShop_ANALYTICS)')}",
                        unsafe_allow_html=True)
            rmb, err_rmb = lire(donnees.lire, "SELECT client_id, commande_id, date_demande, libelle_motif, statut, "
                                "montant_rembourse_ttc FROM app.v_client_remboursements WHERE produit_id = ?",
                                (produit_id,), base="ANALYTICS")
            if err_rmb:
                st.caption(f"Lecture impossible ({err_rmb}).")
            elif rmb.empty:
                st.caption("Aucun retour.")
            else:
                motifs = rmb["libelle_motif"].map(texte_lisible).value_counts()
                C.barres([(m, n / motifs.max(), f"{F.nombre(n)} · {F.pct(n / len(rmb))}") for m, n in motifs.items()])
                tri = rmb.assign(_d=pd.to_datetime(rmb["date_demande"])).sort_values("_d", ascending=False, kind="stable").head(10)
                C.tableau_cliquable(pd.DataFrame({
                    "Date": tri["date_demande"].map(F.date_fr), "Commande": tri["commande_id"],
                    "Motif": tri["libelle_motif"].map(texte_lisible),
                    "Remboursé": tri["montant_rembourse_ttc"].map(lambda v: F.montant(v, 3))}),
                    list(tri["commande_id"]), "fiche_commande", "fp_retours")
                st.caption(f"{F.nombre(len(rmb))} retours, {F.montant(rmb['montant_rembourse_ttc'].astype(float).sum(), 3)} "
                           "remboursés. Les 10 plus récents ci-dessus.")
    with d3:
        with st.container(border=True):
            st.markdown(f"**Avis · {F.nombre(x.nb_avis)} en {p.annee} · note {F.nombre(x.note_moyenne, 1)}**")
            try:
                th = donnees.fonction_id("fn_produit_themes", produit_id).sort_values("mentions", ascending=False, kind="stable")
            except Exception:
                th = None
            if th is None:
                st.caption("Thèmes par produit indisponibles : la vue des thèmes ne porte pas le produit.")
            elif th.empty:
                st.caption(f"Aucun avis analysé pour ce produit ({P.libelle()}).")
            else:
                maxi = th["mentions"].max()
                C.barres([(francais(r.theme), r.mentions / maxi, f"{F.nombre(r.mentions)} · {F.nombre(r.negatives)} nég.")
                          for r in th.itertuples()])
            C.bandeau_photo()
        with st.container(border=True):
            st.markdown(f"**Derniers avis commentés analysés** {C.source('courant.v_tm_avis · ' + P.libelle())}",
                        unsafe_allow_html=True)
            av, err_av = lire(donnees.lire, "SELECT TOP (5) date_avis, note, langue, texte_nettoye, polarite_globale "
                              "FROM courant.v_tm_avis WHERE produit_id = ? ORDER BY date_avis DESC", (produit_id,),
                              base="ANALYTICS")
            if err_av:
                st.caption(f"Lecture impossible ({err_av}).")
            elif av.empty:
                st.caption("Aucun avis commenté analysé pour ce produit.")
            else:
                for a in av.itertuples():
                    st.markdown(f"**{int(a.note)}/5** · {F.date_fr(a.date_avis)} · {html.escape(str(a.langue or ''))} · "
                                f"{html.escape(francais(a.polarite_globale) if isinstance(a.polarite_globale, str) else '')}"
                                f"  \n« {html.escape(str(a.texte_nettoye or ''))} »", unsafe_allow_html=True)
            st.caption(f"Le text mining couvre les avis jusqu'à {P.lire()['annee_tm']} ({P.libelle()}).")

# ================================================================ 4. prévisions et ventes associées
with onglets[3]:
    g4, d4 = st.columns([1.3, 1])
    with g4:
        with st.container(border=True):
            st.markdown(f"**Prévision face au réel, mois par mois** "
                        f"{C.source('courant.v_ml_demande, courant.v_ml_scores_demande · app.fn_produit_ventes_mois')}", unsafe_allow_html=True)
            lignes = []
            for r in prev.itertuples():
                am = mois_prevision(r.mois)
                if not am:
                    continue
                reel = vm[(vm["annee"] == am[0]) & (vm["mois"] == am[1])]["quantite"]
                fini = date(am[0], am[1], 1) <= date_donnees.replace(day=1)
                q_reel = float(reel.sum()) if fini else None
                lignes.append({"Mois": f"{F.MOIS[am[1] - 1]} {am[0]}", "Prévu": F.nombre(float(r.quantite_prevue), 1),
                               "Réel": F.nombre(q_reel) if q_reel is not None else "–",
                               "Écart": (F.nombre(q_reel - float(r.quantite_prevue), 1) if q_reel is not None else "–")})
            if lignes:
                st.dataframe(pd.DataFrame(lignes), hide_index=True, width="stretch")
                st.caption("Réel du mois en cours : partiel. Année de test : prévision calculée sans ses ventes.")
            else:
                st.caption("Pas de prévision pour ce produit.")
            C.bandeau_photo()
    with d4:
        with st.container(border=True):
            st.markdown(f"**Ventes associées** {C.source('courant.v_dm_regles · ' + P.libelle())}", unsafe_allow_html=True)
            regles = donnees.lire("SELECT niveau, antecedents, consequents, confidence, lift, stable FROM courant.v_dm_regles",
                                  base="ANALYTICS")
            r = regles[regles["niveau"].astype(str).str.lower().str.startswith("cat")
                       & regles["antecedents"].astype(str).str.contains(str(x.categorie), regex=False)]
            if r.empty:
                st.caption(f"Aucune règle qui part de la catégorie {x.categorie}.")
            else:
                r = r.sort_values("lift", ascending=False, kind="stable").head(3)
                for l in r.itertuples():
                    st.markdown(f"Règle : **{l.antecedents} → {l.consequents}**, lift {F.nombre(float(l.lift), 2)}, "
                                f"confiance {F.pct(float(l.confidence))}.")
            C.bandeau_photo()
