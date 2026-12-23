"""
Commande : python manage.py importer_livraisons

Charge les 61 793 livraisons du jeu de données TuniShop dans TuniShop_OLTP.
Prérequis : référentiel et commandes déjà importés.
Règle « on ajoute ce qui manque » (voir tunishop/outils_import.py).
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from logistique.models import Livraison
from tunishop.outils_import import (
    DOSSIER_REFERENCE, refuser_base_active, en_date, en_datetime, en_decimal, en_entier, inserer_manquants, lire_csv,
)


class Command(BaseCommand):
    help = "Importe les livraisons dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        fichier = Path(options["dossier"]) / "livraisons.csv"
        if not fichier.exists():
            raise CommandError(f"Fichier introuvable : {fichier}")

        livraisons = [
            Livraison(
                livraison_id=l["livraison_id"],
                commande_id=l["commande_id"],
                entrepot_id=l["entrepot_id"],
                transporteur_id=l["transporteur_id"],
                gouvernorat_destination_id=l["gouvernorat_destination_id"],
                date_expedition=en_datetime(l["date_expedition"]),
                date_livraison_prevue=en_date(l["date_livraison_prevue"]),
                date_livraison_reelle=en_datetime(l["date_livraison_reelle"]),
                date_dernier_evenement=en_datetime(l["date_dernier_evenement"]),
                statut_livraison=l["statut_livraison"],
                nb_tentatives=en_entier(l["nb_tentatives"]),
                poids_kg=en_decimal(l["poids_kg"]),
                cout_transport_ht=en_decimal(l["cout_transport_ht"]),
            )
            for l in lire_csv(fichier)
        ]

        with transaction.atomic():
            inseres, presents = inserer_manquants(Livraison, livraisons)

        self.stdout.write(f"Livraisons : {inseres} insérées, {presents} déjà présentes")
        self.stdout.write(self.style.SUCCESS("Import des livraisons terminé."))
