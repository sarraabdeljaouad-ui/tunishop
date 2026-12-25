"""Fausses réponses de la base pour les tests sans SQL Server (une par requête de l'application)."""
from datetime import date, datetime
from decimal import Decimal

import pandas as pd

ETAT = pd.DataFrame([{
    "date_derniere_commande": date(2026, 12, 16), "id_dernier_lot": 1062, "statut_dernier_lot": "SUCCES",
    "date_debut_dernier_lot": datetime(2026, 12, 18, 6, 50), "date_fin_dernier_lot": datetime(2026, 12, 18, 6, 53),
    "duree_s_dernier_lot": 135, "id_dernier_lot_reussi": 1062, "statut_dernier_lot_reussi": "SUCCES",
    "date_fin_dernier_lot_reussi": datetime(2026, 12, 18, 6, 53)}])


def kpi(echelle: float) -> pd.DataFrame:
    return pd.DataFrame([{
        "commandes_passees": int(39000 * echelle), "commandes_reconnues": int(35000 * echelle),
        "ca_reconnu_ttc": 9_600_000.0 * echelle, "clients_actifs": int(9700 * echelle),
        "rembourse_ttc": 500_000.0 * echelle, "livraisons_echouees": int(1500 * echelle),
        "paiements_echoues": int(800 * echelle), "clients_inscrits": 19000,
        "livraisons_livrees": int(35000 * echelle), "livraisons_en_retard": int(5000 * echelle),
        "nb_avis": int(5600 * echelle), "note_moyenne": 4.02 + echelle / 100,
        "ca_ht_reconnu": 8_100_000.0 * echelle, "marge_brute_ht": 2_500_000.0 * echelle,
        "achats_ht": 5_000_000.0 * echelle, "commandes_fournisseur": int(5000 * echelle)}])


def reponse(requete: str, params=(), base: str = "DWH") -> pd.DataFrame:
    if "v_etat_donnees" in requete:
        return ETAT.copy()
    if "requeteur.v_" in requete:
        return requeteur(requete)
    r = fiches_6_5(requete, params)
    if r is not None:
        return r
    annee = params[0].year if params and hasattr(params[0], "year") else 2026
    e = 1.0 if annee == 2026 else 0.75
    if "fn_dashboard_kpi" in requete:
        return kpi(e)
    if "fn_dashboard_ca_mensuel" in requete:
        return pd.DataFrame({"mois": range(1, 13), "ca_reconnu_ttc": [Decimal(str(700_000 * e + 10_000 * m)) for m in range(12)]})
    if "fn_dashboard_statuts" in requete:
        return pd.DataFrame({"statut_commande": ["livree", "annulee", "expediee", "-1"],
                             "libelle_statut": ["Livrée", "Annulée", "Expédiée", "Inconnu"],
                             "commandes": [30000, 1500, 200, 1]})
    if "fn_dashboard_categories" in requete:
        return pd.DataFrame({"categorie": ["Mode", "Électroménager"], "ca_reel_ttc": [1.7e6, 2.0e6],
                             "ca_prevu_ttc": [1.76e6, 2.13e6], "nb_mois": [11, 11]})
    if "fn_dashboard_top_produits" in requete:
        return pd.DataFrame({"produit_id": ["PRD0094"], "nom_produit": ["Imprimante Nexora Premium 71"],
                             "categorie": ["Électronique"], "ca_ttc": [165784.7], "quantite": [133], "taux_marge": [0.119]})
    if "fn_dashboard_paiements" in requete:
        return pd.DataFrame({"mode_paiement": ["Paiement à la livraison", "Carte bancaire"],
                             "ca_reconnu_ttc": [Decimal("4000000.125"), Decimal("3000000.500")]})
    if "fn_dashboard_canaux" in requete:
        return pd.DataFrame({"groupe_canal": ["Application mobile", "Autres"],
                             "ca_reconnu_ttc": [Decimal("4500000.000"), Decimal("300000.000")]})
    if "fn_dashboard_a_traiter" in requete:
        return pd.DataFrame([{"commandes_en_cours": 374, "fournisseurs_degrades": 3, "fournisseurs_mesures": 40}])
    if "YEAR(d.[date]) AS annee" in requete:            # tendance depuis 2023 du Dashboard
        return pd.DataFrame([{"annee": a, "mois": m, "ca_reconnu_ttc": D(str(400_000 + 30_000 * (a - 2023) + 5_000 * m)),
                              "commandes": 2000 + 100 * m} for a in (2023, 2024, 2025, 2026) for m in range(1, 13)
                             if not (a == 2026 and m == 12)])
    if "FROM courant.v_client_identite WHERE client_id" in requete:     # score d'un client
        return pd.DataFrame([{"client_id": "CLI007402", "date_scoring": date(2026, 12, 16), "proba_churn": D("0.973"),
                              "decile_risque": 1, "segment_rfm": "À risque", "cluster": "Réguliers",
                              "action_recommandee": "Reconquête prioritaire : offre personnalisée."}])
    if "FROM app.v_client_annee" in requete:
        return pd.DataFrame([{"client_id": "CLI007402", "annee": a, "nb_commandes": 2, "nb_commandes_reconnues": 2,
                              "ca_reconnu_ttc": D("190.500"), "panier_moyen_ttc": D("95.250"), "taux_annulation": 0.0,
                              "marge_brute_ht": D("50"), "quantite_vendue": 4, "quantite_retournee": 1,
                              "taux_retour": 0.25, "montant_rembourse_ttc": D("20"), "nb_avis": 1, "note_moyenne": 4.0}
                             for a in (2024, 2025)])
    if "FROM app.v_client_habitudes" in requete:
        canaux = ["Application mobile", "Site web / mobile", "Site web / ordinateur", "Réseaux sociaux", "Téléphone"]
        return pd.DataFrame({"dimension": ["catégorie"] * 9 + ["appareil"] + ["canal"] * 5 + ["mode de paiement"],
                             "valeur": ["Beauté & Santé", "Mode", "Électroménager", "Électronique & High-Tech",
                                        "Maison & Cuisine", "Bébé & Enfants", "Sport & Loisirs", "Fournitures & Livres",
                                        "Épicerie fine", "mobile"] + canaux + ["Carte bancaire"],
                             "nb_commandes": [3, 1, 1, 1, 1, 1, 1, 1, 1, 4, 1, 1, 1, 1, 1, 4],
                             "montant_ttc": [D("300"), D("88"), D("80"), D("70"), D("60"), D("50"), D("40"), D("30"),
                                             D("20")] + [None] * 7})
    if "FROM app.v_client_remboursements WHERE commande_id" in requete:
        return pd.DataFrame([{"remboursement_id": "RMB000001", "nom_produit": "Crème", "date_demande": date(2025, 2, 1),
                              "libelle_motif": "Produit défectueux", "responsabilite": "fournisseur",
                              "statut": "rembourse", "quantite": 1, "montant_rembourse_ttc": D("20.000")}])
    if "FROM app.v_client_remboursements" in requete:
        return pd.DataFrame([{"remboursement_id": "RMB000002", "commande_id": "CMD0050001", "nom_produit": "Robe",
                              "date_demande": date(2024, 12, 20), "libelle_motif": "Changement d avis",
                              "statut": "rembourse", "montant_rembourse_ttc": D("35.000")},
                             {"remboursement_id": "RMB000001", "commande_id": "CMD0066073", "nom_produit": "Crème",
                              "date_demande": date(2025, 2, 1), "libelle_motif": "Taille inadaptee",
                              "statut": "rembourse", "montant_rembourse_ttc": D("20.000")}])
    if "FROM bi.v_fact_evenements AS e" in requete:
        return pd.DataFrame([{"horodatage": datetime(2026, 12, 21, 21, 57), "type_evenement": "demande_client",
                              "libelle_type_evenement": "Demande au service client", "commande_id": "CMD0066073",
                              "code_erreur": None}])
    if "v_index_recherche" in requete:                   # index de la recherche floue
        return pd.DataFrame({"type_entite": ["Client", "Client", "Produit", "Fournisseur"],
                             "id": ["CLI007402", "CLI000002", "PRD0100", "FRN001"],
                             "libelle": ["Khadija Saidi", "Nour Ben Ali", "Enceinte Bluetooth BassLab Classic 23",
                                         "Carthage Import-Export"],
                             "detail": ["Tunis", "Sousse", "BassLab", "Tunisie"],
                             "sku": [None, None, "TS-04-00100", None]})
    if "v_ml_scores_churn" in requete and ("TOP (" in requete or "OFFSET" in requete):       # alertes churn
        return pd.DataFrame([{"client_id": "CLI007402", "nom_complet": "Khadija Saidi", "ville": "Tunis",
                              "segment_rfm": "À risque", "decile_risque": 1, "proba_churn": D("0.97"),
                              "montant_reconnu_ttc": D("388.900"), "derniere_commande": date(2026, 3, 2),
                              "ca_en_jeu": D("377.233")}])
    if "v_ml_scores_churn" in requete or "v_ml_scores_demande" in requete:
        return pd.DataFrame([{"n": 1476, "revenus": 300}])
    r = ventes(requete, params)
    if r is not None:
        return r
    r = catalogue(requete, params)
    if r is not None:
        return r
    r = logistique(requete, params)
    if r is not None:
        return r
    r = entonnoir(requete, params)
    if r is not None:
        return r
    raise AssertionError(f"Requête inattendue dans le test : {requete[:80]}")


D = Decimal
CMD = pd.DataFrame([{
    "commande_id": "CMD0066073", "date_commande": date(2025, 12, 29), "client_id": "CLI007402", "nom_client": "Khadija Saidi",
    "gouvernorat": "Tunis", "canal": "Site web mobile", "mode_paiement": "Paiement à la livraison", "nb_articles": 6,
    "montant_total_ttc": D("252.400"), "transporteur": "SahelLog", "statut_commande": "livree",
    "libelle_statut": "Livrée", "est_ca_reconnu": True, "delai_livraison_j": 3}])
CLIENT = pd.DataFrame([{
    "client_id": "CLI007402", "nom_complet": "Khadija Saidi", "type_client": "particulier", "ville": "Tunis",
    "gouvernorat": "Tunis", "date_inscription": date(2024, 4, 2), "segment_fidelite": "Or", "commandes": 5,
    "commandes_reconnues": 4, "ca_reconnu_ttc": D("388.900"), "derniere_commande": date(2025, 12, 29),
    "segment_rfm": "Champions", "groupe": "Grands clients", "canal_inscription": "application_mobile",
    "region": "Grand Tunis"}])


def ventes(requete: str, params) -> pd.DataFrame | None:
    q = requete
    if "COUNT(*) AS n FROM app.v_" in q:
        return pd.DataFrame([{"n": 1}])
    if "SELECT DISTINCT" in q:
        return pd.DataFrame({"v": ["Champions", "particulier", "Tunis", "SahelLog"]})
    if "FROM app.v_commande_liste" in q:
        return CMD.copy()
    if "FROM app.v_client_liste" in q:
        return CLIENT.copy()
    if "fn_commandes_kpi" in q:
        return pd.DataFrame([{"commandes": 39912, "commandes_reconnues": 35757, "ca_reconnu_ttc": D("9796027.0"),
                              "delai_moyen_livraison_j": D("3.6"), "annulees_ou_echouees": 3781}])
    if "fn_commandes_motifs" in q:
        return pd.DataFrame({"motif": ["Taille inadaptée", "Produit défectueux"], "lignes": [791, 341]})
    if "fn_commandes_produits_retournes" in q:
        return pd.DataFrame([{"produit_id": "PRD0001", "nom_produit": "Mocassins Sabra Plus 42", "retours": 61,
                              "premier_motif": "Taille inadaptée", "premier_motif_n": 34}])
    if "fn_commande_entete" in q:
        e = CMD.iloc[0].to_dict()
        e.update({"type_client": "particulier", "ville": "Tunis", "region": "Grand Tunis", "nb_lignes": 6,
                  "sous_total_ttc": D("252.400"), "remise_coupon_ttc": D("0"), "frais_livraison_ttc": D("0"),
                  "montant_rembourse_ttc": D("0"), "nb_tentatives_paiement": 1, "appareil": "mobile"})
        return pd.DataFrame([e])
    if "fn_commande_lignes" in q:
        return pd.DataFrame([{"produit_id": "PRD0439", "nom_produit": "Poêle Fakhar Eco 71", "categorie": "Maison & Cuisine",
                              "quantite": 1, "prix_unitaire_ttc": D("105.9"), "montant_ttc": D("105.9"), "stock": 9,
                              "date_stock": date(2026, 11, 30)}])
    if "fn_commande_livraisons" in q:
        return pd.DataFrame([{"livraison_id": "LIV0061609", "nom_transporteur": "SahelLog", "region": "Grand Tunis",
                              "gouvernorat": "Tunis", "statut_livraison": "livree", "nb_tentatives": 1,
                              "date_expedition": date(2025, 12, 29), "date_prevue": date(2026, 1, 1),
                              "date_livraison": date(2026, 1, 3), "retard_j": 2, "est_livree": True,
                              "est_livree_a_temps": False, "annee_expedition": 2025}])
    if "fn_transporteurs_region" in q:
        return pd.DataFrame({"nom_transporteur": ["SahelLog", "TunExpress"], "livrees": [900, 800],
                             "taux_retard": [0.574, 0.077]})
    if "fn_commande_paiements" in q:
        return pd.DataFrame(columns=["paiement_id", "num_tentative", "date_paiement", "statut_paiement", "est_reussi",
                                     "code_erreur", "prestataire", "montant_ttc"])
    if "fn_commande_evenements" in q:
        return pd.DataFrame(columns=["horodatage", "type_evenement", "libelle_type_evenement", "resultat_paiement", "code_erreur"])
    if "fn_clients_kpi" in q:
        return pd.DataFrame([{"clients": 23276, "professionnels": 980, "nouveaux": 7000}])
    if "fn_client_entete" in q:
        return CLIENT.copy()
    if "fn_client_commandes" in q:
        return CMD.copy()
    if "fn_client_produits" in q:
        return pd.DataFrame([{"produit_id": "PRD0375", "nom_produit": "Huile d'argan", "categorie": "Beauté & Santé",
                              "quantite": 1, "montant_ttc": D("83.9"), "dernier_achat": date(2025, 12, 29)}])
    if "fn_client_experience" in q:
        return pd.DataFrame([{"livrees": 4, "en_retard": 1, "remboursements": 0, "paiements_echoues": 0}])
    if "fn_client_avis" in q:
        return pd.DataFrame([{"avis_id": "AV1", "date_avis": date(2024, 4, 20), "note": 1,
                              "commentaire": "Produit non conforme à la description.", "commande_id": "CMD1",
                              "nom_produit": "Thé vert"}])
    if "fn_client_versions" in q:
        return pd.DataFrame([{"client_sk": 1, "gouvernorat": "Sousse", "ville": "Sousse", "segment_fidelite": "Or",
                              "date_debut_validite": date(2024, 4, 2), "date_fin_validite": date(2026, 12, 16),
                              "est_courant": False}])
    if "fn_client_parcours_rfm" in q:
        return pd.DataFrame({"date_observation": [date(2025, 6, 30), date(2025, 9, 30)],
                             "segment_rfm": ["Hibernants", "Champions"]})
    if "fn_marketing_canaux" in q:
        return pd.DataFrame({"canal": ["Application mobile", "Site web mobile"], "commandes": [100, 50],
                             "reconnues": [88, 44], "ca_reconnu_ttc": [D("30000"), D("10000")]})
    if "fn_marketing_coupons" in q:
        return pd.DataFrame({"type_remise": ["pourcentage", "pourcentage", "montant", "pourcentage"],
                             "valeur": [D("10"), D("20"), D("5"), D("15")], "commandes": [1213, 275, 80, 155],
                             "remise_ttc": [D("20357"), D("9000"), D("400"), D("3000")]})
    if "fn_marketing_themes" in q:
        return pd.DataFrame({"theme": ["Livraison", "Prix"], "mentions": [725, 287], "negatives": [181, 40]})
    if "FROM courant.v_ml_scores_retard WHERE livraison_id" in q:
        return pd.DataFrame([{"proba_retard": 0.41, "alerte_retard": 1}])
    if "FROM courant.v_ml_scores_retard" in q:
        return pd.DataFrame([{"n": 120, "alertes": 14}])
    if "rupture_sans_reappro = 1" in q:
        return pd.DataFrame([{"n": 376, "premier": __import__("datetime").date(2027, 1, 1)}])
    if "FROM courant.v_ml_valeur_clients WHERE client_id" in q:
        return pd.DataFrame([{"client_id": "CLI007402", "decile_valeur": 2, "valeur_12m_ttc": 1250.5,
                              "delai_retenu_j": 34.0, "source_delai": "client"}])
    if "v_photo" in q:
        return pd.DataFrame([{"date_photo": __import__("datetime").date(2026, 12, 16), "source": "photo du 16/12/2026",
                              "date_rfm": __import__("datetime").date(2026, 9, 30), "derniere_annee_tm": 2026}])
    if "FROM courant.v_ml_modeles WHERE cas = N'Churn'" in q:
        return pd.DataFrame([{"modele": "GB", "AUC": 0.818, "cas": "churn"}])
    if "v_dm_clients" in q:
        return pd.DataFrame({"segment_rfm": ["Champions", "Perdus"], "clients": [1698, 931]})
    if "dm02_profil_clusters" in q:
        return pd.DataFrame({"cluster": ["Réguliers", "Chasseurs de coupons", "Grands clients"],
                             "clients": [2682, 799, 1488], "part_clients": [0.364, 0.108, 0.291]})
    if "ml03_importance" in q:
        return pd.DataFrame({"cle": ["recence_j", "nb_livraisons"], "perte_AUC": [0.241, 0.009]})
    if "v_dm_regles" in q:
        return pd.DataFrame({"niveau": ["categorie"], "antecedents": ["Beauté & Santé"], "consequents": ["Mode"],
                             "confidence": [0.093], "lift": [1.81], "stable": [True]})
    return None


# ---------------------------------------------------------------- catalogue et achats
FOURNISSEURS = [("FRN026", "Guangzhou Home Appliances", "Chine", False, 45, "30 / 70", D("0.99")),
                ("FRN007", "Kairouan Artisanat", "Tunisie", True, 8, "60 jours", D("91"))]


def produits(e: float) -> pd.DataFrame:
    return pd.DataFrame([
        {"produit_id": "PRD0100", "sku": "TS-04-00100", "nom_produit": "Enceinte Bluetooth BassLab Classic 23",
         "marque": "BassLab", "categorie": "Électronique", "sous_categorie": "Audio & Casques", "statut_produit": "actif",
         "prix_catalogue_ttc": D("208.900"), "fournisseur_id": "FRN026", "nom_fournisseur": "Guangzhou Home Appliances",
         "pays": "Chine", "ca_ttc": D(str(round(26954.8 * e, 3))), "quantite": int(132 * e),
         "ca_ht": D(str(round(22650 * e, 3))), "marge_ht": D(str(round(7656 * e, 3))), "lignes_vendues": int(120 * e),
         "lignes_retour": int(10 * e), "nb_avis": int(16 * e), "note_moyenne": D("4.2")},
        {"produit_id": "PRD0420", "sku": "TS-05-00420", "nom_produit": "Couscoussier Fakhar Eco 33", "marque": "Fakhar",
         "categorie": "Maison & Cuisine", "sous_categorie": "Cuisson", "statut_produit": "actif",
         "prix_catalogue_ttc": D("89.900"), "fournisseur_id": "FRN007", "nom_fournisseur": "Kairouan Artisanat",
         "pays": "Tunisie", "ca_ttc": D(str(round(17000 * e, 3))), "quantite": int(190 * e),
         "ca_ht": D(str(round(14300 * e, 3))), "marge_ht": D(str(round(4500 * e, 3))), "lignes_vendues": int(180 * e),
         "lignes_retour": int(5 * e), "nb_avis": int(20 * e), "note_moyenne": D("4.0")},
        {"produit_id": "PRD0599", "sku": "TS-05-00599", "nom_produit": "Plateau Fakhar ancien", "marque": "Fakhar",
         "categorie": "Maison & Cuisine", "sous_categorie": "Service", "statut_produit": "arrete",
         "prix_catalogue_ttc": D("19.900"), "fournisseur_id": "FRN007", "nom_fournisseur": "Kairouan Artisanat",
         "pays": "Tunisie", "ca_ttc": D("0"), "quantite": 0, "ca_ht": D("0"), "marge_ht": D("0"), "lignes_vendues": 0,
         "lignes_retour": 0, "nb_avis": 0, "note_moyenne": None}])


STOCK = pd.DataFrame([
    {"produit_id": "PRD0100", "sku": "TS-04-00100", "nom_produit": "Enceinte Bluetooth BassLab Classic 23",
     "categorie": "Électronique", "statut_produit": "actif", "fournisseur_id": "FRN026",
     "nom_fournisseur": "Guangzhou Home Appliances", "pays": "Chine", "date_stock": date(2026, 11, 30),
     "stock_mois": 20, "mouvements_depuis": -6, "en_commande": 10, "vendu_90j": 36,
     "conso_j": D("0.4"), "delai_j": D("45.1"), "source_delai": "réel", "stock_estime": 14,
     "point_commande": D("18.04"), "couverture_j": D("35"), "etat": "a_commander", "quantite_proposee": D("21")},
    {"produit_id": "PRD0420", "sku": "TS-05-00420", "nom_produit": "Couscoussier Fakhar Eco 33",
     "categorie": "Maison & Cuisine", "statut_produit": "actif", "fournisseur_id": "FRN007",
     "nom_fournisseur": "Kairouan Artisanat", "pays": "Tunisie", "date_stock": date(2026, 11, 30),
     "stock_mois": 80, "mouvements_depuis": -10, "en_commande": 0, "vendu_90j": 54,
     "conso_j": D("0.6"), "delai_j": D("9.0"), "source_delai": "réel", "stock_estime": 70,
     "point_commande": D("5.4"), "couverture_j": D("116.7"), "etat": "ok", "quantite_proposee": D("0")},
    {"produit_id": "PRD0599", "sku": "TS-05-00599", "nom_produit": "Plateau Fakhar ancien",
     "categorie": "Maison & Cuisine", "statut_produit": "arrete", "fournisseur_id": "FRN007",
     "nom_fournisseur": "Kairouan Artisanat", "pays": "Tunisie", "date_stock": date(2026, 11, 30),
     "stock_mois": 0, "mouvements_depuis": 0, "en_commande": 0, "vendu_90j": 0,
     "conso_j": D("0"), "delai_j": D("9.0"), "source_delai": "annoncé", "stock_estime": 0,
     "point_commande": D("0"), "couverture_j": None, "etat": "sans_vente", "quantite_proposee": D("0")}])


def fournisseurs(e: float) -> pd.DataFrame:
    lignes = []
    for i, (fid, nom, pays, local, delai, cond, fiab) in enumerate(FOURNISSEURS):
        lignes.append({"fournisseur_id": fid, "nom_fournisseur": nom, "pays": pays, "est_local": local,
                       "conditions_paiement": cond, "delai_annonce_j": delai, "fiabilite_annoncee": fiab,
                       "produits": 16 - i * 5, "achats_ht": D(str(round(131203 * e / (i + 1), 3))),
                       "commandes": int(90 * e), "lignes_mesurees": int(300 * e),
                       "ponctualite": D(str(round(0.42 + (0.1 if e < 1 and i == 0 else 0) - 0.02 * i, 4))),
                       "delai_reel_j": D(str(delai + 1.1)), "taux_reception": D(str(0.79 + (0.19 if e < 1 else 0))),
                       "ca_genere_ttc": D(str(round(245126 * e / (i + 1), 3)))})
    return pd.DataFrame(lignes)


def catalogue(requete: str, params) -> pd.DataFrame | None:
    q = requete
    annee = params[0].year if params and hasattr(params[0], "year") else 2026
    e = 1.0 if annee == 2026 else 0.75
    if "app.fn_produits(" in q:
        return produits(e)
    if "app.fn_stock(" in q:
        return STOCK.copy()
    if "app.fn_fournisseurs(" in q:
        return fournisseurs(e)
    if "app.fn_achats_mois(" in q:
        return pd.DataFrame({"fournisseur_id": ["FRN026"] * 11 + ["FRN007"], "annee": [annee] * 12,
                             "mois": list(range(1, 12)) + [3],
                             "achats_ht": [D(str(10000 * e + 500 * m)) for m in range(12)], "commandes": [8] * 12})
    if "fn_produit_ventes_mois" in q:
        return pd.DataFrame({"annee": [2025] * 12 + [2026] * 12, "mois": list(range(1, 13)) * 2,
                             "quantite": [D(str(8 + m % 4)) for m in range(24)], "ca_ttc": [D("1000")] * 24})
    if "fn_produit_prevision" in q:
        return pd.DataFrame({"mois": [date(2026, m, 1) for m in range(1, 13)],
                             "quantite_prevue": [D(str(12.5 + m)) for m in range(12)]})
    if "fn_produit_themes" in q:
        return pd.DataFrame({"theme": ["Satisfaction generale", "Livraison"], "mentions": [12, 3], "negatives": [1, 2]})
    return None


# ---------------------------------------------------------------- logistique, finance, supervision
TRANSPORTEURS = ["SahelLog", "Poste Colis Plus", "Rapid Colis", "TunExpress"]
REGIONS = ["Grand Tunis", "Centre-Est", "Sud-Ouest"]


def logistique(requete: str, params) -> pd.DataFrame | None:
    q = requete
    annee = params[0].year if params and hasattr(params[0], "year") else 2026
    e = 1.0 if annee == 2026 else 0.75
    if "fn_livraisons_kpi" in q:
        return pd.DataFrame([{"expediees": int(30000 * e), "livrees": int(28000 * e), "en_retard": int(4100 * e + 200),
                              "retard_moyen_j": D("1.6"), "transit_moyen_j": D("3.1"), "echecs": int(1200 * e)}])
    if "fn_livraisons_transporteurs" in q:
        lignes = []
        for i, t in enumerate(TRANSPORTEURS):
            for j, reg in enumerate(REGIONS):
                liv = int((900 + 100 * i) * e)
                lignes.append({"nom_transporteur": t, "region": reg, "expediees": liv + 40, "livrees": liv,
                               "en_retard": int(liv * (0.37 - 0.1 * i + 0.01 * j)), "jours_retard": int(liv * 0.5),
                               "echecs": 12})
        return pd.DataFrame(lignes)
    if "fn_livraisons_jour" in q:
        return pd.DataFrame({"jour_expedition": range(1, 8), "livrees": [4000] * 6 + [0],
                             "en_retard": [940, 920, 860, 500, 360, 320, 0]})
    if "MAX(d) FROM j WHERE nb >= 10" in q:
        return pd.DataFrame([{"d": date(2026, 12, 10), "apres": 2}])
    if "v_livraison_en_cours" in q:
        return pd.DataFrame([
            {"livraison_id": "LIV0101", "commande_id": "CMD0066073", "client_id": "CLI007402", "nom_client": "Khadija Saidi",
             "nom_transporteur": "SahelLog", "region": "Grand Tunis", "gouvernorat": "Tunis", "statut_livraison": "en_transit",
             "nb_tentatives": 1, "date_expedition": date(2026, 12, 10), "date_prevue": date(2026, 12, 13)},
            {"livraison_id": "LIV0102", "commande_id": "CMD0066074", "client_id": "CLI000002", "nom_client": "Nour Ben Ali",
             "nom_transporteur": "TunExpress", "region": "Sud-Ouest", "gouvernorat": "Gafsa", "statut_livraison": "en_preparation",
             "nb_tentatives": 0, "date_expedition": date(2026, 12, 16), "date_prevue": date(2026, 12, 19)}])
    if "fn_finance_kpi" in q:
        return pd.DataFrame([{"commandes_reconnues": int(26000 * e), "ca_reconnu_ttc": D(str(7134753 * e)),
                              "rembourse_ttc": D(str(414297 * e)), "sous_total_ttc": D(str(7074523 * e)),
                              "remise_coupon_ttc": D(str(53772 * e)), "frais_livraison_ttc": D(str(114002 * e)),
                              "lignes_ttc": D(str(7068897 * e)), "ca_ht": D(str(5940249 * e)),
                              "marge_ht": D(str(1870096 * e)), "achats_ht": D(str(4181478 * e))}])
    if "fn_finance_mensuel" in q:
        return pd.DataFrame({"annee": [annee] * 12, "mois": range(1, 13),
                             "ca_reconnu_ttc": [D(str(500000 + 20000 * m)) for m in range(12)],
                             "rembourse_ttc": [D(str(30000 + 1000 * m)) for m in range(12)]})
    if "fn_finance_categories" in q:
        return pd.DataFrame({"categorie": ["Électronique & High-Tech", "Mode"], "ca_ttc": [D("2469439"), D("1223830")],
                             "ca_ht": [D("2075159"), D("1028428")], "marge_ht": [D("426428"), D("518833")]})
    if "fn_finance_paiements" in q:
        return pd.DataFrame({"mode_paiement": ["Paiement à la livraison", "Carte bancaire"], "commandes": [12129, 8612],
                             "ca_ttc": [D("2908918"), D("2381320")]})
    if "sysjobhistory" in q:
        lignes, inst = [], 1400
        for jour in (16, 17, 18):
            for step, nom, duree in ((1, "01 Staging (Python)", 102), (2, "02 Entrepôt (SSIS)", 52), (0, "(Job outcome)", 154)):
                inst += 1
                lignes.append({"instance_id": inst, "step_id": step, "step_name": nom, "run_status": 1,
                               "run_date": 20261200 + jour, "run_time": 220000 if step != 2 else 220102,
                               "run_duration": duree, "message": "The job succeeded. The Job was invoked by Schedule 13"})
        return pd.DataFrame(lignes)
    if "sysjobsteps" in q:
        return pd.DataFrame({"step_id": [1, 2], "step_name": ["01 Staging (Python)", "02 Entrepôt (SSIS)"],
                             "subsystem": ["CmdExec", "CmdExec"], "commande": ["cmd /c …", "cmd /c …"],
                             "output_file_name": [r"C:\TuniShop\Logs_Agent\nuit_01_staging.log",
                                                  r"C:\TuniShop\Logs_Agent\nuit_02_entrepot.log"]})
    if "sysschedules" in q:
        return pd.DataFrame({"job": ["TuniShop - Chaine complete", "TuniShop - Nuit"], "actif": [0, 1],
                             "planification": ["TuniShop - Chaque nuit", "TuniShop - 22 h"],
                             "planification_active": [0, 1], "active_start_time": [220000, 220000]})
    if "v_supervision_lots" in q:
        return pd.DataFrame([{"id_chargement": 1063, "nom_chaine": "TuniShop_ETL", "declencheur": "python",
                              "date_debut": datetime(2026, 12, 18, 22, 0), "date_fin": datetime(2026, 12, 18, 22, 2),
                              "duree_s": 112, "statut": "SUCCES", "nb_taches": 40, "nb_lignes_dwh": 1520, "nb_erreurs": 0,
                              "nb_controles_ko": 0, "commentaire": "Chargement incrémental (CDC)"}])
    if "audit.controle_resultat" in q:                   # contrôles du dernier lot
        return CONTROLES.copy()
    if "statut NOT IN ('SUCCES'" in q:
        return pd.DataFrame([{"id_chargement": 9, "nom_chaine": "TuniShop_ETL", "declencheur": "python",
                              "date_debut": datetime(2026, 12, 3, 10, 0), "date_fin": None, "duree_s": None,
                              "statut": "EN_COURS", "commentaire": "Test"}])
    if "audit.parametre" in q:
        return pd.DataFrame({"cle": ["seuil_retard"], "valeur": [D("0.22")], "description": ["Seuil du modèle de retard"]})
    if "sys.databases" in q:
        return pd.DataFrame({"base": ["TuniShop_ADMIN", "TuniShop_DWH", "TuniShop_OLTP"], "etat": ["ONLINE"] * 3})
    if "auth_group AS g" in q:
        return pd.DataFrame(columns=["groupe", "utilisateurs"])
    if "dbo.auth_user" in q:
        return pd.DataFrame([{"comptes": 13214, "actifs": 13200, "equipe": 1, "administrateurs": 1}])
    if "v_ml_suivi_historique" in q:
        return pd.DataFrame([{"date_donnees": date(2025, 12, 31), "calcule_le": datetime(2026, 12, 5), "cas": cas,
                              "objet": t, "periode": f"2025-{m:02d}", "indicateur": "écart taux prévu - réel",
                              "valeur": D(str(round(-0.19 + 0.02 * m if t == "SahelLog" else 0.01, 3))),
                              "seuil": D("0.05"), "statut": "ok"}
                             for cas in ("retard", "retard production") for t in TRANSPORTEURS for m in range(1, 13)])
    if "v_ml_suivi" in q:
        return pd.DataFrame({"cas": ["churn", "retard", "retard", "churn"],
                             "objet": ["global", "SahelLog", "TunExpress", "tous clients"],
                             # périodes avec des dates ISO, comme sur la vraie base
                             "periode": ["2025-12", "3 derniers mois au 2025-12-30", "2025-12", "2025-03-31"],
                             "indicateur": ["auc", "PSI", "ecart_taux", "ecart_taux"],
                             "valeur": [D("0.81"), 3.31628343076156, D("0.01"), D("0.07")],
                             "seuil": [D("0.05")] * 4, "statut": ["ok", "alerte", "ok", "alerte"]})
    if "v_ml_registre" in q:
        return REGISTRE.copy()
    if "v_ml_modeles" in q:
        return MODELES.copy()
    return None


REGISTRE = pd.DataFrame([
    {"nom": "churn_production", "cas": "churn", "role": "production", "version": "2026.12.15.2337",
     "appris_le": datetime(2026, 12, 15, 23, 37), "periode_apprentissage": "photos du 2023-06-30 au 2025-09-30",
     "seuil": "0,4", "notes": "modèle évalué : Gradient boosting (lent) ; réappris sur 2023-2025"},
    {"nom": "clustering_kmeans", "cas": "segmentation", "role": "production", "version": "2026.12.15.2337",
     "appris_le": datetime(2026, 12, 15, 23, 37), "periode_apprentissage": "photo du 2024-09-30", "seuil": None,
     "notes": "groupes : Grands clients"},
    {"nom": "demande_v2", "cas": "demande", "role": "production", "version": "2026.12.15.2337",
     "appris_le": datetime(2026, 12, 15, 23, 37), "periode_apprentissage": "année précédente", "seuil": None,
     "notes": "retenue sur la validation 2024"},
    {"nom": "prevision_ventes_ridge_2023_2025", "cas": "ventes", "role": "production", "version": "2026.12.15.2337",
     "appris_le": datetime(2026, 12, 15, 23, 37), "periode_apprentissage": "mois de 2023 à 2025", "seuil": None,
     "notes": "Ridge « calendrier » réappris sur 2023-2025"},
    {"nom": "retard_production", "cas": "retard", "role": "production", "version": "2026.12.15.2337",
     "appris_le": datetime(2026, 12, 15, 23, 37), "periode_apprentissage": "12 derniers mois", "seuil": "0,22",
     "notes": "modèle évalué : Régression logistique (tout l'historique) ; production : réappris chaque mois"}])

MODELES = pd.DataFrame([
    ("Churn", "Gradient boosting (lent)", "candidat", "AUC", 0.8219), ("Churn", "Forêt aléatoire", "candidat", "AUC", 0.8202),
    ("Churn", "Règle « récence » (référence)", "référence", "AUC", 0.8034),
    ("Demande par produit", "Gradient boosting (Poisson)", "candidat", "WAPE", 0.5711),
    ("Demande par produit", "Catégorie × part produit (v2)", "candidat", "WAPE", 0.5514),
    ("Demande par produit", "Naïf saisonnier", "référence", "WAPE", 0.6074),
    ("Prévision des ventes", "Ridge « calendrier »", "candidat", "MAPE", 0.0839),
    ("Prévision des ventes", "Ridge « mois »", "candidat", "MAPE", 0.1038),
    ("Prévision des ventes", "Holt-Winters (référence)", "référence", "MAPE", None),
    ("Retard de livraison", "Régression logistique (tout l'historique)", "candidat", "AUC", 0.7290),
    ("Retard de livraison", "Gradient boosting (tout l'historique)", "candidat", "AUC", 0.7111),
    ("Retard de livraison", "Règle transporteur 6 mois (référence)", "référence", "AUC", 0.6399)],
    columns=["cas", "modele", "role", "mesure", "valeur_validation"])


# ---------------------------------------------------------------- entonnoir
def entonnoir(requete: str, params) -> pd.DataFrame | None:
    q = requete
    annee = params[0].year if params and hasattr(params[0], "year") else 2026
    if "fn_entonnoir_detail" in q:
        if annee < 2026:
            return pd.DataFrame(columns=["annee", "mois", "client_connecte", "depuis_campagne", "sessions", "paniers",
                                         "debuts_commande", "commandes", "retraits_panier"])
        return pd.DataFrame([{"annee": 2026, "mois": m, "client_connecte": c, "depuis_campagne": k,
                              "sessions": 2000 + 100 * m, "paniers": 900 + 40 * m + 100 * c,
                              "debuts_commande": 600, "commandes": 400 + 20 * m + 50 * c, "retraits_panier": 300}
                             for m in range(1, 13) for c in (0, 1) for k in (0, 1)])
    if "fn_entonnoir_paiements" in q:
        return pd.DataFrame({"type_evenement": ["paiement_tente", "paiement_refuse", "paiement_refuse"],
                             "code_erreur": ["–", "fonds_insuffisants", "authentification_3ds_echouee"],
                             "evenements": [21921, 1800, 841]})
    if "fn_entonnoir_recherches" in q:
        return pd.DataFrame({"terme": ["chicha", "jebba enfant"], "recherches": [400, 220], "sans_resultat": [0, 0],
                             "resultats_moyens": [D("12.5"), D("4.0")], "total": [39754] * 2,
                             "total_sans_resultat": [0] * 2, "total_corrigees": [1200] * 2})
    if "fn_entonnoir" in q:
        sessions = [130000, 110000, 110000, 53000, 42300, 39000] if annee >= 2026 else [0] * 6
        return pd.DataFrame({"marche": range(1, 7),
                             "code": ["session", "vue_produit", "ajout_panier", "debut_commande", "choix_livraison",
                                      "commande_confirmee"],
                             "libelle": ["Session", "Vue d'une fiche produit", "Ajout au panier", "Début de commande",
                                         "Choix de la livraison", "Commande confirmée"],
                             "sessions": sessions})
    return None


# ---------------------------------------------------------------- fiches produit, fournisseur, transporteur
def fiches_6_5(requete: str, params) -> pd.DataFrame | None:
    q = requete
    r = voix_6_6(q, params)
    if r is not None:
        return r
    if "FROM bi.v_dim_transporteur" in q:
        return pd.DataFrame({"transporteur_id": ["TR01", "TR02", "TR03", "TR04"], "nom_transporteur": TRANSPORTEURS,
                             "couverture": ["Nationale", "Nationale", "Grand Tunis", "Nationale"],
                             "cout_base_ht": [D("7.000"), D("6.500"), D("8.000"), D("7.500")]})
    if "FROM bi.v_fact_ventes AS v" in q and "pr.produit_id = ?" in q:
        return pd.DataFrame([{"client_id": "CLI007402", "nom_complet": "Khadija Saidi", "montant_ttc": D("417.800"),
                              "quantite": 2, "commandes": 2, "dernier_achat": date(2026, 3, 2)}])
    if "FROM app.v_client_remboursements WHERE produit_id" in q:
        return pd.DataFrame([{"client_id": "CLI007402", "commande_id": "CMD0066073", "date_demande": date(2024, 12, 20),
                              "libelle_motif": "Changement d avis", "statut": "rembourse",
                              "montant_rembourse_ttc": D("208.900")},
                             {"client_id": "CLI000002", "commande_id": "CMD0066074", "date_demande": date(2025, 2, 1),
                              "libelle_motif": "Produit defectueux", "statut": "rembourse",
                              "montant_rembourse_ttc": D("208.900")}])
    if "FROM courant.v_tm_avis WHERE produit_id" in q:
        return pd.DataFrame([{"date_avis": date(2025, 11, 3), "note": 5, "langue": "fr",
                              "texte_nettoye": "son puissant, batterie qui tient", "polarite_globale": "positif"}])
    if "bi.v_fact_achats_fournisseur" in q:
        return pd.DataFrame([{"commande_fournisseur_id": "CF0005012", "date_commande": date(2026, 11, 20),
                              "montant_ht": D("12450.000"), "quantite_commandee": 150, "quantite_recue": 0,
                              "delai_reel_j": None, "retard_max_j": None},
                             {"commande_fournisseur_id": "CF0004890", "date_commande": date(2026, 9, 2),
                              "montant_ht": D("9800.000"), "quantite_commandee": 120, "quantite_recue": 118,
                              "delai_reel_j": 47.0, "retard_max_j": 3}])
    if "app.v_fournisseur_annee" in q:
        return pd.DataFrame({"annee": [2023, 2024, 2025, 2026], "ca_aval_ttc": [D("150000"), D("180000"), D("210000"),
                                                                               D("245126")],
                             "quantite_vendue": [900, 1000, 1150, 1300], "quantite_retournee": [40, 45, 50, 52],
                             "taux_retour": [0.044, 0.045, 0.043, 0.04]})
    if "AS frais, SUM(f.remise_coupon_ttc)" in q:
        return pd.DataFrame([{"frais": D("14.000"), "remises": D("0.000"), "total": D("752.000")}])
    return None


# ---------------------------------------------------------------- Voix du client
def voix_6_6(q: str, params) -> pd.DataFrame | None:
    if "SELECT DISTINCT categorie FROM courant.v_tm_avis" in q:
        return pd.DataFrame({"categorie": ["Beauté & Santé", "Électronique & High-Tech", "Mode"]})
    if "FROM bi.v_fact_avis AS f" in q and "GROUP BY d.annee" in q:
        return pd.DataFrame({"annee": [2023, 2024, 2025, 2026], "nb_avis": [2026, 2895, 4393, 5663],
                             "note_moyenne": [4.1, 4.05, 4.0, 3.98], "nb_notes_basses": [210, 300, 470, 640]})
    if "FROM bi.v_fact_avis AS f" in q and "GROUP BY f.note" in q:
        return pd.DataFrame({"note": [1, 2, 3, 4, 5], "nb": [300, 340, 700, 1900, 2423]})
    if "YEAR(a.date_avis) AS annee" in q:
        return pd.DataFrame({"annee": [2023, 2024, 2025], "nb_commentes": [1311, 1905, 2865],
                             "nb_derja": [400, 610, 930]})
    if "COUNT(DISTINCT a.texte_nettoye)" in q:
        return pd.DataFrame([{"nb_commentes": 6081, "nb_derja": 1940, "nb_formulations": 212, "nb_incoherents": 95}])
    if "FROM courant.v_tm_avis_themes AS t" in q:
        return pd.DataFrame({"theme": ["Satisfaction générale", "Livraison", "Qualité produit"],
                             "mentions": [2900, 1400, 1100], "negatives": [120, 610, 300]})
    if "SELECT a.langue, COUNT(*)" in q:
        return pd.DataFrame({"langue": ["français", "derja"], "avis": [4141, 1940]})
    if "TOP (5) a.texte_nettoye" in q:
        return pd.DataFrame([{"expression": "behi barcha", "sens": "très bien", "polarite": "positif", "avis": 120}])
    if "v_tm_verification_faits" in q:
        return pd.DataFrame({"theme": ["Livraison", "Qualité produit", "Satisfaction générale", "Toutes"],
                             "polarite": ["négatif", "négatif", "positif", "toutes"], "avis": [610, 300, 2800, 6081],
                             "part_colis_en_retard": [0.31, 0.29, 0.12, 0.17], "part_retour": [0.08, 0.2, 0.03, 0.06],
                             "motifs_lies": [None, "produit_defectueux", None, None],
                             "part_retour_motif_lie": [None, 0.12, None, None]})
    return None


# contrôles d'un lot (chargement et contrôles de nuit) ; les tests remplacent ce tableau au besoin
CONTROLES = pd.DataFrame([
    {"code_controle": c, "categorie": cat, "description": d, "valeur_mesuree": D(v), "seuil": D(s), "resultat": r,
     "bloquant": b, "date_controle": datetime(2026, 12, 18, 22, 2)}
    for c, cat, d, v, s, r, b in (
        ("C-01", "RECONCILIATION", "Écart de CA TTC entre STG_INTEGRATED et DWH", "0", "0.01", "OK", 1),
        ("D-01", "FRAICHEUR", "Jours depuis la dernière commande", "6", "2", "AVERTISSEMENT", 0),
        ("D-02", "VOLUMETRIE", "Commandes actives (pas moins qu'au lot précédent)", "94780", "94780", "OK", 1),
        ("D-05", "QUALITE", "Montants négatifs ou quantités <= 0", "0", "0", "OK", 1))])


def requeteur(requete: str) -> pd.DataFrame:
    """Réponse à une requête du requêteur : trois valeurs par axe, et un nombre par indicateur."""
    import re
    valeurs = {"annee": [2024, 2025, 2026], "trimestre": ["2026-T1", "2026-T2", "2026-T3"], "mois": ["2026-01", "2026-02", "2026-03"],
               "canal": ["Application mobile", "Réseaux sociaux", "Site web mobile"]}
    if "SELECT DISTINCT" in requete:
        return pd.DataFrame({"valeur": valeurs["canal"]})
    axes = re.search(r"GROUP BY ([^\n]*)", requete)
    axes = axes[1].split(", ") if axes else []
    df = pd.DataFrame({"x": range(3 if axes else 1)})
    for n, a in enumerate(axes):
        v = valeurs.get(a, ["A", "B", "C"])
        df[a] = v if n == 0 else v[0]
    for n, k in enumerate(re.findall(r"AS (kpi_\d+)", requete)):
        df[k] = [Decimal(100 * (n + 1) + 10 * i) for i in df["x"]]
    return df.drop(columns="x")
