"""Écrans d'administration du référentiel."""
from django.contrib import admin

from .models import Entrepot, Fournisseur, Gouvernorat, Transporteur


@admin.register(Gouvernorat)
class GouvernoratAdmin(admin.ModelAdmin):
    list_display = ("gouvernorat_id", "gouvernorat", "region", "entrepot_rattachement", "zone_livraison")
    list_filter = ("region", "zone_livraison", "entrepot_rattachement")
    search_fields = ("gouvernorat",)


@admin.register(Entrepot)
class EntrepotAdmin(admin.ModelAdmin):
    list_display = ("entrepot_id", "nom_entrepot", "ville", "gouvernorat", "date_ouverture", "surface_m2")


@admin.register(Transporteur)
class TransporteurAdmin(admin.ModelAdmin):
    list_display = ("transporteur_id", "nom_transporteur", "couverture", "cout_base_ht", "ecart_delai_moyen_j")


@admin.register(Fournisseur)
class FournisseurAdmin(admin.ModelAdmin):
    list_display = ("fournisseur_id", "nom_fournisseur", "pays", "delai_appro_moyen_j", "fiabilite_livraison")
    list_filter = ("pays", "conditions_paiement")
    search_fields = ("fournisseur_id", "nom_fournisseur")
