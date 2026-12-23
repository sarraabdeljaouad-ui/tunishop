"""Écrans d'administration du catalogue (fournis par Django, réglés ici)."""
from django.contrib import admin

from .models import Categorie, PrixHistorique, Produit


@admin.register(Categorie)
class CategorieAdmin(admin.ModelAdmin):
    list_display = ("categorie_id", "categorie", "sous_categorie", "taux_tva")
    search_fields = ("categorie", "sous_categorie")


class PrixHistoriqueEnLigne(admin.TabularInline):
    """Affiche l'historique des prix directement dans la fiche du produit."""
    model = PrixHistorique
    extra = 0
    fields = ("date_debut", "date_fin", "prix_catalogue_ttc", "cout_achat_unitaire_ht")


@admin.register(Produit)
class ProduitAdmin(admin.ModelAdmin):
    list_display = ("produit_id", "nom_produit", "categorie", "marque", "fournisseur",
                    "prix_catalogue_ttc_actuel", "statut_produit")
    list_filter = ("statut_produit", "categorie__categorie", "fournisseur__pays", "marque")
    search_fields = ("produit_id", "sku", "nom_produit", "marque", "fournisseur__nom_fournisseur")
    list_per_page = 50
    inlines = [PrixHistoriqueEnLigne]


@admin.register(PrixHistorique)
class PrixHistoriqueAdmin(admin.ModelAdmin):
    list_display = ("prix_id", "produit", "date_debut", "date_fin", "prix_catalogue_ttc")
    search_fields = ("produit__produit_id", "produit__nom_produit")
    date_hierarchy = "date_debut"
