"""Tests sans SQL Server ni SSIS. Depuis la racine du dépôt : python -m unittest discover -s 05_entrepot_dwh/tests"""
import re
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
import charger_entrepot as ce   # noqa: E402

SSIS = ICI.parent / "ssis" / "TuniShop_DWH_SSIS"
DTS = "{www.microsoft.com/SqlServer/Dts}"
TACHE = "{www.microsoft.com/sqlserver/dts/tasks/sqltask}"


def paquet(nom):
    return ET.parse(SSIS / nom).getroot()


def instructions(racine):
    return [e.get(TACHE + "SqlStatementSource") for e in racine.iter(TACHE + "SqlTaskData")]


def procedures():
    texte = (ce.ps.RACINE / ce.SCRIPTS[1]).read_text(encoding="utf-8-sig")
    return texte, set(re.findall(r"CREATE OR ALTER PROCEDURE (dw\.usp_charger_(?:dim|fact)_\w+)", texte))


class Paquets(unittest.TestCase):
    def test_ssis_appelle_toutes_les_procedures(self):
        appels = [re.search(r"dw\.usp_charger_\w+", i) for n in ce.PAQUETS for i in instructions(paquet(n))]
        self.assertEqual({a[0] for a in appels if a}, procedures()[1])

    def test_ssis_et_la_procedure_de_secours_font_la_meme_chose(self):
        texte, toutes = procedures()
        appels = set(re.findall(r"EXEC (dw\.usp_charger_(?:dim|fact)_\w+) @id_chargement", texte))
        self.assertEqual(appels, toutes)

    def test_un_paquet_ouvert_vise_les_bases_d_essai(self):
        for nom in ce.PAQUETS:
            valeurs = {v.get(DTS + "ObjectName"): v.find(DTS + "VariableValue").text for v in paquet(nom).iter(DTS + "Variable")}
            self.assertEqual(valeurs["Cible"], "TEST", nom)
            texte = (SSIS / nom).read_text(encoding="utf-8-sig")
            self.assertEqual(re.findall(r"Initial Catalog=(\w+);", texte), ["TuniShop_ADMIN_TEST", "TuniShop_DWH_TEST"])
            self.assertFalse([i for i in instructions(paquet(nom)) if "TuniShop_" in i])

    def test_chaque_paquet_traite_ses_echecs(self):
        for nom in ce.PAQUETS:
            gestionnaires = [g.get(DTS + "EventName") for g in paquet(nom).iter(DTS + "EventHandler")]
            self.assertEqual(gestionnaires, ["OnError"], nom)

    def test_identifiants_uniques_et_connexions_connues(self):
        for nom in ce.PAQUETS:
            r = paquet(nom)
            ids = [e.get(DTS + "DTSID") for e in r.iter() if e.get(DTS + "DTSID")]
            self.assertEqual(len(ids), len(set(ids)), nom)
            connexions = {c.get(DTS + "DTSID") for c in r.iter(DTS + "ConnectionManager") if c.get(DTS + "DTSID")}
            self.assertTrue({e.get(TACHE + "Connection") for e in r.iter(TACHE + "SqlTaskData")} <= connexions)

    def test_les_contraintes_visent_des_taches_existantes(self):
        for nom in ce.PAQUETS:
            r = paquet(nom)
            refs = {e.get(DTS + "refId") for e in r.iter(DTS + "Executable")}
            for c in r.iter(DTS + "PrecedenceConstraint"):
                self.assertIn(c.get(DTS + "From"), refs)
                self.assertIn(c.get(DTS + "To"), refs)


class Scripts(unittest.TestCase):
    def test_aucune_suppression_de_table(self):
        for nom in ce.SCRIPTS:
            texte = re.sub(r"/\*.*?\*/|--[^\n]*", "", (ce.ps.RACINE / nom).read_text(encoding="utf-8-sig"), flags=re.S)
            self.assertIsNone(re.search(r"\bDROP\s+(TABLE|DATABASE|VIEW|SCHEMA)\b|\bTRUNCATE\b", texte), nom)

    def test_supprimer_refuse_sans_suffixe(self):
        with self.assertRaises(SystemExit):
            ce.main(["supprimer"])

    def test_ssis_refuse_un_autre_suffixe(self):
        ce.ps.configurer("_AUTRE")
        with self.assertRaises(SystemExit):
            ce.ssis()
        ce.ps.configurer("")


if __name__ == "__main__":
    unittest.main()
