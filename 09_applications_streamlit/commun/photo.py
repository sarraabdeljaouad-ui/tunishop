"""
La photo des analyses montrée par les écrans.

Les zones issues des modèles lisent les vues courant de TuniShop_ANALYTICS : la dernière photo publiée. Ce module donne
sa date et le libellé à afficher (vue courant.v_photo). Si la base ne répond pas, il rend la photo de référence du
31/12/2025 et le dit : les écrans restent lisibles et le libellé reste honnête.
"""
from __future__ import annotations

from datetime import date, datetime

import pandas as pd

from commun import donnees

REPLI = date(2025, 12, 31)                  # photo de référence des modèles
REPLI_RFM = date(2025, 9, 30)               # dernière photo RFM de cette référence
REPLI_ANNEE_AVIS = 2025                             # dernière année d'avis analysée


def _date(v) -> date | None:
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def lire() -> dict:
    """{"date", "libelle", "est_repli", "date_rfm", "annee_tm"} ; photo de référence si la vue manque ou ne répond pas."""
    try:
        df = donnees.lire("SELECT date_photo, source, date_rfm, derniere_annee_tm FROM courant.v_photo", base="ANALYTICS")
    except Exception:                    # noqa: BLE001 : vue pas encore créée, base arrêtée
        df = pd.DataFrame()
    if df.empty or _date(df.iloc[0]["date_photo"]) is None:
        return {"date": REPLI, "libelle": "photo de référence du 31/12/2025", "est_repli": True, "date_rfm": REPLI_RFM, "annee_tm": REPLI_ANNEE_AVIS}
    r = df.iloc[0]
    annee_tm = r["derniere_annee_tm"]
    return {"date": _date(r["date_photo"]), "libelle": str(r["source"]), "est_repli": False,
            "date_rfm": _date(r["date_rfm"]) or REPLI_RFM,
            "annee_tm": int(annee_tm) if annee_tm is not None and pd.notna(annee_tm) else REPLI_ANNEE_AVIS}


def date_photo() -> date:
    return lire()["date"]


def libelle() -> str:
    """« photo du 16/12/2026 » (ou « photo de référence du 31/12/2025 »)."""
    return lire()["libelle"]


def date_fr(d: date | None = None) -> str:
    return (d or date_photo()).strftime("%d/%m/%Y")


def date_rfm_fr() -> str:
    return lire()["date_rfm"].strftime("%d/%m/%Y")


def date_sql() -> str:
    """La date de la photo, en littéral SQL sûr (« '20261216' ») : une date, jamais un texte saisi."""
    return f"'{date_photo():%Y%m%d}'"


def modele(cas: str | None = None) -> str:
    """Libellé court d'un modèle pour les cartes : « Modèle de churn (photo du 16/12/2026) »."""
    return f"Modèle{' de ' + cas if cas else ''} · {libelle()}"
