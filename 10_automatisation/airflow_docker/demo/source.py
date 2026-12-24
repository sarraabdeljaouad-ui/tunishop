"""Lecture de SQL Server. Aucune écriture : le compte airflow_tunishop n'a que des droits de lecture."""
from __future__ import annotations

import os
import re
from collections.abc import Iterator
from dataclasses import dataclass, field

LOT_LECTURE = 20_000

# Entrepôt et résultats d'analyse : toutes les tables, dans leur structure d'origine. L'entrepôt garde son schéma.
SCHEMAS_COMPLETS = {"entrepot": ("TuniShop_DWH", "dw", "dw"), "analyses": ("TuniShop_ANALYTICS", "analyse", "resultats")}

# Suivi : seulement les colonnes montrées par les écrans.
_JOBS = "(SELECT job_id FROM msdb.dbo.sysjobs WHERE name LIKE N'TuniShop - %')"
SUIVI = {
    "audit.execution_lot": (
        "id_chargement integer, nom_chaine text, declencheur text, date_debut timestamp(0), date_fin timestamp(0), "
        "duree_s integer, statut text, commentaire text",
        "SELECT id_chargement, nom_chaine, declencheur, date_debut, date_fin, duree_s, statut, commentaire "
        "FROM TuniShop_ADMIN.audit.execution_lot"),
    "audit.execution_tache": (
        "id_tache bigint, id_chargement integer, couche text, objet text, nb_lus bigint, nb_inseres bigint, nb_maj bigint, "
        "nb_supprimes bigint, nb_rejetes bigint, statut text, date_fin timestamp(0)",
        "SELECT id_tache, id_chargement, couche, objet, nb_lus, nb_inseres, nb_maj, nb_supprimes, nb_rejetes, statut, date_fin "
        "FROM TuniShop_ADMIN.audit.execution_tache"),
    "audit.journal_erreur": (
        "id_erreur bigint, id_chargement integer, objet text, date_erreur timestamp(0)",
        "SELECT id_erreur, id_chargement, objet, date_erreur FROM TuniShop_ADMIN.audit.journal_erreur"),
    "audit.parametre": (
        "cle text, valeur numeric(18,4), description text",
        "SELECT cle, valeur, description FROM TuniShop_ADMIN.audit.parametre"),
    "audit.controle_resultat": (
        "id_controle bigint, id_chargement integer, code_controle text, categorie text, objet text, description text, "
        "valeur_mesuree numeric(18,4), seuil numeric(18,4), resultat text, bloquant smallint, date_controle timestamp(0)",
        "SELECT id_controle, id_chargement, code_controle, categorie, objet, description, valeur_mesuree, seuil, resultat, "
        "bloquant, date_controle FROM TuniShop_ADMIN.audit.controle_resultat"),
    "dbo.sysjobs": (
        "job_id text, name text, enabled smallint",
        f"SELECT CAST(job_id AS VARCHAR(36)) AS job_id, name, enabled FROM msdb.dbo.sysjobs WHERE job_id IN {_JOBS}"),
    "dbo.sysjobhistory": (
        "instance_id integer, job_id text, step_id integer, step_name text, run_status integer, run_date integer, "
        "run_time integer, run_duration integer, message text",
        "SELECT instance_id, CAST(job_id AS VARCHAR(36)) AS job_id, step_id, step_name, run_status, run_date, run_time, "
        f"run_duration, LEFT(message, 400) AS message FROM msdb.dbo.sysjobhistory WHERE job_id IN {_JOBS}"),
    "dbo.sysjobsteps": (
        "job_id text, step_id integer, step_name text, subsystem text, command text, output_file_name text",
        "SELECT CAST(job_id AS VARCHAR(36)) AS job_id, step_id, step_name, subsystem, LEFT(command, 400) AS command, "
        f"output_file_name FROM msdb.dbo.sysjobsteps WHERE job_id IN {_JOBS}"),
    "dbo.sysjobschedules": (
        "job_id text, schedule_id integer",
        f"SELECT CAST(job_id AS VARCHAR(36)) AS job_id, schedule_id FROM msdb.dbo.sysjobschedules WHERE job_id IN {_JOBS}"),
    "dbo.sysschedules": (
        "schedule_id integer, name text, enabled integer, active_start_time integer",
        "SELECT schedule_id, name, enabled, active_start_time FROM msdb.dbo.sysschedules WHERE schedule_id IN "
        f"(SELECT schedule_id FROM msdb.dbo.sysjobschedules WHERE job_id IN {_JOBS})"),
    "dbo.auth_user": (
        "id integer, is_active smallint, is_staff smallint, is_superuser smallint",
        "SELECT id, is_active, is_staff, is_superuser FROM TuniShop_OLTP.dbo.auth_user"),
    "dbo.auth_group": ("id integer, name text", "SELECT id, name FROM {actions}.dbo.auth_group"),
    "dbo.auth_user_groups": (
        "id bigint, user_id integer, group_id integer",
        "SELECT id, user_id, group_id FROM {actions}.dbo.auth_user_groups"),
    "sys.databases": (
        "name text, state_desc text",
        "SELECT name, state_desc FROM sys.databases WHERE name LIKE N'TuniShop%'"),
}


@dataclass
class Table:
    cible: str                                         # dw.fact_ventes
    colonnes: list[tuple[str, str]]                    # (nom, type PostgreSQL)
    requete: str                                       # lecture dans SQL Server
    masquer: bool = False
    sommes: list[str] = field(default_factory=list)    # colonnes numériques contrôlées


def _numeriques(colonnes: list[tuple[str, str]]) -> list[str]:
    return [n for n, t in colonnes if t.startswith(("numeric", "integer", "bigint", "smallint", "double", "real"))]


class SourceSqlServer:
    """Une connexion, en lecture. Réglages dans les variables d'environnement SQLSERVER_*."""

    def __init__(self) -> None:
        import pymssql
        self.cnx = pymssql.connect(server=os.environ.get("SQLSERVER_HOTE", "host.docker.internal"),
                                   port=os.environ.get("SQLSERVER_PORT", "1433"),
                                   user=os.environ["SQLSERVER_UTILISATEUR"], password=os.environ["SQLSERVER_MDP"],
                                   database="TuniShop_DWH", login_timeout=15, timeout=900, charset="UTF-8")

    def lignes(self, requete: str) -> Iterator[list[tuple]]:
        """Les lignes par paquets, pour ne pas charger une table entière en mémoire."""
        with self.cnx.cursor() as cur:
            cur.execute(requete)
            while paquet := cur.fetchmany(LOT_LECTURE):
                yield paquet

    def tout(self, requete: str) -> list[tuple]:
        return [l for paquet in self.lignes(requete) for l in paquet]

    def resultat(self, requete: str) -> tuple[list[str], list[tuple]]:
        with self.cnx.cursor() as cur:
            cur.execute(requete)
            return [d[0] for d in cur.description], cur.fetchall()

    def fermer(self) -> None:
        self.cnx.close()

    # ------------------------------------------------------------ structure des tables
    def tables(self, groupe: str) -> list[Table]:
        if groupe == "suivi":
            return self._tables_suivi()
        from commun.traduction import type_postgres
        base, schema, cible = SCHEMAS_COMPLETS[groupe]
        structure: dict[str, list[tuple[str, str]]] = {}
        for table, colonne, type_sql, precision, echelle in self.tout(
                f"SELECT t.name, c.name, y.name, c.precision, c.scale FROM {base}.sys.tables AS t "
                f"JOIN {base}.sys.schemas AS s ON s.schema_id = t.schema_id "
                f"JOIN {base}.sys.columns AS c ON c.object_id = t.object_id "
                f"JOIN {base}.sys.types AS y ON y.user_type_id = c.user_type_id "
                f"WHERE s.name = '{schema}' ORDER BY t.name, c.column_id"):
            structure.setdefault(table, []).append((colonne, type_postgres(type_sql, precision, echelle)))
        if not structure:
            raise RuntimeError(f"Aucune table lisible dans {base}.{schema} : relancer sql/01_droits_airflow.sql.")
        return [Table(f"{cible}.{t}", cols, f"SELECT {', '.join(f'[{c}]' for c, _ in cols)} FROM {base}.{schema}.[{t}]",
                      masquer=t.startswith("journal_"), sommes=_numeriques(cols)) for t, cols in structure.items()]

    def _tables_suivi(self) -> list[Table]:
        actions = os.environ.get("TUNISHOP_BASE_ACTIONS", "TuniShop_OLTP_TEST")
        if not re.fullmatch(r"\w+", actions):
            raise ValueError("TUNISHOP_BASE_ACTIONS : nom de base refusé.")
        tables = []
        for cible, (colonnes, requete) in SUIVI.items():
            cols = [tuple(c.strip().split(" ", 1)) for c in re.split(r",\s+(?=[a-z_]+ )", colonnes)]
            tables.append(Table(cible, cols, requete.replace("{actions}", actions), masquer=True, sommes=_numeriques(cols)))
        return tables

    # ------------------------------------------------------------ état de la chaîne
    def chaine_en_cours(self) -> str | None:
        """Un lot de moins de 6 heures encore en cours : la copie attend la fin de la nuit."""
        l = self.tout("SELECT TOP (1) id_chargement, date_debut FROM TuniShop_ADMIN.audit.execution_lot "
                      "WHERE statut = 'EN_COURS' AND date_debut > DATEADD(HOUR, -6, SYSDATETIME()) ORDER BY id_chargement DESC")
        return f"lot {l[0][0]}, démarré le {l[0][1]:%d/%m/%Y à %H:%M}" if l else None

    def dernier_lot(self) -> int:
        return int(self.tout("SELECT MAX(id_chargement) FROM TuniShop_ADMIN.audit.execution_lot")[0][0])

    def noms_a_masquer(self) -> list[str]:
        """Noms de comptes et de machine lus dans les journaux : ils ne partent pas en ligne."""
        noms = set()
        for (n,) in self.tout("SELECT DISTINCT utilisateur FROM TuniShop_ADMIN.audit.execution_lot UNION "
                              "SELECT DISTINCT machine FROM TuniShop_ADMIN.audit.execution_lot UNION "
                              "SELECT CAST(SERVERPROPERTY('MachineName') AS NVARCHAR(128))"):
            noms.update(x for x in re.split(r"[\\@]", n or "") if len(x) > 2 and x.upper() not in ("NT SERVICE", "LOCALHOST"))
        return sorted(noms, key=len, reverse=True)
