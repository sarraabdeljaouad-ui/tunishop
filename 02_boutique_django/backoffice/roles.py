"""Les 7 rôles du back-office (maquette « Administration ») et leurs droits."""

ROLES = {
    "Direction": [],                                             # tous les écrans, en lecture
    "Ventes et marketing": ["agir_ventes", "agir_marketing"],
    "Catalogue et stocks": ["agir_catalogue", "agir_stocks"],
    "Achats": ["agir_achats"],
    "Logistique": ["agir_logistique", "agir_ventes"],
    "Finance": ["agir_finance"],
    "Administrateur": ["agir_ventes", "agir_logistique", "agir_achats", "agir_stocks", "agir_catalogue",
                       "agir_marketing", "agir_finance", "administrer"],
}

# Tout rôle voit le journal
DROIT_LECTURE = "view_journalaction"
