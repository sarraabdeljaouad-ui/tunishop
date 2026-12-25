from pathlib import Path

from commun import navigation

APP = Path(__file__).resolve().parents[1]
ATTENDUS = {"Achats", "Administration", "Chaîne de nuit", "Clients", "Commandes", "Dashboard", "Fiche client",
             "Fiche commande", "Fiche fournisseur", "Fiche produit", "Finance", "Fournisseurs", "Livraisons",
             "Marketing", "Produits", "Requêteur", "Stocks", "Suivi des modèles"}


def test_18_ecrans_de_back_office():
    assert {e.titre for e in navigation.BACK_OFFICE} == ATTENDUS
    assert len({e.cle for e in navigation.BACK_OFFICE}) == 18


def test_fichiers_et_sections():
    for e in navigation.BACK_OFFICE:
        assert (APP / e.chemin).exists(), e.cle
        assert e.section in navigation.SECTIONS


def test_fiches_cachees_de_la_barre():
    visibles = [e.titre for e in navigation.BACK_OFFICE if e.visible]
    assert visibles == ["Dashboard", "Requêteur", "Commandes", "Clients", "Marketing", "Produits", "Stocks", "Fournisseurs",
                        "Achats", "Livraisons", "Finance", "Administration", "Chaîne de nuit", "Suivi des modèles"]


def test_vue_360():
    assert [e.titre for e in navigation.VUE_360] == ["Recherche", "Alertes 360", "Voix du client", "Fiche transporteur"]
    for e in navigation.VUE_360:
        assert (APP / e.chemin).exists(), e.chemin
        assert e.section in navigation.SECTIONS


def test_les_fiches_sont_dans_la_vue_360():
    fiches = [e for e in navigation.ECRANS if e.cle.startswith("fiche_")]
    assert len(fiches) == 5 and all(e.dossier == "vue_360" and not e.visible for e in fiches)
    assert len(navigation.ECRANS) == 22
