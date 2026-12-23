#!/usr/bin/env python3
# -*- coding: utf-8 -*-
r"""
Cubes : source, déploiement, traitement et contrôles, sans ouvrir Visual Studio.

    python cubes.py source                       crée les vues olap de l'entrepôt
    python cubes.py deployer                     crée la base de cubes à partir du projet Visual Studio
    python cubes.py traiter                      charge les données dans les cubes
    python cubes.py controler                    compare les cubes au SQL de l'entrepôt ; n'écrit rien
    python cubes.py comparer --avec NOM          compare toutes les mesures à celles d'une autre base ; n'écrit rien
    python cubes.py sauvegarder                  sauvegarde les bases de cubes TuniShop du serveur
    python cubes.py exporter                     écrit le script XMLA, pour le jouer à la main dans SSMS
    python cubes.py supprimer                    supprime la base d'essai (suffixe obligatoire)

--suffixe _TEST vise la base TuniShop_OLAP_TEST. Les cubes lisent toujours TuniShop_DWH, sans jamais y écrire.
Serveur : TUNISHOP_SSAS dans .env, localhost\DEV par défaut.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import logging
import os
import re
import sys
import time
from pathlib import Path

from lxml import etree

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent / "04_staging" / "python"))
import pipeline_staging as ps   # noqa: E402

log = logging.getLogger("tunishop")
PROJET = ICI / "projet_vs" / "TuniShop_OLAP"
AS = "http://schemas.microsoft.com/analysisservices/2003/engine"
DW = "http://schemas.microsoft.com/DataWarehouse/Designer/1.0"
DDL200 = "http://schemas.microsoft.com/analysisservices/2010/engine/200"
IGNORES = {"CreatedTimestamp", "LastSchemaUpdate", "LastProcessed", "State", "CurrentStorageMode", "EstimatedRows", "EstimatedSize"}
RENOMMES = {"Taux Refus Colis": "Taux Refus Tous Modes", "Taux Echec Paiement": "Taux Echec Par Tentative", "Taux Retours": "Retours Par Colis Livre",
            "Delai Moyen Livraison J": "Delai Commande Livraison J", "Retard Moyen Appro J": "Retard Appro Par Ligne J"}
ANNEES = (2023, 2024, 2025, 2026)
BASE = "TuniShop_OLAP"


def q(nom: str) -> str:
    return f"{{{AS}}}{nom}"


# ---------------------------------------------------------------------------
# Du projet Visual Studio au script XMLA
# ---------------------------------------------------------------------------
def lire(nom: str) -> etree._Element:
    """Un fichier du projet, sans les marques du concepteur Visual Studio."""
    racine = etree.parse(str(PROJET / nom), etree.XMLParser(huge_tree=True, remove_blank_text=True)).getroot()
    for e in list(racine.iter()):
        if not isinstance(e.tag, str):
            continue
        for a in [a for a in e.attrib if a.startswith(f"{{{DW}}}")]:
            del e.attrib[a]
        if e.tag.startswith(f"{{{DW}}}") or (e.tag.startswith(f"{{{AS}}}") and etree.QName(e).localname in IGNORES):
            e.getparent().remove(e)
    return racine


def assembler(base: str) -> str:
    """Le script XMLA qui crée la base : dimensions, cubes et leurs partitions, source, vue de source."""
    projet = etree.parse(str(PROJET / "TuniShop_OLAP.dwproj")).getroot()
    fichiers = {b: [e.findtext("FullPath") for e in projet.find(b)] for b in ("Dimensions", "Cubes", "DataSources", "DataSourceViews")}
    db = etree.Element(q("Database"), nsmap={None: AS, "xsd": "http://www.w3.org/2001/XMLSchema", "xsi": "http://www.w3.org/2001/XMLSchema-instance", "ddl200": DDL200})
    for nom, valeur in (("ID", base), ("Name", base)):
        etree.SubElement(db, q(nom)).text = valeur
    etree.SubElement(db, f"{{{DDL200}}}CompatibilityLevel").text = "1100"
    etree.SubElement(db, q("Language")).text = "1036"
    etree.SubElement(db, q("Collation")).text = "Latin1_General_CI_AS"
    etree.SubElement(etree.SubElement(db, q("DataSourceImpersonationInfo")), q("ImpersonationMode")).text = "Default"
    textes: list[str] = []
    for bloc in ("Dimensions", "Cubes", "DataSources", "DataSourceViews"):
        conteneur = etree.SubElement(db, q(bloc))
        for nom in fichiers[bloc]:
            objet = lire(nom)
            if bloc == "Cubes":
                groupes = {g.findtext(q("ID")): g for g in objet.find(q("MeasureGroups"))}
                for g in lire(nom.replace(".cube", ".partitions")).find(q("MeasureGroups")):
                    cible = groupes[g.findtext(q("ID"))]
                    vide = cible.find(q("Partitions"))
                    if vide is not None:
                        cible.replace(vide, copy.deepcopy(g.find(q("Partitions"))))
                    else:
                        cible.append(copy.deepcopy(g.find(q("Partitions"))))
            # Chaque objet garde ses propres préfixes XML : les types « xs:int » de la vue de source en dépendent.
            # Greffer l'élément dans l'arbre les effacerait. Il est donc inséré comme texte, à la place d'un repère.
            textes.append(etree.tostring(objet, encoding="unicode"))
            conteneur.append(etree.Comment(f"objet {len(textes) - 1}"))
    creation = etree.Element(q("Create"), nsmap={None: AS}, AllowOverwrite="true")
    etree.SubElement(creation, q("ObjectDefinition")).append(db)
    return re.sub(r"<!--objet (\d+)-->", lambda m: textes[int(m[1])], etree.tostring(creation, encoding="unicode"))


# ---------------------------------------------------------------------------
# Serveur de cubes
# ---------------------------------------------------------------------------
class ErreurCubes(Exception):
    """Refus du serveur de cubes, avec tous ses messages."""

    def __init__(self, messages: list[str]):
        super().__init__("\n".join(messages))
        self.messages = messages


class Cubes:
    """Connexion au serveur de cubes, par le fournisseur MSOLAP installé avec SQL Server."""

    def __init__(self, base: str | None = None):
        import win32com.client
        self._client = win32com.client
        self.serveur = os.environ.get("TUNISHOP_SSAS") or r"localhost\DEV"
        self.cnx = win32com.client.Dispatch("ADODB.Connection")
        self.cnx.CommandTimeout = 0
        self.cnx.Open(f"Provider=MSOLAP;Data Source={self.serveur};Integrated Security=SSPI;" + (f"Initial Catalog={base};" if base else ""))

    def commande(self, xmla: str):
        try:
            self.cnx.Execute(xmla)
        except Exception as e:
            if not hasattr(e, "excepinfo"):
                raise
            messages = [erreur_com(e)]                 # le serveur renvoie souvent plusieurs messages : les garder tous
            for i in range(self.cnx.Errors.Count):
                m = str(self.cnx.Errors.Item(i).Description).strip()
                if m and m not in messages:
                    messages.append(m)
            raise ErreurCubes(messages) from None

    def lire(self, requete: str) -> tuple[list[str], list[tuple]]:
        rs = self._client.Dispatch("ADODB.Recordset")
        rs.Open(requete, self.cnx)
        noms = [rs.Fields.Item(i).Name for i in range(rs.Fields.Count)]
        lignes = [] if rs.EOF else list(zip(*rs.GetRows()))
        rs.Close()
        return noms, lignes

    def bases(self) -> list[str]:
        return [r[0] for r in self.lire("SELECT [CATALOG_NAME] FROM $SYSTEM.DBSCHEMA_CATALOGS")[1]]

    def mesures(self) -> dict[str, list[str]]:
        r: dict[str, list[str]] = {}
        for cube, mesure, visible in self.lire("SELECT [CUBE_NAME], [MEASURE_NAME], [MEASURE_IS_VISIBLE] FROM $SYSTEM.MDSCHEMA_MEASURES")[1]:
            if not cube.startswith("$") and visible:
                r.setdefault(cube, []).append(mesure)
        return r

    def par_annee(self, cube: str, mesures: list[str]) -> dict[int, dict[str, object]]:
        """{année: {mesure: valeur}}, par paquets de 40 mesures."""
        r: dict[int, dict[str, object]] = {a: {} for a in ANNEES}
        lignes_mdx = ", ".join(f"[Date].[Calendrier].[Année].&[{a}]" for a in ANNEES)
        for i in range(0, len(mesures), 40):
            paquet = mesures[i:i + 40]
            noms, lignes = self.lire(f"SELECT {{ {', '.join(f'[Measures].[{m}]' for m in paquet)} }} ON 0, {{ {lignes_mdx} }} ON 1 FROM [{cube}]")
            place = {n: k for k, n in enumerate(noms)}
            if len(lignes) != len(ANNEES):
                raise RuntimeError(f"Cube {cube} : {len(lignes)} années reçues au lieu de {len(ANNEES)}")
            for a, ligne in zip(ANNEES, lignes):
                for m in paquet:
                    k = place.get(f"[Measures].[{m}]")          # une mesure vide partout peut manquer
                    r[a][m] = ligne[k] if k is not None else None
        return r


def erreur_com(e: Exception) -> str:
    info = getattr(e, "excepinfo", None)
    return (info[2] if info and info[2] else str(e)).strip()


def montrer(e: ErreurCubes):
    for m in e.messages[:12]:
        log.info("      ÉCHEC : %s", m)


def ecart(a, b, tolerance: float) -> bool:
    if isinstance(a, str) or isinstance(b, str):
        return a != b
    return abs(float(a or 0) - float(b or 0)) > tolerance


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------
def source(a) -> int:
    log.info("=== Vues lues par les cubes, dans TuniShop_DWH")
    ps.jouer_script(ps.Sql(base="master", autocommit=True), ICI / "sql" / "01_vues_olap.sql")
    return 0


def exporter(a) -> int:
    sortie = ICI / f"{a.base}.xmla"
    sortie.write_text(assembler(a.base), encoding="utf-8-sig")
    log.info("  %s écrit : à jouer dans SSMS, connexion Analysis Services, requête XMLA", sortie.name)
    return 0


def sauvegarder(a) -> int:
    c = Cubes()
    moment = dt.datetime.now().strftime("%Y%m%d_%H%M")
    for base in [b for b in c.bases() if b.startswith("TuniShop")]:
        t0 = time.time()
        c.commande(f'<Backup xmlns="{AS}"><Object><DatabaseID>{base}</DatabaseID></Object><File>{base}_{moment}.abf</File>'
                   "<AllowOverwrite>true</AllowOverwrite></Backup>")
        log.info("  %-24s sauvegardée dans %s_%s.abf  (%.1f s)", base, base, moment, time.time() - t0)
    return 0


def deployer(a) -> int:
    c = Cubes()
    existe = a.base in c.bases()
    if existe and not a.suffixe:
        log.info("La base %s existe déjà : sauvegarde avant de la remplacer.", a.base)
        sauvegarder(a)
    t0 = time.time()
    c.commande(assembler(a.base))
    log.info("  %s %s sur %s  (%.1f s). Suite : « traiter ».", a.base, "remplacée" if existe else "créée", c.serveur, time.time() - t0)
    return 0


def traiter(a) -> int:
    c = Cubes()
    t0 = time.time()

    def plein(objet: str = ""):
        c.commande(f'<Batch xmlns="{AS}" Transaction="true"><Process><Object><DatabaseID>{a.base}</DatabaseID>{objet}</Object><Type>ProcessFull</Type></Process></Batch>')
    try:
        plein()
    except ErreurCubes as e:
        if not a.suffixe:
            raise
        # Base d'essai : le traitement global s'arrête au premier échec et cache la cause. Chercher objet par objet.
        montrer(e)
        log.info("  Recherche de la cause, un objet à la fois :")
        base = etree.fromstring(assembler(a.base)).find(f"{q('ObjectDefinition')}/{q('Database')}")
        for bloc, balise in (("Dimensions", "DimensionID"), ("Cubes", "CubeID")):
            rates = 0
            for objet in base.find(q(bloc)):
                nom = objet.findtext(q("ID"))
                try:
                    plein(f"<{balise}>{nom}</{balise}>")
                    log.info("    %-20s OK", nom)
                except ErreurCubes as e2:
                    rates += 1
                    log.info("    %-20s EN ÉCHEC", nom)
                    montrer(e2)
            if rates:
                break
        return 1
    log.info("  %s traitée en %.1f s", a.base, time.time() - t0)
    return 0


def supprimer(a) -> int:
    if not a.suffixe:
        raise SystemExit("« supprimer » refusé sur la base réelle. Ajouter --suffixe _TEST.")
    c = Cubes()
    if a.base in c.bases():
        c.commande(f'<Delete xmlns="{AS}"><Object><DatabaseID>{a.base}</DatabaseID></Object></Delete>')
        log.info("  %s supprimée", a.base)
    return 0


def controler(a) -> int:
    """Chaque mesure par année, puis le refus par profil et le retour par sous-catégorie, face au SQL des vues bi."""
    c = Cubes(a.base)
    sql = ps.Sql(base="TuniShop_DWH")
    texte = (ICI / "tests" / "controle_cubes.sql").read_text(encoding="utf-8-sig")
    attendu: dict[str, dict[str, dict[int, object]]] = {}
    cur = sql.cnx.cursor()
    for lot in (b for b in re.split(r"^\s*GO\s*$", texte, flags=re.M) if b.strip()):
        cur.execute(lot)
        while True:
            if cur.description:
                colonnes = [d[0] for d in cur.description]
                for ligne in cur.fetchall():
                    for m, v in zip(colonnes[2:], ligne[2:]):
                        attendu.setdefault(ligne[0], {}).setdefault(m, {})[ligne[1]] = v
            if not cur.nextset():
                break
    n = ecarts = 0
    for cube, mesures in attendu.items():
        recu = c.par_annee(cube, list(mesures))
        for m, valeurs in mesures.items():
            faux = [an for an in ANNEES if ecart(recu[an][m], valeurs.get(an), 0.0015 if abs(float(valeurs.get(an) or 0)) > 1000 else 0.00001)]
            n += len(ANNEES)
            ecarts += len(faux)
            log.info("  %-18s %-32s %16s %16s  %s", cube, m, *(f"{float(x or 0):.4f}" for x in (recu[2025][m], valeurs.get(2025))),
                     "OK" if not faux else "ECART en " + ", ".join(map(str, faux)))
    for titre, mdx, requete in COUPES:
        cube = {tuple(str(x) for x in r[:-1]): r[-1] for r in c.lire(mdx)[1]}
        base = {tuple(str(x) for x in r[:-1]): r[-1] for r in sql.exec(requete)}
        faux = [k for k in set(cube) | set(base) if ecart(cube.get(k), base.get(k), 0.00001)]
        n += len(base)
        ecarts += len(faux)
        log.info("  %-45s %3d lignes  %s", titre, len(base), "OK" if not faux else f"ECART : {faux[:3]}")
    log.info("=== %d valeurs comparées, %s", n, "CUBES CONFORMES A L'ENTREPOT" if not ecarts else f"{ecarts} ECART(S)")
    return 1 if ecarts else 0


COUPES = [
    ("Refus à la livraison, par profil de commande",
     "SELECT { [Measures].[Taux Refus A La Livraison] } ON 0, NON EMPTY [Profil commande].[Profil].[Profil].Members "
     "DIMENSION PROPERTIES MEMBER_CAPTION ON 1 FROM [Livraisons]",
     """SELECT CONCAT(CASE WHEN c.est_premiere_commande = 1 THEN N'Oui' ELSE N'Non' END, N' · ',
               CASE WHEN c.montant_total_ttc <= 100 THEN N'Jusqu''à 100 DT' WHEN c.montant_total_ttc <= 200 THEN N'De 100 à 200 DT'
                    WHEN c.montant_total_ttc <= 400 THEN N'De 200 à 400 DT' ELSE N'Plus de 400 DT' END) AS profil,
               AVG(CASE WHEN l.statut_livraison = 'echec_retour_expediteur' THEN 1.0E0 ELSE 0 END) AS taux
        FROM bi.v_fact_livraisons l JOIN bi.v_fact_commandes c ON c.commande_id = l.commande_id
        JOIN bi.v_dim_mode_paiement m ON m.mode_paiement_sk = c.mode_paiement_sk
        WHERE m.mode_paiement = 'paiement_a_la_livraison' AND l.statut_livraison IN ('livree', 'echec_retour_expediteur')
        GROUP BY CONCAT(CASE WHEN c.est_premiere_commande = 1 THEN N'Oui' ELSE N'Non' END, N' · ',
               CASE WHEN c.montant_total_ttc <= 100 THEN N'Jusqu''à 100 DT' WHEN c.montant_total_ttc <= 200 THEN N'De 100 à 200 DT'
                    WHEN c.montant_total_ttc <= 400 THEN N'De 200 à 400 DT' ELSE N'Plus de 400 DT' END)"""),
    ("Écart à la cible de retour, par sous-catégorie",
     "SELECT { [Measures].[Ecart Retour Cible] } ON 0, NON EMPTY [Produit].[Sous-catégorie].[Sous-catégorie].Members "
     "DIMENSION PROPERTIES MEMBER_CAPTION ON 1 FROM [Livraisons]",
     """SELECT p.sous_categorie, 100 * (AVG(CASE WHEN r.ligne_id IS NULL THEN 0.0E0 ELSE 1 END) - AVG(CAST(p.taux_retour_cible AS FLOAT)))
        FROM bi.v_fact_ventes v JOIN bi.v_dim_produit p ON p.produit_sk = v.produit_sk
        LEFT JOIN (SELECT DISTINCT x.ligne_id FROM bi.v_fact_remboursements x JOIN bi.v_dim_motif_retour m ON m.motif_retour_sk = x.motif_retour_sk
                   WHERE x.ligne_id IS NOT NULL AND m.type_remboursement = 'retour' AND x.statut <> 'refuse') r ON r.ligne_id = v.ligne_id
        WHERE v.est_ca_reconnu = 1 GROUP BY p.sous_categorie"""),
]


def comparer(a) -> int:
    """Toutes les mesures visibles, par année, face à une autre base. Les mesures renommées sont suivies."""
    if a.avec in ("", a.base):
        raise SystemExit("Indiquer une autre base avec --avec.")
    neuve, ancienne = Cubes(a.base), Cubes(a.avec)
    m_neuve, m_ancienne = neuve.mesures(), ancienne.mesures()

    def nouveau_nom(m: str) -> str:
        for avant, apres in RENOMMES.items():
            r = re.fullmatch(rf"((?:Couleur |Ecart |Evolution |Statut )?){re.escape(avant)}((?: A-1)?)", m)
            if r:
                return r[1] + apres + r[2]
        return m
    total = ecarts = 0
    log.info("  %-20s %9s %9s %9s %9s %9s", "cube", "communes", "renommées", "neuves", "perdues", "écarts")
    for cube in m_ancienne:
        noms = {m: nouveau_nom(m) for m in m_ancienne[cube]}
        presentes = set(m_neuve.get(cube, []))
        communes = [m for m in noms if noms[m] in presentes]
        perdues = [m for m in noms if noms[m] not in presentes]
        neuves = presentes - set(noms.values())
        avant_v, apres_v = ancienne.par_annee(cube, communes), neuve.par_annee(cube, [noms[m] for m in communes])
        faux = [(m, an, avant_v[an][m], apres_v[an][noms[m]]) for m in communes for an in ANNEES
                if ecart(avant_v[an][m], apres_v[an][noms[m]], 0.0015 if not isinstance(avant_v[an][m], str) and abs(float(avant_v[an][m] or 0)) > 1000 else 0.00001)]
        total += len(communes) * len(ANNEES)
        ecarts += len(faux) + len(perdues)
        log.info("  %-20s %9d %9d %9d %9d %9d", cube, len(communes), sum(noms[m] != m for m in communes), len(neuves), len(perdues), len(faux))
        for m in perdues[:5]:
            log.info("      perdue : %s", m)
        for f in faux[:5]:
            log.info("      écart : %s, %s : %s contre %s", *f)
    log.info("=== %d valeurs comparées à %s, %s", total, a.avec, "AUCUN ECART" if not ecarts else f"{ecarts} ECART(S)")
    return 1 if ecarts else 0


def main(argv=None) -> int:
    commandes = {f.__name__: f for f in (source, deployer, traiter, controler, comparer, sauvegarder, exporter, supprimer)}
    p = argparse.ArgumentParser(description="TuniShop : cubes")
    p.add_argument("commande", choices=list(commandes))
    p.add_argument("--suffixe", default="", help="suffixe de la base de cubes, par exemple _TEST")
    p.add_argument("--avec", default="", help="comparer : l'autre base")
    a = p.parse_args(argv)
    if not re.fullmatch(r"(_[A-Za-z0-9]+)?", a.suffixe):
        raise SystemExit("--suffixe : un tiret bas puis des lettres ou des chiffres, par exemple _TEST")
    a.base = BASE + a.suffixe
    logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s", datefmt="%H:%M:%S")
    ps.configurer("")                          # l'entrepôt lu est toujours TuniShop_DWH
    log.info("Base de cubes visée : %s", a.base)
    try:
        return commandes[a.commande](a)
    except ErreurCubes as e:
        montrer(e)
        return 1
    except Exception as e:
        if hasattr(e, "excepinfo"):
            log.info("ÉCHEC : %s", erreur_com(e))
            return 1
        raise


if __name__ == "__main__":
    sys.exit(main())
