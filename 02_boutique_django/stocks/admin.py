"""Écrans d'administration des stocks."""
from django.contrib import admin

from .models import InventaireMensuel, MouvementStock


@admin.register(MouvementStock)
class MouvementStockAdmin(admin.ModelAdmin):
    list_display = ("mouvement_id", "date_mouvement", "produit", "entrepot", "type_mouvement",
                    "quantite", "reference_id")
    list_filter = ("type_mouvement", "entrepot")
    search_fields = ("mouvement_id", "produit__produit_id", "reference_id")
    date_hierarchy = "date_mouvement"
    raw_id_fields = ("produit",)
    list_select_related = ("produit", "entrepot")


@admin.register(InventaireMensuel)
class InventaireMensuelAdmin(admin.ModelAdmin):
    list_display = ("inventaire_id", "date_inventaire", "produit", "entrepot", "stock_fin_mois",
                    "quantite_en_commande", "valeur_stock_ht")
    list_filter = ("entrepot", "date_inventaire")
    search_fields = ("inventaire_id", "produit__produit_id", "produit__nom_produit")
    raw_id_fields = ("produit",)
    list_select_related = ("produit", "entrepot")
