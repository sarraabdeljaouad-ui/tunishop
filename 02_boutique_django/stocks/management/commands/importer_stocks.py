"""
Commande : python manage.py importer_stocks

Charge les mouvements de stock (140 184) et les inventaires mensuels (56 562)
du jeu de données TuniShop dans TuniShop_OLTP. Prérequis : référentiel et catalogue.
Règle « on ajoute ce qui manque » (voir tunishop/outils_import.py).
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from stocks.models import InventaireMensuel, MouvementStock
from tunishop.outils_import import (
    DOSSIER_REFERENCE, refuser_base_active, en_date, en_datetime, en_decimal, inserer_manquants, lire_csv,
)


class Command(BaseCommand):
    help = "Importe les mouvements de stock et les inventaires mensuels dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in ("mouvements_stock.csv", "stocks_mensuels.csv"):
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        mouvements = [
            MouvementStock(
                mouvement_id=m["mouvement_id"],
                date_mouvement=en_datetime(m["date_mouvement"]),
                produit_id=m["produit_id"],
                entrepot_id=m["entrepot_id"],
                type_mouvement=m["type_mouvement"],
                quantite=int(m["quantite"]),
                reference_id=m["reference_id"],
                cout_unitaire_ht=en_decimal(m["cout_unitaire_ht"]),
            )
            for m in lire_csv(dossier / "mouvements_stock.csv")
        ]
        inventaires = [
            InventaireMensuel(
                inventaire_id=i["inventaire_id"],
                date_inventaire=en_date(i["date_inventaire"]),
                produit_id=i["produit_id"],
                entrepot_id=i["entrepot_id"],
                stock_fin_mois=int(i["stock_fin_mois"]),
                quantite_en_commande=int(i["quantite_en_commande"]),
                cout_unitaire_ht=en_decimal(i["cout_unitaire_ht"]),
                valeur_stock_ht=en_decimal(i["valeur_stock_ht"]),
            )
            for i in lire_csv(dossier / "stocks_mensuels.csv")
        ]

        with transaction.atomic():
            m_ins, m_pre = inserer_manquants(MouvementStock, mouvements)
            i_ins, i_pre = inserer_manquants(InventaireMensuel, inventaires)

        self.stdout.write(f"Mouvements de stock : {m_ins} insérés, {m_pre} déjà présents")
        self.stdout.write(f"Inventaires mensuels : {i_ins} insérés, {i_pre} déjà présents")
        self.stdout.write(self.style.SUCCESS("Import des stocks terminé."))
