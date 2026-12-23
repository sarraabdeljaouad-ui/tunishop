# -*- coding: utf-8 -*-
"""
executer_analyse.py : exécute les notebooks de l'analyse dans l'ordre, sans ouvrir Jupyter
=========================================================================================

    python executer_analyse.py                                    # tout : EDA, data mining, ML
    python executer_analyse.py ml                                 # seulement le ML
    python executer_analyse.py masquer                            # retire les chemins de ce poste des notebooks
    python executer_analyse.py --suffixe _TEST                    # publie dans TuniShop_ANALYTICS_TEST
    python executer_analyse.py --suffixe _TEST --photo 2026-12-16  # rejoue une photo déjà publiée

Chaque notebook est exécuté sur place (ses résultats et graphiques sont enregistrés dedans),
il lit le DWH et écrit ses résultats en fichiers ET dans TuniShop_ANALYTICS.
Au premier notebook en erreur, le script s'arrête avec le code 1 : le job SQL Agent passe
alors en échec.

Journal : chaque exécution est tracée
  - dans exports/journaux/execution_AAAAMMJJ_HHMM.log (détail, dont l'erreur complète) ;
  - dans exports/journaux/journal_executions.csv (une ligne par notebook : date, statut, durée) ;
  - dans la table analyse.journal_execution de TuniShop_ANALYTICS (sql/01_creer_analytics.sql).
  Le journal SQL est « au mieux » : s'il est indisponible, l'exécution continue et le message
  est écrit dans le .log. Les fichiers restent la trace de secours.
"""
import csv
import json
import datetime as dt
import os
import platform
import subprocess
import sys
import time
from pathlib import Path

COMMUN = Path(__file__).resolve().parent              # commun/
RACINE = COMMUN.parent                                # 07_analyses_ml/
sys.path.insert(0, str(COMMUN))                       # chemin absolu : marche quel que soit le dossier courant
JOURNAUX = RACINE / "exports" / "journaux"
DEBUT = dt.datetime.now()
JOURNAUX.mkdir(parents=True, exist_ok=True)
FICHIER_LOG = JOURNAUX / f"execution_{DEBUT:%Y%m%d_%H%M}.log"
FICHIER_CSV = JOURNAUX / "journal_executions.csv"
ID_EXECUTION = f"{DEBUT:%Y%m%d_%H%M%S}"               # regroupe les lignes d'un même lancement
# une seule version pour tous les notebooks du lancement (lue par config.version_execution)
os.environ.setdefault("TUNISHOP_VERSION", f"{DEBUT:%Y.%m.%d.%H%M}")
_connexion_sql = None                                 # connexion au journal SQL (ouverte au 1er besoin)
_sql_indisponible = False                             # True après un échec : on n'essaie plus


def ecrire(texte: str) -> None:
    """Affiche le texte et l'ajoute au fichier .log de l'exécution."""
    print(texte, flush=True)
    with open(FICHIER_LOG, "a", encoding="utf-8") as f:
        f.write(texte + "\n")


def _connexion_journal():
    """Connexion à TuniShop_ANALYTICS pour le journal (authentification Windows), ou None.

    Renvoie None, sans lever d'erreur, si la publication SQL est coupée (config.PUBLIER_SQL,
    TUNISHOP_PUBLIER_SQL=0), en mode test (TUNISHOP_SQLITE_TEST) ou si la connexion échoue.
    """
    global _connexion_sql, _sql_indisponible
    if _connexion_sql is not None or _sql_indisponible:
        return _connexion_sql
    try:
        from tunishop_analytics import config
        if (not config.PUBLIER_SQL or os.environ.get("TUNISHOP_PUBLIER_SQL", "1") == "0"
                or os.environ.get("TUNISHOP_SQLITE_TEST")):
            _sql_indisponible = True
            return None
        import pyodbc
        installes = pyodbc.drivers()
        pilote = next((p for p in config.PILOTES if p in installes), None)
        if pilote is None:
            raise RuntimeError("aucun pilote ODBC SQL Server installé")
        cs = (f"DRIVER={{{pilote}}};SERVER={config.SERVEUR};DATABASE={config.BASE_ANALYTICS};"
              "Trusted_Connection=yes;")
        if pilote.startswith("ODBC Driver 18"):
            cs += "Encrypt=yes;TrustServerCertificate=yes;"
        _connexion_sql = pyodbc.connect(cs, timeout=15, autocommit=True)
    except Exception as e:                            # le journal ne doit jamais bloquer l'analyse
        _sql_indisponible = True
        ecrire(f"ATTENTION journal SQL indisponible (fichiers seulement) : {e}")
    return _connexion_sql


def tracer_sql(phase: str, notebook: str, statut: str, debut: dt.datetime, duree: float,
               message: str | None) -> None:
    """Ajoute une ligne à analyse.journal_execution (au mieux : une erreur est notée dans le .log)."""
    global _sql_indisponible
    cn = _connexion_journal()
    if cn is None:
        return
    try:
        from tunishop_analytics import config
        cn.cursor().execute(
            f"INSERT INTO {config.SCHEMA_JOURNAL}.journal_execution (id_execution, phase, notebook, statut, debut, "
            "fin, duree_s, message, machine) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [ID_EXECUTION, phase, notebook, statut, debut.replace(microsecond=0),
             dt.datetime.now().replace(microsecond=0), round(duree),
             message[-4000:] if message else None, platform.node()])
    except Exception as e:
        _sql_indisponible = True
        ecrire(f"ATTENTION écriture du journal SQL impossible (analytics.py deployer lancé ?) : {e}")


def tracer(phase: str, notebook: str, statut: str, debut: dt.datetime, duree: float,
           message: str | None = None) -> None:
    """Trace un notebook : journal CSV (séparateur « ; » pour Excel) puis table SQL."""
    nouveau = not FICHIER_CSV.exists()
    with open(FICHIER_CSV, "a", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        if nouveau:
            w.writerow(["execution", "notebook", "statut", "duree_s", "fin"])
        w.writerow([f"{DEBUT:%Y-%m-%d %H:%M}", notebook, statut, round(duree), f"{dt.datetime.now():%Y-%m-%d %H:%M:%S}"])
    tracer_sql(phase, notebook, statut, debut, duree, message)

PHASES = {
    "eda": ["eda/01_EDA_Global", "eda/02_EDA_Sales", "eda/03_EDA_Customers", "eda/04_EDA_Products",
            "eda/05_EDA_Stock_Logistics", "eda/06_EDA_Marketing_Finance"],
    "dm": ["data_mining/01_Segmentation_RFM", "data_mining/02_Clustering_Clients",
           "data_mining/03_Association_Produits", "data_mining/04_Analyse_Comportement_Achat",
           "data_mining/05_Text_Mining_Avis"],
    "ml": ["machine_learning/01_Preparation_Datasets_ML", "machine_learning/02_Prevision_Ventes",
           "machine_learning/03_Prediction_Churn", "machine_learning/04_Prediction_Demande",
           "machine_learning/06_Prediction_Retard_Livraison", "machine_learning/05_Evaluation_Modeles",
           "machine_learning/08_Scoring_Actuel",
           "machine_learning/10_Valeur_Client_Prochain_Achat", "machine_learning/11_Recommandations_Test_AB",
           "machine_learning/09_Suivi_Modeles"],
}


def masquer_chemins(chemin: Path) -> int:
    """Remplace, dans un notebook, le chemin du dépôt sur ce poste par « tunishop ». Renvoie le nombre de remplacements."""
    texte = chemin.read_text(encoding="utf-8")
    depot = str(RACINE.parent)
    total = 0
    # selon l'affichage, chaque barre oblique inverse est écrite une, deux ou quatre fois dans le fichier
    for forme in (depot.replace("\\", "\\" * 4), depot.replace("\\", "\\" * 2), depot, depot.replace("\\", "/")):
        total += texte.count(forme)
        texte = texte.replace(forme, "tunishop")
    if total:
        json.loads(texte)                             # le notebook doit rester lisible
        chemin.write_text(texte, encoding="utf-8", newline="\n")
    return total


def executer(phase: str, notebook: str) -> bool:
    chemin = RACINE / f"{notebook}.ipynb"
    horodatage = dt.datetime.now()
    debut = time.time()
    # jupyter nbconvert : exécute toutes les cellules ; le dossier de travail est celui du notebook
    commande = [sys.executable, "-m", "jupyter", "nbconvert", "--to", "notebook", "--execute", "--inplace",
                "--ExecutePreprocessor.timeout=1800", str(chemin)]
    resultat = subprocess.run(commande, cwd=chemin.parent, capture_output=True, text=True)
    duree = time.time() - debut
    masquer_chemins(chemin)
    if resultat.returncode == 0:
        ecrire(f"OK      {notebook}  ({duree:.0f} s)")
        tracer(phase, notebook, "OK", horodatage, duree)
        return True
    ecrire(f"ERREUR  {notebook}  ({duree:.0f} s)\n{resultat.stderr[-3000:]}")
    tracer(phase, notebook, "ERREUR", horodatage, duree, resultat.stderr)
    return False


def main(arguments: list[str]) -> int:
    options = {"--suffixe": "", "--photo": ""}
    reste = list(arguments)
    for o in options:
        if o in reste:
            i = reste.index(o)
            options[o] = reste[i + 1]
            del reste[i:i + 2]
    if options["--suffixe"]:
        os.environ["TUNISHOP_BASE_ANALYTICS"] = "TuniShop_ANALYTICS" + options["--suffixe"]
    if options["--photo"]:
        os.environ["TUNISHOP_DATE_PHOTO"] = options["--photo"]
    if reste == ["masquer"]:
        for notebook in (n for liste in PHASES.values() for n in liste):
            total = masquer_chemins(RACINE / f"{notebook}.ipynb")
            if total:
                print(f"  {notebook} : {total} chemin(s) masqué(s)")
        return 0
    phases = [a.lower() for a in reste] or list(PHASES)
    inconnues = [p for p in phases if p not in PHASES]
    if inconnues:
        print("Phases inconnues :", inconnues, "- choix possibles :", list(PHASES))
        return 2
    ecrire(f"Analyse TuniShop : {time.strftime('%d/%m/%Y %H:%M')} : phases : {', '.join(phases)}")
    for phase in phases:
        for notebook in PHASES[phase]:
            if not executer(phase, notebook):
                ecrire(f"Arrêt : voir le détail dans {FICHIER_LOG.relative_to(RACINE)}")
                return 1
    from tunishop_analytics import config
    publie = config.PUBLIER_SQL and os.environ.get("TUNISHOP_PUBLIER_SQL", "1") != "0"
    ecrire(f"Terminé : résultats publiés dans {config.BASE_ANALYTICS}, schéma " + config.SCHEMA_RESULTATS + "."
           if publie else "Terminé : fichiers seulement (publication SQL coupée), rien n'est écrit dans TuniShop_ANALYTICS.")
    if _connexion_sql is not None:
        _connexion_sql.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
