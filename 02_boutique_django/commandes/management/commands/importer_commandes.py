"""
Commande : python manage.py importer_commandes

Charge les commandes, leurs lignes et les paiements du jeu de données TuniShop
dans TuniShop_OLTP (environ 246 700 lignes).
Prérequis : référentiel, catalogue, marketing et clients déjà importés.

Règle « on ajoute ce qui manque » (voir tunishop/outils_import.py) :
l'historique ne change pas, les lignes déjà présentes sont laissées
telles quelles. Relançable sans doublon.
"""
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from commandes.models import Commande, LigneCommande, Paiement
from tunishop.outils_import import (
    DOSSIER_REFERENCE, refuser_base_active, en_booleen, en_date, en_datetime, en_decimal, en_entier,
    inserer_manquants, lire_csv, ou_none,
)

FICHIERS = ("commandes.csv", "lignes_commande.csv", "paiements.csv")


class Command(BaseCommand):
    help = "Importe les commandes, les lignes de commande et les paiements dans TuniShop_OLTP."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def bilan(self, nom, resultat):
        inseres, presents = resultat
        self.stdout.write(f"{nom} : {inseres} insérés, {presents} déjà présents")

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = Path(options["dossier"])
        for nom in FICHIERS:
            if not (dossier / nom).exists():
                raise CommandError(f"Fichier introuvable : {dossier / nom}")

        self.stdout.write("Lecture des fichiers...")
        commandes = [
            Commande(
                commande_id=c["commande_id"],
                client_id=c["client_id"],
                date_commande=en_datetime(c["date_commande"]),
                canal=c["canal"],
                appareil=c["appareil"],
                gouvernorat_livraison_id=c["gouvernorat_livraison_id"],
                ville_livraison=c["ville_livraison"],
                entrepot_id=ou_none(c["entrepot_id"]),
                campagne_id=ou_none(c["campagne_id"]),
                coupon_id=ou_none(c["code_coupon"]),
                mode_paiement=c["mode_paiement"],
                nb_lignes=int(c["nb_lignes"]),
                nb_articles=int(c["nb_articles"]),
                sous_total_ttc=en_decimal(c["sous_total_ttc"]),
                remise_coupon_ttc=en_decimal(c["remise_coupon_ttc"]),
                frais_livraison_ttc=en_decimal(c["frais_livraison_ttc"]),
                montant_total_ttc=en_decimal(c["montant_total_ttc"]),
                statut_commande=c["statut_commande"],
                motif_annulation=ou_none(c["motif_annulation"]),
                date_annulation=en_datetime(c["date_annulation"]),
                est_premiere_commande=en_booleen(c["est_premiere_commande"]),
            )
            for c in lire_csv(dossier / "commandes.csv")
        ]
        lignes = [
            LigneCommande(
                ligne_id=l["ligne_id"],
                commande_id=l["commande_id"],
                num_ligne=int(l["num_ligne"]),
                produit_id=l["produit_id"],
                quantite=int(l["quantite"]),
                prix_catalogue_ttc=en_decimal(l["prix_catalogue_ttc"]),
                remise_promo_unitaire_ttc=en_decimal(l["remise_promo_unitaire_ttc"]),
                prix_unitaire_ttc=en_decimal(l["prix_unitaire_ttc"]),
                taux_tva=int(l["taux_tva"]),
                montant_ligne_ttc=en_decimal(l["montant_ligne_ttc"]),
                montant_ligne_ht=en_decimal(l["montant_ligne_ht"]),
                montant_tva=en_decimal(l["montant_tva"]),
                cout_achat_unitaire_ht=en_decimal(l["cout_achat_unitaire_ht"]),
            )
            for l in lire_csv(dossier / "lignes_commande.csv")
        ]
        paiements = [
            Paiement(
                paiement_id=p["paiement_id"],
                commande_id=p["commande_id"],
                num_tentative=en_entier(p["num_tentative"]),
                mode_paiement=p["mode_paiement"],
                montant_ttc=en_decimal(p["montant_ttc"]),
                statut_paiement=p["statut_paiement"],
                code_erreur=ou_none(p["code_erreur"]),
                date_paiement=en_datetime(p["date_paiement"]),
                prestataire=p["prestataire"],
                reference_transaction=p["reference_transaction"],
                date_reversement=en_date(p["date_reversement"]),
            )
            for p in lire_csv(dossier / "paiements.csv")
        ]

        # Une seule transaction : en cas d'erreur, rien n'est enregistré
        with transaction.atomic():
            self.bilan("Commandes", inserer_manquants(Commande, commandes))
            self.bilan("Lignes de commande", inserer_manquants(LigneCommande, lignes))
            self.bilan("Paiements", inserer_manquants(Paiement, paiements))

        self.stdout.write(self.style.SUCCESS("Import des commandes terminé."))
