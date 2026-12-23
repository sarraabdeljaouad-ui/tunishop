#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Entrepôt : installation, chargement et contrôles.

    python charger_entrepot.py deployer      crée ou met à jour la base, les procédures et les contrôles de nuit
    python charger_entrepot.py ssis          lance les deux paquets SSIS avec dtexec, sans Visual Studio
    python charger_entrepot.py procedure     fait le même chargement sans SSIS (dw.usp_charger_dwh)
    python charger_entrepot.py exceptions    inscrit les cas historiques connus, une seule fois
    python charger_entrepot.py nuit          joue les contrôles de nuit sur le dernier lot
    python charger_entrepot.py controler     compare la boutique et l'entrepôt ; n'écrit rien
    python charger_entrepot.py supprimer     supprime l'entrepôt d'essai (suffixe obligatoire)

Option : --suffixe _TEST vise les bases d'essai. Sans lui, les bases de la chaîne réelle.
"""
from __future__ import annotations

import argparse
import logging
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "04_staging" / "python"))
import pipeline_staging as ps   # noqa: E402

log = logging.getLogger("tunishop")
SCRIPTS = ["05_entrepot_dwh/sql/01_creer_entrepot.sql", "05_entrepot_dwh/sql/02_procedures_entrepot.sql",
           "11_qualite_derive/sql/02_controles_nuit.sql"]
PAQUETS = ["DWH_01_Chargement_Dimensions.dtsx", "DWH_02_Chargement_Faits.dtsx"]


def deployer():
    log.info("=== Installation de l'entrepôt")
    for nom in SCRIPTS:
        ps.jouer_script(ps.Sql(base="master", autocommit=True), ps.RACINE / nom)
    log.info("Installation terminée.")


def dernier_lot(sql: ps.Sql) -> int:
    """Le dernier lot, s'il est terminé. Un lot en cours ou en échec n'est pas chargé."""
    r = sql.exec("SELECT TOP (1) id_chargement, statut FROM audit.execution_lot ORDER BY id_chargement DESC")
    if not r:
        raise SystemExit(f"Aucun lot dans {ps.DB_ADMIN} : charger d'abord le staging.")
    if r[0][1] not in ("SUCCES", "AVERTISSEMENT"):
        raise SystemExit(f"Le lot {r[0][0]} est au statut {r[0][1]} : chargement de l'entrepôt annulé.")
    return r[0][0]


def bilan(sql: ps.Sql, lot: int, depuis: int) -> int:
    """Lignes écrites depuis la tâche « depuis », contrôles du lot et statut."""
    log.info("  %-30s %9s %9s %9s", "table", "ajout", "modif", "suppr")
    for r in sql.exec("SELECT objet, nb_inseres, nb_maj, nb_supprimes FROM audit.execution_tache "
                      "WHERE id_chargement = ? AND couche = 'DWH' AND id_tache > ? ORDER BY id_tache", lot, depuis):
        log.info("  %-30s %9d %9d %9d", r[0], r[1] or 0, r[2] or 0, r[3] or 0)
    ko = sql.exec("SELECT code_controle, valeur_mesuree, resultat FROM audit.controle_resultat WHERE resultat <> 'OK' AND id_controle IN "
                  "(SELECT MAX(id_controle) FROM audit.controle_resultat WHERE id_chargement = ? GROUP BY code_controle)", lot)
    for code, valeur, resultat in ko:
        log.info("  %-8s %-14s %s", code, resultat, valeur)
    erreurs = sql.scalaire("SELECT COUNT(*) FROM audit.journal_erreur WHERE id_chargement = ?", lot)
    statut = sql.scalaire("SELECT statut FROM audit.execution_lot WHERE id_chargement = ?", lot)
    log.info("=== Lot %s : %s, %d contrôle(s) à regarder, %d erreur(s) journalisée(s)", lot, statut, len(ko), erreurs)
    return 0 if statut in ("SUCCES", "AVERTISSEMENT") else 1


def derniere_tache(sql: ps.Sql) -> int:
    return sql.scalaire("SELECT ISNULL(MAX(id_tache), 0) FROM audit.execution_tache")


def trouver_dtexec() -> str:
    for version in ("150", "160"):
        chemin = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Microsoft SQL Server" / version / "DTS" / "Binn" / "DTExec.exe"
        if chemin.is_file():
            return str(chemin)
    trouve = shutil.which("dtexec")
    if trouve:
        return trouve
    raise SystemExit("dtexec introuvable : lancer les paquets dans Visual Studio, ou utiliser « procedure ».")


def ssis() -> int:
    if ps.SUFFIXE not in ("", "_TEST"):
        raise SystemExit("Les paquets SSIS ne connaissent que les bases réelles et les bases en _TEST.")
    cible = "TEST" if ps.SUFFIXE else "REEL"
    sql = ps.Sql()
    lot, depuis = dernier_lot(sql), derniere_tache(sql)
    sql.cnx.commit()
    dtexec = trouver_dtexec()
    for paquet in PAQUETS:
        t0 = time.time()
        r = subprocess.run([dtexec, "/FILE", str(ICI / "ssis" / "TuniShop_DWH_SSIS" / paquet),
                            "/SET", rf"\Package.Variables[User::Cible].Properties[Value];{cible}", "/REPORTING", "E"],
                           capture_output=True, text=True, errors="replace")
        log.info("  %-36s %s  %5.1f s", paquet, "réussi" if r.returncode == 0 else f"ÉCHEC (code {r.returncode})", time.time() - t0)
        if r.returncode:
            print(r.stdout[-3000:], r.stderr[-1000:])
            return 1
    return bilan(sql, lot, depuis)


def procedure() -> int:
    sql = ps.Sql(autocommit=True)
    lot, depuis = dernier_lot(sql), derniere_tache(sql)
    t0 = time.time()
    sql.exec(f"EXEC [{ps.DB_DWH}].dw.usp_charger_dwh @id_chargement = ?", lot)
    log.info("  dw.usp_charger_dwh terminée en %.1f s", time.time() - t0)
    return bilan(sql, lot, depuis)


def exceptions():
    sql = ps.Sql(autocommit=True)
    if not ps.SUFFIXE and sql.scalaire(f"SELECT OBJECT_ID(N'[{ps.DB_DWH}].dw.controle_exception')") and \
            sql.scalaire(f"SELECT COUNT(*) FROM [{ps.DB_DWH}].dw.controle_exception"):
        raise SystemExit("Les cas historiques sont déjà inscrits : rien n'a été modifié.")
    ps.jouer_script(ps.Sql(base="master", autocommit=True), ps.RACINE / "11_qualite_derive/sql/01_exceptions.sql")
    for code, n in sql.exec(f"SELECT code_controle, COUNT(*) FROM [{ps.DB_DWH}].dw.controle_exception GROUP BY code_controle "
                            "UNION ALL SELECT code_controle, COUNT(*) FROM audit.exception_controle WHERE actif = 1 GROUP BY code_controle ORDER BY 1"):
        log.info("  %s : %d cas", code, n)


def nuit() -> int:
    sql = ps.Sql(autocommit=True)
    cur = sql.exec(f"EXEC [{ps.DB_DWH}].dw.usp_controles_nuit @id_chargement = ?, @lever_erreur = 0", dernier_lot(sql), lire_tout=False)
    lignes = []
    while True:
        if cur.description:
            lignes = cur.fetchall()
        if not cur.nextset():
            break
    bloquants = 0
    for code, _, description, valeur, seuil, resultat, bloquant in lignes:
        bloquants += bool(bloquant) and resultat == "ECHEC"
        log.info("  %-5s %-14s %14s  %s", code, resultat, "" if valeur is None else valeur, description)
    log.info("=== %d contrôles, %d bloquant(s) en échec", len(lignes), bloquants)
    return 1 if bloquants or not lignes else 0


def controler() -> int:
    sql = ps.Sql()
    texte = ps.adapter((ICI / "tests" / "controle_entrepot.sql").read_text(encoding="utf-8-sig"))
    ecarts = -1
    for lot in (b for b in ps.re.split(r"^\s*GO\s*$", texte, flags=ps.re.M) if b.strip()):
        cur = sql.cnx.cursor()
        cur.execute(lot)
        while True:
            if cur.description:
                ecarts = 0
                for r in cur.fetchall():
                    ecarts += r[-1] != "OK"
                    log.info("  %-34s %16s %16s  %s", *[str(x) for x in r])
            if not cur.nextset():
                break
    log.info("=== %s", "ENTREPOT CONFORME A LA BOUTIQUE" if ecarts == 0 else f"{ecarts} ECART(S)")
    return 0 if ecarts == 0 else 1


def supprimer():
    ps.exiger_suffixe("supprimer")
    assert ps.DB_DWH.endswith(ps.SUFFIXE)
    sql = ps.Sql(base="master", autocommit=True)
    if sql.scalaire("SELECT DB_ID(?)", ps.DB_DWH):
        sql.exec(f"ALTER DATABASE [{ps.DB_DWH}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; DROP DATABASE [{ps.DB_DWH}];")
        log.info("  %s supprimée", ps.DB_DWH)


def main(argv=None) -> int:
    commandes = {f.__name__: f for f in (deployer, ssis, procedure, exceptions, nuit, controler, supprimer)}
    p = argparse.ArgumentParser(description="TuniShop : entrepôt")
    p.add_argument("commande", choices=list(commandes))
    p.add_argument("--suffixe", default="", help="suffixe des bases visées, par exemple _TEST")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    ps.configurer(a.suffixe)
    log.info("Base visée : %s, depuis %s", ps.DB_DWH, ps.DB_INTEG)
    return commandes[a.commande]() or 0


if __name__ == "__main__":
    sys.exit(main())
