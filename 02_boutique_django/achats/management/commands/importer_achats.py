"""
Commande : python manage.py importer_achats

Charge les commandes fournisseurs (10 370) et leurs lignes (11 793) du
jeu de données TuniShop dans TuniShop_OLTP. Prérequis : référentiel et catalogue.
Règle « on ajoute ce qui manque » (voir tunishop/outils_import.py).
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from achats.models import CommandeFournisseur, LigneCommandeFournisseur
from tunishop.outils_import import (
    DOSSIER_REFERENCE, refuser_base_active, en_date, en_datetime, en_decimal, en_entier, inserer_manquants, lire_csv,
)


class Command(BaseCommand):
    help = "Importe les commandes fournisseurs et leurs lignes dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in ("commandes_fournisseurs.csv", "lignes_commande_fournisseur.csv"):
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        commandes = [
            CommandeFournisseur(
                commande_fournisseur_id=c["commande_fournisseur_id"],
                fournisseur_id=c["fournisseur_id"],
                entrepot_id=c["entrepot_id"],
                date_commande=en_datetime(c["date_commande"]),
                date_livraison_prevue=en_date(c["date_livraison_prevue"]),
                date_reception=en_datetime(c["date_reception"]),
                statut=c["statut"],
                montant_total_ht=en_decimal(c["montant_total_ht"]),
            )
            for c in lire_csv(dossier / "commandes_fournisseurs.csv")
        ]
        lignes = [
            LigneCommandeFournisseur(
                ligne_cf_id=l["ligne_cf_id"],
                commande_fournisseur_id=l["commande_fournisseur_id"],
                produit_id=l["produit_id"],
                quantite_commandee=int(l["quantite_commandee"]),
                quantite_recue=en_entier(l["quantite_recue"]),
                cout_unitaire_ht=en_decimal(l["cout_unitaire_ht"]),
                montant_ligne_ht=en_decimal(l["montant_ligne_ht"]),
            )
            for l in lire_csv(dossier / "lignes_commande_fournisseur.csv")
        ]

        with transaction.atomic():
            c_ins, c_pre = inserer_manquants(CommandeFournisseur, commandes)
            l_ins, l_pre = inserer_manquants(LigneCommandeFournisseur, lignes)

        self.stdout.write(f"Commandes fournisseurs : {c_ins} insérées, {c_pre} déjà présentes")
        self.stdout.write(f"Lignes de commande fournisseur : {l_ins} insérées, {l_pre} déjà présentes")
        self.stdout.write(self.style.SUCCESS("Import des achats terminé."))
