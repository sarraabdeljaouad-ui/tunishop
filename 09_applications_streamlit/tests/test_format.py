from commun import format_fr as F

E, M = F.ESPACE, F.MOINS


def test_nombre_milliers_et_decimales():
    assert F.nombre(7134753) == f"7{E}134{E}753"
    assert F.nombre(268.8, 2) == "268,80"
    assert F.nombre(-1234.5, 1) == f"{M}1{E}234,5"
    assert F.nombre(None) == F.VIDE


def test_arrondi_commercial():
    assert F.nombre(2.5) == "3"          # Python round() donnerait 2
    assert F.nombre(0.125, 2) == "0,13"
    assert F.nombre(-0.04, 1) == "0,0"   # pas de « −0,0 »


def test_montant_pct_variation():
    assert F.montant(165784.7, 3) == f"165{E}784,700{E}DT"
    assert F.pct(0.173) == f"17,3{E}%"
    assert F.variation(0.421) == f"+42,1{E}%"
    assert F.variation(-0.01) == f"{M}1,0{E}%"
    assert F.variation(0) == f"0,0{E}%"
    assert F.ecart_points(0.032) == f"+3,2{E}pts"


def test_dates_et_durees():
    from datetime import date, datetime
    assert F.date_fr(date(2026, 12, 7)) == "07/12/2026"
    assert F.date_heure_fr(datetime(2026, 12, 17, 22, 0)) == "17/12/2026 à 22 h"
    assert F.date_heure_fr(datetime(2026, 12, 17, 22, 1, 52)) == "17/12/2026 à 22 h 01"
    assert F.duree(112) == "1 min 52 s"
    assert F.duree(3773) == "1 h 02 min 53 s"
    assert F.duree(9) == "9 s"
