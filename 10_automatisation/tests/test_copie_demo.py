"""Copie vers la démo : masquage, contrôles et comparaison, sans aucune base."""
import re
import sys
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

ICI = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ICI / "airflow_docker"), str(ICI.parent / "09_applications_streamlit")]

from demo import comparaison as K  # noqa: E402
from demo import copie, source  # noqa: E402

DOCKER = ICI / "airflow_docker"


class Masquage(unittest.TestCase):
    def test_dossiers_et_comptes(self):
        m = copie.masqueur(["PC-ESSAI", "prenom.nom"])
        self.assertEqual(m(r'"D:\Dossiers\prenom.nom\projet\python.exe" nuit.py'), '"python.exe" nuit.py')
        self.assertEqual(m(r"Executed as user: PC-ESSAI\prenom.nom. OK"), r"Executed as user: poste\poste. OK")
        self.assertEqual(m("Chargement OK"), "Chargement OK")
        self.assertEqual(m(12), 12)

    def test_colonnes_personnelles_jamais_copiees(self):
        for cible, (colonnes, requete) in source.SUIVI.items():
            for interdit in ("utilisateur", "machine", "password", "email", "chemin", "first_name", "last_name"):
                self.assertNotIn(interdit, colonnes + requete, cible)


class Structure(unittest.TestCase):
    def test_autant_de_colonnes_lues_que_creees(self):
        tables = source.SourceSqlServer.__new__(source.SourceSqlServer)._tables_suivi()
        self.assertEqual(len(tables), len(source.SUIVI))
        for t in tables:
            lues = re.sub(r"\([^()]*\)", "", t.requete.split(" FROM ")[0].removeprefix("SELECT ")).split(",")
            self.assertEqual(len(lues), len(t.colonnes), t.cible)

    def test_requetes_de_controle(self):
        t = source.Table("dw.f", [("a", "integer"), ("x", "double precision"), ("t", "text")], "SELECT 1", sommes=["a", "x"])
        q_source, q_copie = copie._requetes_totaux(t)
        self.assertIn("SUM(CAST(q.[a] AS DECIMAL(38,6)))", q_source)
        self.assertIn('"prep_dw"."f"', q_copie)


class Controle(unittest.TestCase):
    def test_egalite(self):
        self.assertTrue(copie._egal(Decimal("10.500000"), Decimal("10.5")))
        self.assertTrue(copie._egal(None, None))
        self.assertFalse(copie._egal(None, 0))
        self.assertFalse(copie._egal(Decimal("10.001"), Decimal("10.002")))


class Requeteur(unittest.TestCase):
    def test_chaque_indicateur_est_compare(self):
        requetes = K.requetes_requeteur()
        texte = " ".join(q for _, q in requetes)
        self.assertEqual(len(set(re.findall(r"AS (kpi_\d+)", texte))), 51)
        self.assertNotIn("?", texte)
        self.assertTrue(all("FROM requeteur." in q for _, q in requetes))
        self.assertIn("requeteur", copie.SCHEMAS_VUES)


class Comparaison(unittest.TestCase):
    def test_ordre_des_lignes_sans_effet(self):
        self.assertIsNone(K.ecart(["id", "v"], [("a", Decimal("1.1")), ("b", 2)], ["id", "v"], [("b", 2.0), ("a", 1.1)]))

    def test_arrondi_des_divisions_admis(self):
        self.assertIsNone(K.ecart(["t"], [(Decimal("0.333333"),)], ["t"], [(Decimal("0.33333333333"),)]))

    def test_vraies_differences_vues(self):
        self.assertIn("ligne(s)", K.ecart(["a"], [(1,)], ["a"], []))
        self.assertIn("colonne v", K.ecart(["id", "v"], [("a", 1.0)], ["id", "v"], [("a", 1.01)]))
        self.assertIn("colonne n", K.ecart(["n"], [("Été",)], ["n"], [("ÉTÉ",)]))
        self.assertIn("colonnes", K.ecart(["a"], [], ["b"], []))

    def test_dates(self):
        self.assertIsNone(K.ecart(["Date"], [(datetime(2026, 1, 1),)], ["date"], [(date(2026, 1, 1),)]))

    def test_chaque_fonction_a_des_cas(self):
        from commun import traduction
        script = (ICI.parent / "09_applications_streamlit/sql/01_vues_entrepot.sql").read_text(encoding="utf-8-sig")
        for nom, (params, _) in traduction.objets(script, "app").items():
            self.assertTrue(K.cas(params, ("Nord",)), nom)


class Fichiers(unittest.TestCase):
    def test_rien_d_ouvert_au_reseau(self):
        ports = re.findall(r'^\s+- "(\S+:\d+)"', (DOCKER / "docker-compose.yml").read_text(encoding="utf-8"), re.M)
        self.assertEqual(len(ports), 2)
        self.assertTrue(all(p.startswith("127.0.0.1:") for p in ports))

    def test_aucun_mot_de_passe(self):
        modele = (DOCKER / ".env.example").read_text(encoding="utf-8")
        self.assertEqual(re.findall(r"^\w+_MDP=(.+)$", modele, re.M), [])
        self.assertIn("N'A_REMPLACER'", (DOCKER / "sql/01_droits_airflow.sql").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
