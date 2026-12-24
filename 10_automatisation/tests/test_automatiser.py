"""Tests sans SQL Server. Depuis la racine du dépôt : python -m unittest discover -s 10_automatisation/tests"""
import argparse
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
import automatiser as A   # noqa: E402


class FauxAgent:
    """Garde les ordres reçus ; répond aux lectures avec « reponses » : (morceau de requête, lignes)."""

    def __init__(self, reponses=()):
        self.ordres, self.reponses = [], list(reponses)

    def exec(self, sql, *params):
        if sql.startswith("EXEC"):
            self.ordres.append((re.match(r"EXEC dbo\.(\w+)", sql)[1], dict(zip(re.findall(r"@(\w+) = \?", sql), params))))
            return []
        return next((r for m, r in self.reponses if m in sql), [])

    def scalaire(self, sql, *params):
        r = self.exec(sql, *params)
        return r[0][0] if r else 0

    def noms(self):
        return [o for o, _ in self.ordres]


def passage(statut, message="Invoked by User", etape=0):
    return [(10, etape or 1, "01", statut, 30, "m", 20270101, 220000), (11, 0, "(fin)", statut, 130, message, 20270101, 220000)]


ARGS = argparse.Namespace(job="nuit", reel=False)


class Contenu(unittest.TestCase):
    def test_ordre_de_la_nuit(self):
        mots = ["pipeline_nuit.py nuit", "charger_entrepot.py ssis", "usp_controles_nuit", "ProcessFull", "'SUCCES'", "'ECHEC'"]
        for e, mot in zip(A.etapes_nuit(), mots, strict=True):
            self.assertIn(mot, e.commande)

    def test_les_scripts_appeles_existent(self):
        for e in A.etapes_nuit() + A.etapes_analyses():
            for script in re.findall(r"utf8 (\S+\.py)", e.commande):
                self.assertTrue((A.ps.RACINE / script.replace("\\", "/")).is_file(), script)

    def test_un_echec_arrete_la_suite(self):
        self.assertEqual([A.parcours_attendu(n) for n in range(5)],
                         [([1, 2, 3, 4, 5], True), ([1], False), ([1, 2], False), ([1, 2, 3], False), ([1, 2, 3, 4, 6], False)])

    def test_les_controles_sont_bloquants_et_avant_les_cubes(self):
        self.assertIn("@lever_erreur = 1", A.etapes_nuit()[2].commande)

    def test_aucun_chemin_personnel_dans_les_fichiers(self):
        for f in ICI.parent.rglob("*"):
            if f.suffix in (".py", ".md", ".sql"):
                self.assertNotRegex(f.read_text(encoding="utf-8"), r"C:\\Users")


class Jobs(unittest.TestCase):
    def test_creation_inactive_puis_renvoi(self):
        sql = FauxAgent()
        A.creer(sql, A.NUIT, "d", A.etapes_nuit())
        A.planifier(sql, A.NUIT, "p", 220000)
        self.assertEqual(sql.ordres[0][1]["job_name"], A.NUIT)
        self.assertEqual(sql.noms().count("sp_add_jobstep"), 6)
        self.assertLess(max(i for i, n in enumerate(sql.noms()) if n == "sp_add_jobstep"), sql.noms().index("sp_update_jobstep"))
        renvoi = next(p for n, p in sql.ordres if n == "sp_update_jobstep")
        self.assertEqual((renvoi["step_id"], renvoi["on_fail_step_id"]), (4, 6))

    def test_le_proxy_ne_sert_qu_aux_lignes_de_commande(self):
        sql = FauxAgent()
        A.creer(sql, A.NUIT, "d", A.etapes_nuit())
        for p in (p for n, p in sql.ordres if n == "sp_add_jobstep"):
            self.assertEqual("proxy_name" in p, p["subsystem"] == "CmdExec")
            self.assertEqual("server" in p, p["subsystem"] == "ANALYSISCOMMAND")

    def _activer(self, reponses):
        sql = FauxAgent(reponses)
        with mock.patch.object(A, "agent", return_value=sql), mock.patch.object(A, "etat", return_value=0):
            A.activer(ARGS)
        return sql

    def test_pas_d_activation_sans_passage_reussi(self):
        for histo in ([], passage(0)):
            with self.assertRaises(SystemExit):
                self._activer([("COUNT(*) FROM dbo.sysjobs", [(1,)]), ("sysjobhistory", histo)])

    def test_l_activation_met_les_autres_en_pause_avant(self):
        sql = self._activer([("COUNT(*) FROM dbo.sysjobs", [(1,)]), ("sysjobhistory", passage(1)), ("NOT IN", [("TuniShop - Autre", 1)])])
        etats = [(p["job_name"], p["enabled"]) for n, p in sql.ordres if n == "sp_update_job"]
        self.assertEqual(etats, [("TuniShop - Autre", 0), (A.NUIT, 1)])

    def test_rien_ne_se_lance_pendant_un_autre_job(self):
        with self.assertRaises(SystemExit):
            A.exiger_calme(FauxAgent([("sysjobactivity", [("TuniShop - Autre",)])]))

    def _retirer(self, message, actif=0, reel=True):
        sql = FauxAgent([("COUNT(*) FROM dbo.sysjobs", [(1,)]), ("sysjobhistory", passage(1, message)), ("NOT IN", [("TuniShop - Autre", actif)])])
        with mock.patch.object(A, "agent", return_value=sql):
            A.retirer(argparse.Namespace(job="nuit", reel=reel))
        return sql.noms()

    def test_retrait_apres_une_nuit_planifiee(self):
        self.assertEqual(self._retirer("The Job was invoked by Schedule 12"), ["sp_delete_job"])
        self.assertEqual(self._retirer("The Job was invoked by Schedule 12", reel=False), [])
        for message, actif in (("The Job was invoked by User X", 0), ("The Job was invoked by Schedule 12", 1)):
            with self.assertRaises(SystemExit):
                self._retirer(message, actif)

    def _essai(self, message, en_service=1):
        class Agent(FauxAgent):
            def exec(self, sql, *params):
                if "sysjobhistory h" in sql and "sp_add_jobschedule" not in self.noms():
                    return []
                return super().exec(sql, *params)
        sql = Agent([("enabled = 1", [(en_service,)]), ("DATEADD", [("2027-01-05 04:07:30",)]), ("MAX(instance_id)", [(9,)]),
                     ("sysjobhistory h", passage(1, message))])
        with mock.patch.object(A, "agent", return_value=sql), mock.patch.object(A.time, "sleep"):
            return A.essai_planifie(ARGS), sql

    def test_essai_planifie_puis_nettoyage(self):
        code, sql = self._essai("The Job was invoked by Schedule 14")
        self.assertEqual((code, sql.noms()), (0, ["sp_add_jobschedule", "sp_detach_schedule"]))
        self.assertEqual((sql.ordres[0][1]["active_start_date"], sql.ordres[0][1]["active_start_time"]), (20270105, 40730))
        self.assertEqual(self._essai("The Job was invoked by User X")[0], 1)
        with self.assertRaises(SystemExit):
            self._essai("", en_service=0)

    def test_dernier_passage_seul(self):
        lignes = passage(0) + [(12, 1, "01", 1, 5, "m", 20270102, 220000), (13, 0, "(fin)", 1, 5, "m", 20270102, 220000)]
        p = A.dernier_passage(FauxAgent([("sysjobhistory", lignes)]), A.NUIT)
        self.assertEqual([(x[0], x[2]) for x in p], [(1, 1), (0, 1)])
        self.assertEqual((A.duree(214), A.duree(45), A.duree(10203)), ("2 min 14 s", "45 s", "62 min 03 s"))


if __name__ == "__main__":
    unittest.main()
