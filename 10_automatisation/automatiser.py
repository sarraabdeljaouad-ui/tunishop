#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
Automatisation : les deux jobs SQL Server Agent de TuniShop.

    python automatiser.py verifier               vérifie ce qu'il faut avant d'installer ; ne crée rien
    python automatiser.py installer              crée (ou recrée) les deux jobs, inactifs
    python automatiser.py essai_echec            prouve, sur un job factice, qu'une étape en échec arrête la suite
    python automatiser.py lancer                 lance la chaîne de nuit maintenant, attend la fin et montre les étapes
    python automatiser.py activer                met la nuit en service à 22 h et met en pause les autres jobs TuniShop
    python automatiser.py essai_planifie         programme un passage unique dans 90 secondes, pour prouver que la nuit démarre seule
    python automatiser.py suspendre              met la nuit en pause
    python automatiser.py etat                   montre les jobs, leur planification et leur dernier passage
    python automatiser.py retirer                liste les autres jobs TuniShop ; --reel les supprime

Option : --job analyses vise le job du dimanche (lancer, activer, suspendre). Sans elle, le job de nuit.

Les chemins sont ceux de ce dépôt et du Python qui lance la commande : l'installer depuis l'environnement .venv.
Réglages facultatifs dans .env : TUNISHOP_PROXY, TUNISHOP_JOURNAUX, TUNISHOP_SSAS.
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "04_staging" / "python"))
import pipeline_staging as ps   # noqa: E402

log = logging.getLogger("tunishop")
NUIT, ANALYSES, ESSAI = "TuniShop - Nuit", "TuniShop - Analyses hebdo", "TuniShop - Essai d'arrêt"
JOBS = {"nuit": NUIT, "analyses": ANALYSES}
CUBES = "TuniShop_OLAP"
SUIVANTE, FIN_SUCCES, FIN_ECHEC, ALLER_A = 3, 1, 2, 4          # codes de SQL Server Agent
ATTENTE_MAX_S = 2 * 3600
RESULTATS = {0: "ÉCHEC", 1: "réussie", 2: "nouvel essai", 3: "annulée", 4: "en cours"}


@dataclass
class Etape:
    nom: str
    outil: str                     # CmdExec, TSQL ou ANALYSISCOMMAND
    commande: str
    journal: str
    base: str | None = None        # base (TSQL) ou serveur (ANALYSISCOMMAND)
    succes: int = SUIVANTE
    echec: int = FIN_ECHEC
    si_echec: int = 0              # étape visée quand echec = ALLER_A


def proxy() -> str:
    return os.environ.get("TUNISHOP_PROXY") or "Proxy_TuniShop"


def journaux() -> str:
    return (os.environ.get("TUNISHOP_JOURNAUX") or r"C:\TuniShop\Logs_Agent").rstrip("\\")


def serveur_cubes() -> str:
    return os.environ.get("TUNISHOP_SSAS") or r"localhost\DEV"


# ---------------------------------------------------------------------------
# Contenu des jobs
# ---------------------------------------------------------------------------
def commande_python(script: str, arguments: str = "") -> str:
    """Se place à la racine du dépôt, puis lance le script. -X utf8 : les journaux contiennent des accents."""
    return f'cmd /c cd /d "{ps.RACINE}" && "{sys.executable}" -X utf8 {script} {arguments}'.rstrip()


def journaliser_cubes(statut: str) -> str:
    return ("DECLARE @lot INT = (SELECT MAX(id_chargement) FROM audit.execution_lot);\n"
            f"EXEC audit.usp_journaliser_tache @id_chargement = @lot, @couche = 'CUBE', @objet = N'{CUBES}', @statut = '{statut}';")


def etapes_nuit() -> list[Etape]:
    """Une étape en échec arrête la nuit. Les cubes gardent alors les données de la veille."""
    traitement = ('<Batch xmlns="http://schemas.microsoft.com/analysisservices/2003/engine" Transaction="true"><Process><Object>'
                  f"<DatabaseID>{CUBES}</DatabaseID></Object><Type>ProcessFull</Type></Process></Batch>")
    return [
        Etape("01 Staging (Python)", "CmdExec", commande_python(r"04_staging\python\pipeline_nuit.py", "nuit --forcer"), "nuit_01_staging.log"),
        Etape("02 Entrepôt (SSIS)", "CmdExec", commande_python(r"05_entrepot_dwh\charger_entrepot.py", "ssis"), "nuit_02_entrepot.log"),
        Etape("03 Contrôles de nuit (T-SQL)", "TSQL", "EXEC dw.usp_controles_nuit @id_chargement = NULL, @lever_erreur = 1;   -- NULL : dernier lot",
              "nuit_03_controles.log", base="TuniShop_DWH"),
        Etape("04 Cubes (SSAS)", "ANALYSISCOMMAND", traitement, "nuit_04_cubes.log", base=serveur_cubes(), echec=ALLER_A, si_echec=6),
        Etape("05 Journal des cubes (T-SQL)", "TSQL", journaliser_cubes("SUCCES"), "nuit_05_journal.log", base="TuniShop_ADMIN", succes=FIN_SUCCES),
        Etape("06 Journal d'un échec des cubes (T-SQL)", "TSQL", journaliser_cubes("ECHEC"), "nuit_06_journal_echec.log", base="TuniShop_ADMIN", succes=FIN_ECHEC),
    ]


def etapes_analyses() -> list[Etape]:
    return [Etape("01 Analyses, si les données sont nouvelles (Python)", "CmdExec", commande_python(r"07_analyses_ml\commun\analyses_hebdo.py"),
                  "analyses_hebdo.log", succes=FIN_SUCCES)]


def etapes_factices(en_echec: int) -> list[Etape]:
    """Les mêmes étapes et les mêmes renvois que la nuit, avec des commandes sans effet. en_echec = 0 : tout réussit."""
    return [Etape(e.nom, "CmdExec", f"cmd /c exit {int(i == en_echec)}", "essai_arret.log", succes=e.succes, echec=e.echec, si_echec=e.si_echec)
            for i, e in enumerate(etapes_nuit(), 1)]


def parcours_attendu(en_echec: int) -> tuple[list[int], bool]:
    """Étapes jouées et résultat du job, d'après les renvois."""
    joues, i, etapes = [], 1, etapes_factices(en_echec)
    while True:
        e = etapes[i - 1]
        joues.append(i)
        action = e.echec if i == en_echec else e.succes
        if action in (FIN_SUCCES, FIN_ECHEC):
            return joues, action == FIN_SUCCES
        i = e.si_echec if action == ALLER_A else i + 1


# ---------------------------------------------------------------------------
# SQL Server Agent
# ---------------------------------------------------------------------------
def agent() -> ps.Sql:
    return ps.Sql(base="msdb", autocommit=True)


def existe(sql, job: str) -> bool:
    return bool(sql.scalaire("SELECT COUNT(*) FROM dbo.sysjobs WHERE name = ?", job))


def en_cours(sql) -> list[str]:
    return [r[0] for r in sql.exec(
        "SELECT j.name FROM dbo.sysjobactivity a JOIN dbo.sysjobs j ON j.job_id = a.job_id "
        "WHERE a.session_id = (SELECT MAX(session_id) FROM dbo.syssessions) AND a.start_execution_date IS NOT NULL "
        "AND a.stop_execution_date IS NULL AND j.name LIKE N'TuniShop%'")]


def exiger_calme(sql):
    actifs = en_cours(sql)
    if actifs:
        raise SystemExit(f"Un job TuniShop est en cours : {', '.join(actifs)}. Attendre la fin, puis relancer.")


def autres_jobs(sql) -> list[tuple[str, int]]:
    return [(r[0], r[1]) for r in sql.exec(
        "SELECT name, CAST(enabled AS INT) FROM dbo.sysjobs WHERE name LIKE N'TuniShop%' AND name NOT IN (?, ?) ORDER BY name", NUIT, ANALYSES)]


def creer(sql, job: str, description: str, etapes: list[Etape], avec_proxy: bool = True):
    if existe(sql, job):
        sql.exec("EXEC dbo.sp_delete_job @job_name = ?, @delete_unused_schedule = 1", job)
    sql.exec("EXEC dbo.sp_add_job @job_name = ?, @enabled = 0, @description = ?", job, description)
    for i, e in enumerate(etapes, 1):
        champs = {"job_name": job, "step_id": i, "step_name": e.nom, "subsystem": e.outil, "command": e.commande,
                  "on_success_action": e.succes, "on_fail_action": FIN_ECHEC, "retry_attempts": 0,
                  "output_file_name": f"{journaux()}\\{e.journal}", "flags": 0}
        if e.outil == "CmdExec" and avec_proxy:
            champs["proxy_name"] = proxy()
        if e.base:
            champs["server" if e.outil == "ANALYSISCOMMAND" else "database_name"] = e.base
        sql.exec("EXEC dbo.sp_add_jobstep " + ", ".join(f"@{c} = ?" for c in champs), *champs.values())
    for i, e in enumerate(etapes, 1):              # les renvois, quand toutes les étapes existent
        if e.echec == ALLER_A:
            sql.exec("EXEC dbo.sp_update_jobstep @job_name = ?, @step_id = ?, @on_fail_action = ?, @on_fail_step_id = ?", job, i, ALLER_A, e.si_echec)
    sql.exec("EXEC dbo.sp_update_job @job_name = ?, @start_step_id = 1", job)
    sql.exec("EXEC dbo.sp_add_jobserver @job_name = ?, @server_name = N'(local)'", job)


def planifier(sql, job: str, nom: str, heure: int, dimanche: bool = False):
    sql.exec("EXEC dbo.sp_add_jobschedule @job_name = ?, @name = ?, @enabled = 0, @freq_type = ?, @freq_interval = 1, "
             "@freq_recurrence_factor = ?, @active_start_time = ?", job, nom, 8 if dimanche else 4, 1 if dimanche else 0, heure)


def basculer(sql, job: str, actif: bool):
    """Le job et sa planification changent ensemble."""
    sql.exec("EXEC dbo.sp_update_job @job_name = ?, @enabled = ?", job, int(actif))
    for (planif,) in sql.exec("SELECT js.schedule_id FROM dbo.sysjobschedules js JOIN dbo.sysjobs j ON j.job_id = js.job_id WHERE j.name = ?", job):
        sql.exec("EXEC dbo.sp_update_schedule @schedule_id = ?, @enabled = ?", planif, int(actif))


def dernier_passage(sql, job: str, apres: int = 0) -> list[tuple] | None:
    """Étapes puis résultat du dernier passage terminé : (étape, nom, statut, durée hhmmss, message, date, heure)."""
    lignes = sql.exec("SELECT h.instance_id, h.step_id, h.step_name, h.run_status, h.run_duration, h.message, h.run_date, h.run_time "
                      "FROM dbo.sysjobhistory h JOIN dbo.sysjobs j ON j.job_id = h.job_id WHERE j.name = ? AND h.instance_id > ? ORDER BY h.instance_id",
                      job, apres)
    fins = [i for i, r in enumerate(lignes) if r[1] == 0]
    if not fins:
        return None
    debut = fins[-2] + 1 if len(fins) > 1 else 0
    return [tuple(r[1:]) for r in lignes[debut:fins[-1] + 1]]


def duree(hhmmss: int) -> str:
    h, m, s = hhmmss // 10000, hhmmss // 100 % 100, hhmmss % 100
    return f"{h * 60 + m} min {s:02d} s" if h or m else f"{s} s"


def planifie(passage: list[tuple] | None) -> bool:
    """Le passage a réussi, et c'est une planification qui l'a démarré."""
    return bool(passage) and passage[-1][2] == 1 and bool(re.search(r"schedule|planification", str(passage[-1][4]), re.I))


def lancer_et_attendre(sql, job: str, limite: int = ATTENTE_MAX_S, pause: float = 2.0, demarrer=None) -> list[tuple]:
    repere = sql.scalaire("SELECT ISNULL(MAX(instance_id), 0) FROM dbo.sysjobhistory")
    if demarrer:
        demarrer()
    else:
        sql.exec("EXEC dbo.sp_start_job @job_name = ?", job)
    t0 = time.time()
    while time.time() - t0 < limite:
        time.sleep(pause)
        passage = dernier_passage(sql, job, repere)
        if passage:
            return passage
    raise SystemExit(f"« {job} » n'a pas fini en {limite // 60} minutes. Le suivre dans SSMS : SQL Server Agent, Moniteur d'activité des travaux.")


def montrer(passage: list[tuple]):
    for etape, nom, statut, d, message, *_ in passage[:-1]:
        log.info("  %d  %-42s %-10s %14s", etape, nom, RESULTATS.get(statut, "?"), duree(d))
        if statut == 0:
            log.info("     %s", str(message)[:600])


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------
def verifier(a) -> int:
    sql, manques = agent(), []

    def point(libelle: str, ok: bool, remede: str = ""):
        log.info("  %-52s %s", libelle, "OK" if ok else "À CORRIGER")
        if not ok:
            manques.append(remede)
    point("SQL Server Agent démarré", bool(sql.scalaire(
        "SELECT COUNT(*) FROM sys.dm_server_services WHERE servicename LIKE N'SQL Server Agent%' AND status = 4")), "Démarrer le service SQL Server Agent.")
    point(f"Proxy {proxy()}, actif pour CmdExec", bool(sql.scalaire(
        "SELECT COUNT(*) FROM dbo.sysproxies p JOIN dbo.sysproxysubsystem x ON x.proxy_id = p.proxy_id "
        "JOIN dbo.syssubsystems s ON s.subsystem_id = x.subsystem_id WHERE p.name = ? AND p.enabled = 1 AND s.subsystem = N'CmdExec'", proxy())),
        "Créer le proxy : voir README, « Première installation ».")
    dossier = Path(journaux())
    try:
        dossier.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    point(f"Dossier des journaux {dossier}", dossier.is_dir(), f"Créer le dossier {dossier}.")
    point("Python d'un environnement virtuel", sys.prefix != sys.base_prefix, "Lancer cette commande depuis l'environnement .venv du dépôt.")
    for script in (r"04_staging/python/pipeline_nuit.py", r"05_entrepot_dwh/charger_entrepot.py", r"07_analyses_ml/commun/analyses_hebdo.py"):
        point(script, (ps.RACINE / script).is_file(), f"Fichier absent : {script}.")
    for objet in ("TuniShop_DWH.dw.usp_controles_nuit", "TuniShop_ADMIN.audit.usp_journaliser_tache"):
        point(objet, sql.scalaire("SELECT OBJECT_ID(?, N'P')", objet) is not None, f"Procédure absente : {objet}.")
    point("CDC actif sur TuniShop_OLTP", bool(sql.scalaire("SELECT CONVERT(INT, is_cdc_enabled) FROM sys.databases WHERE name = N'TuniShop_OLTP'")),
          "Jouer 04_staging/sql/06_activer_cdc.sql.")
    try:
        sys.path.insert(0, str(ps.RACINE / "06_cubes_ssas"))
        import cubes
        presente = CUBES in cubes.Cubes().bases()
    except Exception as e:                          # serveur de cubes arrêté, ou fournisseur absent
        log.info("     %s", str(e)[:200])
        presente = False
    point(f"{CUBES} sur {serveur_cubes()}", presente, "Démarrer SSAS, puis cubes.py deployer.")
    try:
        import charger_entrepot
    except ImportError:
        sys.path.insert(0, str(ps.RACINE / "05_entrepot_dwh"))
        import charger_entrepot
    try:
        point("dtexec, pour lancer SSIS", bool(charger_entrepot.trouver_dtexec()))
    except SystemExit:
        point("dtexec, pour lancer SSIS", False, "Installer Integration Services.")
    for m in manques:
        log.info("  -> %s", m)
    log.info("=== %s", "PRÊT" if not manques else f"{len(manques)} POINT(S) À CORRIGER")
    return int(bool(manques))


def installer(a) -> int:
    if verifier(a):
        log.info("Rien n'a été créé.")
        return 1
    sql = agent()
    exiger_calme(sql)
    creer(sql, NUIT, "Chaque nuit : staging, entrepôt, contrôles, cubes. Une étape en échec arrête la suite.", etapes_nuit())
    planifier(sql, NUIT, "TuniShop - Chaque nuit", 220000)
    creer(sql, ANALYSES, "Chaque dimanche : recalcule les analyses et les modèles si les données sont nouvelles.", etapes_analyses())
    planifier(sql, ANALYSES, "TuniShop - Chaque dimanche", 223000, dimanche=True)
    log.info("=== Deux jobs créés, INACTIFS. Suite : « essai_echec », puis « lancer », puis « activer ».")
    return 0


def essai_echec(a) -> int:
    """Cinq passages d'un job factice : aucun échec, puis un échec à chacune des quatre étapes de la chaîne."""
    sql, faux = agent(), 0
    exiger_calme(sql)
    try:
        for n in range(5):
            creer(sql, ESSAI, "Essai d'arrêt, supprimé à la fin.", etapes_factices(n))
            passage = lancer_et_attendre(sql, ESSAI, limite=300, pause=1.0)
            joues, reussi = [p[0] for p in passage[:-1]], passage[-1][2] == 1
            attendu = parcours_attendu(n)
            ok = (joues, reussi) == attendu
            faux += not ok
            log.info("  %-28s étapes jouées %-18s job %-8s %s", "aucun échec" if not n else f"échec à l'étape {n}",
                     ", ".join(map(str, joues)), "réussi" if reussi else "en échec", "OK" if ok else f"ATTENDU {attendu}")
    finally:
        if existe(sql, ESSAI):
            sql.exec("EXEC dbo.sp_delete_job @job_name = ?, @delete_unused_schedule = 1", ESSAI)
    log.info("=== %s", "ARRÊTS CONFORMES" if not faux else f"{faux} ÉCART(S)")
    return int(bool(faux))


def lancer(a) -> int:
    sql, job = agent(), JOBS[a.job]
    if not existe(sql, job):
        raise SystemExit(f"« {job} » n'existe pas : lancer « installer ».")
    exiger_calme(sql)
    log.info("« %s » lancé, attente de la fin...", job)
    passage = lancer_et_attendre(sql, job)
    montrer(passage)
    fin = passage[-1]
    log.info("=== %s en %s. Journaux : %s", "PASSAGE RÉUSSI" if fin[2] == 1 else "PASSAGE EN ÉCHEC", duree(fin[3]), journaux())
    return int(fin[2] != 1)


def activer(a) -> int:
    sql, job = agent(), JOBS[a.job]
    exiger_calme(sql)
    passage = dernier_passage(sql, job) if existe(sql, job) else None
    if not passage or passage[-1][2] != 1:
        raise SystemExit(f"« {job} » n'a pas encore réussi un passage : lancer « lancer » d'abord.")
    if job == NUIT:
        for nom, actif in autres_jobs(sql):
            if actif:
                basculer(sql, nom, False)
                log.info("  « %s » mis en pause", nom)
    basculer(sql, job, True)
    log.info("  « %s » en service", job)
    return etat(a)


def essai_planifie(a) -> int:
    """Une planification unique, retirée ensuite. Celle de 22 h ne change pas."""
    sql, nom = agent(), "TuniShop - Essai unique"
    if not sql.scalaire("SELECT COUNT(*) FROM dbo.sysjobs WHERE name = ? AND enabled = 1", NUIT):
        raise SystemExit(f"« {NUIT} » n'est pas en service : lancer « activer » d'abord.")
    exiger_calme(sql)
    quand = str(sql.scalaire("SELECT CONVERT(VARCHAR(19), DATEADD(SECOND, 90, SYSDATETIME()), 120)"))
    jour, heure = int(quand[:10].replace("-", "")), int(quand[11:].replace(":", ""))
    log.info("Passage programmé à %s. Ne rien lancer, SQL Server Agent démarre seul...", quand[11:])
    try:
        passage = lancer_et_attendre(sql, NUIT, limite=1800, demarrer=lambda: sql.exec(
            "EXEC dbo.sp_add_jobschedule @job_name = ?, @name = ?, @enabled = 1, @freq_type = 1, @active_start_date = ?, @active_start_time = ?",
            NUIT, nom, jour, heure))
    finally:
        sql.exec("EXEC dbo.sp_detach_schedule @job_name = ?, @schedule_name = ?, @delete_unused_schedule = 1", NUIT, nom)
    montrer(passage)
    ok = planifie(passage)
    log.info("=== %s", f"PASSAGE PLANIFIÉ RÉUSSI en {duree(passage[-1][3])}" if ok else f"NON CONFORME : {passage[-1][4]}")
    return int(not ok)


def suspendre(a) -> int:
    basculer(agent(), JOBS[a.job], False)
    return etat(a)


def etat(a) -> int:
    sql = agent()
    log.info("  %-34s %-9s %-14s %s", "job", "actif", "planification", "dernier passage")
    prochains = []
    for nom, actif, planif, heure in sql.exec(
            "SELECT j.name, CAST(j.enabled AS INT), CAST(s.enabled AS INT), s.active_start_time FROM dbo.sysjobs j "
            "LEFT JOIN dbo.sysjobschedules js ON js.job_id = j.job_id LEFT JOIN dbo.sysschedules s ON s.schedule_id = js.schedule_id "
            "WHERE j.name LIKE N'TuniShop%' ORDER BY j.name"):
        p = dernier_passage(sql, nom)
        quand = "-"
        if p:
            d, h = str(p[-1][5]), f"{p[-1][6]:06d}"
            quand = f"{d[6:]}/{d[4:6]}/{d[:4]} {h[:2]}:{h[2:4]}, {'réussi' if p[-1][2] == 1 else 'en échec'}"
        log.info("  %-34s %-9s %-14s %s", nom, "oui" if actif else "non",
                 "-" if heure is None else f"{heure // 10000:02d}:{heure // 100 % 100:02d} {'active' if planif else 'inactive'}", quand)
        if actif and planif:
            suivant = sql.scalaire("SELECT TOP (1) CONVERT(VARCHAR(16), a.next_scheduled_run_date, 120) FROM dbo.sysjobactivity a "
                                   "JOIN dbo.sysjobs j ON j.job_id = a.job_id WHERE j.name = ? ORDER BY a.session_id DESC", nom)
            prochains.append((nom, suivant))
    for nom, suivant in prochains:
        log.info("  %-34s prochain passage prévu par SQL Server Agent : %s", nom, suivant or "aucun")
    return 0


def retirer(a) -> int:
    """Les autres jobs TuniShop, une fois que la nuit a réussi seule, sans lancement à la main."""
    sql = agent()
    exiger_calme(sql)
    autres = autres_jobs(sql)
    for nom, actif in autres:
        log.info("  %-34s %s", nom, "ACTIF" if actif else "en pause")
    if not a.reel:
        log.info("=== %d autre(s) job(s). Rien n'a été retiré. Ajouter --reel pour le faire.", len(autres))
        return 0
    passage = dernier_passage(sql, NUIT) if existe(sql, NUIT) else None
    if not planifie(passage):
        raise SystemExit(f"« {NUIT} » n'a pas encore réussi un passage planifié : rien n'a été retiré.")
    if any(actif for _, actif in autres):
        raise SystemExit("Un de ces jobs est encore actif : rien n'a été retiré.")
    for nom, _ in autres:
        sql.exec("EXEC dbo.sp_delete_job @job_name = ?, @delete_unused_schedule = 1", nom)
    log.info("=== %d job(s) retiré(s)", len(autres))
    return 0


def main(argv=None) -> int:
    commandes = {f.__name__: f for f in (verifier, installer, essai_echec, lancer, activer, essai_planifie, suspendre, etat, retirer)}
    p = argparse.ArgumentParser(description="TuniShop : automatisation")
    p.add_argument("commande", choices=list(commandes))
    p.add_argument("--job", choices=list(JOBS), default="nuit")
    p.add_argument("--reel", action="store_true", help="retirer : supprimer vraiment")
    a = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    ps.configurer("")
    return commandes[a.commande](a)


if __name__ == "__main__":
    sys.exit(main())
