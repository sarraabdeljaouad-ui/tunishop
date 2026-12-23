"""Tests sans SQL Server. Lancement, depuis la racine du dépôt : python -m unittest discover -s 04_staging/tests"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "python"))
import pipeline_nuit as pn        # noqa: E402
import pipeline_staging as ps     # noqa: E402
import prolonger_calendrier as pc  # noqa: E402


class Suffixe(unittest.TestCase):
    def tearDown(self):
        ps.configurer("")

    def test_les_noms_suivent_le_suffixe(self):
        ps.configurer("_TEST")
        self.assertEqual(ps.DB_RAW, "TuniShop_STG_RAW_TEST")
        self.assertEqual(ps.adapter("USE [TuniShop_ADMIN]; SELECT * FROM TuniShop_OLTP.dbo.commande"),
                         "USE [TuniShop_ADMIN_TEST]; SELECT * FROM TuniShop_OLTP.dbo.commande")

    def test_adapter_deux_fois_ne_double_pas_le_suffixe(self):
        ps.configurer("_TEST")
        self.assertEqual(ps.adapter(ps.adapter("[TuniShop_STG_CLEAN]")), "[TuniShop_STG_CLEAN_TEST]")

    def test_aucun_script_ne_garde_un_nom_reel(self):
        ps.configurer("_TEST")
        for nom in ps.SCRIPTS:
            texte = ps.adapter((ps.RACINE / nom).read_text(encoding="utf-8-sig"))
            self.assertIsNone(re.search(r"TuniShop_(STG_RAW|STG_CLEAN|STG_INTEGRATED|DWH|ADMIN)\b", texte), nom)

    def test_commandes_refusees_sans_suffixe(self):
        for argv in (["extrait"], ["supprimer"]):
            with self.assertRaises(SystemExit):
                ps.main(argv)
        for argv in (["nuit", "--rejouer"], ["tout", "--source", "TuniShop_OLTP_TEST"]):
            with self.assertRaises(SystemExit):
                pn.main(argv)
        pn.OLTP = "TuniShop_OLTP"

    def test_suffixe_invalide(self):
        with self.assertRaises(SystemExit):
            ps.configurer("; DROP")


class Scripts(unittest.TestCase):
    def test_aucune_suppression_de_table(self):
        for nom in ps.SCRIPTS:
            texte = re.sub(r"/\*.*?\*/|--[^\n]*", "", (ps.RACINE / nom).read_text(encoding="utf-8-sig"), flags=re.S)
            self.assertIsNone(re.search(r"\bDROP\s+(TABLE|DATABASE|VIEW|SCHEMA)\b|\bTRUNCATE\b", texte), nom)


class Donnees(unittest.TestCase):
    def test_volumes_de_l_extrait(self):
        for src in ps.SOURCES:
            n = sum(len(ps.lire(f, src)) for f in ps.fichiers(ps.EXTRAIT_SALE, src))
            self.assertEqual(n, ps.ATTENDUS["raw"][src.table], src.table)

    def test_calendrier_conforme_aux_regles(self):
        self.assertEqual(pc.main([]), 0)


if __name__ == "__main__":
    unittest.main()
