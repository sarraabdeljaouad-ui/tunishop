from django.contrib import admin

from .models import Evenement


@admin.register(Evenement)
class EvenementAdmin(admin.ModelAdmin):
    list_display = ("horodatage", "type_evenement", "session_cle", "client", "produit", "commande", "valeur")
    list_filter = ("type_evenement",)
    search_fields = ("session_cle", "client__client_id", "produit__produit_id", "commande__commande_id")
    date_hierarchy = "horodatage"
    list_select_related = ("client", "produit", "commande")

    # Le journal est en lecture seule : un événement ne se corrige pas.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
