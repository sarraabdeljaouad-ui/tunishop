"""
Commande : python manage.py importer_marketing

Charge les campagnes, les coupons et les dépenses quotidiennes du jeu de données
TuniShop dans TuniShop_OLTP. Le catalogue doit être importé avant
(une campagne peut cibler une catégorie). Relançable sans doublon.
"""
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from marketing.models import Campagne, Coupon, DepenseMarketing
from tunishop.outils_import import DOSSIER_REFERENCE, refuser_base_active

FICHIERS = ("campagnes_marketing.csv", "coupons.csv", "marketing_depenses_quotidiennes.csv")


def lire_csv(chemin):
    with open(chemin, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def en_date(texte):
    return date.fromisoformat(texte) if texte else None


def en_decimal(texte):
    """Case vide = None (NULL en base), sinon un nombre décimal exact."""
    return Decimal(texte) if texte else None


def ou_none(texte):
    """Une clé étrangère vide devient None."""
    return texte or None


class Command(BaseCommand):
    help = "Importe les campagnes, les coupons et les dépenses marketing dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def bilan(self, nom, resultats):
        crees = sum(resultats)
        self.stdout.write(f"{nom} : {crees} créés, {len(resultats) - crees} mis à jour")

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in FICHIERS:
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        with transaction.atomic():
            # 1. Campagnes (la colonne code_coupon du fichier n'est pas reprise)
            resultats = []
            for c in lire_csv(dossier / "campagnes_marketing.csv"):
                _, cree = Campagne.objects.update_or_create(
                    campagne_id=c["campagne_id"],
                    defaults={
                        "nom_campagne": c["nom_campagne"],
                        "canal": c["canal"],
                        "objectif": c["objectif"],
                        "theme": c["theme"],
                        "categorie_ciblee_id": ou_none(c["categorie_ciblee_id"]),
                        "date_debut": en_date(c["date_debut"]),
                        "date_fin": en_date(c["date_fin"]),
                        "budget_ht": Decimal(c["budget_ht"]),
                    },
                )
                resultats.append(cree)
            self.bilan("Campagnes", resultats)

            # 2. Coupons : leur campagne existe maintenant
            resultats = []
            for c in lire_csv(dossier / "coupons.csv"):
                _, cree = Coupon.objects.update_or_create(
                    code_coupon=c["code_coupon"],
                    defaults={
                        "type_remise": c["type_remise"],
                        "valeur": Decimal(c["valeur"]),
                        "montant_min_ttc": Decimal(c["montant_min_ttc"]),
                        "plafond_remise_ttc": en_decimal(c["plafond_remise_ttc"]),
                        "date_debut": en_date(c["date_debut"]),
                        "date_fin": en_date(c["date_fin"]),
                        "campagne_id": ou_none(c["campagne_id"]),
                        "reserve_premiere_commande": c["reserve_premiere_commande"] == "True",
                    },
                )
                resultats.append(cree)
            self.bilan("Coupons", resultats)

            # 3. Dépenses quotidiennes
            resultats = []
            for d in lire_csv(dossier / "marketing_depenses_quotidiennes.csv"):
                _, cree = DepenseMarketing.objects.update_or_create(
                    depense_id=d["depense_id"],
                    defaults={
                        "campagne_id": d["campagne_id"],
                        "date": en_date(d["date"]),
                        "canal": d["canal"],
                        "depense_ht": Decimal(d["depense_ht"]),
                        "impressions": int(d["impressions"]),
                        "clics": int(d["clics"]),
                        "commandes_attribuees": int(d["commandes_attribuees"]),
                        "nouveaux_clients_attribues": int(d["nouveaux_clients_attribues"]),
                        "ca_attribue_ttc": Decimal(d["ca_attribue_ttc"]),
                    },
                )
                resultats.append(cree)
            self.bilan("Dépenses marketing", resultats)

        self.stdout.write(self.style.SUCCESS("Import du marketing terminé."))
