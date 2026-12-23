"""
Commande : python manage.py importer_sav

Charge les remboursements (8 815) et les avis clients (9 314) du jeu de données
TuniShop dans TuniShop_OLTP. Prérequis : commandes, catalogue et clients.
Règle « on ajoute ce qui manque » (voir tunishop/outils_import.py).
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from sav.models import Avis, Remboursement
from tunishop.outils_import import (
    DOSSIER_REFERENCE, refuser_base_active, en_booleen, en_datetime, en_decimal, en_entier, inserer_manquants,
    lire_csv, ou_none,
)


class Command(BaseCommand):
    help = "Importe les remboursements et les avis clients dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in ("remboursements.csv", "avis_clients.csv"):
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        remboursements = [
            Remboursement(
                remboursement_id=r["remboursement_id"],
                commande_id=r["commande_id"],
                ligne_id=ou_none(r["ligne_id"]),
                type_remboursement=r["type_remboursement"],
                motif=r["motif"],
                quantite=en_entier(r["quantite"]),
                montant_rembourse_ttc=en_decimal(r["montant_rembourse_ttc"]),
                montant_demande_ttc=en_decimal(r["montant_demande_ttc"]),
                date_demande=en_datetime(r["date_demande"]),
                date_reception_retour=en_datetime(r["date_reception_retour"]),
                date_remboursement=en_datetime(r["date_remboursement"]),
                mode_remboursement=r["mode_remboursement"],
                statut=r["statut"],
                etat_article=ou_none(r["etat_article"]),
            )
            for r in lire_csv(dossier / "remboursements.csv")
        ]
        avis = [
            Avis(
                avis_id=a["avis_id"],
                commande_id=a["commande_id"],
                ligne_id=a["ligne_id"],
                produit_id=a["produit_id"],
                client_id=a["client_id"],
                date_avis=en_datetime(a["date_avis"]),
                note=int(a["note"]),
                commentaire=ou_none(a["commentaire"]),
                achat_verifie=en_booleen(a["achat_verifie"]),
            )
            for a in lire_csv(dossier / "avis_clients.csv")
        ]

        with transaction.atomic():
            r_ins, r_pre = inserer_manquants(Remboursement, remboursements)
            a_ins, a_pre = inserer_manquants(Avis, avis)

        self.stdout.write(f"Remboursements : {r_ins} insérés, {r_pre} déjà présents")
        self.stdout.write(f"Avis : {a_ins} insérés, {a_pre} déjà présents")
        self.stdout.write(self.style.SUCCESS("Import du SAV terminé."))
