"""
Commande : python manage.py importer_referentiel

Charge les gouvernorats, entrepôts, transporteurs et fournisseurs du jeu de données
TuniShop (données de référence de l'historique) dans TuniShop_OLTP.
Relançable sans doublon (update_or_create).
"""
import csv
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from referentiel.models import Entrepot, Fournisseur, Gouvernorat, Transporteur
from tunishop.outils_import import DOSSIER_REFERENCE, refuser_base_active

FICHIERS = ("ref_gouvernorats.csv", "entrepots.csv", "transporteurs.csv", "fournisseurs.csv")


def lire_csv(chemin):
    with open(chemin, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


class Command(BaseCommand):
    help = "Importe le référentiel (gouvernorats, entrepôts, transporteurs, fournisseurs) dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def compter(self, nom, resultats):
        crees = sum(1 for cree in resultats if cree)
        self.stdout.write(f"{nom} : {crees} créés, {len(resultats) - crees} mis à jour")

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in FICHIERS:
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        gouvernorats = lire_csv(dossier / "ref_gouvernorats.csv")

        with transaction.atomic():
            # 1. Gouvernorats SANS leur entrepôt : les entrepôts n'existent pas encore
            resultats = []
            for g in gouvernorats:
                _, cree = Gouvernorat.objects.update_or_create(
                    gouvernorat_id=g["gouvernorat_id"],
                    defaults={
                        "gouvernorat": g["gouvernorat"],
                        "region": g["region"],
                        "zone_livraison": g["zone_livraison"],
                    },
                )
                resultats.append(cree)
            self.compter("Gouvernorats", resultats)

            # 2. Entrepôts : leur gouvernorat existe maintenant
            resultats = []
            for e in lire_csv(dossier / "entrepots.csv"):
                _, cree = Entrepot.objects.update_or_create(
                    entrepot_id=e["entrepot_id"],
                    defaults={
                        "nom_entrepot": e["nom_entrepot"],
                        "ville": e["ville"],
                        "gouvernorat_id": e["gouvernorat_id"],
                        "date_ouverture": date.fromisoformat(e["date_ouverture"]),
                        "surface_m2": int(e["surface_m2"]),
                    },
                )
                resultats.append(cree)
            self.compter("Entrepôts", resultats)

            # 3. On revient sur les gouvernorats pour renseigner leur entrepôt
            for g in gouvernorats:
                Gouvernorat.objects.filter(gouvernorat_id=g["gouvernorat_id"]).update(
                    entrepot_rattachement_id=g["entrepot_rattachement_id"]
                )
            self.stdout.write("Gouvernorats : rattachement aux entrepôts renseigné")

            # 4. Transporteurs
            resultats = []
            for t in lire_csv(dossier / "transporteurs.csv"):
                _, cree = Transporteur.objects.update_or_create(
                    transporteur_id=t["transporteur_id"],
                    defaults={
                        "nom_transporteur": t["nom_transporteur"],
                        "couverture": t["couverture"],
                        "cout_base_ht": Decimal(t["cout_base_ht"]),
                        "ecart_delai_moyen_j": Decimal(t["ecart_delai_moyen_j"]),
                        "date_debut_contrat": date.fromisoformat(t["date_debut_contrat"]),
                    },
                )
                resultats.append(cree)
            self.compter("Transporteurs", resultats)

            # 5. Fournisseurs
            resultats = []
            for f in lire_csv(dossier / "fournisseurs.csv"):
                _, cree = Fournisseur.objects.update_or_create(
                    fournisseur_id=f["fournisseur_id"],
                    defaults={
                        "nom_fournisseur": f["nom_fournisseur"],
                        "pays": f["pays"],
                        "delai_appro_moyen_j": int(f["delai_appro_moyen_j"]),
                        "conditions_paiement": f["conditions_paiement"],
                        "fiabilite_livraison": Decimal(f["fiabilite_livraison"]),
                        "email_contact": f["email_contact"],
                    },
                )
                resultats.append(cree)
            self.compter("Fournisseurs", resultats)

        self.stdout.write(self.style.SUCCESS("Import du référentiel terminé."))
