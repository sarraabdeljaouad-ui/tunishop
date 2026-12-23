"""
Commande : python manage.py initialiser_compteurs

Place chaque compteur sur le plus grand identifiant déjà en base.
À lancer après importer_historique. Relançable : un compteur ne recule
jamais, même si on relance la commande après de nouvelles commandes.
"""
from django.apps import apps
from django.core.management.base import BaseCommand
from django.db.models import Max

from boutique.identifiants import FORMATS
from boutique.models import CompteurIdentifiant


class Command(BaseCommand):
    help = "Initialise les compteurs d'identifiants à partir des données en base."

    def handle(self, *args, **options):
        for prefixe, (app_label, nom_modele, largeur) in FORMATS.items():
            modele = apps.get_model(app_label, nom_modele)
            cle = modele._meta.pk.attname
            plus_grand = modele.objects.aggregate(m=Max(cle))["m"]
            numero_base = int(plus_grand[len(prefixe):]) if plus_grand else 0

            compteur, cree = CompteurIdentifiant.objects.get_or_create(
                prefixe=prefixe,
                defaults={"dernier_numero": numero_base, "largeur": largeur,
                          "table_cible": modele._meta.db_table},
            )
            if not cree and numero_base > compteur.dernier_numero:
                compteur.dernier_numero = numero_base
                compteur.save(update_fields=["dernier_numero"])
            prochain = f"{prefixe}{compteur.dernier_numero + 1:0{largeur}d}"
            self.stdout.write(f"{prefixe} : dernier en base {plus_grand}, prochain {prochain}")
        self.stdout.write(self.style.SUCCESS("Compteurs prêts."))
