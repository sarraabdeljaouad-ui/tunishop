# -*- coding: utf-8 -*-
"""
temporal_split.py : dates de coupure et découpage apprentissage / test
======================================================================

Règle n° 1 du machine learning : on évalue un modèle sur des données qu'il n'a JAMAIS vues,
et qui ressemblent à l'usage réel. Pour des données datées, cela veut dire : apprendre sur le
passé, tester sur une période plus récente. Jamais l'inverse, jamais au hasard.

Découpage retenu :
    apprentissage = 2023, 2024 et 2025   (le modèle apprend)
    test          = 2026, jusqu'à la date de photo (16/12/2026 : année partielle)
    production    = modèles réappris sur toutes les données jusqu'à la date de photo

Ces dates sont utilisées par l'EDA (pour comparer 2026 à 2023-2025), par le data mining
(RFM calculé à une date donnée) et par les 4 cas de ML (ventes, churn, demande, retard de
livraison). Les changer ici les change partout. FIN_DONNEES n'est pas écrite : c'est la date de
photo, lue dans le DWH à la première utilisation (config.date_photo).
"""
from __future__ import annotations

import pandas as pd

# Période couverte par les données du DWH. FIN_DONNEES = date de photo (voir __getattr__ en bas du module).
DEBUT_DONNEES = pd.Timestamp("2023-01-01")

# Découpage apprentissage / test
FIN_APPRENTISSAGE = pd.Timestamp("2025-12-31")
DEBUT_TEST = pd.Timestamp("2026-01-01")
ANNEE_TEST = DEBUT_TEST.year                     # 2026, année partielle jusqu'à la date de photo
ANNEES_COMPLETES = list(range(DEBUT_DONNEES.year, ANNEE_TEST))    # [2023, 2024, 2025]
ANNEE_PREVISION = ANNEE_TEST + 1                 # 2027, année prévue par les modèles de production

# --- Churn (cas ML n° 1)
# Un client est « actif » à une date d'observation s'il a passé au moins une commande
# (hors échec de paiement) dans les FENETRE_ACTIVITE_J jours précédents.
# Il est « perdu » (churn = 1) s'il ne repasse AUCUNE commande dans les HORIZON_CHURN_J jours suivants.
FENETRE_ACTIVITE_J = 365
HORIZON_CHURN_J = 90

# --- Retard de livraison (cas ML n° 4), modèle de production
# Le modèle de production est réappris chaque mois sur les FENETRE_RETARD_PRODUCTION_MOIS derniers mois.
# Choix fait sur le suivi (09_Suivi_Modeles) : rejouée mois par mois sur 2025, la fenêtre de 12 mois
# donne 7 alertes de calibrage sur 48 (transporteur x mois), contre 14 pour tout l'historique, et
# corrige la sous-estimation de SahelLog dès que sa rupture de juillet 2024 sort de la fenêtre.
FENETRE_RETARD_PRODUCTION_MOIS = 12

# Dates d'observation : une photo des clients à chaque fin de trimestre.
# Condition : la fenêtre « avenir » (date + 90 jours) doit rester dans la même période,
# sinon la cible d'apprentissage utiliserait des données de la période de test.
# 10 photos d'apprentissage (30/06/2023 au 30/09/2025 ; le 31/12/2024 devient possible) ;
# test 2026 : 31/03 et 30/06 seulement, car le 30/09/2026 + 90 jours dépasse la photo du 16/12/2026.
DATES_OBS_APPRENTISSAGE = pd.to_datetime(["2023-06-30", "2023-09-30", "2023-12-31",
                                          "2024-03-31", "2024-06-30", "2024-09-30", "2024-12-31",
                                          "2025-03-31", "2025-06-30", "2025-09-30"])
DATES_OBS_TEST = pd.to_datetime(["2026-03-31", "2026-06-30"])


def periode(dates: pd.Series) -> pd.Series:
    """Renvoie 'apprentissage' ou 'test' selon la date (série de dates pandas)."""
    return pd.Series(["apprentissage" if d <= FIN_APPRENTISSAGE else "test" for d in dates],
                     index=dates.index, dtype="category")


def verifier_dates_obs() -> pd.DataFrame:
    """Tableau de contrôle : chaque date d'observation, la fin de sa fenêtre « avenir »,
    et la vérification que cette fenêtre ne déborde pas sur la période suivante."""
    lignes = []
    for jeu, dates, limite in (("apprentissage", DATES_OBS_APPRENTISSAGE, FIN_APPRENTISSAGE),
                               ("test", DATES_OBS_TEST, __getattr__("FIN_DONNEES"))):
        for d in dates:
            fin = d + pd.Timedelta(days=HORIZON_CHURN_J)
            lignes.append({"jeu": jeu, "date_observation": d.date(), "fin_fenetre_avenir": fin.date(),
                           "limite": limite.date(), "statut": "OK" if fin <= limite else "DÉBORDE"})
    return pd.DataFrame(lignes)


def separer(df: pd.DataFrame, colonne_date: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Coupe une table en (apprentissage, test) selon une colonne de date.

        app, test = temporal_split.separer(expeditions, "date_expedition")
    """
    dates = pd.to_datetime(df[colonne_date])
    return df[dates <= FIN_APPRENTISSAGE].copy(), df[(dates >= DEBUT_TEST) & (dates <= __getattr__("FIN_DONNEES"))].copy()


def dernier_mois_complet() -> pd.Timestamp:
    """Premier jour du dernier mois entièrement couvert par la photo.

    Photo du 16/12/2026 -> 01/11/2026 : décembre 2026 n'a que 16 jours, il ne compte ni dans le test
    des modèles mensuels (ventes, demande), ni dans celui du retard (colis de décembre pas encore tous livrés).
    Il est traité à part (prévision de décembre, comparée au réel à date à titre indicatif).
    Une photo prise le dernier jour d'un mois rend ce mois complet.
    """
    fin = __getattr__("FIN_DONNEES")
    debut = fin.to_period("M").to_timestamp()
    return debut if fin == debut + pd.offsets.MonthEnd(0) else debut - pd.DateOffset(months=1)


def fin_mois_complets() -> pd.Timestamp:
    """Dernier jour du dernier mois complet (30/11/2026 pour la photo du 16/12/2026)."""
    return dernier_mois_complet() + pd.offsets.MonthEnd(0)


def __getattr__(nom: str):
    """FIN_DONNEES = date de photo (dernier jour des données du DWH), lue à la première utilisation."""
    if nom == "FIN_DONNEES":
        from . import config
        return config.date_photo()
    raise AttributeError(f"module {__name__!r} has no attribute {nom!r}")
