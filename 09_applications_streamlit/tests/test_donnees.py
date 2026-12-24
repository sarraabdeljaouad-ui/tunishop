import pytest

from commun import donnees


@pytest.mark.parametrize("requete", [
    "SELECT * FROM app.v_etat_donnees",
    "WITH x AS (SELECT 1 AS a) SELECT a FROM x",
    "-- commentaire\nSELECT 1",
    "SELECT N'mise à jour : DELETE interdit' AS texte",
])
def test_lecture_acceptee(requete):
    donnees.verifier_lecture(requete)


@pytest.mark.parametrize("requete", [
    "DELETE FROM dbo.commande",
    "SELECT 1; DROP TABLE x",
    "UPDATE dbo.produit SET prix = 0",
    "EXEC dw.usp_charger_dwh",
    "WITH x AS (SELECT 1 AS a) INSERT INTO t SELECT a FROM x",
])
def test_ecriture_refusee(requete):
    with pytest.raises(donnees.LectureSeuleErreur):
        donnees.verifier_lecture(requete)


def test_lecture_seule_dans_la_chaine():
    from commun import config
    config.PILOTE_ODBC = "ODBC Driver 17 for SQL Server"
    assert "ApplicationIntent=ReadOnly" in donnees.chaine_connexion("DWH")
    assert "DATABASE=TuniShop_DWH" in donnees.chaine_connexion("DWH")


def test_precharger_lit_en_meme_temps_et_ignore_une_erreur(monkeypatch):
    import threading
    ensemble, lues = threading.Barrier(3, timeout=5), []

    def lecture(nom, debut, fin):
        ensemble.wait()                                    # passe seulement si les trois lectures sont en cours
        if nom == "fn_b":
            raise RuntimeError("base coupée")
        lues.append(nom)

    monkeypatch.setattr(donnees, "fonction_app", lecture)
    monkeypatch.setattr(donnees.config, "DEMO", False)
    donnees.precharger(["fn_a", "fn_b", "fn_c"], None, None)
    assert sorted(lues) == ["fn_a", "fn_c"]
