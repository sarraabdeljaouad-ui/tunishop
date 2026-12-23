#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Provoque un échec de SSIS dans les bases d'essai, et vérifie qu'il se voit.

    python essai_echec.py --suffixe _TEST

1. Ouvre un lot d'essai, puis renomme la procédure des avis : le second paquet ne la trouve plus.
2. Lance les deux paquets.
3. Remet le nom de la procédure, quoi qu'il arrive.
4. Vérifie : paquet en échec, erreur écrite dans le journal, lot fermé en ECHEC, lot refusé au chargement suivant.
Ensuite, jouer « pipeline_nuit.py nuit --suffixe _TEST » pour ouvrir un lot sain.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import charger_entrepot as ce   # noqa: E402

ps, log = ce.ps, logging.getLogger("tunishop")
NOM = "usp_charger_fact_avis"


def renommer(ancien: str, nouveau: str):
    ps.Sql(base=ps.DB_DWH, autocommit=True).exec("EXEC sp_rename ?, ?, 'OBJECT'", f"dw.{ancien}", nouveau)


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Échec volontaire de SSIS, dans les bases d'essai")
    p.add_argument("--suffixe", default="_TEST")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    ps.configurer(a.suffixe)
    ps.exiger_suffixe("essai_echec")
    sql = ps.Sql()
    lot = ps.ouvrir_lot(sql, "Essai : échec volontaire de SSIS")
    sql.exec("EXEC audit.usp_fermer_lot @id_chargement = ?", lot)
    sql.cnx.commit()
    log.info("Lot d'essai %s ouvert. Procédure %s renommée le temps de l'essai.", lot, NOM)
    renommer(NOM, NOM + "_absente")
    try:
        code = ce.ssis()
    finally:
        renommer(NOM + "_absente", NOM)
        log.info("Procédure %s remise en place.", NOM)
    journal = sql.exec("SELECT objet, message FROM audit.journal_erreur WHERE id_chargement = ? AND source = 'SSIS' ORDER BY id_erreur", lot)
    for objet, message in journal:
        log.info("  journal : %s : %s", objet, (message or "").strip()[:160])
    statut = sql.scalaire("SELECT statut FROM audit.execution_lot WHERE id_chargement = ?", lot)
    try:
        ce.dernier_lot(sql)
        refuse = False
    except SystemExit:
        refuse = True
    controles = [("Le paquet sort en échec", code != 0), ("L'erreur est dans le journal", bool(journal)),
                 ("Le lot est fermé en ECHEC", statut == "ECHEC"), ("Ce lot est refusé au chargement suivant", refuse)]
    for libelle, ok in controles:
        log.info("  %-42s %s", libelle, "OK" if ok else "ECART")
    conforme = all(ok for _, ok in controles)
    log.info("=== %s", "ECHEC BIEN TRAITE" if conforme else "ESSAI NON CONFORME")
    return 0 if conforme else 1


if __name__ == "__main__":
    sys.exit(main())
