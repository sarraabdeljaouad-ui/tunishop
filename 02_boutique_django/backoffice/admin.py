from django.contrib import admin

from .models import JournalAction


@admin.register(JournalAction)
class JournalActionAdmin(admin.ModelAdmin):
    list_display = ("horodatage", "nom_utilisateur", "action", "objet_type", "objet_id", "statut", "base")
    list_filter = ("statut", "action", "base")
    search_fields = ("objet_id", "nom_utilisateur", "resume")

    def has_change_permission(self, request, obj=None):      # un journal ne se modifie pas
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


from .models import ClotureMois  # noqa: E402


@admin.register(ClotureMois)
class ClotureMoisAdmin(admin.ModelAdmin):
    list_display = ("mois", "cloture_le", "nom_utilisateur", "base", "photo_stock_prise")

    def has_change_permission(self, request, obj=None):      # un mois clos ne se rouvre pas
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False
