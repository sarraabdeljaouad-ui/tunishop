"""
Lectures techniques des écrans Administration et Chaîne de nuit : historique de SQL Server Agent (msdb),
journal des lots (TuniShop_ADMIN), état des bases, comptes Django (TuniShop_OLTP), modèles (vues courant).
Tout passe par donnees.lire : SELECT seulement, connexion en lecture seule. Aucune adresse e-mail ni aucun mot de passe
n'est lu.
"""
from __future__ import annotations

import pandas as pd

from commun import config
from commun import donnees


def job_historique(lignes: int = 200) -> pd.DataFrame:
    return donnees.lire(
        "SELECT TOP (?) h.instance_id, h.step_id, h.step_name, h.run_status, h.run_date, h.run_time, "
        "h.run_duration, LEFT(h.message, 400) AS message "
        "FROM dbo.sysjobs AS j JOIN dbo.sysjobhistory AS h ON h.job_id = j.job_id "
        "WHERE j.name = ? ORDER BY h.instance_id DESC", (lignes, config.JOB_NUIT), base="MSDB")


def job_etapes() -> pd.DataFrame:
    return donnees.lire(
        "SELECT st.step_id, st.step_name, st.subsystem, LEFT(st.command, 160) AS commande, st.output_file_name "
        "FROM dbo.sysjobs AS j JOIN dbo.sysjobsteps AS st ON st.job_id = j.job_id "
        "WHERE j.name = ? ORDER BY st.step_id", (config.JOB_NUIT,), base="MSDB")


def jobs() -> pd.DataFrame:
    """Jobs TuniShop, leur état et leur planification."""
    return donnees.lire(
        "SELECT j.name AS job, CAST(j.enabled AS INT) AS actif, s.name AS planification, "
        "CAST(s.enabled AS INT) AS planification_active, s.active_start_time "
        "FROM dbo.sysjobs AS j LEFT JOIN dbo.sysjobschedules AS js ON js.job_id = j.job_id "
        "LEFT JOIN dbo.sysschedules AS s ON s.schedule_id = js.schedule_id "
        "WHERE j.name LIKE 'TuniShop%' ORDER BY j.name", base="MSDB")


def lots(n: int = 30) -> pd.DataFrame:
    return donnees.lire(
        "SELECT TOP (?) s.id_chargement, l.nom_chaine, s.declencheur, s.date_debut, s.date_fin, s.duree_s, s.statut, "
        "s.nb_taches, s.nb_lignes_dwh, s.nb_erreurs, s.nb_controles_ko, l.commentaire "
        "FROM audit.v_supervision_lots AS s JOIN audit.execution_lot AS l ON l.id_chargement = s.id_chargement "
        "ORDER BY s.id_chargement DESC", (n,), base="ADMIN")


def taches_lot(id_chargement: int) -> pd.DataFrame:
    return donnees.lire(
        "SELECT couche, objet, nb_lus, nb_inseres, nb_maj, nb_supprimes, nb_rejetes, statut, date_fin "
        "FROM audit.execution_tache WHERE id_chargement = ? ORDER BY id_tache", (id_chargement,), base="ADMIN")


def controles_lot(id_chargement: int) -> pd.DataFrame:
    """Contrôles d'un lot (chargement et contrôles de nuit D-01 à D-14), dernier résultat par code."""
    return donnees.lire(
        "SELECT c.code_controle, c.categorie, c.description, c.valeur_mesuree, c.seuil, c.resultat, "
        "CAST(c.bloquant AS INT) AS bloquant, c.date_controle FROM audit.controle_resultat AS c "
        "WHERE c.id_chargement = ? AND c.id_controle IN (SELECT MAX(id_controle) FROM audit.controle_resultat "
        "WHERE id_chargement = ? GROUP BY code_controle) ORDER BY c.code_controle",
        (id_chargement, id_chargement), base="ADMIN")


def parametres() -> pd.DataFrame:
    return donnees.lire("SELECT cle, valeur, description FROM audit.parametre ORDER BY cle", base="ADMIN")


def bases() -> pd.DataFrame:
    return donnees.lire("SELECT name AS base, state_desc AS etat FROM sys.databases "
                        "WHERE name LIKE 'TuniShop%' ORDER BY name")


def comptes_django() -> pd.DataFrame:
    """Comptes seulement : aucun nom, aucune adresse."""
    return donnees.lire(
        "SELECT (SELECT COUNT(*) FROM dbo.auth_user) AS comptes, "
        "(SELECT COUNT(*) FROM dbo.auth_user WHERE is_active = 1) AS actifs, "
        "(SELECT COUNT(*) FROM dbo.auth_user WHERE is_staff = 1) AS equipe, "
        "(SELECT COUNT(*) FROM dbo.auth_user WHERE is_superuser = 1) AS administrateurs", base="OLTP")


def groupes_django() -> pd.DataFrame:
    """Rôles du back-office : ils vivent dans la base des actions (config.BASE_ACTIONS)."""
    return donnees.lire(
        "SELECT g.name AS groupe, COUNT(ug.user_id) AS utilisateurs FROM dbo.auth_group AS g "
        "LEFT JOIN dbo.auth_user_groups AS ug ON ug.group_id = g.id GROUP BY g.name ORDER BY g.name", base="ACTIONS")


def modeles() -> dict[str, pd.DataFrame]:
    """Modèles de la dernière photo : registre, métriques, dernier contrôle,
    historique du suivi."""
    vues = {"registre": "courant.v_ml_registre", "modeles": "courant.v_ml_modeles", "suivi": "courant.v_ml_suivi",
            "historique": "courant.v_ml_suivi_historique"}
    return {cle: donnees.lire(f"SELECT * FROM {vue}", base="ANALYTICS") for cle, vue in vues.items()}


def lots_non_reussis() -> pd.DataFrame:
    """Lots ni réussis ni avec avertissements, sur tout l'historique (dont l'exécution restée « en cours »)."""
    return donnees.lire(
        "SELECT id_chargement, nom_chaine, declencheur, date_debut, date_fin, duree_s, statut, commentaire "
        "FROM audit.execution_lot WHERE statut NOT IN ('SUCCES', 'AVERTISSEMENT') ORDER BY id_chargement DESC",
        base="ADMIN")
