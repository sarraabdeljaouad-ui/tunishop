"""Test de fumée sans base : chaque écran s'ouvre, avec puis sans données (donnees.lire remplacé)."""
from datetime import date, datetime
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import faux_dwh
from commun import navigation

APP = str(Path(__file__).resolve().parents[1] / "app.py")

ETAT = pd.DataFrame([{
    "date_derniere_commande": date(2026, 12, 17), "id_dernier_lot": 1062, "statut_dernier_lot": "SUCCES",
    "date_debut_dernier_lot": datetime(2026, 12, 18, 6, 40), "date_fin_dernier_lot": datetime(2026, 12, 18, 6, 42),
    "duree_s_dernier_lot": 112, "id_dernier_lot_reussi": 1062, "statut_dernier_lot_reussi": "SUCCES",
    "date_fin_dernier_lot_reussi": datetime(2026, 12, 18, 6, 42)}])


def _app(monkeypatch, avec_base: bool) -> AppTest:
    from commun import donnees

    def faux_lire(requete, params=(), base="DWH"):
        if not avec_base:
            raise ConnectionError("base arrêtée (test)")
        return faux_dwh.reponse(requete, params, base)
    monkeypatch.setattr(donnees, "lire", faux_lire)
    return AppTest.from_file(APP, default_timeout=30)


@pytest.mark.parametrize("cle", [e.cle for e in navigation.BACK_OFFICE])
def test_chaque_ecran_avec_donnees(monkeypatch, cle):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page(navigation.par_cle(cle).chemin).run()
    assert not at.exception, at.exception
    e = navigation.par_cle(cle)
    if e.periode:
        assert at.selectbox[0].value == "2026 à date vs 2025"
    else:                                        # pas de sélecteur là où la période ne sert pas
        assert not [b for b in at.selectbox if b.value and " vs " in str(b.value)]
    if e.visible and e.periode:                  # une fiche sans ?id= n'affiche pas la période
        assert any("16/12/2026" in m.value for m in at.markdown)
    assert not at.warning


def test_ecarts_de_retard_un_mois_par_ligne(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page(navigation.par_cle("suivi_modeles").chemin).run()
    t = next(d.value for d in at.dataframe if d.value.index.name == "Mois")
    assert len(t) == 12 and t.index[0] == "déc. 2025" and "SahelLog" in t.columns


def test_clients_actifs_hors_paiement_echoue():
    """KPI-30 : tout client avec une commande, sauf celles en échec de paiement, comme dans les cubes."""
    sql = (Path(__file__).resolve().parents[1] / "sql" / "01_vues_entrepot.sql").read_text(encoding="utf-8")
    assert "COUNT(DISTINCT CASE WHEN statut_commande <> 'paiement_echoue' AND client_id LIKE 'CLI%'" in sql


def test_stock_a_date_par_les_mouvements():
    """Le stock à date suit tous les mouvements, pas seulement les ventes et les réceptions."""
    sql = (Path(__file__).resolve().parents[1] / "sql" / "01_vues_entrepot.sql").read_text(encoding="utf-8")
    f = sql[sql.index("FUNCTION app.fn_stock "):sql.index("FUNCTION app.fn_fournisseurs ")]
    assert "bi.v_fact_mouvements_stock" in f and "vendu_depuis" not in f and "recu_depuis" not in f


def test_sans_base_l_app_s_ouvre(monkeypatch):
    at = _app(monkeypatch, False)
    at.run()
    assert not at.exception
    assert "injoignable" in at.warning[0].value


def test_changement_de_periode(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.selectbox[0].select("Année 2025 vs 2024").run()
    assert any("Année 2025 comparée à 2024" in m.value for m in at.markdown)


@pytest.mark.parametrize("fiche, identifiant", [("fiche_commande", "CMD0066073"), ("fiche_client", "CLI007402"),
                                                  ("fiche_produit", "PRD0100"), ("fiche_fournisseur", "FRN026")])
def test_fiches_avec_identifiant(monkeypatch, fiche, identifiant):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page(navigation.par_cle(fiche).chemin)
    at.query_params["id"] = identifiant
    at.run()
    assert not at.exception, at.exception
    assert any(identifiant in m.value for m in list(at.markdown) + list(at.caption))


def test_onglets_clients_et_commandes(monkeypatch):
    for page, cle in (("clients", "cli_onglet"), ("commandes", "cmd_onglet")):
        at = _app(monkeypatch, True)
        at.run()
        at.switch_page(navigation.par_cle(page).chemin).run()
        radio = at.radio(key=cle)
        for option in radio.options:
            radio.set_value(option).run()
            assert not at.exception, (page, option, at.exception)


def test_recherche_par_identifiant_ouvre_la_fiche(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.text_input(key="recherche").input("cmd0066073").run()
    assert not at.exception, at.exception
    assert any("Commande CMD0066073" in m.value for m in at.markdown)


def test_onglets_et_filtres_catalogue(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("back_office/produits.py").run()
    radio = at.radio(key="prd_onglet")
    for option in radio.options:
        radio.set_value(option).run()
        assert not at.exception, (option, at.exception)
    at.selectbox(key="prd_etat").select("À commander").run()
    assert not at.exception, at.exception
    at.switch_page("back_office/stocks.py").run()
    for option in at.selectbox(key="stk_etat").options:
        at.selectbox(key="stk_etat").select(option).run()
        assert not at.exception, (option, at.exception)
    at.switch_page("back_office/fournisseurs.py").run()
    for option in at.selectbox(key="frn_ecart").options:
        at.selectbox(key="frn_ecart").select(option).run()
        assert not at.exception, (option, at.exception)


def test_boutons_d_ecriture_desactives(monkeypatch):
    for page in ("produits", "stocks", "fournisseurs", "achats"):
        at = _app(monkeypatch, True)
        at.run()
        at.switch_page(navigation.par_cle(page).chemin).run()
        assert at.button, page
        assert all(b.disabled for b in at.button if b.label not in ("Rapport Power BI",)), page


def test_fiches_inconnues(monkeypatch):
    for fiche, identifiant in (("fiche_produit", "PRD9999"), ("fiche_fournisseur", "FRN999")):
        at = _app(monkeypatch, True)
        at.run()
        at.switch_page(navigation.par_cle(fiche).chemin)
        at.query_params["id"] = identifiant
        at.run()
        assert not at.exception, at.exception
        assert at.warning and identifiant in at.warning[0].value


@pytest.mark.parametrize("page, identifiant", [("produits", None), ("stocks", None), ("fournisseurs", None),
                                               ("achats", None), ("fiche_produit", "PRD0100"),
                                               ("fiche_fournisseur", "FRN026"), ("livraisons", None),
                                               ("finance", None), ("administration", None),
                                               ("chaine_de_nuit", None), ("suivi_modeles", None)])
def test_ecrans_sur_une_annee_complete(monkeypatch, page, identifiant):
    at = _app(monkeypatch, True)
    at.run()
    at.selectbox[0].select("Année 2025 vs 2024").run()
    at.switch_page(navigation.par_cle(page).chemin)
    if identifiant:
        at.query_params["id"] = identifiant
    at.run()
    assert not at.exception, at.exception


def test_achats_sans_proposition(monkeypatch):
    """Cas réel du 19/12/2026 : tout ce qui est sous le seuil est couvert par les commandes en cours."""
    stock = faux_dwh.STOCK.copy()
    stock["quantite_proposee"] = 0
    stock.loc[0, "etat"] = "en_reception"
    monkeypatch.setattr(faux_dwh, "STOCK", stock)
    for page in ("achats", "stocks", "produits"):
        at = _app(monkeypatch, True)
        at.run()
        at.switch_page(navigation.par_cle(page).chemin).run()
        assert not at.exception, (page, at.exception)
        if page == "achats":
            assert any("couverts par les commandes en cours" in m.value for m in at.markdown)


def test_encadre_colis_figes(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("back_office/livraisons.py").run()
    assert not at.exception, at.exception
    assert any("Dernière journée" in m.value and "10/12/2026" in m.value for m in at.markdown)


def test_onglet_entonnoir(monkeypatch):
    for periode in ("2026 à date vs 2025", "Année 2025 vs 2024"):
        at = _app(monkeypatch, True)
        at.run()
        at.selectbox[0].select(periode).run()
        at.switch_page("back_office/marketing.py").run()
        assert not at.exception, (periode, at.exception)
        assert not any("Entonnoir de conversion" in m.value for m in at.markdown)      # calculé à l'ouverture seulement
        at.session_state["mkt_onglet"] = "Entonnoir"
        at.run()
        assert not at.exception, (periode, at.exception)
        textes = [m.value for m in at.markdown] + [i.value for i in at.info]
        if periode.startswith("2026"):
            assert any("Entonnoir de conversion" in t for t in textes)
        else:
            assert any("commencent le 01/01/2026" in t for t in textes)


# ------------------------------------------------------------------ recherche floue et alertes 360
def test_alertes_360(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/alertes_360.py").run()
    assert not at.exception, at.exception
    assert any("photo du 16/12/2026" in m.value for m in at.markdown)       # photo des vues courant


def test_recherche_floue_avec_fautes(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/recherche.py")
    at.query_params["q"] = "khadija saydi"
    at.run()
    assert not at.exception, at.exception
    assert any("Khadija" in m.value for m in at.markdown)


def test_recherche_sans_resultat_propose_une_correction(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/recherche.py")
    at.query_params["q"] = "zzzz qqqq"
    at.run()
    assert not at.exception, at.exception
    assert any("Aucun résultat" in i.value for i in at.info)


def test_barre_du_haut_envoie_vers_la_recherche(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.text_input(key="recherche").set_value("carthage").run()
    assert not at.exception, at.exception
    assert any("Carthage" in m.value for m in at.markdown)


def test_nouvelle_recherche_sur_la_page_n_est_pas_ecrasee(monkeypatch):
    """Défaut du 21/12/2026 : après « carthage » par la barre du haut, une 2e recherche revenait à « carthage »."""
    at = _app(monkeypatch, True)
    at.run()
    at.text_input(key="recherche").set_value("carthage").run()
    at.text_input(key="r360_saisie").set_value("khadija").run()
    at.run()                                            # un autre clic relance la page
    assert at.text_input(key="r360_saisie").value == "khadija"
    assert any("Khadija" in m.value for m in at.markdown)
    at.text_input(key="recherche").set_value("nour").run()      # la barre du haut reprend la main
    assert at.text_input(key="r360_saisie").value == "nour"


def test_alertes_restent_sur_la_situation_actuelle(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.selectbox[0].select("Année 2025 vs 2024").run()
    at.switch_page("vue_360/alertes_360.py").run()
    assert not at.exception, at.exception
    assert not [b for b in at.selectbox if b.value and " vs " in str(b.value)]
    assert any("situation au 16/12/2026" in m.value for m in at.markdown)


def test_dashboard_tendance_depuis_2023(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    assert not at.exception, at.exception
    assert any("Tendance depuis 2023" in m.value for m in at.markdown)
    tableau = [d for d in at.dataframe if "Année" in d.value.columns][0].value
    assert list(tableau["Année"])[:3] == ["2023", "2024", "2025"]
    assert list(tableau["Année"])[-1].startswith("2026 à date")


# ------------------------------------------------------------------ fiche client 360 en 5 onglets
def test_fiche_client_360_cinq_onglets(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/fiche_client.py")
    at.query_params["id"] = "CLI007402"
    at.run()
    assert not at.exception, at.exception
    assert [t.label for t in at.tabs] == ["Vue d'ensemble", "Transactions, paiements et livraisons",
                                          "Interactions et réclamations", "Comportement, RFM et segmentation",
                                          "Prédictions et recommandations"]
    textes = " ".join(m.value for m in at.markdown)
    for attendu in ("Action recommandée", "Par année", "Frise des interactions", "Demande au service client",
                    "Parcours RFM", "Rythme d'achat", "Risque de départ", "Les clients achètent aussi", "À risque (photo du 16/12/2026)"):
        assert attendu in textes, attendu
    # valeur en décile, montant plancher, pas de date de prochain achat
    for attendu in ("Valeur client et rythme d'achat", "2 sur 10", "plancher", "tous les 34 jours"):
        assert attendu in textes, attendu


def test_fiche_client_correctif(monkeypatch):
    """Captures du 21/12 : K-means en %, retours triés sur la date, listes complètes, libellés lisibles."""
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/fiche_client.py")
    at.query_params["id"] = "CLI007402"
    at.run()
    assert not at.exception, at.exception
    html_ = " ".join(m.value for m in at.markdown)
    assert "29,1" in html_ and "0,3 %" not in html_                         # part K-means : fraction → %
    assert "Épicerie fine" in html_                                       # 9 catégories, plus de coupure à 8
    assert "Autres (1)" in html_                                          # 5e canal regroupé
    assert "Récence (jours sans commande)" in html_ and "recence_j" not in html_
    assert "Taille inadaptée" in html_ and "remboursé" in html_            # frise : libellés corrigés
    assert "30/09/2026" in html_                                          # dernière photo RFM (courant.v_photo)
    retours = next(d.value for d in at.dataframe if "Motif" in d.value.columns)
    assert list(retours["Date"]) == ["01/02/2025", "20/12/2024"]          # tri sur la date, pas sur le texte
    assert "Changement d'avis" in list(retours["Motif"])


def test_clients_a_relancer_option_a(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("back_office/clients.py").run()
    assert not at.exception, at.exception
    radio = at.radio(key="cli_onglet")
    option = next(o for o in radio.options if o.startswith("À relancer"))
    assert option == "À relancer · 1\u202f176"                              # 1 476 − 300 revenus (faux DWH)
    radio.set_value(option).run()
    assert not at.exception, at.exception
    assert any("Khadija Saidi" in str(d.value) for d in at.dataframe)


def _fiche(monkeypatch, fiche, identifiant):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page(navigation.par_cle(fiche).chemin)
    if identifiant is not None:
        at.query_params["id"] = identifiant
    at.run()
    assert not at.exception, at.exception
    return at


# ------------------------------------------------------------------ fiches produit, fournisseur, transporteur
def test_fiche_produit_360(monkeypatch):
    at = _fiche(monkeypatch, "fiche_produit", "PRD0100")
    assert [t.label for t in at.tabs] == ["Vue d'ensemble", "Ventes et clients", "Retours et avis",
                                          "Prévisions et ventes associées"]
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    for attendu in ("Meilleurs clients", "Retours (toutes années)", "Derniers avis commentés",
                    "son puissant", "Prévision face au réel", "Ventes associées", "Réapprovisionnement"):
        assert attendu in textes, attendu
    assert any("Khadija Saidi" in str(d.value) for d in at.dataframe)
    assert any("Changement d'avis" in str(d.value) for d in at.dataframe)      # libellé corrigé à l'affichage


def test_fiche_fournisseur_360(monkeypatch):
    at = _fiche(monkeypatch, "fiche_fournisseur", "FRN026")
    assert [t.label for t in at.tabs] == ["Vue d'ensemble", "Historique et commandes d'achat", "Produits et qualité"]
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    for attendu in ("Achats HT par mois", "Points d'attention", "Historique annuel", "Commandes d'achat récentes",
                    "Produits fournis", "Ventes et retours de ses produits"):
        assert attendu in textes, attendu
    assert any("CF0005012" in str(d.value) for d in at.dataframe)


@pytest.mark.parametrize("identifiant", ["SahelLog", "TR01", "sahellog"])
def test_fiche_transporteur(monkeypatch, identifiant):
    at = _fiche(monkeypatch, "fiche_transporteur", identifiant)
    assert any("SahelLog" in m.value for m in at.markdown)
    assert [t.label for t in at.tabs] == ["Vue d'ensemble", "Régions", "Colis en cours"]
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    for attendu in ("Historique annuel", "Comparaison des transporteurs", "Taux de retard par région", "Colis en cours"):
        assert attendu in textes, attendu
    assert any("CMD0066073" in str(d.value) for d in at.dataframe)    # colis SahelLog en cours


def test_fiche_transporteur_sans_id_et_inconnu(monkeypatch):
    at = _fiche(monkeypatch, "fiche_transporteur", None)
    assert not at.warning
    at = _fiche(monkeypatch, "fiche_transporteur", "TR99")
    assert at.warning and "TR99" in at.warning[0].value


def test_transporteur_dans_la_recherche(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.text_input(key="recherche").input("poste colis").run()
    assert not at.exception, at.exception
    assert any("TRANSPORTEURS" in m.value for m in at.markdown)
    at = _app(monkeypatch, True)
    at.run()
    at.text_input(key="recherche").input("tr02").run()
    assert not at.exception, at.exception
    assert any("Poste Colis Plus" in m.value for m in at.markdown)


def test_categories_rapprochees_du_ca(monkeypatch):
    at = _fiche(monkeypatch, "fiche_client", "CLI007402")
    assert any("frais de livraison 14,000" in c.value and "CA reconnu 752,000" in c.value for c in at.caption)


def test_voix_du_client(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/voix_client.py").run()
    assert not at.exception, at.exception
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    for attendu in ("Volume par thème", "Langue", "Le texte suit-il les faits", "Avis par année",
                    "le texte suit la note", "Satisfaction générale"):
        assert attendu in textes, attendu
    # analyses non lues : 2026 sans text mining, avis réels et notes seulement
    from commun import photo
    monkeypatch.setattr(photo, "lire", lambda: {"date": photo.REPLI, "libelle": "photo de référence du 31/12/2025", "est_repli": True,
                                                "date_rfm": photo.REPLI_RFM, "annee_tm": photo.REPLI_ANNEE_AVIS})
    at.run()
    at.selectbox(key="vdc_annee").set_value("2026").run()
    assert not at.exception, at.exception
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    assert "Répartition des notes, 2026" in textes and "Volume par thème" not in textes
    assert any("non analysé" in str(d.value) for d in at.dataframe)      # 2026 hors text mining


def test_suivi_modeles_complete(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("back_office/suivi_modeles.py").run()
    assert not at.exception, at.exception
    textes = " ".join(m.value for m in list(at.markdown) + list(at.caption))
    assert "Variables les plus importantes" in textes and "Registre des versions" in textes and "Alimente" in textes


def test_libelles():
    from commun.metier import texte_lisible, variable_modele
    assert texte_lisible("Ne correspond pas a la description") == "Ne correspond pas à la description"
    assert texte_lisible("Non applicable") == "Non applicable" and texte_lisible(None) == ""
    assert texte_lisible("Erreur de preparation") == "Erreur de préparation"          # capture PRD0043 du 22/12
    assert variable_modele("nb_livraisons") == "Nombre de livraisons"


def test_fiche_commande_retours_et_lien_360(monkeypatch):
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("vue_360/fiche_commande.py")
    at.query_params["id"] = "CMD0066073"
    at.run()
    assert not at.exception, at.exception
    assert any("Retours et remboursements" in m.value for m in at.markdown)


def test_mesure_sans_valeur_ni_nom():
    from commun.metier import texte_mesure
    assert texte_mesure(float("nan"), None) == "–"
    assert texte_mesure("nan", float("nan")) == "–"


def test_chaine_de_nuit_alertes(monkeypatch):
    """le bloc « Alertes » montre les contrôles du dernier lot qui ne sont pas OK, bloquants d'abord."""
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("back_office/chaine_de_nuit.py").run()
    assert not at.exception, at.exception
    textes = " ".join(m.value for m in at.markdown)
    assert "D-01" in textes and "Avertissement" in textes and "Bloquant" not in textes

    ko = faux_dwh.CONTROLES.copy()
    ko.loc[ko["code_controle"] == "D-05", ["valeur_mesuree", "resultat"]] = [faux_dwh.D("1"), "ECHEC"]
    monkeypatch.setattr(faux_dwh, "CONTROLES", ko)
    at = _app(monkeypatch, True)
    at.run()
    at.switch_page("back_office/chaine_de_nuit.py").run()
    assert not at.exception, at.exception
    textes = " ".join(m.value for m in at.markdown)
    assert textes.index("D-05") < textes.index("D-01")            # le bloquant d'abord
    assert "Bloquant" in textes and "gardent les données de la veille" in textes


def test_alertes_controles_tout_ok():
    from commun import metier
    ok = faux_dwh.CONTROLES.assign(resultat="OK")
    assert metier.alertes_controles(ok).empty
    assert metier.valeur_controle(faux_dwh.D("6")) == "6" and metier.valeur_controle(None) == "–"
