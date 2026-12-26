"""
Requêteur : poser une question aux données sans écrire de SQL.

Cinq onglets : Guidé (sujet, indicateurs, axes, filtres, visuel), Question (la même chose, écrite en français), SQL (réservé au rôle Analyste),
Mes requêtes (tableau de bord et requêtes enregistrées), Catalogue (les indicateurs, leur définition, et ce que le requêteur sait lire).
Règles et SQL : commun/requeteur.py. Lecture des questions : commun/question.py. Éditeur SQL et ses barrières : commun/editeur_sql.py. Affichage : commun/visuels.py. Enregistrement et journal : commun/suivi_requeteur.py.
"""
from __future__ import annotations

import zlib
from datetime import date

import pandas as pd
import streamlit as st

from commun import composants as C
from commun import donnees
from commun import editeur_sql as X
from commun import format_fr as F
from commun import question as N
from commun import recherche as R
from commun import requeteur as Q
from commun import suivi_requeteur as S
from commun import visuels as V

ONGLETS = ["Guidé", "Question", "SQL", "Mes requêtes", "Catalogue"]
SOUS_TITRES = {
    "Guidé": "Cocher les données, choisir le visuel. La requête s'écrit toute seule, en lecture seule.",
    "Question": "Poser la question en français, même avec des fautes.",
    "SQL": "Écrire la requête soi-même, sur les vues du requêteur seulement. Réservé au rôle Analyste.",
    "Mes requêtes": "Les requêtes épinglées forment un tableau de bord. Leur largeur vient de la taille choisie.",
    "Catalogue": "Les indicateurs, leur définition, et ce que le requêteur sait lire.",
}
ICONES = {"tableau": ":material/table:", "barres": ":material/bar_chart:", "courbe": ":material/show_chart:",
          "anneau": ":material/donut_large:", "secteurs": ":material/pie_chart:", "carte": ":material/looks_one:"}
DEPART = Q.Choix("commandes", ["KPI-04"], ["canal"], visuel="barres")

etat = st.session_state.get("etat_donnees") or {}
DATE = etat.get("date_derniere_commande") or date.today()
NUIT = etat.get("date_fin_dernier_lot_reussi")
E = st.session_state


def charger(c: Q.Choix) -> None:
    """Met un choix complet dans l'écran : au départ, et quand une requête enregistrée s'ouvre."""
    E["rq_choix"] = c
    E["rq_version"] = E.get("rq_version", 0) + 1               # nouveaux composants, donc nouvelles valeurs de départ


if "rq_choix" not in E:
    charger(DEPART)
if "rq_ouvrir" in E:                                           # posé par « Ouvrir », avant le choix de l'onglet
    charger(E.pop("rq_ouvrir"))
    E["rq_onglet"] = "Guidé"
if "rq_sql_ouvrir" in E:
    E["rq_sql_depart"] = E.pop("rq_sql_ouvrir")
    E["rq_sql_version"] = E.get("rq_sql_version", 0) + 1
    E.pop("rq_sql_resultat", None)
    E["rq_onglet"] = "SQL"

haut, droite = st.columns([1.7, 1.9], vertical_alignment="bottom")
with droite:
    onglet = st.segmented_control("Onglet", ONGLETS, default=None if "rq_onglet" in E else "Guidé", key="rq_onglet",
                                  label_visibility="collapsed") or "Guidé"
with haut:
    C.entete("Requêteur", SOUS_TITRES[onglet])

if etat and etat.get("statut_dernier_lot") not in (None, "SUCCES", "AVERTISSEMENT"):
    C.ligne_a_traiter("!", f"La dernière chaîne de nuit n'a pas réussi. Les chiffres sont ceux du {F.date_heure_fr(NUIT)}.", "orange")


def fraicheur() -> str:
    return f"Données au {F.date_heure_fr(NUIT)}" if NUIT else f"Données au {F.date_fr(DATE)}"


@st.cache_data(ttl=3600, show_spinner=False)
def valeurs_filtre(sujet: str, axe: str) -> list[str]:
    v = [str(x) for x in donnees.lire(Q.valeurs_axe(sujet, axe), (), "REQUETEUR")["valeur"] if x is not None]
    return sorted(v, key=lambda x: Q.cle_tri(axe, x))


# ================================================================ onglet Guidé
def choisir() -> Q.Choix:
    """Sujet, indicateurs, axes, période et filtres."""
    c: Q.Choix = E["rq_choix"]
    n = E["rq_version"]

    st.markdown("**1 · Sujet**")
    sujet = st.selectbox("Sujet", list(Q.SUJETS), index=list(Q.SUJETS).index(c.sujet), format_func=lambda x: Q.SUJETS[x].libelle,
                         key=f"rq_sujet_{n}", label_visibility="collapsed")
    s = Q.SUJETS[sujet]
    if sujet != c.sujet:                                       # autre sujet : on repart de son premier indicateur
        charger(Q.Choix(sujet, [s.indicateurs[0].code], ["mois"], periode=c.periode, debut=c.debut, fin=c.fin, visuel="courbe", taille=c.taille))
        st.rerun()
    st.caption(f"Grain : {s.grain}.")

    st.markdown("**2 · Indicateurs**")
    indicateurs, serre = [], st.container(gap="xsmall")
    for i in s.indicateurs:
        k = i.fiche
        if serre.checkbox(i.nom, value=i.code in c.indicateurs, key=f"rq_i_{n}_{i.code}",
                       help=f"**{i.code} · {k['nom']}**  \n{k['definition']}  \nDate retenue : {k['date'].lower()}.  \nSe cumule : {k['cumul'].lower()}."):
            indicateurs.append(i.code)

    st.markdown("**3 · Axes, deux au plus**")
    permis, choisis = Q.axes_permis(sujet, indicateurs), []
    tous = Q.axes_permis(sujet, [])
    coches = [a for a in tous if E.get(f"rq_a_{n}_{a}", a in c.axes) and a in permis]
    moities = [x.container(gap="xsmall") for x in st.columns(2)]
    for rang, a in enumerate(tous):
        cle = f"rq_a_{n}_{a}"
        hors, plein = a not in permis, len(coches) >= 2 and a not in coches
        if hors and E.get(cle):
            E[cle] = False                                     # l'indicateur ajouté n'a pas cet axe
        if moities[rang * 2 // len(tous)].checkbox(Q.AXES[a].libelle, key=cle, disabled=hors or plein, **({} if cle in E else {"value": a in c.axes and not hors}),
                       help="Pas dans les axes de tous les indicateurs cochés." if hors else ("Deux axes au plus." if plein else None)):
            choisis.append(a)

    st.markdown("**4 · Période et filtres**")
    periodes = Q.periodes(DATE)
    periode = st.selectbox("Période", list(periodes), index=list(periodes).index(c.periode) if c.periode in periodes else 0,
                           format_func=periodes.get, key=f"rq_p_{n}", label_visibility="collapsed")
    debut = fin = None
    annees: list[str] = []
    if periode == "annees":
        toutes = [str(a) for a in range(Q.PREMIERE_ANNEE, DATE.year + 1)][-Q.ANNEES_MAX:]
        depart = c.annees or toutes[-2:]
        rangee = st.container(horizontal=True)
        for a in toutes:
            if rangee.checkbox(a, a in depart, key=f"rq_an_{n}_{a}"):
                annees.append(a)
        if not annees:
            st.caption(f"Aucune année cochée : {periodes['a-date'].lower()}.")
            periode = "a-date"
        elif len(annees) == 1:
            st.caption("Une seule année cochée : cocher une deuxième année pour comparer.")
        elif str(DATE.year) in annees and (DATE.month, DATE.day) != (12, 31):
            st.caption(f"{DATE.year} n'est pas finie : toutes les années s'arrêtent au {DATE:%d/%m}.")
    elif "annee" in choisis and periode != "perso":
        st.caption("Une seule année dans la période. Pour les mettre côte à côte, choisir « Comparer plusieurs années ».")
    if periode == "perso":
        g, d = st.columns(2)
        debut = g.date_input("Du", date.fromisoformat(c.debut) if c.debut else date(DATE.year, 1, 1), format="DD/MM/YYYY", key=f"rq_d_{n}")
        fin = d.date_input("Au", date.fromisoformat(c.fin) if c.fin else DATE, format="DD/MM/YYYY", key=f"rq_f_{n}")
    filtrables = [a for a in permis if not Q.AXES[a].temps]
    cle = f"rq_fa_{n}"
    if cle in E:
        E[cle] = [a for a in E[cle] if a in filtrables]
    filtres = {}
    for a in st.multiselect("Filtrer par", filtrables, key=cle, format_func=lambda x: Q.AXES[x].libelle, placeholder="Ajouter un filtre",
                            **({} if cle in E else {"default": [a for a in c.filtres if a in filtrables]})):
        try:
            possibles = valeurs_filtre(sujet, a)
        except Exception as exc:
            st.caption(V.message_erreur(exc))
            continue
        v = st.multiselect(Q.AXES[a].libelle, possibles, default=[x for x in c.filtres.get(a, []) if x in possibles],
                           format_func=lambda x, a=a: V.etiquette(a, x), key=f"rq_fv_{n}_{a}", placeholder="Toutes les valeurs")
        if v:
            filtres[a] = v
        elif a not in choisis:
            st.caption(f"Aucune valeur choisie : rien n'est filtré. Pour comparer les valeurs entre elles, cocher l'axe « {Q.AXES[a].libelle} ».")

    nouveau = Q.Choix(sujet, indicateurs, choisis, filtres, periode, debut and debut.isoformat(), fin and fin.isoformat(),
                      E.get(f"rq_v_{n}", c.visuel), c.taille, c.valeurs, c.comparer, annees)
    return nouveau


def habiller(c: Q.Choix, n, rangs: tuple[str, str] = ("5 · ", "6 · ")) -> None:
    """Visuel, taille et options, au-dessus de l'aperçu : on voit tout de suite l'effet de chaque choix."""
    raisons = Q.raisons(c)
    if raisons[c.visuel]:                                      # le visuel d'avant n'a plus de sens : on prend le plus naturel
        c.visuel = next((v for v in (("carte",) if not c.axes_lus else ("courbe", "barres")) if not raisons[v]), "tableau")
    st.markdown(f"**{rangs[0]}Visuel**")
    for colonne, v in zip(st.columns(6), Q.VISUELS):
        if colonne.button(Q.VISUELS[v], key=f"rq_b_{n}_{v}", icon=ICONES[v], width="stretch", disabled=bool(raisons[v]),
                          type="primary" if v == c.visuel else "secondary", help=raisons[v] and raisons[v][0].upper() + raisons[v][1:] + "."):
            E[f"rq_v_{n}"] = v
            st.rerun()
    groupes: dict[str, list[str]] = {}
    for v, r in raisons.items():
        if r:
            groupes.setdefault(r, []).append(Q.VISUELS[v])
    if groupes:
        st.caption("Grisés. " + " · ".join(f"**{', '.join(v)}** : {r}" for r, v in groupes.items()))
    st.markdown(f"**{rangs[1]}Taille et options**")
    t, o1, o2 = st.columns([1.3, 1, 1.4], vertical_alignment="center")
    c.taille = t.segmented_control("Taille", list(Q.TAILLES), default=c.taille, format_func=Q.TAILLES.get, key=f"rq_t_{n}",
                                   label_visibility="collapsed") or c.taille
    c.valeurs = o1.checkbox("Afficher les valeurs", c.valeurs, key=f"rq_val_{n}")
    pourquoi = V.compare_possible(c, Q.bornes(c, DATE)[0])
    c.comparer = o2.checkbox("Comparer à l'année précédente", c.comparer, key=f"rq_cmp_{n}", disabled=bool(pourquoi),
                             help=pourquoi and pourquoi[0].upper() + pourquoi[1:] + ".") and not pourquoi


@st.dialog("Enregistrer la requête")
def fenetre_enregistrer(c: Q.Choix, mode: str = "guide") -> None:
    nom = st.text_input("Nom", Q.titre(c), max_chars=120)
    epingler = st.checkbox("Épingler à mon tableau de bord", True)
    partager = st.checkbox("Partager : les autres comptes peuvent l'ouvrir, pas la modifier", False)
    if c.periode == "a-date":
        st.caption("Période « à date » : la requête suivra les nouvelles données, nuit après nuit.")
    if st.button("Enregistrer", type="primary", disabled=not nom.strip()):
        try:
            S.enregistrer(nom, c, epingler, partager, mode)
        except Exception as exc:
            st.error(f"Rien n'a été enregistré ({exc if isinstance(exc, (ValueError, PermissionError)) else type(exc).__name__}).")
            return
        E["rq_message"] = f"Requête « {nom.strip()} » enregistrée."
        st.rerun()


def lire(c: Q.Choix, requete_id: int | None = None, question: str | None = None, inconnus: list[str] | None = None) -> tuple[pd.DataFrame, date, date]:
    debut, fin = Q.bornes(c, DATE)
    df = V.lire(c, debut, fin, requete_id, question, inconnus)
    if c.comparer and not V.compare_possible(c, debut):
        df = V.avec_annee_precedente(c, df, debut, fin, requete_id)
    return df, debut, fin


def guide() -> None:
    gauche, droite = st.columns([1, 2.4])
    with gauche, st.container(border=True):
        c = choisir()
    with droite:
        if message := E.pop("rq_message", None):
            st.success(message)
        if not c.indicateurs:
            st.info("Cocher au moins un indicateur.")
            return
        if c.periode == "perso" and c.debut > c.fin:
            st.warning("La date de début est après la date de fin.")
            return
        with st.container(border=True):
            habiller(c, E["rq_version"])
        apercu(c)


def apercu(c: Q.Choix, question: str | None = None, inconnus: list[str] | None = None) -> None:
    """Le résultat, le tableau, la requête et les boutons : les mêmes pour Guidé et Question."""
    with st.container():
        try:
            Q.valider(c)
            df, debut, fin = lire(c, None, question, inconnus)
        except Q.ChoixRefuse as exc:
            st.warning(str(exc))
            return
        except Exception as exc:
            st.warning(V.message_erreur(exc), icon=":material/database_off:")
            return
        if len(df) > Q.LIGNES_MAX:
            st.warning(f"Plus de {F.nombre(Q.LIGNES_MAX)} lignes : seules les premières sont montrées. Ajouter un filtre ou retirer un axe.")
            df = df.head(Q.LIGNES_MAX)
        with st.container(border=True):
            st.markdown(f"#### {Q.titre(c, DATE)}")
            filtres = " · ".join(f"{Q.AXES[a].libelle} : {', '.join(V.etiquette(a, x) for x in v)}" for a, v in c.filtres.items())
            st.caption(fraicheur() + (f" · {filtres}" if filtres else ""))
            V.montrer(c, df)
        if c.visuel != "tableau":
            with st.expander("Voir en tableau"):
                V.grille(c, df)
        with st.expander("Voir la requête générée"):
            st.code(Q.litterale(*Q.construire(c, debut, fin)), language="sql")
            st.caption("Lisible telle quelle dans SSMS, sur la base TuniShop_DWH.")
            if not X.raison():
                st.button("Ouvrir dans l'éditeur SQL", key="rq_vers_sql", icon=":material/code:", on_click=vers_sql,
                          args=(Q.litterale(*Q.construire(c, debut, fin)),))
        raison = S.raison()
        b1, b2, _ = st.columns([1.3, 1, 1.6])
        if b1.button("Enregistrer la requête", type="primary", icon=":material/bookmark:", disabled=bool(raison), help=raison,
                     key="rq_enregistrer", width="stretch"):
            fenetre_enregistrer(c, "question" if question else "guide")
        b2.download_button("Exporter en CSV", V.csv(c, df, DATE, NUIT, debut, fin), file_name="requeteur.csv", mime="text/csv",
                           icon=":material/download:", key="rq_csv", width="stretch")
        st.caption(f"Lecture seule · {F.nombre(Q.LIGNES_MAX)} lignes au plus · 30 s au plus"
                   + (" · exécution journalisée" if E.get("rq_journal_ok") else " · journal indisponible"))


# ================================================================ onglet Question
EXEMPLES = ["chiffre d'affaires par canal en 2025", "chiffre d'affaires par année et par mois", "taux de retard par transporteur",
            "taux de retour de la mode femme"]


@st.cache_resource(ttl=3600, show_spinner="Lecture du vocabulaire...")
def vocabulaire(jour: date) -> N.Vocabulaire:
    """Mots connus : le catalogue, les synonymes, et les valeurs présentes dans les données. Relu chaque heure."""
    lues = {a: [str(x) for x in donnees.lire(Q.valeurs_axe(sujet, a), (), "REQUETEUR")["valeur"] if x is not None]
            for a, sujet in N.SOURCES.items()}
    return N.vocabulaire(lues | N.VALEURS_FIXES)


def essayer(exemple: str) -> None:
    E["rq_question"] = exemple


def questionner() -> None:
    if message := E.pop("rq_message", None):
        st.success(message)
    texte = st.text_input("Question", key="rq_question", max_chars=300, label_visibility="collapsed",
                          placeholder="Exemple : marge brute par univers en 2025").strip()
    for colonne, exemple in zip(st.columns(len(EXEMPLES)), EXEMPLES):
        colonne.button(exemple, key=f"rq_ex_{EXEMPLES.index(exemple)}", on_click=essayer, args=(exemple,), width="stretch")
    if not texte:
        st.caption("Une question contient un indicateur, et si besoin un axe (« par canal »), un filtre (« à Sfax ») et une période (« en mars 2026 »). "
                   "Aucune intelligence artificielle : des règles, donc toujours la même réponse à la même question.")
        return
    try:
        r = N.comprendre(texte, vocabulaire(DATE), DATE)
    except Exception as exc:
        st.warning(V.message_erreur(exc), icon=":material/database_off:")
        return
    corrections = ("Fautes corrigées : " + ", ".join(f"« {a} » lu « {b} »" for a, b in r.corrections)) if r.corrections else ""
    if not r.choix:
        posees = E.setdefault("rq_refusees", set())
        if texte not in posees:
            posees.add(texte)
            S.journaliser(None, "refusee", None, 0, r.refus, None, texte, r.inconnus)
        st.warning(r.refus)
        if corrections:
            st.caption(corrections)
        if r.inconnus:
            st.caption("Mots non compris : " + ", ".join(f"« {m} »" for m in r.inconnus))
        if r.suggestions:
            st.caption("Indicateurs proches : " + ", ".join(r.suggestions) + ". La liste complète est dans l'onglet Catalogue.")
        return
    with st.container(border=True):
        g, d = st.columns([3.6, 1], vertical_alignment="center")
        g.markdown("**Compris**  \n" + " · ".join(f"{k} : **{v}**" for k, v in r.compris))
        if corrections:
            g.caption(corrections)
        d.button("Ajuster dans Guidé", key="rq_ajuster", icon=":material/tune:", on_click=ajuster, args=(r.choix,))
    if r.inconnus:
        st.warning("Mots non compris : " + ", ".join(f"« {m} »" for m in r.inconnus) + ". **Le résultat n'en tient pas compte.**")
    for phrase in r.laisses:
        st.warning(phrase)
    n = f"q{zlib.crc32(texte.encode())}"                       # une autre question repart de zéro
    c = r.choix
    c.visuel = E.get(f"rq_v_{n}", c.visuel)
    with st.container(border=True):
        habiller(c, n, ("", ""))
    apercu(c, texte, r.inconnus)


def ajuster(c: Q.Choix) -> None:
    E["rq_ouvrir"] = c


# ================================================================ onglet SQL
SQL_DEPART = """SELECT gouvernorat,
       COUNT(*)               AS commandes,
       SUM(montant_total_ttc) AS ca_reconnu_ttc
FROM requeteur.v_commandes
WHERE est_reconnue = 1 AND annee = 2025
GROUP BY gouvernorat
ORDER BY ca_reconnu_ttc DESC"""


def vers_sql(sql: str) -> None:
    E["rq_sql_ouvrir"] = sql


def saisir(vues: dict) -> tuple[str, bool]:
    """L'éditeur. Rend (texte, vrai si « Lancer » vient d'être demandé)."""
    depart, n = E.get("rq_sql_depart", SQL_DEPART), E.get("rq_sql_version", 0)
    try:
        from code_editor import code_editor
    except ImportError:                                        # composant non installé : même écran, sans suggestions
        texte = st.text_area("Requête SQL", depart, height=240, key=f"rq_sql_texte_{n}", max_chars=X.LONGUEUR_MAX)
        lance = st.button("Lancer", type="primary", icon=":material/play_arrow:", key="rq_sql_lancer")
        st.caption("Suggestions absentes : pip install -r requirements.txt.")
        return texte, lance
    r = code_editor(depart, lang="sql", height=[9, 22], key=f"rq_sql_editeur_{n}", response_mode="blur", completions=X.suggestions(vues),
                    options={"enableBasicAutocompletion": True, "enableLiveAutocompletion": True, "showLineNumbers": True},
                    buttons=[{"name": "Lancer", "feather": "Play", "primary": True, "alwaysOn": True, "hasText": True, "showWithIcon": True,
                              "commands": ["submit"], "style": {"bottom": "0.5rem", "right": "0.5rem", "backgroundColor": "#FFFFFF", "border": "1px solid #134E5E",
                                                           "padding": "0.35rem 0.9rem", "borderRadius": "0.5rem"}}])
    lance = r["type"] == "submit" and r["id"] != E.get("rq_sql_dernier")      # le composant redonne sa dernière réponse à chaque affichage
    if lance:
        E["rq_sql_dernier"] = r["id"]
    return r["text"] or depart, lance


@st.dialog("Enregistrer la requête SQL")
def fenetre_enregistrer_sql(sql: str) -> None:
    nom = st.text_input("Nom", max_chars=120)
    epingler = st.checkbox("Épingler à mon tableau de bord", True)
    partager = st.checkbox("Partager : les autres comptes Analyste peuvent l'ouvrir, pas la modifier", False)
    st.caption("Les dates écrites dans la requête ne bougent pas : elle ne suivra pas les nouvelles données d'elle-même.")
    if st.button("Enregistrer", type="primary", disabled=not nom.strip()):
        try:
            S.enregistrer_sql(nom, sql, epingler, partager)
        except Exception as exc:
            st.error(f"Rien n'a été enregistré ({exc if isinstance(exc, (ValueError, PermissionError)) else type(exc).__name__}).")
            return
        E["rq_message"] = f"Requête « {nom.strip()} » enregistrée."
        st.rerun()


def grille_sql(df: pd.DataFrame, hauteur: int = 420) -> None:
    formats = {c: st.column_config.NumberColumn(format="localized") for c in df.columns if V.est_nombre(df[c]) and c.lower() != "annee"}
    st.dataframe(df, hide_index=True, width="stretch", height=hauteur if len(df) * 35 + 40 > hauteur else "auto", column_config=formats)


def editeur() -> None:
    if raison := X.raison():
        st.info(raison, icon=":material/lock:")
        return
    if message := E.pop("rq_message", None):
        st.success(message)
    try:
        vues = X.colonnes_des_vues()
    except Exception as exc:
        st.warning(V.message_erreur(exc), icon=":material/database_off:")
        return
    texte, lance = saisir(vues)
    st.caption(f"Ctrl + Entrée pour lancer, Ctrl + Espace pour les suggestions. Lecture seule · {F.nombre(Q.LIGNES_MAX)} lignes au plus · "
               f"{X.DELAI_S} s au plus · chaque exécution est journalisée, refus compris.")
    if lance:
        E.pop("rq_sql_resultat", None)
        try:
            with st.spinner("Lecture..."):
                E["rq_sql_resultat"] = (texte, X.executer(texte))
        except Exception as exc:
            E["rq_sql_resultat"] = (texte, X.expliquer(exc, texte))
    if "rq_sql_resultat" in E:
        lue, r = E["rq_sql_resultat"]
        if isinstance(r, str):
            st.warning(r)
        else:
            resultat_sql(lue, r, texte)
    with st.expander("Vues et colonnes"):
        noms = {s.vue: s for s in Q.SUJETS.values()}
        vue = st.selectbox("Vue", list(vues), format_func=lambda v: f"requeteur.{v}" + (f" · {noms[v].libelle}" if v in noms else ""), key="rq_sql_vue")
        if vue in noms:
            st.caption(f"Grain : {noms[vue].grain}. Une colonne est_... vaut 0 ou 1 : elle se somme pour compter.")
        st.dataframe(pd.DataFrame({"Colonne": list(vues[vue]), "Type": list(vues[vue].values())}), hide_index=True, width="stretch")


def resultat_sql(lue: str, r: X.Resultat, texte: str) -> None:
    with st.container(border=True):
        st.markdown(f"#### {F.nombre(len(r.df))} ligne{'s' if len(r.df) > 1 else ''}")
        st.caption(f"{fraicheur()} · lu en {F.nombre(r.duree_ms)} ms" + ("" if E.get("rq_journal_ok") else " · journal indisponible"))
        if texte.strip() != lue.strip():
            st.caption("La requête a changé depuis : ce résultat est celui de la version lancée.")
        if r.tronque:
            st.warning(f"Plus de {F.nombre(Q.LIGNES_MAX)} lignes : seules les premières sont montrées. Ajouter un filtre ou un GROUP BY.")
        if r.df.empty:
            st.info("La requête est juste, mais ne rend aucune ligne.")
        else:
            grille_sql(r.df)
    b1, b2, _ = st.columns([1.3, 1, 1.6])
    if b1.button("Enregistrer la requête", type="primary", icon=":material/bookmark:", key="rq_sql_enregistrer", width="stretch"):
        fenetre_enregistrer_sql(lue)
    b2.download_button("Exporter en CSV", X.csv(lue, r.df, NUIT), file_name="requete_sql.csv", mime="text/csv", icon=":material/download:",
                       key="rq_sql_csv", width="stretch")


# ================================================================ onglet Mes requêtes
@st.dialog("Renommer la requête")
def fenetre_renommer(requete_id: int, ancien: str) -> None:
    nom = st.text_input("Nom", ancien, max_chars=120)
    if st.button("Renommer", type="primary", disabled=not nom.strip()):
        agir(S.renommer, requete_id, nom)
        st.rerun()


def agir(action, *args) -> None:
    try:
        action(*args)
    except Exception as exc:
        E["rq_erreur"] = f"Rien n'a changé ({exc if isinstance(exc, (ValueError, PermissionError)) else type(exc).__name__})."


def ouvrir(configuration: str, mode: str = "guide") -> None:
    try:
        if mode == "sql":
            E["rq_sql_ouvrir"] = S.texte_sql(configuration)
            return
        E["rq_ouvrir"] = Q.Choix.depuis_json(configuration)
    except ValueError as exc:
        E["rq_erreur"] = f"Cette requête ne s'ouvre plus : {exc}"


UNITES = {"petit": 1, "moyen": 2, "grand": 4}


def tableau_de_bord(epinglees: pd.DataFrame) -> None:
    """Quatre unités par ligne : petit = 1, moyen = 2, grand = 4."""
    cartes = []
    for r in epinglees.itertuples():
        if r.mode == "sql":
            cartes.append((r, None))
            continue
        try:
            cartes.append((r, Q.Choix.depuis_json(r.configuration)))
        except Q.ChoixRefuse as exc:
            st.caption(f"« {r.nom} » ne s'affiche plus : {exc}")
    lignes, place = [], 0
    for r, c in cartes:
        u = UNITES[c.taille if c else "moyen"]
        if not lignes or place + u > 4:
            lignes.append([])
            place = 0
        lignes[-1].append((r, c, u))
        place += u
    for ligne in lignes:
        reste = 4 - sum(u for *_, u in ligne)
        colonnes = st.columns([u for *_, u in ligne] + ([reste] if reste else []))
        for colonne, (r, c, _) in zip(colonnes, ligne):
            with colonne, st.container(border=True):
                st.markdown(f"**{r.nom}**")
                if c is None:
                    carte_sql(r.configuration)
                    continue
                st.caption(Q.libelle_periode(c, DATE))
                try:
                    V.montrer(c, lire(c, int(r.requete_id))[0].head(Q.LIGNES_MAX), serre=True)
                except Exception as exc:
                    st.caption(V.message_erreur(exc))


def carte_sql(configuration: str) -> None:
    try:
        sql = S.texte_sql(configuration)
        r = X.relire(sql, NUIT)
        st.caption("Requête SQL")
        grille_sql(r.df, 240)
    except Exception as exc:
        st.caption(X.expliquer(exc))


def resume(configuration: str, mode: str = "guide") -> tuple[str, str]:
    if mode == "sql":
        return "Requête SQL", "Tableau"
    try:
        c = Q.Choix.depuis_json(configuration)
        return Q.SUJETS[c.sujet].libelle, Q.VISUELS[c.visuel]
    except Q.ChoixRefuse:
        return "À revoir", "–"


def lignes_requetes(df: pd.DataFrame, a_moi: bool) -> None:
    largeurs = [3, 2, 1.1, 1.2, 1.9]
    for colonne, titre in zip(st.columns(largeurs), ("Nom", "Sujet", "Visuel", "Modifiée le", "")):
        colonne.caption(titre)
    for r in df.itertuples():
        k, (sujet, visuel) = int(r.requete_id), resume(r.configuration, r.mode)
        nom, c_sujet, c_visuel, c_date, c_actions = st.columns(largeurs, vertical_alignment="center")
        signes = (" :material/push_pin:" if r.est_epinglee and a_moi else "") + (" :material/group:" if r.est_partagee and a_moi else "")
        nom.markdown(r.nom.replace("[", "(").replace("]", ")") + signes + ("" if a_moi else f" · {r.proprietaire}"))
        c_sujet.write(sujet)
        c_visuel.write(visuel)
        c_date.write(F.date_fr(r.modifiee_le))
        with c_actions, st.container(horizontal=True):
            if r.est_archivee:
                st.button("Restaurer", key=f"rq_res_{k}", on_click=agir, args=(S.archiver, k, False))
                continue
            st.button("Ouvrir", key=f"rq_ouv_{k}", on_click=ouvrir, args=(r.configuration, r.mode))
            if a_moi:
                with st.popover("Plus"):
                    if st.button("Renommer", key=f"rq_ren_{k}", width="stretch"):
                        fenetre_renommer(k, r.nom)
                    st.button("Désépingler" if r.est_epinglee else "Épingler", key=f"rq_epi_{k}", width="stretch", on_click=agir,
                              args=(S.epingler, k, not r.est_epinglee))
                    st.button("Ne plus partager" if r.est_partagee else "Partager", key=f"rq_par_{k}", width="stretch", on_click=agir,
                              args=(S.partager, k, not r.est_partagee))
                    st.button("Archiver", key=f"rq_arc_{k}", width="stretch", on_click=agir, args=(S.archiver, k, True))


def mes_requetes() -> None:
    if raison := S.raison():
        st.info(raison.replace("pour enregistrer", "pour retrouver ses requêtes"))
        return
    if erreur := E.pop("rq_erreur", None):
        st.error(erreur)
    try:
        miennes, partagees = S.miennes(), S.partagees()
    except Exception as exc:
        st.warning(f"Requêtes enregistrées illisibles ({type(exc).__name__}).")
        return
    epinglees = miennes[miennes["est_epinglee"].astype(bool)]
    if len(epinglees):
        st.caption(fraicheur())
        tableau_de_bord(epinglees)
    with st.container(border=True):
        st.markdown("**Requêtes enregistrées**")
        if miennes.empty:
            st.caption("Aucune requête. Dans l'onglet Guidé : « Enregistrer la requête ».")
        else:
            lignes_requetes(miennes, True)
        if st.toggle("Voir les requêtes archivées", key="rq_archives"):
            archivees = S.miennes(archivees=True)
            if archivees.empty:
                st.caption("Aucune requête archivée.")
            else:
                lignes_requetes(archivees, True)
    if len(partagees):
        with st.container(border=True):
            st.markdown("**Partagées par les autres**")
            lignes_requetes(partagees, False)


# ================================================================ onglet Catalogue
def catalogue() -> None:
    lignes = []
    for code, k in Q.catalogue().items():
        s = Q.sujet_de(code)
        axes = [Q.AXES[a].libelle.lower() for a in s.indicateur(code).axes] if s else []
        lignes.append({"Code": code, "Indicateur": k["nom"], "Dans le requêteur": s.libelle if s else f"Pas encore. {Q.ABSENTS[code]}",
                       "Se cumule": k["cumul"], "Axes": ("temps, " + ", ".join(axes)) if s else "–", "Définition": k["definition"], "Domaine": k["domaine"], "Unité": k["unite"]})
    t = pd.DataFrame(lignes)
    g, d = st.columns([2, 1])
    saisie = g.text_input("Chercher", placeholder="Chercher un indicateur ou un axe, même avec des fautes", key="rq_cherche", label_visibility="collapsed")
    domaine = d.selectbox("Domaine", ["Tous les domaines", *sorted(t["Domaine"].unique())], key="rq_domaine", label_visibility="collapsed")
    if domaine != "Tous les domaines":
        t = t[t["Domaine"] == domaine]
    if saisie.strip():
        cles = (t["Code"] + " " + t["Indicateur"] + " " + t["Axes"] + " " + t["Définition"]).map(R.normaliser)
        scores = R.scores_mot_a_mot(R.normaliser(saisie), cles)
        t = t.assign(score=scores)[scores >= 75].sort_values("score", ascending=False, kind="stable").drop(columns="score")
    if t.empty:
        st.info("Rien de proche dans le catalogue.")
        return
    st.dataframe(t, hide_index=True, width="stretch", height=620 if len(t) > 16 else "auto",
                 column_config={"Dans le requêteur": st.column_config.TextColumn(width="medium"), "Se cumule": st.column_config.TextColumn(width="medium")})
    lus = sum(Q.sujet_de(c) is not None for c in Q.catalogue())
    st.caption(f"{F.nombre(len(t))} indicateur(s) affiché(s). Le requêteur en lit {lus} sur {len(Q.catalogue())}. « Se cumule : non » interdit l'anneau, "
               "les secteurs et les totaux.")
    with st.expander("Axes du catalogue que le requêteur ne propose pas"):
        st.dataframe(pd.DataFrame([{"Indicateur": f"{c} · {Q.catalogue()[c]['nom']}", "Axe": a, "Raison": r[0].upper() + r[1:]}
                                   for (c, a), r in Q.AXES_ECARTES.items()]), hide_index=True, width="stretch")


{"Guidé": guide, "Question": questionner, "SQL": editeur, "Mes requêtes": mes_requetes, "Catalogue": catalogue}[onglet]()
