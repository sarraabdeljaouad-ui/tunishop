"""Écrans d'administration du service après-vente."""
from django.contrib import admin

from .models import Avis, DemandeClient, Remboursement


@admin.register(Remboursement)
class RemboursementAdmin(admin.ModelAdmin):
    list_display = ("remboursement_id", "commande", "type_remboursement", "motif", "statut",
                    "montant_demande_ttc", "montant_rembourse_ttc", "date_demande")
    list_filter = ("type_remboursement", "statut", "motif", "mode_remboursement")
    search_fields = ("remboursement_id", "commande__commande_id")
    date_hierarchy = "date_demande"
    raw_id_fields = ("commande", "ligne")


@admin.register(Avis)
class AvisAdmin(admin.ModelAdmin):
    list_display = ("avis_id", "produit", "client", "note", "date_avis", "commentaire")
    list_filter = ("note", "produit__categorie__categorie")
    search_fields = ("avis_id", "produit__nom_produit", "commentaire")
    date_hierarchy = "date_avis"
    raw_id_fields = ("commande", "ligne", "produit", "client")
    list_select_related = ("produit", "client")


@admin.register(DemandeClient)
class DemandeClientAdmin(admin.ModelAdmin):
    """Lecture seule : les réponses passent par le back-office et son journal."""
    list_display = ("demande_id", "commande", "client", "motif", "statut", "date_demande", "date_reponse")
    list_filter = ("statut", "motif")
    search_fields = ("demande_id", "commande__commande_id", "client__client_id")
    date_hierarchy = "date_demande"
    raw_id_fields = ("commande", "client")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
