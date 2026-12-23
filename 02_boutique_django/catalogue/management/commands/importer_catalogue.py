"""
Commande : python manage.py importer_catalogue

Charge les catégories, les produits (avec leur fournisseur) et l'historique
des prix du jeu de données TuniShop (données de référence de l'historique) dans TuniShop_OLTP.
Le référentiel doit être importé avant (importer_referentiel) : chaque
produit pointe vers un fournisseur.

La commande peut être relancée sans risque (idempotente) : une ligne
déjà présente est mise à jour, une ligne absente est créée.
"""
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from catalogue.models import Categorie, PrixHistorique, Produit
from tunishop.outils_import import DOSSIER_REFERENCE, refuser_base_active


def lire_csv(chemin):
    """Renvoie les lignes d'un CSV sous forme de dictionnaires {colonne: valeur}."""
    with open(chemin, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def en_date(texte):
    """'2023-01-01' devient une date ; une case vide devient None (NULL en base)."""
    return date.fromisoformat(texte) if texte else None


class Command(BaseCommand):
    help = "Importe les catégories, les produits et l'historique des prix dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dossier",
            default=str(DOSSIER_REFERENCE),
            help="Dossier contenant categories.csv, produits.csv et produits_prix_historique.csv",
        )

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in ("categories.csv", "produits.csv", "produits_prix_historique.csv"):
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        # transaction.atomic : tout est enregistré, ou rien du tout en cas d'erreur
        with transaction.atomic():
            # 1. Les catégories d'abord : chaque produit pointe vers une catégorie
            crees = maj = 0
            for ligne in lire_csv(dossier / "categories.csv"):
                _, cree = Categorie.objects.update_or_create(
                    categorie_id=ligne["categorie_id"],
                    defaults={
                        "categorie": ligne["categorie"],
                        "sous_categorie": ligne["sous_categorie"],
                        "taux_tva": int(ligne["taux_tva"]),
                        "taux_retour_cible": Decimal(ligne["taux_retour_cible"]),
                        "marge_brute_cible": Decimal(ligne["marge_brute_cible"]),
                    },
                )
                crees, maj = (crees + 1, maj) if cree else (crees, maj + 1)
            self.stdout.write(f"Catégories : {crees} créées, {maj} mises à jour")

            # 2. Les produits
            crees = maj = 0
            for ligne in lire_csv(dossier / "produits.csv"):
                _, cree = Produit.objects.update_or_create(
                    produit_id=ligne["produit_id"],
                    defaults={
                        "sku": ligne["sku"],
                        "nom_produit": ligne["nom_produit"],
                        "categorie_id": ligne["categorie_id"],
                        "marque": ligne["marque"],
                        "fournisseur_id": ligne["fournisseur_id"],
                        "prix_catalogue_ttc_actuel": Decimal(ligne["prix_catalogue_ttc_actuel"]),
                        "cout_achat_unitaire_ht_actuel": Decimal(ligne["cout_achat_unitaire_ht_actuel"]),
                        "taux_tva": int(ligne["taux_tva"]),
                        "poids_kg": Decimal(ligne["poids_kg"]),
                        "date_lancement": en_date(ligne["date_lancement"]),
                        "date_arret": en_date(ligne["date_arret"]),
                        "statut_produit": ligne["statut_produit"],
                    },
                )
                crees, maj = (crees + 1, maj) if cree else (crees, maj + 1)
            self.stdout.write(f"Produits : {crees} créés, {maj} mis à jour")

            # 3. L'historique des prix : chaque période pointe vers un produit
            crees = maj = 0
            for ligne in lire_csv(dossier / "produits_prix_historique.csv"):
                _, cree = PrixHistorique.objects.update_or_create(
                    prix_id=ligne["prix_id"],
                    defaults={
                        "produit_id": ligne["produit_id"],
                        "date_debut": en_date(ligne["date_debut"]),
                        "date_fin": en_date(ligne["date_fin"]),
                        "prix_catalogue_ttc": Decimal(ligne["prix_catalogue_ttc"]),
                        "cout_achat_unitaire_ht": Decimal(ligne["cout_achat_unitaire_ht"]),
                        "est_prix_actuel": ligne["est_prix_actuel"] == "True",
                    },
                )
                crees, maj = (crees + 1, maj) if cree else (crees, maj + 1)
            self.stdout.write(f"Historique des prix : {crees} créés, {maj} mis à jour")

        self.stdout.write(self.style.SUCCESS("Import du catalogue terminé."))
