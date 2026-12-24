"""Tests sans SQL Server ni SSAS. Depuis la racine du dépôt : python -m unittest discover -s 06_cubes_ssas/tests"""
import re
import sys
import unittest
from pathlib import Path

from lxml import etree

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))
import cubes   # noqa: E402

q = cubes.q
CUBES = {"Ventes", "Stock", "Achats", "Livraisons", "Marketing Clients", "Direction"}


def base(nom="TuniShop_OLAP_TEST"):
    return etree.fromstring(cubes.assembler(nom)).find(f"{q('ObjectDefinition')}/{q('Database')}")


def scripts():
    return {c.findtext(q("Name")): c.find(f".//{q('MdxScript')}//{q('Text')}").text for c in base().find(q("Cubes"))}


class Projet(unittest.TestCase):
    def test_la_base_porte_le_nom_demande(self):
        for nom in ("TuniShop_OLAP", "TuniShop_OLAP_TEST"):
            self.assertEqual((base(nom).findtext(q("ID")), base(nom).findtext(q("Name"))), (nom, nom))

    def test_six_cubes_et_quinze_dimensions(self):
        self.assertEqual({c.findtext(q("Name")) for c in base().find(q("Cubes"))}, CUBES)
        self.assertEqual(len(base().find(q("Dimensions"))), 15)

    def test_chaque_groupe_de_mesures_a_ses_partitions(self):
        for g in base().iter(q("MeasureGroup")):
            self.assertTrue(len(g.find(q("Partitions"))), g.findtext(q("ID")))

    def test_les_partitions_de_ventes_couvrent_tout_sans_doublon(self):
        for groupe in ("Ventes", "Commandes"):
            g = [g for c in base().find(q("Cubes")) if c.findtext(q("Name")) == "Ventes"
                 for g in c.find(q("MeasureGroups")) if g.findtext(q("ID")) == groupe][0]
            filtres = [r.text for r in g.iter(q("QueryDefinition"))]
            bornes = [tuple(map(int, re.findall(r"\b(20\d{6})\b", f))) for f in filtres]
            for a in range(2023, 2028):
                self.assertEqual(bornes.count((a * 10000 + 101, a * 10000 + 1231)), 1, a)
            self.assertIn((20230101, 20271231), bornes)       # tout le reste : avant 2023, après 2027, sans date
            self.assertEqual(len(filtres), 6)

    def test_aucune_marque_du_concepteur(self):
        for e in base().iter():
            self.assertFalse([a for a in (e.tag, *e.attrib) if cubes.DW in str(a)])

    def test_mesures_et_colonnes_existent_dans_la_vue_de_source(self):
        xs, mp = "{http://www.w3.org/2001/XMLSchema}", "{urn:schemas-microsoft-com:xml-msprop}"
        tables = {t.get("name"): {c.get("name") for c in t.iter(xs + "element")}
                  for t in base().iter(xs + "element") if t.get(mp + "DbTableName")}
        for t in base().iter(q("TableID")):
            c = t.getnext()
            if c is not None and c.tag == q("ColumnID"):
                self.assertIn(c.text, tables[t.text], t.text)


    def test_les_types_de_la_vue_de_source_gardent_leur_prefixe(self):
        xs, n = "http://www.w3.org/2001/XMLSchema", 0
        for schema in base().iter(f"{{{xs}}}schema"):
            texte = etree.tostring(schema.getroottree()).decode()
            self.assertRegex(texte, r'<xs:schema[^>]* xmlns:xs="' + xs + '"')
            for e in schema.iter():
                for a in ("type", "base"):
                    if isinstance(e.tag, str) and ":" in (e.get(a) or ""):
                        self.assertEqual(e.nsmap.get(e.get(a).split(":")[0]), xs)
                        n += 1
        self.assertGreater(n, 100)


class Clients(unittest.TestCase):
    """Un client qui a plusieurs fiches dans l'historique ne compte qu'une fois."""

    def test_les_mesures_distinctes_comptent_le_client_unique(self):
        colonnes = [m.findtext(f".//{q('ColumnID')}") for m in base().iter(q("Measure")) if m.findtext(q("AggregateFunction")) == "DistinctCount"]
        self.assertEqual(colonnes, ["client_unique_sk"] * 2)

    def test_les_clients_fideles_aussi(self):
        self.assertIn("[Client].[Identifiant client].[Identifiant client].MEMBERS", scripts()["Marketing Clients"])

    def test_l_attribut_est_dans_chaque_cube_qui_a_le_client(self):
        for c in base().find(q("Cubes")):
            for d in c.find(q("Dimensions")):
                if d.findtext(q("DimensionID")) == "Client":
                    self.assertIn("Identifiant Client", [x.text for x in d.iter(q("AttributeID"))], c.findtext(q("Name")))


class Calculs(unittest.TestCase):
    def test_les_fichiers_mdx_sont_ceux_des_cubes(self):
        for nom, texte in scripts().items():
            fichier = (ICI.parent / "mdx" / f"{nom.replace(' ', '_')}.mdx").read_text(encoding="utf-8-sig")
            self.assertEqual(fichier.split(), texte.split(), nom)

    def test_chaque_mesure_appelee_existe(self):
        for cube in base().find(q("Cubes")):
            nom = cube.findtext(q("Name"))
            texte = scripts()[nom]
            connues = {m.findtext(q("Name")) for m in cube.iter(q("Measure"))} | set(re.findall(r"CREATE MEMBER CURRENTCUBE\.\[Measures\]\.\[([^\]]+)\] AS", texte))
            corps = re.sub(r"LookupCube\((.*?)\)\s*,", "", re.sub(r"--[^\n]*|/\*.*?\*/", "", texte, flags=re.S), flags=re.S)
            self.assertEqual(set(re.findall(r"\[Measures\]\.\[([^\]]+)\]", corps)) - connues, set(), nom)

    def test_pas_deux_fois_le_meme_calcul(self):
        for nom, texte in scripts().items():
            noms = re.findall(r"CREATE MEMBER CURRENTCUBE\.(\[[^\n]+\]) AS", texte)
            self.assertEqual(len(noms), len(set(noms)), nom)

    def test_les_anciens_noms_ont_disparu(self):
        for nom, texte in scripts().items():
            for ancien in cubes.RENOMMES:
                self.assertIsNone(re.search(rf"\[(?:Couleur |Ecart |Evolution |Statut )?{re.escape(ancien)}(?: A-1)?\]", texte), nom)

    def test_les_controles_visent_des_mesures_connues(self):
        controle = (ICI / "controle_cubes.sql").read_text(encoding="utf-8-sig")
        connues = {m.findtext(q("Name")) for m in base().iter(q("Measure"))}
        for t in scripts().values():
            connues |= set(re.findall(r"\[Measures\]\.\[([^\]]+)\] AS", t))
        self.assertEqual(set(re.findall(r"AS \[([^\]]+)\]", controle)) - connues, set())


class Outil(unittest.TestCase):
    def test_supprimer_refuse_la_base_reelle(self):
        with self.assertRaises(SystemExit):
            cubes.main(["supprimer"])

    def test_suffixe_verifie(self):
        with self.assertRaises(SystemExit):
            cubes.main(["exporter", "--suffixe", "TEST; x"])

    def test_ecart(self):
        self.assertFalse(cubes.ecart(None, 0, 0.001))
        self.assertTrue(cubes.ecart("#1E7B4F", None, 0.001))
        self.assertTrue(cubes.ecart(1.0, 1.1, 0.001))


if __name__ == "__main__":
    unittest.main()
