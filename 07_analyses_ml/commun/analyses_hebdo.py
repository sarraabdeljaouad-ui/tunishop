# -*- coding: utf-8 -*-
"""
analyses_hebdo.py : recalcul hebdomadaire des analyses, seulement s'il y a du nouveau
=============================================================================================================

Lancé chaque dimanche à 22:30 par le job SQL Server Agent « TuniShop - Analyses hebdo », ou à la main :

    python analyses_hebdo.py              # décide, puis lance executer_analyse.py eda dm ml si besoin
    python analyses_hebdo.py --verifier   # affiche la décision, ne lance rien
    python analyses_hebdo.py --forcer     # recalcule même sans données nouvelles (à éviter : remplace la photo)

Règle : la photo publiée (courant.v_photo de TuniShop_ANALYTICS) est comparée à la dernière date de commande
du DWH (même lecture que config.date_photo). Si la photo est à jour, rien n'est lancé : la photo validée reste
intacte. Sinon, executer_analyse.py eda dm ml recalcule et publie une nouvelle photo (environ 11 minutes le 22/12).
Code de sortie : celui d'executer_analyse.py (1 si un notebook échoue : le job passe en échec), 0 sinon.
"""
from __future__ import annotations

import datetime as dt
import subprocess
import sys
from pathlib import Path

COMMUN = Path(__file__).resolve().parent
sys.path.insert(0, str(COMMUN))


def decision(date_donnees: dt.date | None, date_photo: dt.date | None, forcer: bool = False,
             lot_en_cours: int | None = None) -> tuple[bool, str]:
    """(lancer ?, raison). Pure : testée sans base."""
    if lot_en_cours is not None:
        return False, (f"Chaîne de nuit en cours (lot {lot_en_cours}) : rien n'est lancé, "
                       "les analyses ne lisent pas un DWH en cours de chargement.")
    if date_donnees is None:
        return False, "Date des données illisible dans le DWH : rien n'est lancé."
    if forcer:
        return True, f"Recalcul forcé (données au {date_donnees:%d/%m/%Y})."
    if date_photo is None:
        return True, f"Aucune photo publiée : première photo au {date_donnees:%d/%m/%Y}."
    if date_photo >= date_donnees:
        return False, (f"Rien à faire : la photo du {date_photo:%d/%m/%Y} couvre déjà les données "
                       f"(dernière commande le {date_donnees:%d/%m/%Y}).")
    return True, (f"Données nouvelles : dernière commande le {date_donnees:%d/%m/%Y}, photo du {date_photo:%d/%m/%Y} "
                  f"({(date_donnees - date_photo).days} jours) : recalcul.")


def _en_date(v) -> dt.date | None:
    if v is None:
        return None
    try:
        import pandas as pd
        if pd.isna(v):
            return None
        return pd.Timestamp(v).date()
    except (TypeError, ValueError):
        return None


def lot_en_cours() -> int | None:
    """Lot de la chaîne de nuit encore EN_COURS depuis moins de 6 heures (TuniShop_ADMIN, lecture seule)."""
    from tunishop_analytics.chargement import requete
    r = requete("SELECT MAX(id_chargement) AS lot FROM TuniShop_ADMIN.audit.execution_lot "
                "WHERE statut = 'EN_COURS' AND date_debut > DATEADD(HOUR, -6, SYSDATETIME())")["lot"]
    return int(r.iloc[0]) if len(r) and r.iloc[0] is not None and str(r.iloc[0]) != "nan" else None


def lire_dates() -> tuple[dt.date | None, dt.date | None]:
    """Dernière commande (DWH) et date de la photo publiée (ANALYTICS), en lecture seule."""
    from tunishop_analytics.chargement import requete
    sk = requete("SELECT MAX(date_commande_sk) AS d FROM bi.v_fact_commandes")["d"].iloc[0]
    donnees = dt.datetime.strptime(str(int(sk)), "%Y%m%d").date() if sk is not None else None
    photo = requete("SELECT date_photo FROM TuniShop_ANALYTICS.courant.v_photo")["date_photo"]
    return donnees, (_en_date(photo.iloc[0]) if len(photo) else None)


def main(arguments: list[str]) -> int:
    debut = dt.datetime.now()
    print(f"[{debut:%d/%m/%Y %H:%M}] Analyses hebdomadaires TuniShop", flush=True)
    donnees, photo = lire_dates()
    lancer, raison = decision(donnees, photo, forcer="--forcer" in arguments, lot_en_cours=lot_en_cours())
    print(raison, flush=True)
    if "--verifier" in arguments or not lancer:
        return 0
    code = subprocess.run([sys.executable, "-X", "utf8", str(COMMUN / "executer_analyse.py"), "eda", "dm", "ml"],
                          cwd=str(COMMUN)).returncode
    duree = dt.datetime.now() - debut
    print(f"executer_analyse.py terminé, code {code}, en {int(duree.total_seconds() // 60)} min "
          f"{int(duree.total_seconds() % 60):02d} s.", flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
