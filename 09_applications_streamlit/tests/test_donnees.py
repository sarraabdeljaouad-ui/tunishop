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
