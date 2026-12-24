"""
Voix du client : thèmes, langue (français et derja en arabizi), polarité, incohérences entre texte et note, confrontation
des thèmes aux retards et retours réels. Vues courant.v_tm_avis, v_tm_avis_themes et v_tm_verification_faits.
Pour une année que l'analyse des textes ne couvre pas encore, l'écran montre les avis réels et leur note.
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import photo as P
from commun import format_fr as F
from commun.metier import numerique, texte_lisible

DERNIERE_ANNEE = P.lire()["annee_tm"]   # dernière année analysée par le text mining
TON = {"positif": "vert", "négatif": "rouge", "neutre": "neutre", "toutes": "bleu"}


def lire(sql, params=(), base="ANALYTICS"):
    """Une zone qui ne se lit pas n'empêche pas les autres de s'afficher."""
    try:
        return donnees.lire(sql, params, base=base), None
    except Exception as exc:  # noqa: BLE001
        return None, type(exc).__name__


def filtre(categorie, annee, alias="a", col_date="date_avis"):
    clauses, params = [], []
    if categorie:
        clauses.append(f"{alias}.categorie = ?")
        params.append(categorie)
    if annee:
        clauses.append(f"YEAR({alias}.{col_date}) = ?")
        params.append(annee)
    return (" WHERE " + " AND ".join(clauses)) if clauses else "", tuple(params)


etat = st.session_state.get("etat_donnees") or {}
date_donnees = etat.get("date_derniere_commande")
annee_max = date_donnees.year if date_donnees else 2026
C.entete("Voix du client", "Ce que disent les avis : thèmes, langue (français et derja en arabizi), polarité, "
         f"confrontation aux faits · text mining sur 2023 à {DERNIERE_ANNEE} ({P.libelle()}), avis réels jusqu'à "
         + (F.date_fr(date_donnees) if date_donnees else "la dernière chaîne de nuit"),
         ["courant.v_tm_avis · v_tm_avis_themes · v_tm_verification_faits (TuniShop_ANALYTICS)"])

cats, err_cats = lire("SELECT DISTINCT categorie FROM courant.v_tm_avis WHERE categorie IS NOT NULL ORDER BY categorie")
if err_cats:
    st.info(f"Text mining illisible ({err_cats}).")
    st.stop()
f1, f2, _ = st.columns([1.3, 1, 2])
choix_cat = ["Toutes les catégories"] + list(cats["categorie"])
categorie = f1.selectbox("Catégorie", choix_cat, key="vdc_categorie", label_visibility="collapsed")
choix_an = [f"2023 à {DERNIERE_ANNEE} (text mining)"] + [str(a) for a in range(annee_max, 2022, -1)]
periode = f2.selectbox("Période", choix_an, key="vdc_annee", label_visibility="collapsed")
cat = None if categorie == choix_cat[0] else categorie
an = None if periode == choix_an[0] else int(periode)

# ------------------------------------------------------------------ avis réels du DWH, par année (toutes années)
clauses_dwh = " WHERE p.categorie = ?" if cat else ""
reels, err_reels = lire(
    "SELECT d.annee, COUNT(*) AS nb_avis, AVG(CAST(f.note AS float)) AS note_moyenne, "
    "SUM(CASE WHEN f.note <= 2 THEN 1 ELSE 0 END) AS nb_notes_basses "
    "FROM bi.v_fact_avis AS f JOIN bi.v_dim_date AS d ON d.date_sk = f.date_avis_sk "
    "JOIN bi.v_dim_produit AS p ON p.produit_sk = f.produit_sk" + clauses_dwh + " GROUP BY d.annee",
    (cat,) if cat else (), base="DWH")
w_cat, p_cat = filtre(cat, None)
analyses, err_an = lire(
    "SELECT YEAR(a.date_avis) AS annee, COUNT(*) AS nb_commentes, "
    "SUM(CASE WHEN a.langue = 'derja' THEN 1 ELSE 0 END) AS nb_derja FROM courant.v_tm_avis AS a"
    + w_cat + " GROUP BY YEAR(a.date_avis)", p_cat)
if reels is not None:
    reels = numerique(reels, ["annee", "nb_avis", "note_moyenne", "nb_notes_basses"])
if analyses is not None:
    analyses = numerique(analyses, ["annee", "nb_commentes", "nb_derja"])


def avis_par_annee() -> None:
    with st.container(border=True):
        st.markdown(f"**Avis par année : réels et analysés** {C.source('bi.v_fact_avis (DWH) · courant.v_tm_avis')}",
                    unsafe_allow_html=True)
        if reels is None:
            st.caption(f"Lecture impossible ({err_reels}).")
            return
        t = reels.merge(analyses if analyses is not None else pd.DataFrame(columns=["annee"]), on="annee",
                        how="left").sort_values("annee", kind="stable")
        st.dataframe(pd.DataFrame({
            "Année": t["annee"].astype(int).astype(str),
            "Avis (réels)": t["nb_avis"].map(F.nombre),
            "Note moyenne": t["note_moyenne"].map(lambda v: F.nombre(v, 2) if pd.notna(v) else "–"),
            "Notes de 1 ou 2": t["nb_notes_basses"].map(F.nombre),
            "Commentaires analysés": [F.nombre(v) if pd.notna(v) else ("non analysé" if a > DERNIERE_ANNEE else "–")
                                           for v, a in zip(t.get("nb_commentes", pd.Series(dtype=float)), t["annee"])],
            "En derja": t.get("nb_derja", pd.Series(dtype=float)).map(lambda v: F.nombre(v) if pd.notna(v) else "–")}),
            hide_index=True, width="stretch")
        st.caption(f"Avis réels : tous les avis, commentés ou non. Commentaires analysés : avis avec un texte, passés "
                   f"dans le text mining, jusqu'à {DERNIERE_ANNEE} ({P.libelle()})."
                   + (f" {annee_max} : jusqu'au {F.date_fr(date_donnees)}." if date_donnees else ""))


# ================================================================== année sans text mining (2026)
if an and an > DERNIERE_ANNEE:
    r = reels[reels["annee"] == an] if reels is not None else pd.DataFrame()
    r1 = reels[reels["annee"] == an - 1] if reels is not None else pd.DataFrame()
    cartes = st.columns(4)
    with cartes[0]:
        C.carte_kpi(f"Avis {an}", F.nombre(r["nb_avis"].iloc[0]) if len(r) else "–", None, "neutre",
                    f"{F.nombre(r1['nb_avis'].iloc[0])} en {an - 1}" if len(r1) else "")
    with cartes[1]:
        C.carte_kpi("Note moyenne", F.nombre(r["note_moyenne"].iloc[0], 2) if len(r) else "–", None, "neutre",
                    f"{F.nombre(r1['note_moyenne'].iloc[0], 2)} en {an - 1}" if len(r1) else "")
    with cartes[2]:
        part = float(r["nb_notes_basses"].iloc[0]) / float(r["nb_avis"].iloc[0]) if len(r) and r["nb_avis"].iloc[0] else None
        C.carte_kpi("Notes de 1 ou 2", F.pct(part) if part is not None else "–", None, "neutre",
                    f"{F.nombre(r['nb_notes_basses'].iloc[0])} avis" if len(r) else "")
    with cartes[3]:
        C.carte_kpi("Thèmes et langue", "–", None, "neutre", f"text mining jusqu'à {DERNIERE_ANNEE}")
    st.write("")
    C.bandeau_limite(f"Le text mining s'arrête à {DERNIERE_ANNEE} ({P.libelle()}). Pour {an}, l'écran montre les "
                    "avis réels et leur note, sans thème ni langue ; il basculera seul à la prochaine photo.")
    g, d = st.columns([1, 1.4])
    with g:
        with st.container(border=True):
            st.markdown(f"**Répartition des notes, {an}** {C.source('bi.v_fact_avis')}", unsafe_allow_html=True)
            notes, err_n = lire(
                "SELECT f.note, COUNT(*) AS nb FROM bi.v_fact_avis AS f "
                "JOIN bi.v_dim_date AS d ON d.date_sk = f.date_avis_sk "
                "JOIN bi.v_dim_produit AS p ON p.produit_sk = f.produit_sk WHERE d.annee = ?"
                + (" AND p.categorie = ?" if cat else "") + " GROUP BY f.note", (an, cat) if cat else (an,), base="DWH")
            if err_n:
                st.caption(f"Lecture impossible ({err_n}).")
            elif notes.empty:
                st.caption("Aucun avis.")
            else:
                notes = numerique(notes, ["note", "nb"]).sort_values("note", ascending=False, kind="stable")
                tot = notes["nb"].sum()
                C.barres([(f"{int(n.note)} / 5", n.nb / notes["nb"].max(), f"{F.nombre(n.nb)} · {F.pct(n.nb / tot)}")
                          for n in notes.itertuples()])
    with d:
        avis_par_annee()
    st.stop()

# ================================================================== analyse des textes
an_analyse = an                    # None : toutes les années analysées
w, prm = filtre(cat, an_analyse)
res, err_res = lire(
    "SELECT COUNT(*) AS nb_commentes, SUM(CASE WHEN a.langue = 'derja' THEN 1 ELSE 0 END) AS nb_derja, "
    "COUNT(DISTINCT a.texte_nettoye) AS nb_formulations, "
    "SUM(CASE WHEN a.coherence LIKE 'texte %' THEN 1 ELSE 0 END) AS nb_incoherents FROM courant.v_tm_avis AS a" + w, prm)
wt, pt = filtre(cat, an_analyse, alias="t")
themes, err_th = lire(
    "SELECT t.theme, COUNT(*) AS mentions, SUM(CASE WHEN t.polarite = N'négatif' THEN 1 ELSE 0 END) AS negatives "
    "FROM courant.v_tm_avis_themes AS t" + wt + " GROUP BY t.theme ORDER BY COUNT(*) DESC, t.theme", pt)
langues, err_la = lire("SELECT a.langue, COUNT(*) AS avis FROM courant.v_tm_avis AS a" + w
                       + " GROUP BY a.langue ORDER BY COUNT(*) DESC, a.langue", prm)
wd = (w + " AND " if w else " WHERE ") + "a.langue = 'derja'"
expr, err_ex = lire(
    "SELECT TOP (5) a.texte_nettoye AS expression, MAX(a.texte_fr) AS sens, MAX(a.polarite_globale) AS polarite, "
    "COUNT(*) AS avis FROM courant.v_tm_avis AS a" + wd + " GROUP BY a.texte_nettoye ORDER BY COUNT(*) DESC, "
    "a.texte_nettoye", prm)
verif, err_ve = lire("SELECT theme, polarite, avis, part_colis_en_retard, part_retour, motifs_lies, "
                     "part_retour_motif_lie FROM courant.v_tm_verification_faits ORDER BY avis DESC, theme, polarite")

res = numerique(res, ["nb_commentes", "nb_derja", "nb_formulations", "nb_incoherents"]).iloc[0] \
    if res is not None and len(res) else None
themes = numerique(themes, ["mentions", "negatives"]) if themes is not None else None
verif = numerique(verif, ["avis", "part_colis_en_retard", "part_retour", "part_retour_motif_lie"]) \
    if verif is not None else None


def taux_pondere(t: pd.DataFrame, col: str):
    t = t.dropna(subset=[col])
    return None if t.empty or t["avis"].sum() == 0 else float((t[col] * t["avis"]).sum() / t["avis"].sum())


# conclusion de la confrontation aux faits (toutes catégories, toute la période)
r_liv = r_neg_autres = r_pos = None
suit_la_note = None
if verif is not None and len(verif):
    neg = verif[verif["polarite"] == "négatif"]
    liv = neg[neg["theme"] == "Livraison"]
    r_liv = None if liv.empty else float(liv["part_colis_en_retard"].iloc[0])
    r_neg_autres = taux_pondere(neg[neg["theme"] != "Livraison"], "part_colis_en_retard")
    r_pos = taux_pondere(verif[verif["polarite"] == "positif"], "part_colis_en_retard")
    if r_liv is not None and r_neg_autres is not None:
        suit_la_note = r_liv <= r_neg_autres + 0.03

# ------------------------------------------------------------------ cartes
if reels is not None:
    nb_reels = reels[(reels["annee"] == an) if an else (reels["annee"] <= DERNIERE_ANNEE)]["nb_avis"].sum()
else:
    nb_reels = None
cartes = st.columns(5)
with cartes[0]:
    C.carte_kpi("Avis", F.nombre(nb_reels) if nb_reels is not None else "–", None, "neutre",
                "commentés ou non (réels)")
with cartes[1]:
    C.carte_kpi("Avec commentaire", F.nombre(res.nb_commentes) if res is not None else "–", None, "neutre",
                f"{F.pct(res.nb_commentes / nb_reels)} des avis" if res is not None and nb_reels else "")
part_derja = res.nb_derja / res.nb_commentes if res is not None and res.nb_commentes else None
with cartes[2]:
    C.carte_kpi("En derja", F.nombre(res.nb_derja) if res is not None else "–", None, "neutre",
                f"{F.pct(part_derja)} des commentaires" if part_derja is not None else "")
with cartes[3]:
    C.carte_kpi("Formulations distinctes", F.nombre(res.nb_formulations) if res is not None else "–", None, "neutre",
                "phrases différentes")
with cartes[4]:
    C.carte_kpi("Incohérences texte / note", F.nombre(res.nb_incoherents) if res is not None else "–", None,
                "neutre", "texte positif et note basse, ou l'inverse")
st.write("")

# ------------------------------------------------------------------ à retenir
constats = []
if part_derja is not None:
    constats.append(f"{F.pct(part_derja, 0)} des commentaires sont en derja")
if themes is not None and len(themes):
    constats.append(f"le thème « {themes.iloc[0]['theme']} » domine ({F.nombre(themes.iloc[0]['mentions'])} mentions)")
if suit_la_note is not None:
    constats.append("le texte suit la note, pas l'événement vécu" if suit_la_note
                    else "les plaintes de livraison reflètent de vrais retards")
if constats:
    C.ligne_a_traiter("À retenir", " ; ".join(constats) + ".", "bleu")
C.bandeau_photo()

# ------------------------------------------------------------------ thèmes | langue
g, d = st.columns([1.15, 1])
with g:
    with st.container(border=True):
        st.markdown(f"**Volume par thème** {C.source('courant.v_tm_avis_themes · un avis peut en avoir plusieurs')}",
                    unsafe_allow_html=True)
        if err_th:
            st.caption(f"Lecture impossible ({err_th}).")
        elif themes.empty:
            st.caption("Aucun avis commenté pour ce filtre.")
        else:
            maxi = float(themes["mentions"].max()) or 1.0
            C.barres([(str(t.theme), t.mentions / maxi,
                       f"{F.nombre(t.mentions)} · {F.pct(t.negatives / t.mentions if t.mentions else None, 0)} nég.")
                      for t in themes.head(8).itertuples()])
            st.caption("Nombre de mentions, puis part de mentions négatives.")
with d:
    with st.container(border=True):
        st.markdown(f"**Langue** {C.source('courant.v_tm_avis')}", unsafe_allow_html=True)
        if err_la:
            st.caption(f"Lecture impossible ({err_la}).")
        elif langues.empty:
            st.caption("Aucun avis commenté pour ce filtre.")
        else:
            langues = numerique(langues, ["avis"])
            tot = langues["avis"].sum()
            C.barres([(str(l.langue).capitalize(), l.avis / tot, f"{F.nombre(l.avis)} · {F.pct(l.avis / tot, 0)}")
                      for l in langues.itertuples()])
            if expr is not None and len(expr):
                st.markdown("**Expressions derja les plus fréquentes**")
                st.dataframe(pd.DataFrame({
                    "Expression": expr["expression"], "Sens": expr["sens"].fillna("–"),
                    "Polarité": expr["polarite"].fillna("–"), "Avis": expr["avis"].map(F.nombre)}),
                    hide_index=True, width="stretch")

# ------------------------------------------------------------------ le texte suit-il les faits ?
with st.container(border=True):
    st.markdown(f"**Le texte suit-il les faits ?** {C.source('courant.v_tm_verification_faits · retards et retours réels')}",
                unsafe_allow_html=True)
    if err_ve:
        st.caption(f"Lecture impossible ({err_ve}).")
    elif verif.empty:
        st.caption("Confrontation non publiée.")
    else:
        if suit_la_note is not None:
            debut = (f"Les avis négatifs ont plus de retards que les positifs ({F.pct(r_neg_autres)} contre "
                     f"{F.pct(r_pos)}). " if r_pos is not None else "")
            if suit_la_note:
                txt = (debut + "Mais un avis qui parle de livraison n'en a pas plus qu'un autre avis négatif : "
                       f"{F.pct(r_liv)} contre {F.pct(r_neg_autres)}. Le texte suit la note, pas l'événement vécu.")
            else:
                txt = (debut + f"Et un avis qui parle de livraison en a nettement plus : {F.pct(r_liv)} contre "
                       f"{F.pct(r_neg_autres)}. Les plaintes de livraison reflètent de vrais retards.")
            C.ligne_a_traiter("", "Conclusion. " + txt, "orange")
        ordre = {"négatif": 0, "neutre": 1, "positif": 2, "toutes": 3}
        v = verif.assign(o=verif["polarite"].map(ordre).fillna(4)).sort_values(["o", "avis"], ascending=[True, False])

        def motif(r) -> str:
            if pd.isna(r.part_retour_motif_lie):
                return "–"
            codes = (", ".join(texte_lisible(m.strip().replace("_", " ")) for m in str(r.motifs_lies).split(","))
                     if pd.notna(r.motifs_lies) else "")
            return F.pct(r.part_retour_motif_lie) + (f" ({codes})" if codes else "")
        st.dataframe(pd.DataFrame({
            "Thème": v["theme"], "Polarité": v["polarite"], "Avis": v["avis"].map(F.nombre),
            "Colis en retard": v["part_colis_en_retard"].map(F.pct), "Retour": v["part_retour"].map(F.pct),
            "Retour pour le motif lié": [motif(r) for r in v.itertuples()]}), hide_index=True, width="stretch")
        st.caption(f"Toutes catégories, 2023 à {DERNIERE_ANNEE} : la confrontation n'est pas recalculée par filtre. Retour pour le "
                   "motif lié : par exemple, un retour pour « taille inadaptée » quand l'avis parle de taille.")

avis_par_annee()
