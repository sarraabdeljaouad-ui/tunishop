"""
Commande : python manage.py importer_historique

Importe tout l'historique TuniShop (2023 à 2025) dans TuniShop_OLTP,
en enchaînant les 9 commandes d'import dans l'ordre des dépendances :
une table n'est chargée qu'après les tables qu'elle référence.

La commande est relançable : chaque import applique déjà sa règle
(mise à jour pour les petites tables, « on ajoute ce qui manque » pour
les grandes). À la fin, elle compte les 21 tables et compare au
volume attendu du jeu de données de référence.
"""
import time

from django.apps import apps
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

from tunishop.outils_import import DOSSIER_REFERENCE, refuser_base_active

# Ordre des imports : chaque étape ne dépend que des étapes au-dessus.
ORDRE_IMPORTS = [
    ("importer_referentiel", "gouvernorats, entrepôts, transporteurs, fournisseurs"),
    ("importer_catalogue", "catégories, produits, historique des prix"),
    ("importer_marketing", "campagnes, coupons, dépenses"),
    ("importer_clients", "clients"),
    ("importer_commandes", "commandes, lignes, paiements"),
    ("importer_livraisons", "livraisons"),
    ("importer_sav", "remboursements, avis"),
    ("importer_stocks", "mouvements, inventaires mensuels"),
    ("importer_achats", "commandes et lignes fournisseurs"),
]

# Volume attendu par table : nombre de lignes des CSV de donnees_reference.
VOLUMES_ATTENDUS = [
    ("referentiel", "Gouvernorat", 24),
    ("referentiel", "Entrepot", 3),
    ("referentiel", "Transporteur", 4),
    ("referentiel", "Fournisseur", 40),
    ("catalogue", "Categorie", 19),
    ("catalogue", "Produit", 596),
    ("catalogue", "PrixHistorique", 1601),
    ("marketing", "Campagne", 152),
    ("marketing", "Coupon", 68),
    ("marketing", "DepenseMarketing", 3427),
    ("clients", "Client", 16000),
    ("commandes", "Commande", 66268),
    ("commandes", "LigneCommande", 115903),
    ("commandes", "Paiement", 64493),
    ("logistique", "Livraison", 61793),
    ("sav", "Remboursement", 8815),
    ("sav", "Avis", 9314),
    ("stocks", "MouvementStock", 140184),
    ("stocks", "InventaireMensuel", 56562),
    ("achats", "CommandeFournisseur", 10370),
    ("achats", "LigneCommandeFournisseur", 11793),
]


class Command(BaseCommand):
    help = "Importe tout l'historique TuniShop dans TuniShop_OLTP, dans le bon ordre, puis contrôle les volumes."

    def add_arguments(self, parser):
        parser.add_argument("--dossier", default=str(DOSSIER_REFERENCE))

    def handle(self, *args, **options):
        refuser_base_active(self.stdout.write)
        dossier = options["dossier"]
        debut_total = time.perf_counter()

        # 1. Les 9 imports, dans l'ordre
        for numero, (commande, contenu) in enumerate(ORDRE_IMPORTS, start=1):
            self.stdout.write(self.style.MIGRATE_HEADING(
                f"[{numero}/{len(ORDRE_IMPORTS)}] {commande} : {contenu}"
            ))
            debut = time.perf_counter()
            # Si un import échoue, call_command lève l'erreur et tout s'arrête :
            # on ne charge jamais une table dont les dépendances sont incomplètes.
            call_command(commande, dossier=dossier, stdout=self.stdout, stderr=self.stderr)
            self.stdout.write(f"    durée : {time.perf_counter() - debut:.1f} s")

        # 2. Contrôle des volumes des 21 tables
        self.stdout.write(self.style.MIGRATE_HEADING("Contrôle des volumes"))
        total, ecarts = 0, 0
        for app_label, nom_modele, attendu in VOLUMES_ATTENDUS:
            modele = apps.get_model(app_label, nom_modele)
            reel = modele.objects.count()
            total += reel
            statut = "OK" if reel == attendu else "ÉCART"
            if reel != attendu:
                ecarts += 1
            self.stdout.write(f"    {modele._meta.db_table:<28} {reel:>8} / {attendu:>8}  {statut}")

        attendu_total = sum(v for _, _, v in VOLUMES_ATTENDUS)
        self.stdout.write(f"    {'TOTAL':<28} {total:>8} / {attendu_total:>8}")
        self.stdout.write(f"Durée totale : {time.perf_counter() - debut_total:.1f} s")

        if ecarts:
            raise CommandError(f"{ecarts} table(s) en écart de volume. Voir le détail ci-dessus.")
        self.stdout.write(self.style.SUCCESS("Historique complet : 21 tables conformes."))
