"""Requêteur : catalogue, SQL, règles des visuels, enregistrement et écran, sans base."""
import json
import re
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest
import sqlglot
from streamlit.testing.v1 import AppTest

import faux_dwh
from commun import actions, traduction, visuels
from commun import requeteur as Q
from commun import suivi_requeteur as S

APP = Path(__file__).resolve().parents[1]
VUES = (APP / "sql" / "03_vues_requeteur.sql").read_text(encoding="utf-8")
SUIVI = (APP / "sql" / "04_suivi_requeteur.sql").read_text(encoding="utf-8")
D, F = date(2025, 1, 1), date(2025, 12, 31)
TOUS = [(s, i) for s in Q.SUJETS.values() for i in s.indicateurs]


def colonnes(vue: str) -> list[str]:
    arbre = sqlglot.parse_one(traduction.objets(VUES, "requeteur")[vue][1], read="tsql")
    return [c.alias_or_name for c in arbre.selects]


# ---------------------------------------------------------------- catalogue
def test_la_copie_du_catalogue_est_celle_du_classeur():
    openpyxl = pytest.importorskip("openpyxl")
    f = openpyxl.load_workbook(APP.parent / "docs" / "dictionnaire_donnees" / "02_Catalogue_KPI.xlsx", data_only=True)["1_KPI"]
    titres = {f.cell(4, c).value: c for c in range(1, f.max_column + 1)}
    cles = {"code": "Code", "nom": "Indicateur", "domaine": "Domaine", "definition": "Définition", "formule": "Formule", "unite": "Unité",
            "date": "Date retenue", "axes": "Axes d'analyse", "filtre": "Filtre", "valeur_2025": "Valeur 2025", "cumul": "Se cumule"}
    classeur = [{k: f.cell(r, titres[t]).value for k, t in cles.items()} for r in range(5, f.max_row + 1) if f.cell(r, 1).value]
    assert classeur == list(Q.catalogue().values())


def test_chaque_indicateur_est_lu_une_fois_ou_explique():
    lus = [i.code for _, i in TOUS]
    assert len(lus) == len(set(lus)) == 51
    assert set(lus) | set(Q.ABSENTS) == set(Q.catalogue()) and not set(lus) & set(Q.ABSENTS)


def test_les_axes_sont_ceux_du_catalogue():
    noms = {"canal_media": "canal", "segment": "segment", "premiere_commande": "1re commande", "mode_paiement": "mode de paiement"}
    temps = {"date", "période", "date d'expédition", "date de commande"}
    for _, i in TOUS:
        catalogue = {a.strip().lower() for a in i.fiche["axes"].split(",")} - temps
        ecartes = {a for c, a in Q.AXES_ECARTES if c == i.code}
        proposes = {noms.get(a, Q.AXES[a].libelle.lower()) for a in i.axes}
        assert proposes | ecartes == catalogue and not proposes & ecartes, (i.code, proposes, ecartes, catalogue)


# ---------------------------------------------------------------- vues et SQL
def test_chaque_vue_a_les_colonnes_lues():
    for s, i in TOUS:
        presentes = set(colonnes(s.vue)) | set(s.calculs)
        mots = set(re.findall(r"\b[a-z_]{3,}\b", i.expression)) | set(i.axes) | set(Q.TEMPS) | {s.date}
        assert mots <= presentes, (i.code, mots - presentes)


def test_aucune_donnee_personnelle_dans_les_vues():
    interdits = {"nom_complet", "prenom", "nom", "email", "telephone", "adresse", "ville", "genre", "tranche_age", "date_naissance", "commentaire"}
    vues = traduction.objets(VUES, "requeteur")
    assert set(vues) == {s.vue for s in Q.SUJETS.values()} and len(vues) == 9
    for v in vues:
        assert not interdits & set(colonnes(v)), v
    assert "client_id" not in Q.AXES                             # sert à compter, jamais à lister


def test_une_vue_ne_melange_pas_deux_grains():
    assert not {"montant_total_ttc", "remise_coupon_ttc", "frais_livraison_ttc"} & set(colonnes("v_ventes"))
    assert "univers" not in colonnes("v_commandes")


def test_toutes_les_requetes_se_lisent_en_tsql_et_se_traduisent():
    from commun.donnees import verifier_lecture
    n = 0
    for s, i in TOUS:
        for axes in ([], *([a] for a in (*Q.TEMPS, *i.axes)), ["mois", i.axes[0]]):
            sql, params = Q.construire(Q.Choix(s.cle, [i.code], axes, {i.axes[0]: ["x", "y"]}), D, F)
            verifier_lecture(sql)
            assert params == (D, F, "x", "y") and sql.count("?") == 4
            assert sqlglot.parse_one(sql, read="tsql").selects[-1].alias == i.colonne
            traduction.traduire(sql)
            n += 1
    assert n > 250


def test_les_valeurs_passent_en_parametres():
    mal = "x'); DROP TABLE dw.dim_client; --"
    sql, params = Q.construire(Q.Choix("commandes", ["KPI-01"], ["canal"], {"canal": [mal]}), D, F)
    assert "DROP" not in sql and params[-1] == mal
    assert Q.litterale(sql, params).count("''") == 1              # apostrophe doublée dans la requête affichée


def test_stock_du_dernier_inventaire():
    sql, _ = Q.construire(Q.Choix("stock", ["KPI-22"], ["entrepot"]), D, F)
    assert "MAX(date_inventaire) OVER () AS dernier_inventaire" in sql
    sql, _ = Q.construire(Q.Choix("stock", ["KPI-22"], ["mois", "entrepot"]), D, F)
    assert "OVER (PARTITION BY mois)" in sql                      # un dernier inventaire par mois
    sql, _ = Q.construire(Q.Choix("stock", ["KPI-48"]), D, F)
    assert "OVER" not in sql                                      # calcul posé seulement s'il sert


@pytest.mark.parametrize("change, message", [
    ({"sujet": "x"}, "Sujet"), ({"indicateurs": []}, "au moins un"), ({"indicateurs": ["KPI-08"]}, "n'est pas dans le sujet"),
    ({"axes": ["univers"]}, "n'existe pas"), ({"axes": ["mois", "annee", "canal"]}, "Deux axes"), ({"filtres": {"mois": ["2025-01"]}}, "période"),
    ({"filtres": {"canal": "x"}}, "Filtre"), ({"visuel": "courbe"}, "axe de temps"), ({"periode": "2025; x"}, "Période"),
    ({"periode": "perso", "debut": "2025-02-01", "fin": "2025-01-01"}, "après"), ({"taille": "geant"}, "taille")])
def test_un_choix_impossible_est_refuse(change, message):
    with pytest.raises(Q.ChoixRefuse, match=message):
        Q.valider(Q.Choix(**{"indicateurs": ["KPI-04"], "axes": ["canal"], "visuel": "barres"} | change))


# ---------------------------------------------------------------- visuels et période
def permis(**k) -> set:
    return {v for v, r in Q.raisons(Q.Choix(**k)).items() if r is None}


def test_regles_des_visuels():
    ca, panier = {"indicateurs": ["KPI-04"]}, {"indicateurs": ["KPI-10"]}
    assert permis(**ca) == {"tableau", "carte"}
    assert permis(**ca, axes=["canal"]) == {"tableau", "barres", "anneau", "secteurs"}
    assert permis(**ca, axes=["mois"]) == {"tableau", "barres", "courbe"}
    assert permis(**panier, axes=["canal"]) == {"tableau", "barres"}             # une moyenne ne fait pas un total
    assert permis(**ca, axes=["mois", "canal"]) == permis(indicateurs=["KPI-01", "KPI-04"], axes=["canal"]) == {"tableau"}
    assert "anneau" in permis(sujet="stock", indicateurs=["KPI-22"], axes=["entrepot"])
    assert "anneau" not in permis(sujet="clients", indicateurs=["KPI-30"], axes=["gouvernorat"])


def test_axes_communs():
    assert Q.axes_permis("commandes", ["KPI-01", "KPI-10"]) == ["annee", "trimestre", "mois", "canal"]
    assert "segment" in Q.axes_permis("commandes", [])


def test_periodes():
    jour = date(2026, 12, 23)
    c = Q.Choix(indicateurs=["KPI-04"])
    assert Q.bornes(c, jour) == (date(2026, 1, 1), jour) and Q.titre(c, jour) == "CA reconnu TTC · 2026 à date"
    assert Q.titre(c, date(2026, 12, 31)).endswith("· 2026") and Q.titre(c) == "CA reconnu TTC"
    assert Q.annee_precedente(date(2025, 2, 1), date(2025, 2, 28)) == (date(2024, 2, 1), date(2024, 2, 29))
    assert Q.annee_suivante("mois", "2025-03") == "2026-03" and Q.annee_suivante("annee", 2025) == 2026
    assert list(Q.periodes(jour)) == ["a-date", "2025", "2024", "2023", "annees", "perso"]


def test_au_dela_de_six_parts_autres():
    c = Q.Choix("commandes", ["KPI-04"], ["gouvernorat"], visuel="anneau")
    df = pd.DataFrame({"gouvernorat": list("ABCDEFGHI"), "kpi_04": [float(x) for x in range(9, 0, -1)]})
    g = visuels.parts(c, Q.SUJETS["commandes"].indicateur("KPI-04"), df)
    assert len(g) == 7 and g.iloc[-1]["axe"] == "Autres (3)" and g["v"].sum() == 45 and abs(g["part"].sum() - 1) < 1e-9


def test_formats_et_totaux():
    s = Q.SUJETS["commandes"]
    assert visuels.valeur(s.indicateur("KPI-35"), 0.0457) == "4,6\u202f%"
    assert visuels.ecart(s.indicateur("KPI-35"), 0.05, 0.04) == "+1,0\u202fpts" and visuels.ecart(s.indicateur("KPI-04"), 110, 100).startswith("+10,0")
    assert visuels.ecart(s.indicateur("KPI-04"), 5, 0) == visuels.valeur(s.indicateur("KPI-04"), None) == "–"
    assert visuels.etiquette("mois", "2026-03") == "mars 2026"
    t = visuels.totaux(Q.Choix(indicateurs=["KPI-04", "KPI-10"], axes=["canal"]), pd.DataFrame({"kpi_04": [1000.0, 500.0], "kpi_10": [1.0, 2.0]}))
    assert "CA reconnu TTC : 1\u202f500" in t and "Sans total" in t and "Panier moyen TTC" in t
    stock = visuels.totaux(Q.Choix("stock", ["KPI-22"], ["mois"]), pd.DataFrame({"kpi_22": [1.0, 2.0]}))
    assert stock.startswith("Sans total")                        # un stock ne s'additionne pas dans le temps


def test_csv_dit_d_ou_il_vient():
    c = Q.Choix(indicateurs=["KPI-04"], axes=["canal"], filtres={"canal": ["Application mobile"]}, periode="2025")
    texte = visuels.csv(c, pd.DataFrame({"canal": ["Application mobile"], "kpi_04": [12.5]}), date(2026, 12, 23), datetime(2026, 12, 24, 22, 3), D, F).decode("utf-8-sig")
    for attendu in ("# Source : requeteur.v_commandes", "# Période : 01/01/2025 au 31/12/2025", "Canal = Application mobile", "24/12/2026 22:03",
                    "Canal;CA reconnu TTC (DT TTC)", "Application mobile;12,5"):
        assert attendu in texte, attendu


# ---------------------------------------------------------------- enregistrement
class Base:
    """Une table en mémoire, qui note les ordres reçus."""

    def __init__(self):
        self.lignes, self.ordres = [], []

    def ecrire(self, ordre, *p):
        self.ordres.append(ordre)
        if "journal_execution" in ordre:
            return 1
        if ordre.startswith("INSERT"):
            t = datetime(2026, 12, 25, 15)
            self.lignes.append(dict(zip(S.COLONNES.split(", "), (len(self.lignes) + 1, p[0], p[1], p[2], p[3], p[4], p[5], 0, t, t))))
            return 1
        colonne, (v, k, qui) = re.search(r"SET (\w+)", ordre)[1], p
        trouvees = [x for x in self.lignes if x["requete_id"] == k and x["proprietaire"] == qui]
        for x in trouvees:
            x[colonne] = v
        return len(trouvees)

    def lire(self, requete, *p):
        df = pd.DataFrame(self.lignes, columns=S.COLONNES.split(", "))
        if "<>" in requete:
            return df[(df.proprietaire != p[0]) & (df.est_partagee == 1) & (df.est_archivee == 0)]
        return df[(df.proprietaire == p[0]) & (df.est_archivee == p[1])]


@pytest.fixture
def base(monkeypatch):
    b = Base()
    monkeypatch.setattr(S, "_ecrire", b.ecrire)
    monkeypatch.setattr(S, "_lire", b.lire)
    monkeypatch.setattr(S, "indisponible", lambda: None)
    b.agent = {"nom": "sarra", "roles": ["Analyste"], "droits": [], "superutilisateur": False, "id": 1}
    monkeypatch.setattr(actions, "agent", lambda: b.agent)
    return b


def test_chacun_ne_modifie_que_ses_requetes(base):
    S.enregistrer("  CA   par canal ", Q.Choix(indicateurs=["KPI-04"], axes=["canal"]), partager=True)
    assert S.miennes().iloc[0]["nom"] == "CA par canal" and S.partagees().empty
    base.agent = {**base.agent, "nom": "autre"}
    assert S.miennes().empty and len(S.partagees()) == 1
    for action in (lambda: S.renommer(1, "volée"), lambda: S.archiver(1, True), lambda: S.epingler(1, True)):
        with pytest.raises(PermissionError):
            action()
    base.agent = {**base.agent, "nom": "sarra"}
    S.archiver(1, True)
    assert S.miennes().empty and len(S.miennes(archivees=True)) == 1
    base.agent = None
    with pytest.raises(PermissionError):
        S.miennes()


def test_rien_ne_s_efface(base):
    S.enregistrer("a", Q.Choix(indicateurs=["KPI-04"]))
    S.archiver(1, True)
    code = (APP / "commun" / "suivi_requeteur.py").read_text(encoding="utf-8")
    assert not re.search(r"\b(DELETE|DROP|TRUNCATE)\b", code) and not any("DELETE" in o for o in base.ordres)
    assert "INSTEAD OF UPDATE, DELETE" in SUIVI
    droits = (APP.parent / "installation" / "02_droits.sql").read_text(encoding="utf-8-sig")
    assert not re.search(r"GRANT[^;]*\bDELETE\b", droits) and "GRANT SELECT, INSERT         ON OBJECT::suivi_requeteur.journal_execution" in droits


def test_nom_vide_ou_choix_faux_refuses(base):
    with pytest.raises(ValueError):
        S.enregistrer("   ", Q.Choix(indicateurs=["KPI-04"]))
    with pytest.raises(Q.ChoixRefuse):
        S.enregistrer("x", Q.Choix(indicateurs=["KPI-04"], axes=["univers"]))
    assert not base.lignes


def test_une_requete_relue_est_controlee():
    c = Q.Choix(indicateurs=["KPI-04"], axes=["canal"], filtres={"canal": ["Réseaux sociaux"]}, visuel="anneau")
    assert Q.Choix.depuis_json(c.en_json()) == c
    for faux in ("", "[]", '{"indicateurs": ["KPI-04"], "axes": ["1; DROP TABLE x"]}', json.dumps({"indicateurs": ["KPI-99"]})):
        with pytest.raises(Q.ChoixRefuse):
            Q.Choix.depuis_json(faux)


# ---------------------------------------------------------------- écran
@pytest.fixture
def ecran(monkeypatch):
    from commun import donnees
    requetes = []

    def lire(requete, params=(), base="DWH"):
        if "requeteur." in requete:
            requetes.append((requete, params, base))
        return faux_dwh.reponse(requete, params, base)
    monkeypatch.setattr(donnees, "lire", lire)
    at = AppTest.from_file(str(APP / "app.py"), default_timeout=30)
    at.run()
    at.switch_page("back_office/requeteur.py").run()
    at.requetes = requetes
    return at


def coche(at, libelle):
    return next(c for c in at.checkbox if c.label == libelle)


def bouton(at, libelle):
    return next(b for b in at.button if b.label == libelle)


def titre(at):
    return next(m.value for m in at.markdown if m.value.startswith("####"))


def test_ecran_guide(ecran):
    at = ecran
    assert not at.exception, at.exception
    assert titre(at) == "#### CA reconnu TTC par canal · 2026 à date" and at.requetes[-1][2] == "REQUETEUR"
    assert at.requetes[-1][1] == (date(2026, 1, 1), date(2026, 12, 16))
    assert bouton(at, "Courbe").disabled and not bouton(at, "Anneau").disabled and coche(at, "Statut").disabled
    assert bouton(at, "Enregistrer la requête").disabled            # sans compte
    bouton(at, "Anneau").click().run()
    assert not at.exception, at.exception
    coche(at, "Panier moyen TTC").check().run()                     # deux indicateurs : le tableau prend la place de l'anneau
    assert not at.exception and "2 indicateurs" in titre(at) and bouton(at, "Anneau").disabled
    coche(at, "Mois").check().run()
    assert coche(at, "Année").disabled                              # deux axes au plus
    coche(at, "CA reconnu TTC").uncheck().run()
    coche(at, "Panier moyen TTC").uncheck().run()
    assert not at.exception and any("au moins un indicateur" in i.value for i in at.info)


def test_changer_de_sujet_puis_comparer(ecran):
    at = ecran
    next(s for s in at.selectbox if s.label == "Sujet").select("livraisons").run()
    assert not at.exception, at.exception
    assert titre(at).startswith("#### Taux de livraison à l'heure par mois")
    coche(at, "Comparer à l'année précédente").check().run()
    assert not at.exception, at.exception
    assert (date(2025, 1, 1), date(2025, 12, 16)) in [p for _, p, _ in at.requetes]


@pytest.mark.parametrize("sujet", list(Q.SUJETS))
def test_chaque_sujet_s_ouvre(ecran, sujet):
    next(s for s in ecran.selectbox if s.label == "Sujet").select(sujet).run()
    assert not ecran.exception, ecran.exception


def test_mes_requetes_et_tableau_de_bord(ecran, base):
    at = ecran
    S.enregistrer("Mon CA", Q.Choix(indicateurs=["KPI-04"], visuel="carte", taille="petit", comparer=True, periode="2025"), epingler=True)
    S.enregistrer("Anneau", Q.Choix(indicateurs=["KPI-04"], axes=["canal"], visuel="anneau"), epingler=True)
    base.lignes.append({**base.lignes[0], "requete_id": 3, "nom": "Cassée", "configuration": "{}", "est_epinglee": 1})
    at.session_state["rq_onglet"] = "Mes requêtes"
    at.run()
    assert not at.exception, at.exception
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    assert "Mon CA" in textes and "« Cassée » ne s'affiche plus" in textes
    at.button(key="rq_ouv_1").click().run()
    assert not at.exception and titre(at) == "#### CA reconnu TTC · 2025"
    assert not bouton(at, "Enregistrer la requête").disabled
    at.session_state["rq_onglet"] = "Mes requêtes"
    at.run()
    at.button(key="rq_arc_1").click().run()
    assert base.lignes[0]["est_archivee"] == 1


def test_sans_compte_mes_requetes_le_dit(ecran):
    ecran.session_state["rq_onglet"] = "Mes requêtes"
    ecran.run()
    assert not ecran.exception and ecran.info


def test_catalogue_avec_fautes(ecran):
    at = ecran
    at.session_state["rq_onglet"] = "Catalogue"
    at.run()
    assert len(at.dataframe[0].value) == 57
    at.text_input(key="rq_cherche").set_value("marje brut").run()
    assert not at.exception and list(at.dataframe[0].value["Code"]) == ["KPI-08", "KPI-09"]


def test_une_vue_absente_est_expliquee(monkeypatch, ecran):
    from commun import donnees

    def lire(requete, params=(), base="DWH"):
        if "requeteur." in requete:
            raise RuntimeError("('42S02', \"Invalid object name 'requeteur.v_commandes'\")")
        return faux_dwh.reponse(requete, params, base)
    monkeypatch.setattr(donnees, "lire", lire)
    ecran.run()
    assert not ecran.exception and any("installer.py deployer" in w.value for w in ecran.warning)


# ---------------------------------------------------------------- plusieurs années
def test_plusieurs_annees_sql_et_titre():
    jour = date(2026, 12, 24)
    c = Q.Choix("commandes", ["KPI-04"], ["annee", "mois"], periode="annees", annees=["2026", "2024", "2024"], visuel="courbe")
    assert c.axes == ["mois"] and c.annees == ["2024", "2026"] and c.axes_lus == ["mois", "annee"]
    sql, params = Q.construire(c, *Q.bornes(c, jour))
    assert params == (date(2024, 1, 1), date(2024, 12, 24), date(2026, 1, 1), jour)          # arrêt au même jour
    assert "(date_commande BETWEEN ? AND ? OR date_commande BETWEEN ? AND ?)" in sql and "GROUP BY mois, annee" in sql
    assert Q.titre(c, jour) == "CA reconnu TTC par mois · 2024 et 2026, du 01/01 au 24/12 de chaque année"
    assert Q.titre(Q.Choix("commandes", ["KPI-04"], periode="annees", annees=["2024", "2025"], visuel="barres"), jour) == "CA reconnu TTC par année · 2024 et 2025"
    assert Q.Choix.depuis_json(c.en_json()) == c


def test_plusieurs_annees_regles():
    une = Q.Choix("commandes", ["KPI-04"], ["canal"], periode="annees", annees=["2025"], visuel="barres")
    assert une.periode == "2025" and une.annees == []                                        # une seule année cochée
    c = Q.Choix("commandes", ["KPI-04"], [], periode="annees", annees=["2024", "2025"], visuel="barres")
    r = Q.raisons(c)
    assert r["barres"] is None and r["courbe"] is None and r["carte"] and r["anneau"]
    with pytest.raises(Q.ChoixRefuse):
        Q.valider(Q.Choix("commandes", ["KPI-04"], periode="annees", annees=[], visuel="tableau"))
    bissextile = Q.Choix("commandes", ["KPI-04"], periode="annees", annees=["2027", "2028"], visuel="barres")
    assert Q.plages(bissextile, *Q.bornes(bissextile, date(2028, 2, 29)))[0][1] == date(2027, 2, 28)


def test_ecran_plusieurs_annees(ecran, base):
    at = ecran.run()
    n = at.session_state["rq_version"]
    at.selectbox(key=f"rq_p_{n}").set_value("annees").run()
    assert not at.exception, at.exception
    assert titre(at).startswith("#### CA reconnu TTC par canal · 2025 et 2026, du 01/01 au ")
    at.checkbox(key=f"rq_an_{n}_2024").check().run()
    assert not at.exception and "2024, 2025 et 2026" in titre(at)
    bouton(at, "Tableau").click().run()
    assert not at.exception and "2024" in at.dataframe[0].value.columns
    for a in ("2024", "2025", "2026"):
        at.checkbox(key=f"rq_an_{n}_{a}").uncheck().run()
    assert not at.exception and any("Aucune année cochée" in c.value for c in at.caption)
