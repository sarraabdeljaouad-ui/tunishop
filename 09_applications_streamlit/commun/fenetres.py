"""
Fenêtres de confirmation des actions.
Chaque fenêtre relit l'état réel dans la base des actions (config.BASE_ACTIONS), dit ce qui sera écrit,
puis appelle actions.py (droit, transaction, journal). Le résultat s'affiche en haut de la page (app.py).
"""
from __future__ import annotations

from decimal import Decimal

import pandas as pd
import streamlit as st

from commun import actions
from commun import bons
from commun import config
from commun import format_fr as F

ACTIONS_COMMANDE = {
    "expedier": ("Expédier", "agir_logistique"),
    "livrer": ("Livrer", "agir_logistique"),
    "echouer": ("Déclarer un échec de livraison", "agir_logistique"),
    "colis_retourne": ("Colis revenu à l'entrepôt", "agir_logistique"),
    "changer_transporteur": ("Changer de transporteur", "agir_logistique"),
    "demander_retour": ("Enregistrer une demande de retour", "agir_ventes"),
    "recevoir_retour": ("Recevoir un article retourné", "agir_ventes"),
    "geste_commercial": ("Geste commercial (bon d'achat)", "agir_ventes"),
    "rembourser": ("Verser un remboursement", "agir_finance"),
    "recevoir_virement": ("Virement reçu", "agir_finance"),
    "reverser_encaissement": ("Encaissement reversé par le transporteur", "agir_finance"),
}
STATUTS = {"en_preparation": "en préparation", "expediee": "expédiée", "livree": "livrée",
           "livraison_echouee": "livraison échouée", "partiellement_retournee": "partiellement retournée",
           "retournee": "retournée", "annulee": "annulée", "paiement_echoue": "paiement échoué",
           "en_transit": "en transit", "echec_retour_expediteur": "échec, retour à l'expéditeur",
           "en_cours": "en cours", "rembourse": "remboursé", "refuse": "refusé"}
PAIEMENTS = {"carte_bancaire": "carte bancaire", "carte_prepayee": "carte prépayée",
             "paiement_a_la_livraison": "paiement à la livraison", "portefeuille_mobile": "portefeuille mobile",
             "virement": "virement"}
TYPES_RMB = {"retour": "retour", "annulation": "annulation", "geste_commercial": "geste commercial"}


def _fin(resultat: tuple[str, str]) -> None:
    st.session_state["resultat_action"] = resultat
    st.rerun()


def _base() -> str:
    return config.BASE_ACTIONS


def _absente(cid: str) -> None:
    st.warning(f"{cid} n'existe pas dans {_base()}. Les écrans lisent le DWH (base livrée, dernière nuit) ; "
               "la base des actions peut ne pas contenir les commandes les plus récentes.")


def _fr(code) -> str:
    return STATUTS.get(code, str(code).replace("_", " "))


# ================================================================ commande
@st.dialog("Agir sur la commande", width="large")
def fenetre_commande(cid: str) -> None:
    e = actions.etat_commande(cid)
    if e is None:
        _absente(cid)
        return
    liv = e["livraison"]
    st.markdown(f"**{cid}** · {e['client']} · état réel dans **{_base()}** : **{_fr(e['statut'])}**")
    if liv:
        st.caption(f"Livraison {liv['livraison_id']} · {liv['transporteur']} · {_fr(liv['statut'])} · "
                   f"prévue le {F.date_fr(liv['date_prevue'])} · {PAIEMENTS.get(e['mode_paiement'], e['mode_paiement'])}")
    if e["remboursements"]:
        motifs = actions.referentiel().get("motifs", {})
        st.dataframe(pd.DataFrame([{"Remboursement": r["remboursement_id"], "Type": TYPES_RMB.get(r["type"], r["type"]),
                                    "Motif": motifs.get(r["motif"], r["motif"]),
                                    "Montant": F.montant(r["montant_ttc"], 3), "Statut": _fr(r["statut"]),
                                    "Article reçu": "oui" if r["recu"] else "non"} for r in e["remboursements"]]),
                     hide_index=True, width="stretch")
    possibles = [a for a in e["actions"] if a in ACTIONS_COMMANDE]
    permises = [a for a in possibles if actions.peut(ACTIONS_COMMANDE[a][1])]
    if not possibles:
        st.info("Aucune action possible dans cet état.")
        return
    if len(permises) < len(possibles):
        st.caption("Hors de ton rôle : " + ", ".join(ACTIONS_COMMANDE[a][0] for a in possibles if a not in permises))
    if not permises:
        return
    choix = st.radio("Action", permises, format_func=lambda a: ACTIONS_COMMANDE[a][0], horizontal=True)
    ref = actions.referentiel()

    if choix == "expedier":
        st.write(f"Le colis part avec {liv['transporteur']} maintenant : livraison « en transit », commande « expédiée ».")
        if st.button("Confirmer l'expédition", type="primary"):
            _fin(actions.expedier(cid))
    elif choix == "livrer":
        t = st.number_input("Tentatives", 1, 5, 1)
        st.write("Livraison « livrée »." + (" Le livreur encaisse le paiement à la livraison."
                                            if e["mode_paiement"] == "paiement_a_la_livraison" else ""))
        if st.button("Confirmer la livraison", type="primary"):
            _fin(actions.livrer(cid, t))
    elif choix == "echouer":
        t = st.number_input("Tentatives", 1, 5, 3)
        st.write("Le colis repart vers l'entrepôt. Commande payée en ligne : un remboursement « annulation » est créé.")
        if st.button("Confirmer l'échec", type="primary"):
            _fin(actions.echouer(cid, t))
    elif choix == "colis_retourne":
        st.write("Le colis est revenu : le stock remonte (mouvement « retour_echec_livraison »).")
        if st.button("Confirmer le retour du colis", type="primary"):
            _fin(actions.colis_retourne(cid))
    elif choix == "changer_transporteur":
        autres = {k: v for k, v in ref["transporteurs"].items() if k != liv["transporteur_id"]}
        t = st.selectbox("Nouveau transporteur", list(autres), format_func=autres.get)
        st.write("Le coût de transport HT est recalculé. Les frais payés par le client ne changent pas.")
        if st.button("Confirmer le changement", type="primary"):
            _fin(actions.changer_transporteur(cid, t))
    elif choix == "demander_retour":
        lignes = [l for l in e["lignes"] if l["retournable"] > 0]
        l = st.selectbox("Article", lignes, format_func=lambda x: f"{x['nom_produit']} · {x['produit_id']} "
                                                                 f"({x['retournable']} retournable(s))")
        q = st.number_input("Quantité", 1, int(l["retournable"]), 1)
        motif = st.selectbox("Motif", list(ref["motifs"]), format_func=ref["motifs"].get,
                             index=list(ref["motifs"]).index("changement_d_avis"))
        mode = st.selectbox("Mode de remboursement", list(ref["modes"]), format_func=ref["modes"].get)
        st.write("Un remboursement « retour » est créé, en cours, au prorata de la remise.")
        if st.button("Confirmer la demande", type="primary"):
            _fin(actions.demander_retour(cid, l["ligne_id"], q, motif, mode))
    elif choix == "recevoir_retour":
        attente = [r for r in e["remboursements"] if r["type"] == "retour" and not r["recu"] and r["statut"] == "en_cours"]
        r = st.selectbox("Retour", attente, format_func=lambda x: f"{x['remboursement_id']} · ligne {x['ligne_id']} · "
                                                                 f"{x['quantite']} article(s)")
        etat = st.radio("État de l'article", ["revendable", "non_revendable", "refuse"], horizontal=True,
                        format_func={"revendable": "Revendable", "non_revendable": "Non revendable (mis au rebut)",
                                     "refuse": "Retour refusé"}.get)
        if st.button("Confirmer la réception", type="primary"):
            _fin(actions.recevoir_retour(cid, r["remboursement_id"], etat == "revendable", etat == "refuse"))
    elif choix == "rembourser":
        dus = [r for r in e["remboursements"] if r["statut"] == "en_cours" and (r["type"] != "retour" or r["recu"])]
        r = st.selectbox("Remboursement", dus, format_func=lambda x: f"{x['remboursement_id']} · {x['type']} · "
                                                                    f"{F.montant(x['montant_ttc'], 3)}")
        st.write("Le remboursement passe à « remboursé », daté de maintenant. Aucun paiement réel n'est fait.")
        if st.button("Confirmer le versement", type="primary"):
            _fin(actions.rembourser(cid, r["remboursement_id"]))
    elif choix == "geste_commercial":
        m = st.radio("Bon d'achat", [10, 20], horizontal=True, format_func=lambda x: f"{x} DT")
        if st.button("Confirmer le geste", type="primary"):
            _fin(actions.geste_commercial(cid, m))
    elif choix == "recevoir_virement":
        st.write(f"Paiement « réussi » de {F.montant(e['montant_total_ttc'], 3)} par virement, daté de maintenant.")
        if st.button("Confirmer le virement", type="primary"):
            _fin(actions.recevoir_virement(cid))
    elif choix == "reverser_encaissement":
        st.write("Le transporteur a reversé l'argent encaissé à la livraison : date de reversement = aujourd'hui.")
        if st.button("Confirmer le reversement", type="primary"):
            _fin(actions.reverser_encaissement(cid))


@st.dialog("Changer de transporteur", width="large")
def fenetre_transporteur(cids: list[str]) -> None:
    etats = {cid: actions.etat_commande(cid) for cid in cids}
    eligibles = [c for c, e in etats.items() if e and "changer_transporteur" in e["actions"]]
    st.markdown(f"{F.nombre(len(cids))} commande(s) choisie(s) · **{F.nombre(len(eligibles))} en préparation** "
                f"dans {_base()} : seules celles-ci changent.")
    if not eligibles:
        st.info("Aucune commande en préparation dans la sélection.")
        return
    choisies = st.multiselect("Commandes", eligibles, default=eligibles)
    ref = actions.referentiel()
    t = st.selectbox("Nouveau transporteur", list(ref["transporteurs"]), format_func=ref["transporteurs"].get)
    if st.button("Confirmer le changement", type="primary", disabled=not choisies):
        res = [actions.changer_transporteur(c, t) for c in choisies]
        ok = sum(s == "reussie" for s, _ in res)
        _fin(("reussie" if ok == len(res) else "refusee",
              f"transporteur changé pour {ok} commande(s) sur {len(res)} (détail au journal)"))


@st.dialog("Imprimer les bons de livraison", width="large")
def fenetre_bons(cids: list[str]) -> None:
    etats = [e for e in (actions.etat_commande(c) for c in cids) if e]
    manquantes = len(cids) - len(etats)
    st.markdown(f"**{F.nombre(len(etats))} bon(s)**, lus dans {_base()}"
                + (f" · {manquantes} commande(s) absente(s) de cette base" if manquantes else "") + ".")
    st.caption("Un fichier HTML, une page par commande : l'ouvrir puis Ctrl+P (imprimer ou enregistrer en PDF). "
               "Ni e-mail ni téléphone du client.")
    if st.button("Préparer les bons", type="primary", disabled=not etats):
        statut, message = actions.imprimer_bons([e["commande_id"] for e in etats])
        if statut != "reussie":
            st.error(message)
            return
        st.session_state["bons_html"] = bons.html_bons(etats)
    if "bons_html" in st.session_state:
        st.download_button("Télécharger les bons", st.session_state["bons_html"].encode("utf-8"),
                           file_name="bons_de_livraison.html", mime="text/html", icon=":material/download:",
                           on_click=lambda: st.session_state.pop("bons_html", None))


@st.dialog("Prévenir les clients", width="large")
def fenetre_prevenir(cids: list[str], defaut: str) -> None:
    st.markdown(f"**{F.nombre(len(cids))} commande(s)** · une ligne de journal par commande.")
    texte = st.text_area("Message ({commande} est remplacé par le numéro)", value=defaut, height=110)
    st.caption("Aucun e-mail n'est envoyé : le message est inscrit au journal des actions, avec ton nom.")
    if st.button("Inscrire au journal", type="primary", disabled=not (cids and texte.strip())):
        ok, autres = actions.prevenir_clients(cids, texte)
        _fin(("reussie" if not autres else "refusee", f"message inscrit pour {ok} commande(s), {autres} refus"))


# ================================================================ achats et stocks
def _entrepot(ref: dict, cle: str, libelle: str = "Entrepôt de livraison") -> str:
    return st.selectbox(libelle, list(ref["entrepots"]), format_func=ref["entrepots"].get, key=cle)


@st.dialog("Nouvelle commande d'achat", width="large")
def fenetre_achat(fournisseur_id: str | None = None, quantites: dict | None = None) -> None:
    ref = actions.referentiel()
    fournisseurs = ref["fournisseurs"]
    if fournisseur_id and fournisseur_id not in fournisseurs:
        st.warning(f"{fournisseur_id} n'existe pas dans {_base()}.")
        return
    f = fournisseur_id or st.selectbox("Fournisseur", list(fournisseurs), format_func=fournisseurs.get)
    if fournisseur_id:
        st.markdown(f"Fournisseur **{fournisseurs[f]}** ({f})")
    produits = actions.produits_du_fournisseur(f)
    if not produits:
        st.info("Ce fournisseur n'a aucun produit actif.")
        return
    table = pd.DataFrame({"Produit": [p["produit_id"] for p in produits],
                          "Désignation": [p["nom_produit"] for p in produits],
                          "Coût HT": [float(p["cout_achat_unitaire_ht_actuel"]) for p in produits],
                          "Quantité": [int((quantites or {}).get(p["produit_id"], 0)) for p in produits]})
    edit = st.data_editor(table, hide_index=True, width="stretch", disabled=["Produit", "Désignation", "Coût HT"],
                          column_config={"Quantité": st.column_config.NumberColumn(min_value=0, step=1),
                                         "Coût HT": st.column_config.NumberColumn(format="%.3f DT")})
    e = _entrepot(ref, "achat_entrepot")
    q = {r.Produit: int(r.Quantité) for r in edit.itertuples() if r.Quantité and r.Quantité > 0}
    total = sum(float(edit.loc[edit["Produit"] == pid, "Coût HT"].iloc[0]) * n for pid, n in q.items())
    st.write(f"{F.nombre(len(q))} produit(s), {F.nombre(sum(q.values()))} unités, {F.montant(total, 3)} HT au coût "
             "actuel. Livraison prévue : aujourd'hui + délai moyen du fournisseur. Rien n'entre en stock avant la "
             "réception.")
    if st.button("Passer la commande", type="primary", disabled=not q):
        _fin(actions.commande_achat(f, e, q))


@st.dialog("Valider les propositions", width="large")
def fenetre_propositions(prop: pd.DataFrame) -> None:
    """Un bon par fournisseur, aux quantités proposées par la règle de réapprovisionnement (modifiables)."""
    prop = prop[prop["quantite_proposee"] > 0]
    if prop.empty:
        st.info("Aucune quantité proposée.")
        return
    ref = actions.referentiel()
    edit = st.data_editor(pd.DataFrame({
        "Commander": True, "Fournisseur": prop["fournisseur_id"].astype(str),
        "Produit": prop["produit_id"].astype(str), "Désignation": prop["nom_produit"].astype(str),
        "Quantité": prop["quantite_proposee"].astype(int)}), hide_index=True, width="stretch",
        disabled=["Fournisseur", "Produit", "Désignation"])
    e = _entrepot(ref, "prop_entrepot")
    garde = edit[edit["Commander"] & (edit["Quantité"] > 0)]
    st.write(f"{F.nombre(garde['Fournisseur'].nunique())} bon(s) de commande, {F.nombre(int(garde['Quantité'].sum()))} "
             "unités, au coût d'achat actuel.")
    if st.button("Créer les bons", type="primary", disabled=garde.empty):
        res = [actions.commande_achat(f, e, dict(zip(g["Produit"], g["Quantité"].astype(int))))
               for f, g in garde.groupby("Fournisseur")]
        ok = sum(s == "reussie" for s, _ in res)
        _fin(("reussie" if ok == len(res) else "refusee", f"{ok} bon(s) créé(s) sur {len(res)} (détail au journal)"))


@st.dialog("Réceptionner une commande d'achat", width="large")
def fenetre_reception() -> None:
    cfs = actions.lire("commandes_achat_en_cours") or []
    if not cfs:
        st.info(f"Aucune commande d'achat en cours dans {_base()}.")
        return
    cf = st.selectbox("Commande d'achat", cfs, format_func=lambda c: f"{c['commande_fournisseur_id']} · "
                      f"{c['fournisseur']} · prévue le {F.date_fr(c['livraison_prevue'])}")
    edit = st.data_editor(pd.DataFrame({"Ligne": [l["ligne_cf_id"] for l in cf["lignes"]],
                                        "Produit": [f"{l['nom_produit']} · {l['produit_id']}" for l in cf["lignes"]],
                                        "Commandée": [l["quantite"] for l in cf["lignes"]],
                                        "Reçue": [l["quantite"] for l in cf["lignes"]]}),
                          hide_index=True, width="stretch", disabled=["Ligne", "Produit", "Commandée"],
                          column_config={"Reçue": st.column_config.NumberColumn(min_value=0, step=1)})
    partiel = {r.Ligne: int(r.Reçue) for r in edit.itertuples() if int(r.Reçue) != int(r.Commandée)}
    st.write(f"Entrée en stock à {cf['entrepot']}" + (" · réception partielle : le manque n'est pas relivré."
                                                      if partiel else " · tout est reçu."))
    if st.button("Confirmer la réception", type="primary"):
        _fin(actions.receptionner(cf["commande_fournisseur_id"], partiel or None))


@st.dialog("Inventaire", width="large")
def fenetre_inventaire(produit_id: str | None = None) -> None:
    ref = actions.referentiel()
    pid = st.text_input("Produit (PRD…)", value=produit_id or "").strip().upper()
    e = _entrepot(ref, "inv_entrepot", "Entrepôt")
    p = actions.produit(pid) if pid else None
    if pid and p is None:
        st.warning(f"{pid} n'existe pas dans {_base()}.")
        return
    if not p:
        return
    actuel = actions.lire("stock_actuel", pid, e)
    st.markdown(f"**{p['nom_produit']}** · stock des mouvements à {ref['entrepots'][e]} : **{F.nombre(actuel)}**")
    compte = st.number_input("Stock compté (quantité trouvée en rayon)", 0, 1_000_000, int(max(actuel, 0)))
    motif = st.text_input("Motif (casse, vol, erreur de comptage…)", max_chars=16)
    ecart = int(compte) - int(actuel)
    st.write(f"Ajustement d'inventaire : {ecart:+d} au coût d'achat actuel." if ecart else "Aucun écart.")
    if st.button("Confirmer l'ajustement", type="primary", disabled=not ecart or not motif.strip()):
        _fin(actions.inventaire(pid, e, compte, motif))


# ================================================================ catalogue et fournisseurs
@st.dialog("Nouveau produit", width="large")
def fenetre_nouveau_produit() -> None:
    ref = actions.referentiel()
    with st.form("nouveau_produit"):
        nom = st.text_input("Nom", max_chars=120)
        a, b = st.columns(2)
        sku = a.text_input("SKU", max_chars=20)
        marque = b.text_input("Marque", max_chars=50)
        cat = a.selectbox("Catégorie", list(ref["categories"]), format_func=ref["categories"].get)
        f = b.selectbox("Fournisseur", list(ref["fournisseurs"]), format_func=ref["fournisseurs"].get)
        prix = a.number_input("Prix TTC (DT)", 0.0, 1_000_000.0, 0.0, step=0.1, format="%.3f")
        cout = b.number_input("Coût d'achat HT (DT)", 0.0, 1_000_000.0, 0.0, step=0.1, format="%.3f")
        poids = a.number_input("Poids (kg)", 0.0, 1000.0, 1.0, step=0.1, format="%.3f")
        st.caption("Identifiant attribué à la suite du catalogue (PRD…), lancé aujourd'hui, statut actif. "
                   "TVA de la catégorie. Refusé si le prix TTC ne couvre pas le coût TTC.")
        if st.form_submit_button("Créer le produit", type="primary"):
            _fin(actions.creer_produit(nom=nom, sku=sku, categorie_id=cat, marque=marque, fournisseur_id=f,
                                       prix_ttc=prix, cout_ht=cout, poids_kg=poids))


@st.dialog("Modifier le produit", width="large")
def fenetre_modifier_produit(pid: str) -> None:
    p = actions.produit(pid)
    if p is None:
        st.warning(f"{pid} n'existe pas dans {_base()}.")
        return
    st.markdown(f"**{p['nom_produit']}** ({pid}) · valeurs actuelles dans {_base()}")
    a, b = st.columns(2)
    prix = a.number_input("Prix TTC (DT)", 0.0, 1_000_000.0, float(p["prix_catalogue_ttc_actuel"]), step=0.1,
                          format="%.3f")
    cout = b.number_input("Coût d'achat HT (DT)", 0.0, 1_000_000.0, float(p["cout_achat_unitaire_ht_actuel"]),
                          step=0.1, format="%.3f")
    statut = st.radio("Statut", ["actif", "arrete"], index=["actif", "arrete"].index(p["statut_produit"]),
                      format_func={"actif": "Actif", "arrete": "Arrêté (date d'arrêt : aujourd'hui)"}.get,
                      horizontal=True)
    if Decimal(str(round(prix, 3))) != p["prix_catalogue_ttc_actuel"] or \
            Decimal(str(round(cout, 3))) != p["cout_achat_unitaire_ht_actuel"]:
        st.caption("Changement de prix : l'ancien prix entre dans l'historique des prix, du lendemain de sa dernière "
                   "période jusqu'à hier ; le nouveau prix vaut à partir d'aujourd'hui.")
    if st.button("Enregistrer", type="primary"):
        _fin(actions.modifier_produit(pid, prix, cout, statut))


@st.dialog("Nouveau fournisseur", width="large")
def fenetre_nouveau_fournisseur() -> None:
    with st.form("nouveau_fournisseur"):
        nom = st.text_input("Nom", max_chars=60)
        a, b = st.columns(2)
        pays = a.text_input("Pays", value="Tunisie", max_chars=30)
        delai = b.number_input("Délai d'approvisionnement moyen (jours)", 1, 365, 14)
        conditions = a.text_input("Conditions de paiement", value="30 jours", max_chars=50)
        fiab = b.number_input("Fiabilité de livraison annoncée", 0.01, 1.0, 0.9, step=0.01)
        email = st.text_input("E-mail de contact", max_chars=80, type="password",
                              help="Enregistré, puis masqué partout : écrans et journal.")
        if st.form_submit_button("Créer le fournisseur", type="primary"):
            _fin(actions.creer_fournisseur(nom=nom, pays=pays, delai_j=delai, conditions=conditions,
                                           fiabilite=fiab, email=email))


# ================================================================ marketing, clients
@st.dialog("Nouvelle campagne", width="large")
def fenetre_campagne() -> None:
    from datetime import date, timedelta
    ref = actions.referentiel()
    with st.form("nouvelle_campagne"):
        nom = st.text_input("Nom", max_chars=80)
        a, b, c = st.columns(3)
        canal = a.selectbox("Canal", list(ref["canaux"]), format_func=ref["canaux"].get)
        objectif = b.selectbox("Objectif", list(ref["objectifs"]), format_func=ref["objectifs"].get)
        theme = c.selectbox("Thème", list(ref["themes"]), format_func=ref["themes"].get)
        cats = {"": "Toutes"} | ref["categories"]
        cat = a.selectbox("Catégorie ciblée", list(cats), format_func=cats.get)
        debut = b.date_input("Début", date.today(), format="DD/MM/YYYY")
        fin = c.date_input("Fin", date.today() + timedelta(days=14), format="DD/MM/YYYY")
        budget = a.number_input("Budget HT (DT)", 0.0, 10_000_000.0, 1000.0, step=100.0)
        avec_coupon = st.checkbox("Avec un coupon")
        d, e, f, g = st.columns(4)
        code = d.text_input("Code", max_chars=20)
        type_r = e.selectbox("Remise", list(ref["types_coupon"]), format_func=ref["types_coupon"].get)
        valeur = f.number_input("Valeur", 0.0, 1000.0, 10.0)
        minimum = g.number_input("Panier minimum TTC", 0.0, 100_000.0, 0.0)
        st.caption("Le coupon vaut pendant les dates de la campagne. Aucune dépense n'est créée : elles viennent "
                   "jour par jour.")
        if st.form_submit_button("Créer la campagne", type="primary"):
            coupon = ({"code": code.strip().upper(), "type_remise": type_r, "valeur": valeur,
                       "montant_min_ttc": minimum} if avec_coupon else None)
            _fin(actions.creer_campagne({"nom": nom.strip(), "canal": canal, "objectif": objectif, "theme": theme,
                                         "debut": debut, "fin": fin, "budget_ht": Decimal(str(budget)),
                                         "categorie_id": cat or None}, coupon))


@st.dialog("Inscrire au journal", width="large")
def fenetre_note(titre: str, permission: str, action: str, objet_type: str, objet_id: str, defaut: str) -> None:
    st.markdown(f"**{titre}**")
    texte = st.text_area("Contenu", value=defaut, height=120)
    st.caption("Rien n'est envoyé ni modifié dans la boutique : la demande est inscrite au journal, avec ton nom.")
    if st.button("Inscrire au journal", type="primary", disabled=not texte.strip()):
        _fin(actions.note_au_journal(permission, action, objet_type, objet_id, f"{titre} (non envoyé)",
                                     {"contenu": texte.strip()}))


# ================================================================ administration
@st.dialog("Inviter un utilisateur")
def fenetre_inviter() -> None:
    ref = actions.referentiel()
    nom = st.text_input("Nom d'utilisateur", max_chars=150)
    role = st.selectbox("Rôle", ref["roles"])
    st.caption(f"Compte créé dans {_base()}. Mot de passe provisoire affiché une seule fois, jamais journalisé. "
               "Aucun e-mail n'est envoyé : à transmettre de vive voix.")
    if st.button("Créer le compte", type="primary", disabled=not nom.strip()):
        statut, message, mot = actions.inviter_utilisateur(nom.strip(), role)
        if mot:
            st.session_state["mot_provisoire"] = (nom.strip(), mot)
        _fin((statut, message))


# ================================================================ lot 3 : clôture du mois
LIBELLES_RELEVE = {"commandes": "Commandes passées", "commandes_reconnues": "Commandes reconnues",
                   "ca_reconnu_ttc": "CA reconnu TTC", "rembourse_ttc": "Remboursements versés TTC",
                   "achats_ht": "Achats fournisseurs HT", "depenses_marketing_ht": "Dépenses marketing HT",
                   "valeur_stock_fin_ht": "Valeur du stock en fin de mois HT"}


def releve_en_table(releve: dict, actuel: dict | None = None) -> pd.DataFrame:
    lignes = []
    for k, lib in LIBELLES_RELEVE.items():
        v = releve.get(k)
        montant = k not in ("commandes", "commandes_reconnues")
        ligne = {"Chiffre": lib, "Relevé": F.montant(float(v), 3) if montant else F.nombre(v)}
        if actuel is not None:
            a = actuel.get(k)
            ecart = float(a) - float(v)
            ligne["Aujourd'hui"] = F.montant(float(a), 3) if montant else F.nombre(a)
            ligne["Écart"] = "–" if abs(ecart) < 0.0005 else (F.montant(ecart, 3) if montant else f"{ecart:+.0f}")
        lignes.append(ligne)
    return pd.DataFrame(lignes)


@st.dialog("Clôturer le mois", width="large")
def fenetre_cloture() -> None:
    e = actions.etat_clotures()
    if not e or e["prochain"] is None:
        st.info("Aucun mois à clôturer : tous les mois terminés de 2026 sont clos. Décembre se clôture à partir du "
                "1er janvier.")
        return
    p = e["prochain"]
    ligne = next(m for m in e["mois"] if m["mois"] == p)
    st.markdown(f"Prochain mois à clôturer : **{F.MOIS[p.month - 1]} {p.year}**, dans **{_base()}**. Les mois se clôturent dans l'ordre.")
    st.dataframe(releve_en_table(ligne["actuel"]), hide_index=True, width="stretch")
    st.caption("Ces chiffres deviennent le relevé figé du mois. Il ne se rouvre pas ; une action faite ensuite sur "
               "une commande du mois (retour tardif…) est datée d'aujourd'hui et apparaît comme un écart. "
               "Si la photo du stock de fin de mois manque, elle est prise maintenant, au coût actuel.")
    if st.button(f"Clôturer {p:%m/%Y}", type="primary"):
        _fin(actions.cloturer_mois(p))


# ================================================================ demandes au service client
@st.dialog("Traiter la demande", width="large")
def fenetre_demande(d: dict) -> None:
    st.markdown(f"**{d['demande_id']}** · {d['motif']} · commande {d['commande_id']} · {d['libelle_statut'].lower()}")
    st.markdown(f"> {d['message']}")
    if d["statut"] == "close":
        st.info("Cette demande est close.")
        return
    texte = st.text_area("Réponse au client", value=d.get("reponse") or "", height=140)
    st.caption("Aucun e-mail n'est envoyé : le client lit la réponse dans « Mes demandes ». "
               "Le journal garde l'action, pas le texte.")
    g, dr = st.columns(2)
    if g.button("Enregistrer la réponse", type="primary", disabled=not texte.strip()):
        _fin(actions.repondre_demande(d["demande_id"], d["commande_id"], texte))
    if dr.button("Clore la demande"):
        _fin(actions.clore_demande(d["demande_id"], d["commande_id"]))


def bloc_demandes(cle: str, commande_id: str | None = None, client_id: str | None = None,
                  client_fiche: str | None = None) -> None:
    """Bloc « Demandes au service client » des fiches commande et client (base des actions).
    client_fiche : client de la commande dans le DWH ; si la base des actions dit autre chose, on le signale."""
    from commun import composants as C
    with st.container(border=True):
        st.markdown("**Demandes au service client**")
        if not actions.disponible():
            st.caption("Les demandes ne sont pas disponibles dans la démo." if config.DEMO else
                       "Lecture impossible : " + (actions.raison_indisponible() or "actions indisponibles."))
            return
        liste = actions.demandes(commande_id=commande_id, client_id=client_id) or []
        if not liste:
            st.caption(f"Aucune demande dans {_base()}.")
        for d in liste:
            if client_fiche and d["client_id"] != client_fiche:
                st.warning(f"Dans {_base()}, la commande {d['commande_id']} appartient à {d['client_id']}, pas à "
                           f"{client_fiche} : les deux bases ont des commandes différentes sous ce numéro.")
            ligne, bouton = st.columns([4, 1], vertical_alignment="center")
            reponse = f" · répondu le {d['date_reponse']:%d/%m/%Y}" if d.get("date_reponse") else ""
            ligne.markdown(f"**{d['demande_id']}** · {d['motif']} · {d['date_demande']:%d/%m/%Y} · "
                           f"{'commande ' + d['commande_id'] + ' · ' if client_id else ''}{d['libelle_statut']}{reponse}  \n"
                           f"{d['message'][:160]}{'…' if len(d['message']) > 160 else ''}")
            with bouton:
                C.bouton_action("Traiter", f"{cle}_{d['demande_id']}", fenetre=lambda d=d: fenetre_demande(d),
                                droit="agir_ventes", disabled=d["statut"] == "close")
        st.markdown(C.source(f"sav.demande_client · {_base()}"), unsafe_allow_html=True)
