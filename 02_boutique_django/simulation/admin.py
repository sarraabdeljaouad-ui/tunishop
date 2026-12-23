from django.contrib import admin

from .models import Execution, Jour


class JourEnLigne(admin.TabularInline):
    model = Jour
    extra = 0
    can_delete = False
    readonly_fields = ["jour", "facteur", "periode", "tags", "cible_commandes", "sessions"]


@admin.register(Execution)
class ExecutionAdmin(admin.ModelAdmin):
    list_display = ["execution_id", "du", "au", "graine", "base", "statut", "sessions", "lancee_le"]
    inlines = [JourEnLigne]
