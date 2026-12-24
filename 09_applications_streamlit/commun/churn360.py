"""
Le score de churn, lu avec le comportement réel depuis la photo.

La photo est toujours étiquetée, et toujours à côté de la dernière commande réelle. Une alerte (décile 1 ou 2) n'est une
alerte que si le client n'a pas commandé depuis la photo ; sinon il est « revenu depuis ».
Sources, dans TuniShop_ANALYTICS : courant.v_ml_scores_churn, courant.v_client_identite, app.v_client_kpi.
"""
from __future__ import annotations

from datetime import date

import pandas as pd

from commun import donnees
from commun import photo as P

_DERNIER = "(SELECT MAX(date_scoring) FROM courant.v_ml_scores_churn)"


def date_photo() -> date:
    """Date du scoring montré (photo.py)."""
    return P.date_photo()


def revenu_depuis(derniere_commande) -> bool:
    return derniere_commande is not None and pd.notna(derniere_commande) and pd.Timestamp(derniere_commande).date() > date_photo()


def comptes() -> tuple[int, int]:
    """(clients en déciles 1 et 2, dont revenus depuis la photo)."""
    r = donnees.lire(f"""
        SELECT COUNT(*) AS n, SUM(CASE WHEN k.derniere_commande > {P.date_sql()} THEN 1 ELSE 0 END) AS revenus
        FROM courant.v_ml_scores_churn AS s
        LEFT JOIN app.v_client_kpi AS k ON k.client_id = s.client_id
        WHERE s.decile_risque <= 2 AND s.date_scoring = {_DERNIER}""", base="ANALYTICS")
    return int(r.iloc[0]["n"] or 0), int(r.iloc[0]["revenus"] or 0)


def alertes(top: int = 10) -> pd.DataFrame:
    """Clients en déciles 1 et 2 SANS commande depuis la photo, triés par risque × CA reconnu."""
    return donnees.lire(f"""
        SELECT TOP ({int(top)}) s.client_id, i.nom_complet, i.ville, s.segment_rfm, s.decile_risque, s.proba_churn,
               s.montant_reconnu_ttc, k.derniere_commande, s.proba_churn * s.montant_reconnu_ttc AS ca_en_jeu
        FROM courant.v_ml_scores_churn AS s
        JOIN courant.v_client_identite AS i ON i.client_id = s.client_id
        LEFT JOIN app.v_client_kpi AS k ON k.client_id = s.client_id
        WHERE s.decile_risque <= 2 AND s.date_scoring = {_DERNIER}
          AND (k.derniere_commande IS NULL OR k.derniere_commande <= {P.date_sql()})
        ORDER BY s.proba_churn * s.montant_reconnu_ttc DESC, s.client_id""", base="ANALYTICS")


def alertes_page(page: int = 1, par_page: int = 50) -> pd.DataFrame:
    """Même liste qu'alertes(), par page (écran Clients, vue « À relancer »)."""
    debut = max(0, (int(page) - 1) * int(par_page))
    return donnees.lire(f"""
        SELECT s.client_id, i.nom_complet, i.ville, s.segment_rfm, s.decile_risque, s.proba_churn,
               s.montant_reconnu_ttc, k.derniere_commande, s.proba_churn * s.montant_reconnu_ttc AS ca_en_jeu
        FROM courant.v_ml_scores_churn AS s
        JOIN courant.v_client_identite AS i ON i.client_id = s.client_id
        LEFT JOIN app.v_client_kpi AS k ON k.client_id = s.client_id
        WHERE s.decile_risque <= 2 AND s.date_scoring = {_DERNIER}
          AND (k.derniere_commande IS NULL OR k.derniere_commande <= {P.date_sql()})
        ORDER BY s.proba_churn * s.montant_reconnu_ttc DESC, s.client_id
        OFFSET {debut} ROWS FETCH NEXT {int(par_page)} ROWS ONLY""", base="ANALYTICS")


def client(client_id: str) -> dict | None:
    """Score d'un client à la date de la photo et action recommandée de son segment ; None s'il n'a pas été noté."""
    r = donnees.lire("SELECT client_id, date_scoring, proba_churn, decile_risque, segment_rfm, cluster, "
                     "action_recommandee FROM courant.v_client_identite WHERE client_id = ?", (client_id,), base="ANALYTICS")
    if r.empty or pd.isna(r.iloc[0]["proba_churn"]):
        return None
    return r.iloc[0].to_dict()
