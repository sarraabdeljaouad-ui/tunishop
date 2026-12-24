"""
Copie de TuniShop vers la base de démo (PostgreSQL).

    verifier  ->  copier (entrepôt, analyses, suivi)  ->  controler  ->  publier

Airflow ne s'occupe que de la copie. La chaîne de nuit reste à SQL Server Agent. Lancement à la main, une fois la nuit
passée : la démo ne change que quand on le décide.
"""
from __future__ import annotations

import logging
from datetime import timedelta

import pendulum
from airflow.sdk import dag, task

log = logging.getLogger(__name__)


@dag(dag_id="copie_demo", schedule=None, start_date=pendulum.datetime(2026, 12, 1, tz="Europe/Paris"), catchup=False,
     max_active_runs=1, tags=["tunishop", "demo"], doc_md=__doc__,
     default_args={"retries": 1, "retry_delay": timedelta(minutes=1), "execution_timeout": timedelta(minutes=30)})
def copie_demo():

    @task
    def verifier() -> int:
        """Les deux bases répondent, et la chaîne de nuit ne tourne pas. Rend le numéro du dernier lot."""
        from demo import copie
        from demo.source import SourceSqlServer
        source = SourceSqlServer()
        try:
            if en_cours := source.chaine_en_cours():
                raise RuntimeError(f"La chaîne de nuit tourne ({en_cours}). Relancer après sa fin.")
            with copie.connexion_demo() as cnx:
                version = cnx.execute("SHOW server_version").fetchone()[0]
            lot = source.dernier_lot()
            log.info("SQL Server répond, dernier lot %d. PostgreSQL %s répond.", lot, version)
            return lot
        finally:
            source.fermer()

    @task
    def copier(groupe: str) -> dict[str, int]:
        from demo import copie
        from demo.source import SourceSqlServer
        source = SourceSqlServer()
        try:
            with copie.connexion_demo() as cnx:
                return copie.copier(groupe, source, cnx)
        finally:
            source.fermer()

    @task(retries=0)
    def controler(lot: int) -> None:
        """Mêmes lignes et mêmes totaux. Un nouveau lot arrivé pendant la copie arrête tout."""
        from demo import copie
        from demo.source import SourceSqlServer
        source = SourceSqlServer()
        try:
            if source.dernier_lot() != lot:
                raise RuntimeError("Un nouveau lot est arrivé pendant la copie. Relancer le DAG.")
            with copie.connexion_demo() as cnx:
                ecarts = copie.controler(source, cnx)
            if ecarts:
                raise copie.CopieRefusee(f"{len(ecarts)} écart(s) avec SQL Server : rien n'est publié.")
        finally:
            source.fermer()

    @task(retries=0)
    def publier() -> dict:
        from demo import copie
        from demo.source import SourceSqlServer
        source = SourceSqlServer()
        try:
            with copie.connexion_demo() as cnx:
                bilan = copie.publier(source, cnx)
            return {c: v for c, v in bilan.items() if c != "ecarts"}
        finally:
            source.fermer()

    lot = verifier()
    copies = [copier.override(task_id=f"copier_{g}")(g) for g in ("entrepot", "analyses", "suivi")]
    lot >> copies
    controle = controler(lot)
    copies >> controle
    controle >> publier()


copie_demo()
