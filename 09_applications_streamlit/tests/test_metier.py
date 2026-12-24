import pandas as pd

import faux_dwh
from commun import format_fr as F
from commun.metier import debut_version, francais, kpi_lignes, libelle, parts, variable

E = F.ESPACE


def test_onze_cartes_dans_l_ordre():
    l = kpi_lignes(faux_dwh.kpi(1.0).iloc[0], faux_dwh.kpi(0.75).iloc[0], 2025)
    assert [x["libelle"] for x in l] == [
        "CA reconnu TTC", "Commandes passées", "Panier moyen TTC", "Clients actifs", "Taux de retard", "Note moyenne",
        "Marge brute HT", "Remboursements", "Achats fournisseurs HT", "Livraisons échouées", "Paiements échoués"]


def test_valeurs_et_evolutions():
    l = {x["libelle"]: x for x in kpi_lignes(faux_dwh.kpi(1.0).iloc[0], faux_dwh.kpi(0.75).iloc[0], 2025)}
    assert l["CA reconnu TTC"]["texte"] == f"9{E}600{E}000{E}DT"
    assert l["CA reconnu TTC"]["evolution"] == f"+33,3{E}%" and l["CA reconnu TTC"]["sens"] == "hausse"
    assert l["Panier moyen TTC"]["texte"] == f"274,29{E}DT"
    assert l["Clients actifs"]["complement"] == f"sur 19{E}000 clients"
    # le retard qui monte est mauvais : rouge
    k, k1 = faux_dwh.kpi(1.0).iloc[0].copy(), faux_dwh.kpi(1.0).iloc[0].copy()
    k1["livraisons_en_retard"] = 4000
    r = {x["libelle"]: x for x in kpi_lignes(k, k1, 2025)}["Taux de retard"]
    assert r["evolution"] == f"+2,9{E}pts" and r["sens"] == "baisse"
    assert l["Marge brute HT"]["complement"] == f"30,9{E}% du CA HT"


def test_periode_sans_donnees_n1():
    k = faux_dwh.kpi(1.0).iloc[0]
    vide = pd.Series({c: None for c in k.index})
    l = kpi_lignes(k, vide, 2025)
    assert l[0]["evolution"] is None and l[0]["sens"] == "neutre"


def test_parts_lit_les_decimaux_de_pyodbc():
    from decimal import Decimal
    df = parts(pd.DataFrame({"mode": ["a", "b"], "ca": [Decimal("1.5"), Decimal("4.5")]}), "ca")
    assert df["ca"].dtype == float and list(df["mode"]) == ["b", "a"]
    assert abs(df["part"].sum() - 1) < 1e-9 and df.loc[0, "part"] == 0.75


def test_libelles_et_versions_scd2():
    from datetime import date
    assert libelle("application_mobile") == "Application mobile" and libelle("or") == "Or" and libelle(None) == "–"
    assert debut_version(date(1900, 1, 1), date(2022, 2, 17)) == date(2022, 2, 17)
    assert debut_version(date(2026, 12, 16), date(2022, 2, 17)) == date(2026, 12, 16)


def test_accents_des_libelles_du_dataset():
    assert francais("Taille inadaptee") == "Taille inadaptée"
    assert francais("Changement d avis") == "Changement d'avis"
    assert francais("Ne correspond pas a la description") == "Ne correspond pas à la description"
    assert francais("Echec livraison") == "Échec livraison"
    assert francais("echec_retour_expediteur") == "Échec, retour expéditeur"
    assert francais("livree") == "Livrée"
    assert variable("recence_j") == "Récence (jours sans commande)"


def test_fournisseurs_compares_et_points_d_attention():
    from commun.metier import fournisseurs_compares, points_attention
    f = fournisseurs_compares(faux_dwh.fournisseurs(1.0), faux_dwh.fournisseurs(0.75))
    x = f.set_index("fournisseur_id").loc["FRN026"]
    assert abs(x.ecart_ponctualite + 0.10) < 1e-9 and bool(x.en_baisse)
    assert x.fiabilite_annoncee == 0.99
    assert f.set_index("fournisseur_id").loc["FRN007", "fiabilite_annoncee"] == 0.91   # 91 stocké en pourcentage
    couleurs = [c for c, _, _ in points_attention(x, 2026)]
    assert couleurs[0] == "rouge" and "orange" in couleurs


def test_indicateurs_produits():
    from commun.metier import produits_indicateurs
    i = produits_indicateurs(faux_dwh.produits(1.0))
    assert round(i["taux_marge"], 4) == round((7656 + 4500) / (22650 + 14300), 4)
    assert i["vendus"] == 2 and i["taux_retour"] == 15 / 300


def test_mois_prevision():
    from datetime import date, datetime
    from commun.metier import mois_prevision
    assert mois_prevision(date(2026, 3, 1)) == (2026, 3)
    assert mois_prevision(datetime(2026, 3, 1)) == (2026, 3)
    assert mois_prevision("2026-03-01") == (2026, 3)
    assert mois_prevision(None) is None


def test_supervision_msdb_et_lots():
    from datetime import datetime
    from commun.metier import date_agent, duree_agent, passages_job, statut_lot
    assert duree_agent(154) == 114 and duree_agent(10253) == 3773 and duree_agent(None) is None
    assert date_agent(20261218, 65022) == datetime(2026, 12, 18, 6, 50, 22)
    maintenant = datetime(2026, 12, 19, 15, 0)
    assert statut_lot("SUCCES", None, maintenant) == "Réussi"
    assert statut_lot("AVERTISSEMENT", None, maintenant) == "Réussi avec avertissements"
    assert statut_lot("EN_COURS", datetime(2026, 12, 3), maintenant) == "Interrompu"
    assert statut_lot("EN_COURS", datetime(2026, 12, 19, 14), maintenant) == "En cours"
    p = passages_job(faux_dwh.logistique("sysjobhistory", ()))
    assert len(p) == 3 and p[0]["debut"] == datetime(2026, 12, 18, 22, 0)
    assert [e["step_id"] for e in p[0]["etapes"]] == [1, 2] and p[0]["duree_s"] == 114


def test_statuts_livraison():
    from commun.metier import statut_livraison
    assert statut_livraison("echec_retour_expediteur") == "Échec, retour à l'expéditeur"
    assert statut_livraison("en_transit") == "En transit"


def test_modeles_en_production():
    from commun.metier import modeles_production, texte_mesure
    p = modeles_production(faux_dwh.REGISTRE, faux_dwh.MODELES).set_index("nom")
    assert p.loc["churn_production", "modele"] == "Gradient boosting (lent)"
    assert p.loc["demande_v2", "modele"] == "Catégorie × part produit (v2)"
    assert p.loc["prevision_ventes_ridge_2023_2025", "modele"] == "Ridge « calendrier »"
    assert p.loc["retard_production", "modele"] == "Régression logistique (tout l'historique)"
    assert p.loc["retard_production", "reference"] == "Règle transporteur 6 mois (référence)"
    assert pd.isna(p.loc["clustering_kmeans", "modele"])
    assert texte_mesure("MAPE", 0.0839) == f"MAPE 8,4{F.ESPACE}%"
    assert texte_mesure("AUC", 0.8219) == "AUC 0,822"


def test_aucun_chemin_du_poste_dans_les_commentaires():
    from commun.metier import sans_chemin
    assert sans_chemin(r"Chargement depuis C:\Users\X\Desktop\Projet TuniShop\1-Data\donnees") == "Chargement depuis …\\donnees"
    assert sans_chemin("Chargement depuis C:\\Users\\X\\") == "Chargement depuis …"
    assert sans_chemin("Clôturé par --forcer") == "Clôturé par --forcer"
    assert sans_chemin(None) == "–"
