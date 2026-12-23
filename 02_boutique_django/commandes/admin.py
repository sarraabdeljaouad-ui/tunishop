"""Écrans d'administration des commandes."""
from django.contrib import admin

from .models import Commande, LigneCommande, Paiement


class LigneEnLigne(admin.TabularInline):
    model = LigneCommande
    extra = 0
    fields = ("num_ligne", "produit", "quantite", "prix_unitaire_ttc", "montant_ligne_ttc")
    raw_id_fields = ("produit",)


class PaiementEnLigne(admin.TabularInline):
    model = Paiement
    extra = 0
    fields = ("num_tentative", "mode_paiement", "montant_ttc", "statut_paiement", "code_erreur", "date_paiement")


@admin.register(Commande)
class CommandeAdmin(admin.ModelAdmin):
    list_display = ("commande_id", "client", "date_commande", "canal", "statut_commande",
                    "nb_articles", "montant_total_ttc")
    list_filter = ("statut_commande", "canal", "mode_paiement", "appareil")
    search_fields = ("commande_id", "client__client_id", "client__nom")
    date_hierarchy = "date_commande"
    list_per_page = 50
    # Champs à recherche (des milliers de clients et campagnes) au lieu de listes déroulantes
    raw_id_fields = ("client", "campagne", "coupon")
    # Les clés étrangères affichées dans la liste sont chargées en une requête (pas une par ligne)
    list_select_related = ("client",)
    inlines = [LigneEnLigne, PaiementEnLigne]


@admin.register(Paiement)
class PaiementAdmin(admin.ModelAdmin):
    list_display = ("paiement_id", "commande", "num_tentative", "mode_paiement",
                    "statut_paiement", "montant_ttc", "date_paiement")
    list_filter = ("statut_paiement", "mode_paiement", "prestataire")
    search_fields = ("paiement_id", "commande__commande_id", "reference_transaction")
    raw_id_fields = ("commande",)
