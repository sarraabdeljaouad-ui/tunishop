from django.contrib import admin

from .models import CompteurIdentifiant


@admin.register(CompteurIdentifiant)
class CompteurIdentifiantAdmin(admin.ModelAdmin):
    list_display = ("prefixe", "table_cible", "dernier_numero", "largeur")

    # Un compteur se lit, il ne se modifie pas à la main : risque de doublon.
    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
