"""Écrans d'administration des achats."""
from django.contrib import admin

from .models import CommandeFournisseur, LigneCommandeFournisseur


class LigneEnLigne(admin.TabularInline):
    model = LigneCommandeFournisseur
    extra = 0
    fields = ("produit", "quantite_commandee", "quantite_recue", "cout_unitaire_ht", "montant_ligne_ht")
    raw_id_fields = ("produit",)


@admin.register(CommandeFournisseur)
class CommandeFournisseurAdmin(admin.ModelAdmin):
    list_display = ("commande_fournisseur_id", "fournisseur", "entrepot", "date_commande",
                    "date_livraison_prevue", "date_reception", "statut", "montant_total_ht")
    list_filter = ("statut", "entrepot", "fournisseur__pays")
    search_fields = ("commande_fournisseur_id", "fournisseur__nom_fournisseur")
    date_hierarchy = "date_commande"
    list_select_related = ("fournisseur", "entrepot")
    inlines = [LigneEnLigne]
