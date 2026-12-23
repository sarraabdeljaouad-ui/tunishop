"""Écrans d'administration du marketing."""
from django.contrib import admin

from .models import Campagne, Coupon, DepenseMarketing


class CouponEnLigne(admin.TabularInline):
    model = Coupon
    extra = 0
    fields = ("code_coupon", "type_remise", "valeur", "date_debut", "date_fin")


@admin.register(Campagne)
class CampagneAdmin(admin.ModelAdmin):
    list_display = ("campagne_id", "nom_campagne", "canal", "objectif", "theme",
                    "date_debut", "date_fin", "budget_ht")
    list_filter = ("canal", "objectif", "theme")
    search_fields = ("campagne_id", "nom_campagne")
    date_hierarchy = "date_debut"
    inlines = [CouponEnLigne]


@admin.register(Coupon)
class CouponAdmin(admin.ModelAdmin):
    list_display = ("code_coupon", "type_remise", "valeur", "montant_min_ttc", "campagne",
                    "reserve_premiere_commande")
    list_filter = ("type_remise", "reserve_premiere_commande")
    search_fields = ("code_coupon",)


@admin.register(DepenseMarketing)
class DepenseMarketingAdmin(admin.ModelAdmin):
    list_display = ("depense_id", "campagne", "date", "depense_ht", "clics",
                    "commandes_attribuees", "ca_attribue_ttc")
    list_filter = ("canal",)
    search_fields = ("campagne__campagne_id", "campagne__nom_campagne")
    date_hierarchy = "date"
