"""
Morceaux d'affichage réutilisés par tous les écrans : en-tête, étiquette de source, carte KPI,
bandeau « photo » des zones issues des modèles (photo.py), bouton d'action pas encore branché.
"""
from __future__ import annotations

import datetime as dt
import html
import json

import streamlit as st

from commun import config
from commun import format_fr as F
from commun import navigation

CSS = """
<style>
.block-container {padding-top: 1.2rem; max-width: 1500px;}
.ts-titre, .ts-titre p {font-size: 1.9rem !important; font-weight: 700; color: #1F2933; margin: 0; line-height: 1.25;}
.ts-sous-titre {color: #52606D; margin: .1rem 0 1rem 0;}
.ts-source {display: inline-block; border: 1px dashed #7FA7B0; border-radius: 6px; padding: 0 .45rem;
            font-size: .78rem; color: #3E6B76; background: #F7FBFC;}
.ts-carte {background: #FFFFFF; border: 1px solid #E4E7EB; border-radius: 12px; padding: .8rem 1rem; min-height: 8.4rem;}
.ts-kpi-label {color: #52606D; font-size: .9rem;}
.ts-kpi-valeur {font-size: 1.45rem; font-weight: 700; color: #1F2933; line-height: 1.35; white-space: nowrap;}
.ts-pastille {display: inline-block; border-radius: 6px; padding: 0 .4rem; font-size: .82rem; font-weight: 600;}
.ts-hausse {background: #E3F4EA; color: #1E7B45;} .ts-baisse {background: #FCE8E8; color: #B42318;}
.ts-neutre {background: #EEF2F5; color: #52606D;}
.ts-pastille.ts-orange {background: #FFF6E5; color: #B35C00;}
.ts-note {color: #52606D; font-size: .86rem; margin-top: .4rem;}
.ts-photo {background: #FFF7E6; border: 1px solid #F3D19C; color: #8A5A00; border-radius: 8px;
           padding: .35rem .7rem; font-size: .85rem;}
.ts-traiter {border-radius: 10px; padding: .55rem .9rem; margin-bottom: .5rem; display: flex; gap: .9rem;
             align-items: center; border: 1px solid;}
.ts-traiter b {font-size: 1.45rem; min-width: 4.2rem;}
.ts-traiter span {font-size: .92rem; color: #1F2933;}
.ts-rouge {background: #FDECEC; border-color: #F5C2C2;} .ts-rouge b {color: #B42318;}
.ts-orange {background: #FFF6E5; border-color: #F3D19C;} .ts-orange b {color: #B35C00;}
.ts-bleu {background: #F2F6FA; border-color: #D5E0EA;} .ts-bleu b {color: #134E5E;}
.ts-gris {background: #F5F6F7; border-color: #E4E7EB;} .ts-gris b {color: #7B8794; font-size: 1rem;}
.ts-barre {display: grid; grid-template-columns: 11rem 1fr 7.5rem; gap: .6rem; align-items: center;
           margin: .25rem 0; font-size: .92rem;}
.ts-barre .fond {background: #EEF2F5; border-radius: 4px; height: .6rem;}
.ts-barre .plein {background: #1F7A8C; border-radius: 4px; height: .6rem;}
.ts-barre .val {text-align: right; color: #334E68;}
.ts-a-venir {background: #F2F6FA; border: 1px dashed #9FB3C8; border-radius: 12px; padding: 1.2rem 1.4rem;
             color: #334E68;}
</style>
"""


def style() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def source(texte: str) -> str:
    """Étiquette « Donnée : … » (HTML à placer dans un st.markdown)."""
    return f'<span class="ts-source">Donnée : {html.escape(texte)}</span>'


def entete(titre: str, sous_titre: str | None = None, sources: list[str] | None = None) -> None:
    gauche, droite = st.columns([3, 1.4], vertical_alignment="bottom") if sources else (st.container(), None)
    with gauche:
        st.markdown(f'<div class="ts-titre">{html.escape(titre)}</div>', unsafe_allow_html=True)
        if sous_titre:
            st.markdown(f'<div class="ts-sous-titre">{html.escape(sous_titre)}</div>', unsafe_allow_html=True)
    if sources:
        with droite:
            st.markdown(" ".join(source(s) for s in sources), unsafe_allow_html=True)


def sous_titre_periode() -> str:
    """« Du 01/01/2026 au 17/12/2026, comparé à … · dernière chaîne de nuit réussie le … »."""
    periode = st.session_state.get("periode")
    etat = st.session_state.get("etat_donnees")
    morceaux = [periode.sous_titre()] if periode else []
    if etat and etat.get("date_fin_dernier_lot_reussi"):
        morceaux.append("dernière chaîne de nuit réussie le " + F.date_heure_fr(etat["date_fin_dernier_lot_reussi"]))
    return " · ".join(morceaux)


def carte_kpi(label: str, valeur: str, evolution: str | None = None, sens: str = "neutre",
              complement: str | None = None) -> None:
    """sens : « hausse » (vert), « baisse » (rouge) ou « neutre ». Le sens dit si c'est bon, pas le signe."""
    pastille = f'<span class="ts-pastille ts-{sens}">{html.escape(evolution)}</span> ' if evolution else ""
    bas = f'{pastille}<span class="ts-kpi-label">{html.escape(complement or "")}</span>'
    st.markdown(f'<div class="ts-carte"><div class="ts-kpi-label">{html.escape(label)}</div>'
                f'<div class="ts-kpi-valeur">{html.escape(valeur)}</div>{bas}</div>', unsafe_allow_html=True)


def bandeau_photo(date_photo: str | None = None) -> None:
    """Zones issues des modèles et des analyses : la photo vient de photo.py. date_photo : autre date (photo RFM)."""
    from commun import photo as P
    info = P.lire()
    if info["est_repli"]:
        texte = f"Photo de référence du {date_photo or '31/12/2025'} · analyses non lues"
    else:
        texte = f"Modèles et analyses · photo du {date_photo or P.date_fr(info['date'])}"
    st.markdown(f'<div class="ts-photo">{html.escape(texte)}</div>', unsafe_allow_html=True)


def bouton_action(libelle: str, cle: str, raison: str | None = None,
                  fenetre=None, droit: str | None = None, help_ok: str | None = None, **options) -> None:
    """
    Bouton d'écriture. Sans fenêtre (action pas encore branchée) : visible mais désactivé.
    Avec fenêtre (fonction décorée par st.dialog) : actif si Django répond et si la personne connectée
    a le droit ; un clic ouvre la fenêtre de confirmation, qui seule écrit.
    """
    rien_a_faire = bool(options.pop("disabled", False))      # l'écran sait qu'il n'y a rien à traiter
    if fenetre is None:
        aide = raison or "Action non disponible."
        st.button(libelle, key=cle, disabled=True, help=aide, **options)
        return
    from commun import actions
    if not actions.disponible():
        st.button(libelle, key=cle, disabled=True, help="Actions indisponibles : " + (actions.raison_indisponible() or "la boutique Django ne répond pas."),
                  **options)
    elif not actions.agent():
        st.button(libelle, key=cle, disabled=True, help="Se connecter (barre latérale) pour agir.", **options)
    elif droit and not actions.peut(droit):
        st.button(libelle, key=cle, disabled=True, help=f"Votre rôle n'a pas le droit « {droit} ».", **options)
    elif rien_a_faire:
        st.button(libelle, key=cle, disabled=True, help="Rien à traiter dans cette sélection.", **options)
    elif st.button(libelle, key=cle, help=help_ok, **options):
        fenetre()


def resultat_action(statut: str, message: str) -> None:
    """Message après une action : réussie, refusée (règle métier) ou erreur."""
    if statut == "reussie":
        st.success(f"Fait : {message}. Les écrans se mettent à jour à la prochaine lecture ; le DWH, après la "
                   "chaîne de nuit.")
    elif statut == "refusee":
        st.warning(f"Refusé : {message}. Rien n'a été écrit ; le refus est au journal.")
    else:
        st.error(f"Erreur : {message}. Rien n'a été écrit ; l'erreur est au journal.")


def ligne_a_traiter(valeur: str, texte: str, couleur: str = "bleu", note: str | None = None) -> None:
    """Une ligne de la zone « À traiter » (couleur : rouge, orange, bleu, gris)."""
    complement = f'<br><small style="color:#7B8794">{html.escape(note)}</small>' if note else ""
    gras = f"<b>{html.escape(valeur)}</b>" if valeur else ""
    st.markdown(f'<div class="ts-traiter ts-{couleur}">{gras}'
                f'<span>{html.escape(texte)}{complement}</span></div>', unsafe_allow_html=True)


def barres(lignes: list[tuple[str, float, str]]) -> None:
    """Barres horizontales simples : (libellé, part entre 0 et 1, texte de droite)."""
    contenu = "".join(
        f'<div class="ts-barre"><div>{html.escape(lib)}</div><div class="fond"><div class="plein" '
        f'style="width:{max(0.0, min(1.0, part)) * 100:.1f}%"></div></div><div class="val">{html.escape(txt)}</div></div>'
        for lib, part, txt in lignes)
    st.markdown(contenu, unsafe_allow_html=True)


def rapports_power_bi() -> dict:
    """Pages des rapports exportées en images, décrites dans assets/powerbi/rapports.json."""
    fichier = config.DOSSIER_APP / "assets" / "powerbi" / "rapports.json"
    return json.loads(fichier.read_text(encoding="utf-8")) if fichier.exists() else {"date": None, "rapports": {}}


def bouton_power_bi(rapport: str, cle: str) -> None:
    """Bouton « Rapport Power BI » : ouvre les pages du rapport, exportées en images."""
    if st.button("Rapport Power BI", key=cle, type="primary"):
        _fenetre_power_bi(rapport)


@st.dialog("Rapport Power BI", width="large")
def _fenetre_power_bi(rapport: str) -> None:
    tout = rapports_power_bi()
    r = tout["rapports"].get(rapport)
    if not r:
        st.info(f"Les pages du rapport « {rapport} » ne sont pas encore exportées (dossier assets/powerbi).")
        return
    st.caption(f"{r['titre']} · pages exportées le {F.date_fr(dt.date.fromisoformat(tout['date']))}")
    for onglet, (titre, image) in zip(st.tabs([p[0] for p in r["pages"]]), r["pages"]):
        with onglet:
            st.image(str(config.DOSSIER_APP / "assets" / "powerbi" / image), width="stretch")


def pagination(total: int, cle: str, par_page: int = 50) -> int:
    """Sélecteur de page ; rend le numéro de page (1 = première)."""
    pages = max(1, -(-total // par_page))
    if st.session_state.get(cle, 1) > pages:
        st.session_state[cle] = 1
    gauche, droite = st.columns([3, 1], vertical_alignment="center")
    with droite:
        page = st.number_input(f"Page (sur {F.nombre(pages)})", min_value=1, max_value=pages, step=1, key=cle)
    debut = (page - 1) * par_page + 1 if total else 0
    with gauche:
        st.caption(f"{F.nombre(debut)} à {F.nombre(min(page * par_page, total))} sur {F.nombre(total)}")
    return int(page)


def tableau_cliquable(affiche, identifiants: list, page_fiche: str, cle: str, hauteur: int | None = None) -> None:
    """Tableau dont un clic sur une ligne ouvre la fiche correspondante (?id=...)."""
    choix = st.dataframe(affiche, hide_index=True, width="stretch", on_select="rerun",
                         selection_mode="single-row", key=cle, height=hauteur or "auto")
    lignes = choix.selection.rows if choix and hasattr(choix, "selection") else []
    if lignes:
        st.switch_page(f"vue_360/{page_fiche}.py", query_params={"id": identifiants[lignes[0]]})


def lien_fiche(texte: str, page_fiche: str, identifiant: str, cle: str | None = None) -> None:
    st.page_link(f"vue_360/{page_fiche}.py", label=texte, query_params={"id": identifiant})


def bandeau_limite(texte: str) -> None:
    """Zone en attente ou limite à signaler."""
    st.markdown(f'<div class="ts-a-venir">{html.escape(texte)}</div>', unsafe_allow_html=True)


def pastille(texte: str, couleur: str = "neutre") -> str:
    """Petite étiquette colorée (HTML) : hausse (vert), baisse (rouge), neutre (gris)."""
    return f'<span class="ts-pastille ts-{couleur}">{html.escape(texte)}</span>'


def infos(lignes: list[tuple[str, str]]) -> None:
    """Liste libellé / valeur des encadrés « Fiche », « Client », « Livraison »."""
    st.markdown("".join(f'<div style="display:flex;justify-content:space-between;gap:1rem;margin:.22rem 0">'
                        f'<span style="color:#52606D">{html.escape(a)}</span>'
                        f'<span style="text-align:right">{html.escape(str(b))}</span></div>'
                        for a, b in lignes), unsafe_allow_html=True)


def note(texte: str) -> None:
    st.markdown(f'<div class="ts-note">{html.escape(texte)}</div>', unsafe_allow_html=True)


def donut(df, libelle: str, valeur: str, couleurs: list[str]) -> None:
    """Anneau et légende avec les parts (montants Decimal convertis)."""
    import altair as alt
    from commun.metier import parts
    df = parts(df, valeur)
    gauche, droite = st.columns([1, 1.6], vertical_alignment="center")
    with gauche:
        graphe = alt.Chart(df).mark_arc(innerRadius=48, outerRadius=80).encode(
            theta=alt.Theta(f"{valeur}:Q", stack=True),
            color=alt.Color(f"{libelle}:N", sort=list(df[libelle]), legend=None,
                            scale=alt.Scale(domain=list(df[libelle]), range=couleurs[:len(df)])),
            tooltip=[alt.Tooltip(f"{libelle}:N", title=""), alt.Tooltip("part:Q", format=".1%", title="Part")],
        ).properties(height=180)
        st.altair_chart(graphe, width="stretch")
    with droite:
        st.markdown("".join(
            f'<div style="display:flex;justify-content:space-between;margin:.25rem 0">'
            f'<span><span style="display:inline-block;width:.7rem;height:.7rem;background:{c};margin-right:.5rem"></span>'
            f'{html.escape(str(r[libelle]))}</span><b>{F.pct(r.part)}</b></div>'
            for (_, r), c in zip(df.iterrows(), couleurs)), unsafe_allow_html=True)


def page_de(df, cle: str, par_page: int = 50):
    """Lignes de la page courante d'un DataFrame déjà chargé ; afficher ensuite pagination(len(df), cle)."""
    pages = max(1, -(-len(df) // par_page))
    page = min(int(st.session_state.get(cle, 1)), pages)
    return df.iloc[(page - 1) * par_page: page * par_page]


def export_csv(df, nom: str, cle: str) -> None:
    st.download_button("Exporter CSV", df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                       file_name=f"{nom}.csv", mime="text/csv", key=cle, icon=":material/download:")
