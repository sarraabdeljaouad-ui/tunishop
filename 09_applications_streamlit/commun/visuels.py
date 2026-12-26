"""Affichage d'une requête du requêteur : exécution, graphique, tableau et export. Les règles sont dans requeteur.py."""
from __future__ import annotations

import html
import io
import time
from decimal import Decimal

import altair as alt
import pandas as pd
import streamlit as st

from commun import actions, config, donnees
from commun import format_fr as F
from commun import requeteur as Q
from commun import suivi_requeteur as S
from commun.metier import libelle, texte_lisible

AXE_ENTIER = "replace(format(datum.value, ',.0f'), /,/g, '\u202f')"
AXE_DECIMAL = "replace(format(datum.value, '.1f'), '.', ',')"

COULEURS = ["#134E5E", "#1F7A8C", "#5FA5AE", "#97C5CB", "#CBE0E3", "#E3A857", "#B8C4CE"]      # la dernière : « Autres »
PRINCIPALE, PRECEDENTE = "#1F7A8C", "#B8C4CE"
# plusieurs années : la plus récente d'abord
COULEURS_ANNEES = ["#134E5E", "#E3A857", "#5FA5AE", "#A65E4E", "#B8C4CE"]
TROP_DE_VALEURS = "Trop de valeurs pour les écrire sur le graphique : elles s'affichent au survol, et dans le tableau."
HAUTEURS = {"petit": 190, "moyen": 300, "grand": 430}


# ---------------------------------------------------------------- formats
def valeur(ind: Q.Indicateur, x, precis: bool = False) -> str:
    """Une valeur selon l'unité du catalogue."""
    if x is None or pd.isna(x):
        return F.VIDE
    unite, somme = ind.fiche["unite"], ind.cumul.startswith("Oui")
    if unite == "%":
        return F.pct(x)
    if unite == "Points":
        return F.ecart_points(x)
    if unite.startswith("DT"):
        return F.montant(x, 3 if precis or not somme else 0)
    if unite == "Jours":
        return f"{F.nombre(x, 1)}{F.ESPACE}j"
    return F.nombre(x, 0 if somme or ind.code == "KPI-30" else 2)


def ecart(ind: Q.Indicateur, x, avant) -> str:
    if any(v is None or pd.isna(v) for v in (x, avant)):
        return F.VIDE
    if ind.fiche["unite"] in ("%", "Points"):
        return F.ecart_points(float(x) - float(avant))
    return F.variation(float(x) / float(avant) - 1) if float(avant) else F.VIDE


def etiquette(axe: str, v) -> str:
    """Valeur d'un axe, lisible : « 2026-03 » devient « mars 2026 »."""
    if axe == "mois":
        a, m = str(v).split("-")
        return f"{F.MOIS_COURT[int(m) - 1]} {a}"
    if axe == "trimestre":
        a, t = str(v).split("-")
        return f"{t} {a}"
    if axe in ("appareil", "segment"):
        return "Aucun segment" if v == "aucun" else libelle(v)
    return texte_lisible(v) if axe == "motif" else str(v)


def sans_annee(axe: str, v) -> str:
    """« 2026-03 » devient « mars », pour mettre les années en face les unes des autres."""
    if axe == "mois":
        return F.MOIS_COURT[int(str(v).split("-")[1]) - 1]
    return str(v).split("-")[1] if axe == "trimestre" else etiquette(axe, v)


def est_nombre(colonne: pd.Series) -> bool:
    """Vrai pour une colonne de nombres, décimaux de SQL Server compris."""
    valeurs = colonne.dropna()
    return len(valeurs) > 0 and all(isinstance(v, (int, float, Decimal)) and not isinstance(v, bool) for v in valeurs.astype(object))


# ---------------------------------------------------------------- lecture
def lire(c: Q.Choix, debut, fin, requete_id: int | None = None, question: str | None = None, inconnus: list[str] | None = None) -> pd.DataFrame:
    """Exécute la requête. Chaque requête nouvelle dans la session laisse une ligne au journal."""
    sql, params = Q.construire(c, debut, fin)
    vues = st.session_state.setdefault("rq_journal", set())
    empreinte, t0 = (sql, params, question), time.perf_counter()
    try:
        df = donnees.lire(sql, params, "REQUETEUR")
    except Exception as exc:
        S.journaliser(c, "erreur", None, int((time.perf_counter() - t0) * 1000), type(exc).__name__, requete_id, question, inconnus)
        raise
    if empreinte not in vues:
        vues.add(empreinte)
        st.session_state["rq_journal_ok"] = S.journaliser(c, "reussie", min(len(df), Q.LIGNES_MAX),
                                                          int((time.perf_counter() - t0) * 1000), None, requete_id,
                                                          question, inconnus)
    df = df.copy()
    for i in c.indicateurs:                                    # Decimal : les graphiques ne les lisent pas
        k = Q.SUJETS[c.sujet].indicateur(i).colonne
        df[k] = pd.to_numeric(df[k], errors="coerce").astype(float)
    if (axes := c.axes_lus) and len(df):
        cles = df[axes].apply(lambda l: tuple(Q.cle_tri(a, l[a]) for a in axes), axis=1)
        df = df.iloc[sorted(range(len(df)), key=lambda n: cles.iloc[n])].reset_index(drop=True)
    return df


def compare_possible(c: Q.Choix, debut) -> str | None:
    """None si la comparaison à l'année précédente a un sens, sinon la raison."""
    if c.periode == "annees":
        return "les années sont déjà côte à côte"
    if len(c.axes) == 2:
        return "possible avec un seul axe"
    if c.visuel in ("anneau", "secteurs"):
        return "un anneau montre une seule période"
    if debut.year <= Q.PREMIERE_ANNEE:
        return f"l'historique commence en {Q.PREMIERE_ANNEE}"
    return None


def avec_annee_precedente(c: Q.Choix, df: pd.DataFrame, debut, fin, requete_id=None) -> pd.DataFrame:
    """Ajoute une colonne <indicateur>_n1, ligne en face de ligne."""
    avant = lire(c, *Q.annee_precedente(debut, fin), requete_id)
    colonnes = [Q.SUJETS[c.sujet].indicateur(i).colonne for i in c.indicateurs]
    avant = avant.rename(columns={k: k + "_n1" for k in colonnes})
    if not c.axes:
        return pd.concat([df.reset_index(drop=True), avant.reset_index(drop=True)], axis=1)
    a = c.axes[0]
    if Q.AXES[a].temps:
        avant[a] = [Q.annee_suivante(a, v) for v in avant[a]]
        return df.merge(avant, on=a, how="left")
    return df.merge(avant, on=a, how="outer")


# ---------------------------------------------------------------- tableau
def tableau(c: Q.Choix, df: pd.DataFrame) -> pd.DataFrame:
    """Le résultat tel qu'il se lit : libellés du catalogue, formats français."""
    s, t = Q.SUJETS[c.sujet], pd.DataFrame(index=df.index)
    if c.par_annee and len(c.indicateurs) == 1:
        return _tableau_annees(c, s.indicateur(c.indicateurs[0]), df)
    for a in c.axes_lus:
        t[Q.AXES[a].libelle] = [etiquette(a, v) for v in df[a]]
    for code in c.indicateurs:
        i = s.indicateur(code)
        t[i.nom] = [valeur(i, v) for v in df[i.colonne]]
        if i.colonne + "_n1" in df:
            t[f"{i.nom}, N-1"] = [valeur(i, v) for v in df[i.colonne + "_n1"]]
            t[f"{i.nom}, évolution"] = [ecart(i, x, y) for x, y in zip(df[i.colonne], df[i.colonne + "_n1"])]
    return t


def _tableau_annees(c: Q.Choix, i: Q.Indicateur, df: pd.DataFrame) -> pd.DataFrame:
    """Une colonne par année, puis l'évolution entre les deux dernières."""
    lignes: dict[tuple, dict] = {}
    for l in df.to_dict("records"):
        lignes.setdefault(tuple(sans_annee(a, l[a]) for a in c.axes), {})[str(int(l["annee"]))] = l[i.colonne]
    if c.axes[0] in ("mois", "trimestre") and len(c.axes) == 1:           # une année sans janvier ne décale pas l'ordre
        ordre = F.MOIS_COURT if c.axes[0] == "mois" else ["T1", "T2", "T3", "T4"]
        lignes = dict(sorted(lignes.items(), key=lambda x: list(ordre).index(x[0][0])))
    t = pd.DataFrame([dict(zip((Q.AXES[a].libelle for a in c.axes), k)) for k in lignes])
    for an in c.annees:
        t[an] = [valeur(i, v.get(an)) for v in lignes.values()]
    avant, apres = c.annees[-2:]
    t[f"Évolution {avant}-{apres}"] = [ecart(i, v.get(apres), v.get(avant)) for v in lignes.values()]
    return t


def totaux(c: Q.Choix, df: pd.DataFrame) -> str:
    """Le total des indicateurs qui s'additionnent ; pour les autres, le dire."""
    s, sommes, non = Q.SUJETS[c.sujet], [], []
    if c.periode == "annees":
        i = s.indicateur(c.indicateurs[0])
        cumul = i.cumul == "Oui" or i.cumul.startswith("Oui") and not any(Q.AXES[a].temps for a in c.axes)
        if len(c.indicateurs) > 1 or not c.par_annee or not cumul:
            return ""
        return "Total. " + " ; ".join(f"{a} : {valeur(i, df.loc[df['annee'].astype(int) == int(a), i.colonne].sum())}" for a in c.annees)
    for code in c.indicateurs:
        i = s.indicateur(code)
        if i.cumul == "Oui" or (i.cumul.startswith("Oui") and not any(Q.AXES[a].temps for a in c.axes)):
            sommes.append(f"{i.nom} : {valeur(i, df[i.colonne].sum())}")
        else:
            non.append(i.nom)
    return " · ".join((["Total. " + " ; ".join(sommes)] if sommes else [])
                      + ([f"Sans total, car {'ces indicateurs ne s’additionnent' if len(non) > 1 else 'cet indicateur ne s’additionne'} pas : "
                          + ", ".join(non)] if non else []))


def csv(c: Q.Choix, df: pd.DataFrame, date_donnees, nuit, debut, fin) -> bytes:
    """Valeurs brutes, séparées par des points-virgules, après quelques lignes qui disent d'où elles viennent."""
    s, f = Q.SUJETS[c.sujet], io.StringIO()
    a = actions.agent()
    for cle, v in Q.en_tete_csv(c, date_donnees, nuit, a["nom"] if a else None, debut, fin):
        f.write(f"# {cle} : {v}\n")
    noms = {x: Q.AXES[x].libelle for x in c.axes_lus}
    for code in c.indicateurs:
        i = s.indicateur(code)
        noms |= {i.colonne: f"{i.nom} ({i.fiche['unite']})", i.colonne + "_n1": f"{i.nom}, N-1 ({i.fiche['unite']})"}
    df.rename(columns=noms).to_csv(f, index=False, sep=";", decimal=",", lineterminator="\n")
    return f.getvalue().encode("utf-8-sig")


# ---------------------------------------------------------------- graphiques
def _axe_valeurs(ind: Q.Indicateur) -> alt.Axis:
    if ind.fiche["unite"] in ("%", "Points"):
        suffixe = "%" if ind.fiche["unite"] == "%" else "pts"
        return alt.Axis(labelExpr=f"replace(format(datum.value * 100, '.1f'), '.', ',') + ' {suffixe}'", tickCount=5, labelOverlap=True)
    return alt.Axis(labelExpr=AXE_ENTIER if ind.cumul.startswith("Oui") or ind.code == "KPI-30" else AXE_DECIMAL, tickCount=5, labelOverlap=True)


def _donnees_graphe(c: Q.Choix, ind: Q.Indicateur, df: pd.DataFrame) -> pd.DataFrame:
    a = c.axes_lus[0]
    if c.par_annee:
        g = pd.DataFrame({"axe": [sans_annee(a, v) for v in df[a]], "v": df[ind.colonne], "serie": [str(int(x)) for x in df["annee"]]})
    else:
        g = pd.DataFrame({"axe": [etiquette(a, v) for v in df[a]], "v": df[ind.colonne], "serie": "Période"})
    if ind.colonne + "_n1" in df:
        g = pd.concat([g, pd.DataFrame({"axe": g["axe"], "v": df[ind.colonne + "_n1"], "serie": "Année précédente"})], ignore_index=True)
    g = g.dropna(subset=["v"])
    g["texte"] = [valeur(ind, v) for v in g["v"]]
    return g


def _ordre(c: Q.Choix, g: pd.DataFrame) -> list[str]:
    """Ordre des valeurs sur l'axe. Les mois de plusieurs années suivent le calendrier, même si une année n'a pas janvier."""
    valeurs = list(dict.fromkeys(g["axe"]))
    if c.par_annee and c.axes[0] in ("mois", "trimestre"):
        return sorted(valeurs, key=list(F.MOIS_COURT).index if c.axes[0] == "mois" else None)
    return valeurs


def _series(g: pd.DataFrame, c: Q.Choix):
    if c.par_annee:
        return alt.Color("serie:N", title=None, legend=alt.Legend(orient="top"), scale=alt.Scale(
            domain=c.annees, range=COULEURS_ANNEES[:len(c.annees)][::-1])), len(c.annees)
    deux = g["serie"].nunique() > 1
    return alt.Color("serie:N", title=None, legend=alt.Legend(orient="top") if deux else None,
                     scale=alt.Scale(domain=["Période", "Année précédente"], range=[PRINCIPALE, PRECEDENTE])), 2 if deux else 1


def _barres(c, ind, df, hauteur) -> str | None:
    a, note = c.axes_lus[0], None
    if not Q.AXES[a].temps:
        if c.par_annee:                                        # rangées selon la dernière année ; les années restent ensemble
            rang = df[df["annee"].astype(int) == int(c.annees[-1])].sort_values(ind.colonne, ascending=False, kind="stable")[a]
            valeurs = list(dict.fromkeys(df[a] if Q.AXES[a].ordre else [*rang, *df[a]]))
            if len(valeurs) > Q.BARRES_MAX:
                note = f"Les {Q.BARRES_MAX} plus grandes valeurs de {c.annees[-1]} sur {F.nombre(len(valeurs))}. Toutes sont dans le tableau."
            place = {v: k for k, v in enumerate(valeurs[:Q.BARRES_MAX])}
            df = df[df[a].isin(place)].sort_values(a, key=lambda x: x.map(place), kind="stable")
        elif not Q.AXES[a].ordre:
            df = df.sort_values(ind.colonne, ascending=False, kind="stable", na_position="last")
        if not c.par_annee and len(df) > Q.BARRES_MAX:
            note = f"Les {Q.BARRES_MAX} plus grandes valeurs sur {F.nombre(len(df))}. Toutes sont dans le tableau."
            df = df.head(Q.BARRES_MAX)
    g = _donnees_graphe(c, ind, df)
    ordre, (couleur, series) = _ordre(c, g), _series(g, c)
    deux = series > 1
    infos = [alt.Tooltip("axe:N", title=Q.AXES[a].libelle), alt.Tooltip("texte:N", title=ind.nom), alt.Tooltip("serie:N", title="")]
    if Q.AXES[a].temps:
        base = alt.Chart(g).encode(x=alt.X("axe:N", sort=ordre, title=None, axis=alt.Axis(labelAngle=0 if len(ordre) <= 8 else -45)),
                                   y=alt.Y("v:Q", title=None, axis=_axe_valeurs(ind)), color=couleur, tooltip=infos)
        if deux:
            base = base.encode(xOffset=alt.XOffset("serie:N", sort=c.annees or ["Année précédente", "Période"]))
        graphe = base.mark_bar(cornerRadiusEnd=3)
        texte = base.mark_text(dy=-7, fontSize=11).encode(text="texte:N", color=alt.value("#334E68"))
        montrer = c.valeurs and len(g) <= 14
    else:
        base = alt.Chart(g).encode(y=alt.Y("axe:N", sort=ordre, title=None, axis=alt.Axis(labelLimit=230)),
                                   x=alt.X("v:Q", title=None, axis=_axe_valeurs(ind)), color=couleur, tooltip=infos)
        if deux:
            base = base.encode(yOffset=alt.YOffset("serie:N", sort=c.annees or ["Période", "Année précédente"]))
        graphe = base.mark_bar(cornerRadiusEnd=3)
        texte = base.mark_text(align="left", dx=5, fontSize=11).encode(text="texte:N", color=alt.value("#334E68"))
        hauteur, montrer = max(hauteur, len(ordre) * (24 if series == 1 else 34 if series == 2 else 14 * series + 8)), c.valeurs
    if c.valeurs and not montrer:
        note = TROP_DE_VALEURS
    st.altair_chart(((graphe + texte) if montrer else graphe).properties(height=hauteur), width="stretch")
    return note


def _courbe(c, ind, df, hauteur) -> str | None:
    g = _donnees_graphe(c, ind, df)
    ordre, (couleur, series) = _ordre(c, g), _series(g, c)
    base = alt.Chart(g).encode(
        x=alt.X("axe:N", sort=ordre, title=None, axis=alt.Axis(labelAngle=0 if len(ordre) <= 8 else -45)),
        y=alt.Y("v:Q", title=None, axis=_axe_valeurs(ind), scale=alt.Scale(zero=ind.cumul.startswith("Oui"))), color=couleur,
        tooltip=[alt.Tooltip("axe:N", title=Q.AXES[c.axes_lus[0]].libelle), alt.Tooltip("texte:N", title=ind.nom), alt.Tooltip("serie:N", title="")])
    graphe = base.mark_line(point=True, strokeWidth=2.5)
    montrer = c.valeurs and len(g) <= 14 and series <= 2       # trois courbes et leurs valeurs se chevauchent : elles restent au survol
    if montrer:                                                # un contour de la couleur du fond détache la valeur de la ligne
        texte = base.encode(text="texte:N")
        graphe = (graphe + texte.mark_text(dy=-11, fontSize=11, stroke="#F4F6F8", strokeWidth=4, strokeJoin="round").encode(color=alt.value("#F4F6F8"))
                  + texte.mark_text(dy=-11, fontSize=11).encode(color=alt.value("#334E68")))
    st.altair_chart(graphe.properties(height=hauteur), width="stretch")
    return TROP_DE_VALEURS if c.valeurs and not montrer else None


def parts(c: Q.Choix, ind: Q.Indicateur, df: pd.DataFrame) -> pd.DataFrame:
    """6 parts au plus. Au-delà, les plus petites sont réunies : « Autres »."""
    a = c.axes[0]
    g = pd.DataFrame({"axe": [etiquette(a, v) for v in df[a]], "v": df[ind.colonne].fillna(0.0)})
    g = g.sort_values("v", ascending=False, kind="stable").reset_index(drop=True)
    if len(g) > Q.PARTS_MAX:
        reste = g.iloc[Q.PARTS_MAX:]
        g = pd.concat([g.head(Q.PARTS_MAX), pd.DataFrame({"axe": [f"Autres ({len(reste)})"], "v": [reste["v"].sum()]})], ignore_index=True)
    g["part"] = g["v"] / g["v"].sum()
    return g


def _anneau(c, ind, df, hauteur) -> None:
    g = parts(c, ind, df)
    g["texte"], g["pct"] = [valeur(ind, v) for v in g["v"]], [F.pct(p) for p in g["part"]]
    gauche, droite = st.columns([1.1, 1]) if c.taille != "petit" else (st.container(), st.container())
    rayon = min(hauteur, 330) / 2 - (24 if hauteur <= 240 else 8)
    base = alt.Chart(g).mark_arc(innerRadius=rayon * 0.6 if c.visuel == "anneau" else 0, outerRadius=rayon, stroke="#FFFFFF").encode(
        theta=alt.Theta("v:Q", stack=True), order=alt.Order("v:Q", sort="descending"),
        color=alt.Color("axe:N", sort=list(g["axe"]), legend=None, scale=alt.Scale(domain=list(g["axe"]), range=COULEURS[:len(g)])),
        tooltip=[alt.Tooltip("axe:N", title=Q.AXES[c.axes[0]].libelle), alt.Tooltip("texte:N", title=ind.nom), alt.Tooltip("pct:N", title="Part")])
    if c.visuel == "anneau":
        centre = pd.DataFrame({"t": [valeur(ind, g["v"].sum())]})
        base = base + alt.Chart(centre).mark_text(fontSize=15 if c.taille != "petit" else 12, fontWeight="bold", color="#1F2933").encode(text="t:N")
    with gauche:
        st.altair_chart(base.properties(height=min(hauteur, 330)), width="stretch")
    with droite:
        st.markdown("".join(
            f'<div style="display:flex;justify-content:space-between;gap:.6rem;margin:.28rem 0"><span><span style="display:inline-block;'
            f'width:.7rem;height:.7rem;border-radius:2px;background:{k};margin-right:.5rem"></span>{html.escape(l.axe)}</span>'
            f'<span style="white-space:nowrap">{html.escape(l.texte) + " · " if c.valeurs else ""}<b>{l.pct}</b></span></div>'
            for l, k in zip(g.itertuples(), COULEURS)), unsafe_allow_html=True)


def _carte(c, ind, df) -> None:
    ligne = df.iloc[0]
    bas = ""
    if ind.colonne + "_n1" in df:
        avant = ligne[ind.colonne + "_n1"]
        bas = f'<div class="ts-note" style="margin-bottom:.8rem">{html.escape(ecart(ind, ligne[ind.colonne], avant))} · année précédente : {html.escape(valeur(ind, avant, True))}</div>'
    st.markdown(f'<div style="font-size:{"2.4rem" if c.taille == "grand" else "1.8rem"};font-weight:700;color:#134E5E;'
                f'padding:.6rem 0 .2rem">{html.escape(valeur(ind, ligne[ind.colonne], True))}</div>{bas}', unsafe_allow_html=True)


def montrer(c: Q.Choix, df: pd.DataFrame, serre: bool = False) -> None:
    """Le visuel choisi, puis ce qu'il faut savoir pour le lire. serre : dans une carte du tableau de bord."""
    hauteur = min(HAUTEURS[c.taille], 240) if serre else HAUTEURS[c.taille]
    if serre and (c.visuel in ("anneau", "secteurs") or len(df) > 8 and c.visuel == "courbe"):
        c = Q.Choix(**{**c.__dict__, "valeurs": False})        # pas la place : les valeurs restent au survol
    ind = Q.SUJETS[c.sujet].indicateur(c.indicateurs[0])
    vide = df.empty or (c.visuel != "tableau" and df[ind.colonne].isna().all())
    if vide:
        st.info("Aucune ligne pour ces choix.")
        return
    if c.visuel in ("anneau", "secteurs") and ((df[ind.colonne] < 0).any() or not df[ind.colonne].sum()):
        st.info("Une part négative ou nulle ne se dessine pas en anneau. Voici le tableau.")
        c = Q.Choix(**{**c.__dict__, "visuel": "tableau"})
    if c.visuel == "carte":
        _carte(c, ind, df)
    elif c.visuel == "barres":
        if note := _barres(c, ind, df, hauteur):
            st.caption(note)
    elif c.visuel == "courbe":
        if note := _courbe(c, ind, df, hauteur):
            st.caption(note)
    elif c.visuel in ("anneau", "secteurs"):
        _anneau(c, ind, df, hauteur)
    else:
        grille(c, df, hauteur + 60)


def grille(c: Q.Choix, df: pd.DataFrame, hauteur: int | str = "auto") -> None:
    t = tableau(c, df)
    st.dataframe(t, hide_index=True, width="stretch", height=hauteur if isinstance(hauteur, int) and len(t) * 35 + 40 > hauteur else "auto")
    if c.axes_lus and (total := totaux(c, df)):
        st.caption(total)


def message_erreur(exc: Exception) -> str:
    texte = str(exc)
    if "HYT00" in texte or "HYT01" in texte or "timeout" in texte.lower():
        return f"Requête arrêtée : plus de {config.DELAIS_LECTURE_S['REQUETEUR']} secondes. Réduire la période ou ajouter un filtre."
    if "requeteur." in texte.lower() or "42S02" in texte or "does not exist" in texte:
        return "Vues du requêteur absentes : python installer.py deployer."
    return f"Lecture impossible ({type(exc).__name__})."
