"""Tests sans Power BI. Depuis la racine du dépôt : python -m unittest discover -s 08_tableaux_de_bord/tests"""
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ICI = Path(__file__).resolve().parents[1]
DEPOT = ICI.parent
CUBES = DEPOT / "06_cubes_ssas" / "projet_vs" / "TuniShop_OLAP"
AS = "{http://schemas.microsoft.com/analysisservices/2003/engine}"
SYNTHESE = sorted((ICI / "synthese").glob("*.pbip"))


def lire(chemin):
    return json.loads(chemin.read_text(encoding="utf-8-sig"))


def objets_du_cube(nom):
    """(mesures par table, attributs par dimension, niveaux par hiérarchie), tels que Power BI les nomme."""
    cube = ET.parse(CUBES / f"{nom}.cube").getroot()
    texte = "".join(t.text or "" for t in cube.iter(AS + "Text"))
    mesures = {"Measures": set(re.findall(r"CREATE MEMBER CURRENTCUBE\.\[Measures\]\.\[([^\]]+)\] AS", texte))}
    for g in cube.find(AS + "MeasureGroups"):
        mesures[g.findtext(AS + "Name")] = {m.findtext(AS + "Name") for m in g.find(AS + "Measures")}
    attributs, niveaux = {}, {}
    for d in cube.find(AS + "Dimensions"):
        dim = ET.parse(CUBES / f"{d.findtext(AS + 'DimensionID')}.dim").getroot()
        n = d.findtext(AS + "Name")
        attributs[n] = {a.findtext(AS + "Name") for a in dim.find(AS + "Attributes")}
        for h in dim.iter(AS + "Hierarchy"):
            niveaux[n, h.findtext(AS + "Name")] = {x.findtext(AS + "Name") for x in h.iter(AS + "Level")}
    return mesures, attributs, niveaux


def champs(noeud):
    """Tous les champs d'un visuel : ("Measure", table, nom), ("Column", …) ou ("HierarchyLevel", table, hiérarchie, niveau)."""
    if isinstance(noeud, dict):
        for genre in ("Measure", "Column"):
            if genre in noeud and "Property" in noeud[genre]:
                yield genre, noeud[genre]["Expression"]["SourceRef"].get("Entity"), noeud[genre]["Property"]
        if "HierarchyLevel" in noeud:
            h = noeud["HierarchyLevel"]
            e = h["Expression"]["Hierarchy"]
            yield "HierarchyLevel", e["Expression"]["SourceRef"].get("Entity"), e["Hierarchy"], h["Level"]
        for v in noeud.values():
            yield from champs(v)
    elif isinstance(noeud, list):
        for v in noeud:
            yield from champs(v)


class Synthese(unittest.TestCase):
    def test_six_rapports_sur_la_bonne_base(self):
        self.assertEqual(len(SYNTHESE), 6)
        for p in SYNTHESE:
            lien = lire(p.with_suffix(".SemanticModel") / "modelReference.json")["connectionString"]
            self.assertIn("Initial Catalog=TuniShop_OLAP;", lien, p.stem)

    def test_chaque_champ_existe_dans_le_cube(self):
        for p in SYNTHESE:
            lien = lire(p.with_suffix(".SemanticModel") / "modelReference.json")["connectionString"]
            mesures, attributs, niveaux = objets_du_cube(re.search(r"Cube=([^;]+)", lien)[1].strip('"'))
            total = 0
            for f in p.with_suffix(".Report").glob("definition/pages/*/visuals/*/visual.json"):
                for genre, table, *reste in champs(lire(f)):
                    if table is None:  # alias d'un filtre enregistré : la même table est vérifiée par ailleurs
                        continue
                    total += 1
                    ou = {"Measure": mesures.get(table, ()), "Column": attributs.get(table, ()),
                          "HierarchyLevel": niveaux.get((table, reste[0]), ())}[genre]
                    self.assertIn(reste[-1], ou, f"{p.stem} : {table}")
            self.assertGreater(total, 30, p.stem)


class Commun(unittest.TestCase):
    def test_pages_et_visuels(self):
        for r in ICI.glob("*/*.Report"):
            pages = lire(r / "definition" / "pages" / "pages.json")
            self.assertEqual(set(pages["pageOrder"]), {p.name for p in (r / "definition" / "pages").iterdir() if p.is_dir()}, r.name)
            for f in r.glob("definition/pages/*/visuals/*/visual.json"):
                v = lire(f)
                self.assertEqual(v["name"], f.parent.name)
                p = v["position"]
                self.assertTrue(p["x"] + p["width"] <= 1281 and p["y"] + p["height"] <= 721, f)

    def test_aucun_visuel_ne_cache_un_filtre(self):
        for page in (ICI / "synthese").glob("*.Report/definition/pages/*"):
            filtres = [lire(f) for f in page.glob("visuals/*/visual.json")]
            for v in (x for x in filtres if x["visual"]["visualType"] == "slicer"):
                self.assertLess(v["position"]["x"] + v["position"]["width"], 210, page)

    def test_ni_donnees_ni_reglages_locaux_dans_git(self):
        """Power BI écrit un cache et des réglages sur le poste : c'est normal, mais Git doit les ignorer."""
        regles = (DEPOT / ".gitignore").read_text(encoding="utf-8-sig").split()
        self.assertIn("**/.pbi/cache.abf", regles)
        self.assertIn("**/.pbi/localSettings.json", regles)
        self.assertEqual(list(ICI.rglob("*.pbix")), [])


class Analyses(unittest.TestCase):
    modele = ICI / "analyses" / "TB7_Analyses.SemanticModel" / "definition" / "tables"

    def tables(self):
        r = {}
        for f in self.modele.glob("*.tmdl"):
            texte = f.read_text(encoding="utf-8-sig")
            noms = re.findall(r"^\t(?:column|measure) ('(?:[^']|'')+'|\S+)", texte, re.M)
            r[f.stem] = {n.strip("'").replace("''", "'") for n in noms}
        return r

    def test_chaque_champ_existe_dans_le_modele(self):
        t = self.tables()
        for f in (ICI / "analyses").glob("*.Report/definition/pages/*/visuals/*/visual.json"):
            for genre, table, *reste in champs(lire(f)):
                self.assertIn(reste[-1], t.get(table, ()), f"{f.parent.name} : {table}")

    def test_les_tables_lisent_des_vues_existantes(self):
        vues = set(re.findall(r"CREATE OR ALTER VIEW courant\.(\w+)", (DEPOT / "07_analyses_ml" / "sql" / "02_vues_courant.sql").read_text(encoding="utf-8-sig")))
        lues = set()
        for f in self.modele.glob("*.tmdl"):
            for schema, vue in re.findall(r'Schema = "(\w+)", Item = "(\w+)"', f.read_text(encoding="utf-8-sig")):
                self.assertEqual(schema, "courant")
                lues.add(vue)
        self.assertEqual(len(lues), 19)
        self.assertLessEqual(lues, vues)


if __name__ == "__main__":
    unittest.main()
