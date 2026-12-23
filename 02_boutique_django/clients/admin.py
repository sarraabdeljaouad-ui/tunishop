"""Écrans d'administration des clients."""
from django.contrib import admin

from .models import Client


@admin.register(Client)
class ClientAdmin(admin.ModelAdmin):
    list_display = ("client_id", "prenom", "nom", "type_client", "gouvernorat",
                    "segment_fidelite", "date_inscription")
    list_filter = ("type_client", "segment_fidelite", "canal_inscription", "gouvernorat__region")
    search_fields = ("client_id", "nom", "prenom", "raison_sociale", "email", "telephone")
    date_hierarchy = "date_inscription"
    list_per_page = 50
    # 16 000 clients : un champ de recherche au lieu d'une liste déroulante géante
    raw_id_fields = ("compte", "campagne_acquisition")
