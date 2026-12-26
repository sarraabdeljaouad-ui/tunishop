"""Éditeur SQL : relecture, droits, identité, journal, messages et écran. Sans base."""
import re
from pathlib import Path

import pytest

import installer as I
from commun import config, donnees, traduction
from commun import editeur_sql as X
from commun import requeteur as Q
from commun import suivi_requeteur as S
from test_requeteur import D, F, TOUS, VUES, base, bouton, colonnes, ecran, titre  # noqa: F401

APP = Path(__file__).resolve().parents[1]
JUSTE = "SELECT canal, COUNT(*) AS n FROM requeteur.v_commandes GROUP BY canal"
TYPES = {v: {c: "int" for c in colonnes(v)} for v in traduction.objets(VUES, "requeteur")}


# ---------------------------------------------------------------- relecture
@pytest.mark.parametrize("sql", [
    JUSTE, JUSTE + " ;", "select top 5 * from REQUETEUR.V_Ventes", "SELECT * FROM v_stock", "SELECT 1 AS un",
    "-- un commentaire\nSELECT canal FROM requeteur.v_commandes /* fin */",
    "WITH x AS (SELECT mois, SUM(marge_brute_ht) AS m FROM requeteur.v_ventes GROUP BY mois) SELECT mois, m, LAG(m) OVER (ORDER BY mois) AS avant FROM x ORDER BY mois",
    "SELECT c.canal, AVG(l.cout_transport_ht) AS cout FROM requeteur.v_commandes c JOIN requeteur.v_livraisons l ON l.commande_id = c.commande_id GROUP BY c.canal",
    "SELECT mois FROM requeteur.v_ventes UNION SELECT mois FROM requeteur.v_achats",
    "SELECT CASE WHEN statut = N'DROP TABLE x; DELETE' THEN 1 ELSE 0 END AS a FROM requeteur.v_commandes",
    "SELECT [canal] FROM [requeteur].[v_commandes] WHERE date_commande >= '20250101' ORDER BY canal OFFSET 0 ROWS FETCH NEXT 5 ROWS ONLY"])
def test_requetes_acceptees(sql):
    assert X.verifier(sql).startswith(sql.strip()[:10])


@pytest.mark.parametrize("sql, raison", [
    ("", "Écrire"), ("   ;", "Écrire"), ("bonjour", ""), ("SELECT FROM WHERE", ""),
    ("DELETE FROM requeteur.v_commandes", "ne fait que lire"), ("UPDATE requeteur.v_ventes SET quantite = 0", "ne fait que lire"),
    ("DROP TABLE dw.dim_client", "ne fait que lire"), ("TRUNCATE TABLE dw.dim_client", ""), ("EXEC sp_who", ""), ("EXECUTE AS USER = 'dbo'", ""), ("REVERT", ""),
    ("WAITFOR DELAY '00:01:00'", ""), ("GRANT SELECT ON dw.dim_client TO public", ""), ("USE master", ""),
    ("SELECT * INTO #t FROM requeteur.v_commandes", "INTO"), (JUSTE + "; DROP TABLE dw.dim_client", "seule requête"), (JUSTE + "; SELECT 2", "seule requête"),
    ("SELECT * FROM bi.v_dim_client", "« bi.v_dim_client »"), ("SELECT * FROM dw.dim_client", "« dw.dim_client »"),
    ("SELECT * FROM TuniShop_OLTP.dbo.accounts_client", "TuniShop_OLTP"), ("SELECT * FROM TuniShop_DWH.requeteur.v_ventes", "TuniShop_DWH"),
    ("SELECT * FROM serveur.TuniShop_OLTP.dbo.x", ""), ("SELECT * FROM sys.databases", "sys.databases"), ("SELECT * FROM INFORMATION_SCHEMA.TABLES", "INFORMATION_SCHEMA"),
    ("SELECT * FROM requeteur.v_commande", "requeteur.v_commandes"), ("SELECT * FROM ventes", "requeteur.v_ventes"),
    ("SELECT (SELECT COUNT(*) FROM bi.v_dim_client) AS n FROM requeteur.v_stock", "bi.v_dim_client"),
    ("SELECT * FROM requeteur.v_stock WHERE EXISTS (SELECT 1 FROM dw.dim_client)", "dw.dim_client"),
    ("WITH x AS (SELECT * FROM bi.v_dim_client) SELECT * FROM x", "bi.v_dim_client"),
    ("SELECT * FROM requeteur.v_stock UNION ALL SELECT * FROM bi.v_dim_client", "bi.v_dim_client"),
    ("SELECT * FROM OPENROWSET('SQLNCLI', 'x', 'SELECT 1') AS a", ""), ("SELECT * FROM OPENQUERY(serveur, 'SELECT 1') AS a", ""),
    ("SELECT * FROM requeteur.v_commandes WITH (TABLOCKX)", "WITH"), (JUSTE + " OPTION (MAXRECURSION 0)", "OPTION"),
    ("SELECT @@VERSION AS v", "variable"), ("SELECT * FROM requeteur.v_ventes WHERE quantite > ?", "?"), ("SELECT " + "1," * 5000 + "1", "trop longue")])
def test_requetes_refusees(sql, raison):
    with pytest.raises(X.RequeteRefusee) as e:
        X.verifier(sql)
    assert raison in str(e.value)


def test_toutes_les_requetes_du_mode_guide_s_ouvrent_dans_l_editeur():
    for s, i in TOUS:
        for axes in ([], ["mois"], [i.axes[0]]):
            X.verifier(Q.litterale(*Q.construire(Q.Choix(s.cle, [i.code], axes, {i.axes[0]: ["l'été"]}), D, F)))
    c = Q.Choix("commandes", ["KPI-04"], ["mois"], periode="annees", annees=["2024", "2025"], visuel="courbe")
    X.verifier(Q.litterale(*Q.construire(c, *Q.bornes(c, F))))


def test_une_vue_interdite_n_en_propose_pas_une_autre():
    with pytest.raises(X.RequeteRefusee) as e:
        X.verifier("SELECT * FROM bi.v_dim_client")
    assert "Essayer" not in str(e.value)


# ---------------------------------------------------------------- qui, et sous quelle identité
def test_reserve_au_role_analyste(base, monkeypatch):
    assert X.raison() is None
    base.agent = {**base.agent, "roles": ["Finance", "Administrateur"]}
    assert "réservé au rôle Analyste" in X.raison()
    lues = []
    monkeypatch.setattr(X, "_lire", lambda *a: lues.append(a))
    for f in (lambda: X.executer(JUSTE), lambda: X.relire(JUSTE, None)):
        with pytest.raises(X.RequeteRefusee):
            f()
    with pytest.raises(PermissionError):
        S.enregistrer_sql("x", JUSTE)
    base.agent = None
    assert "Se connecter" in X.raison() and not lues and not base.lignes
    base.agent = {"nom": "a", "roles": ["Analyste"], "droits": [], "superutilisateur": False, "id": 1}
    monkeypatch.setattr(S, "indisponible", lambda: "tables absentes")
    assert "journal" in X.raison()                                 # sans journal, pas d'exécution
    monkeypatch.setattr(config, "DEMO", True)
    assert "démo" in X.raison()


class Curseur:
    def __init__(self, cnx):
        self.cnx, self.description = cnx, [("a",), ("",), ("A",)]

    def execute(self, sql, *p):
        self.cnx.ordres.append(sql)
        if self.cnx.erreur and sql == JUSTE:
            raise RuntimeError(self.cnx.erreur)
        return self

    def fetchone(self):
        return b"\x01\xab", self.cnx.qui

    def fetchmany(self, n):
        return [(1, 2, 3)] * min(n, self.cnx.lignes)

    def cancel(self):
        pass

    close = cancel


class Connexion:
    def __init__(self, qui=X.COMPTE, erreur=None, lignes=2):
        self.qui, self.erreur, self.lignes, self.ordres, self.fermee = qui, erreur, lignes, [], False

    def cursor(self):
        return Curseur(self)

    def close(self):
        self.fermee = True


@pytest.mark.parametrize("erreur", [None, "panne"])
def test_identite_prise_puis_rendue(monkeypatch, erreur):
    cnx = Connexion(erreur=erreur)
    monkeypatch.setattr(X, "_connexion", lambda: cnx)
    try:
        assert X._lire(JUSTE, 10) == (["a", "", "A"], [(1, 2, 3)] * 2)
    except RuntimeError:
        assert erreur
    prise, requete, rendue = cnx.ordres
    assert "EXECUTE AS USER = N'requeteur_sql' WITH COOKIE" in prise and requete == JUSTE and rendue == "REVERT WITH COOKIE = 0x01ab;" and cnx.fermee


def test_rien_ne_part_sans_la_bonne_identite(monkeypatch):
    cnx = Connexion(qui="dbo")
    monkeypatch.setattr(X, "_connexion", lambda: cnx)
    with pytest.raises(PermissionError):
        X._lire(JUSTE, 10)
    assert JUSTE not in cnx.ordres and cnx.fermee


def test_10_000_lignes_au_plus_et_journal(base, monkeypatch):
    journal = []
    monkeypatch.setattr(S, "journaliser", lambda *a, **k: journal.append((a, k)) or True)
    monkeypatch.setattr(X, "_connexion", lambda: Connexion(lignes=50_000))
    r = X.executer(JUSTE)
    assert len(r.df) == 10_000 and r.tronque and list(r.df.columns) == ["a", "colonne 2", "A (2)"]
    with pytest.raises(X.RequeteRefusee):
        X.executer("DROP TABLE x")
    monkeypatch.setattr(X, "_connexion", lambda: Connexion(erreur="panne"))
    with pytest.raises(RuntimeError):
        X.executer(JUSTE)
    assert [a[1] for a, _ in journal] == ["reussie", "refusee", "erreur"] and journal[1][1]["sql"] == "DROP TABLE x"


def test_le_journal_garde_le_texte(base):
    del base.ordres[:]
    vus = []
    S._ecrire, avant = lambda o, *p: vus.append(p), S._ecrire
    try:
        import os
        os.environ.pop("TUNISHOP_SANS_JOURNAL", None)
        assert S.journaliser(None, "refusee", None, 0, "non", sql="DROP TABLE x")
    finally:
        S._ecrire = avant
    assert vus[0][1] == "sql" and '{"sql": "DROP TABLE x"}' in vus[0]


def test_droits_de_l_identite():
    texte = re.sub(r"/\*.*?\*/", "", (APP / "sql" / "05_editeur_sql.sql").read_text(encoding="utf-8"), flags=re.S)
    assert re.findall(r"GRANT [^;]+;", texte) == ["GRANT SELECT ON SCHEMA::requeteur TO requeteur_sql;"] and "WITHOUT LOGIN" in texte
    essai = I.adapter_editeur(texte, "_TEST")
    assert "ON SCHEMA::requeteur_TEST TO requeteur_sql_TEST;" in essai and not re.search(r"requeteur(_sql)?\b(?!_)", essai.replace("_TEST", "_T_"))
    droits = (APP.parent / "installation" / "02_droits.sql").read_text(encoding="utf-8-sig")
    assert "GRANT IMPERSONATE ON USER::requeteur_sql TO tunishop_requeteur" in droits
    for q in I.INTERDITS_EDITEUR:                                  # refusées aussi par la relecture
        with pytest.raises(X.RequeteRefusee):
            X.verifier(q)


# ---------------------------------------------------------------- messages
@pytest.mark.parametrize("erreur, attendu", [
    ("[42S22] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Nom de colonne non valide : 'montant_ttcc'. (207) (SQLExecDirectW)", "« montant_ttc »"),
    ("[42S22] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Invalid column name 'univer'. (207) (SQLExecDirectW)", "« univers »"),
    ("[42000] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]The SELECT permission was denied on the object 'x'. (229) (SQLExecDirectW)", "interdite"),
    ("[22012] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Divide by zero error encountered. (8134) (SQLExecDirectW)", "NULLIF"),
    ("[HYT00] [Microsoft][ODBC Driver 17 for SQL Server]Délai de requête expiré (0) (SQLExecDirectW)", "30 secondes"),
    ("[42000] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Autre chose. (999) (SQLExecDirectW)", "Autre chose.")])
def test_messages_en_clair(monkeypatch, erreur, attendu):
    monkeypatch.setattr(X, "colonnes_des_vues", lambda: TYPES)
    assert attendu in X.expliquer(RuntimeError(erreur), "SELECT x FROM requeteur.v_ventes")


def test_un_nom_donne_dans_la_requete_est_aussi_propose(monkeypatch):
    monkeypatch.setattr(X, "colonnes_des_vues", lambda: TYPES)
    erreur = RuntimeError("[42S22] [Microsoft][ODBC Driver 17 for SQL Server][SQL Server]Nom de colonne non valide : 'ca_reconnu_tc'. (207) (SQLExecDirectW)")
    assert "« ca_reconnu_ttc »" in X.expliquer(erreur, "SELECT SUM(montant_total_ttc) AS ca_reconnu_ttc FROM requeteur.v_commandes ORDER BY ca_reconnu_tc")


# ---------------------------------------------------------------- écran
def test_ecran_sql(ecran, base, monkeypatch):  # noqa: F811
    import sys
    monkeypatch.setitem(sys.modules, "code_editor", None)          # le composant ne se teste pas ici : saisie simple
    monkeypatch.setattr(X, "colonnes_des_vues", lambda: TYPES)
    monkeypatch.setattr(X, "_connexion", lambda: Connexion())
    at = ecran.run()
    bouton(at, "Ouvrir dans l'éditeur SQL").click().run()
    assert not at.exception, at.exception
    assert at.session_state["rq_onglet"] == "SQL" and "requeteur.v_commandes" in at.text_area[0].value
    bouton(at, "Lancer").click().run()
    assert not at.exception and titre(at) == "#### 2 lignes" and len(at.dataframe[0].value) == 2
    at.text_area[0].set_value("SELECT * FROM bi.v_dim_client").run()
    assert any("La requête a changé" in c.value for c in at.caption)
    bouton(at, "Lancer").click().run()
    assert any("n'est pas une vue du requêteur" in w.value for w in at.warning) and not any(m.value.startswith("####") for m in at.markdown)
    S.enregistrer_sql("Ma requête", JUSTE, epingler=True)
    at.session_state["rq_onglet"] = "Mes requêtes"
    at.run()
    assert not at.exception and any("Ma requête" in m.value for m in at.markdown) and len(at.dataframe[0].value) == 2
    next(b for b in at.button if b.label == "Ouvrir").click().run()
    assert not at.exception and at.text_area[0].value == JUSTE
    base.agent = {**base.agent, "roles": ["Direction"]}
    at.run()
    assert not at.exception and not at.text_area and any("réservé au rôle" in i.value for i in at.info)
