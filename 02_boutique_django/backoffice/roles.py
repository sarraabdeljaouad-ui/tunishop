"""Les 8 rôles du back-office et leurs droits."""

ROLES = {
    "Direction": [],                                             # tous les écrans, en lecture
    "Ventes et marketing": ["agir_ventes", "agir_marketing"],
    "Catalogue et stocks": ["agir_catalogue", "agir_stocks"],
    "Achats": ["agir_achats"],
    "Logistique": ["agir_logistique", "agir_ventes"],
    "Finance": ["agir_finance"],
    "Analyste": [],                                              # tous les écrans, en lecture ; l'éditeur SQL lui sera réservé
    "Administrateur": ["agir_ventes", "agir_logistique", "agir_achats", "agir_stocks", "agir_catalogue",
                       "agir_marketing", "agir_finance", "administrer"],
}

# Tout rôle voit le journal
DROIT_LECTURE = "view_journalaction"
