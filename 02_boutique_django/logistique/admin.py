"""Écrans d'administration de la logistique."""
from django.contrib import admin

from .models import Livraison


@admin.register(Livraison)
class LivraisonAdmin(admin.ModelAdmin):
    list_display = ("livraison_id", "commande", "transporteur", "entrepot", "statut_livraison",
                    "date_livraison_prevue", "date_livraison_reelle", "en_retard")
    list_filter = ("statut_livraison", "transporteur", "entrepot")
    search_fields = ("livraison_id", "commande__commande_id")
    date_hierarchy = "date_livraison_prevue"
    raw_id_fields = ("commande",)
    list_select_related = ("transporteur", "entrepot")

    @admin.display(boolean=True, description="en retard")
    def en_retard(self, livraison):
        # Colonne calculée : affiche une icône oui / non dans la liste
        return livraison.est_en_retard
