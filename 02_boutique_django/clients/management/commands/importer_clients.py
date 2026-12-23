"""
Commande : python manage.py importer_clients

Charge les 16 000 clients du jeu de données TuniShop dans TuniShop_OLTP.
Le référentiel et le marketing doivent être importés avant.

Méthode par lots : update_or_create ferait 2 requêtes par client
(32 000 allers-retours avec SQL Server). Ici :
  1. on lit en une requête les identifiants déjà en base ;
  2. on insère les nouveaux clients par paquets (bulk_create) ;
  3. on compare les existants au CSV, et on ne met à jour (bulk_update)
     que ceux qui ont vraiment changé.
La commande reste relançable sans doublon. Au deuxième lancement, rien
n'a changé : aucune mise à jour n'est envoyée et la commande est rapide.
"""
import csv
from datetime import date, datetime
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from clients.models import Client
from tunishop.outils_import import DOSSIER_REFERENCE, refuser_base_active

# SQL Server accepte au plus 2 100 paramètres par requête :
# 100 clients x 19 colonnes = 1 900 paramètres, sous la limite.
TAILLE_LOT = 100

CHAMPS = [
    "type_client", "prenom", "nom", "genre", "date_naissance", "raison_sociale",
    "matricule_fiscal", "email", "telephone", "gouvernorat_id", "ville",
    "date_inscription", "canal_inscription", "campagne_acquisition_id",
    "opt_in_email", "opt_in_sms", "segment_fidelite",
]


def vers_client(ligne):
    """Transforme une ligne du CSV en objet Client (pas encore enregistré)."""
    return Client(
        client_id=ligne["client_id"],
        type_client=ligne["type_client"],
        prenom=ligne["prenom"],
        nom=ligne["nom"],
        genre=ligne["genre"],
        date_naissance=date.fromisoformat(ligne["date_naissance"]) if ligne["date_naissance"] else None,
        raison_sociale=ligne["raison_sociale"] or None,
        matricule_fiscal=ligne["matricule_fiscal"] or None,
        email=ligne["email"] or None,
        telephone=ligne["telephone"],
        gouvernorat_id=ligne["gouvernorat_id"],
        ville=ligne["ville"],
        date_inscription=datetime.fromisoformat(ligne["date_inscription"]),
        canal_inscription=ligne["canal_inscription"],
        campagne_acquisition_id=ligne["campagne_acquisition_id"] or None,
        opt_in_email=ligne["opt_in_email"] == "True",
        opt_in_sms=ligne["opt_in_sms"] == "True",
        segment_fidelite=ligne["segment_fidelite"],
    )


class Command(BaseCommand):
    help = "Importe les clients du dataset TuniShop dans TuniShop_OLTP (par lots)."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        fichier = Path(options["dossier"]) / "clients.csv"
        if not fichier.exists():
            raise CommandError(f"Fichier introuvable : {fichier}")

        with open(fichier, encoding="utf-8", newline="") as f:
            clients = [vers_client(ligne) for ligne in csv.DictReader(f)]

        # 1. Une seule requête : les clients déjà en base, avec leurs valeurs
        existants = {
            valeurs[0]: valeurs[1:]
            for valeurs in Client.objects.values_list("client_id", *CHAMPS)
        }
        nouveaux = [c for c in clients if c.client_id not in existants]
        # On ne garde que les clients dont au moins une valeur diffère du CSV.
        # bulk_update sur SQL Server est lent : inutile de réécrire 16 000
        # lignes identiques.
        a_mettre_a_jour = [
            c for c in clients
            if c.client_id in existants
            and tuple(getattr(c, champ) for champ in CHAMPS) != existants[c.client_id]
        ]
        inchanges = len(clients) - len(nouveaux) - len(a_mettre_a_jour)

        with transaction.atomic():
            # 2. Insertion par paquets
            Client.objects.bulk_create(nouveaux, batch_size=TAILLE_LOT)
            # 3. Mise à jour par paquets (le compte de connexion n'est jamais touché)
            Client.objects.bulk_update(a_mettre_a_jour, CHAMPS, batch_size=TAILLE_LOT)

        self.stdout.write(
            f"Clients : {len(nouveaux)} créés, {len(a_mettre_a_jour)} mis à jour, {inchanges} inchangés"
        )
        self.stdout.write(self.style.SUCCESS("Import des clients terminé."))
