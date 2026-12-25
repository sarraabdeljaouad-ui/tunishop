"""
python manage.py simuler [--a-blanc]                                  reprend au lendemain du dernier jour simulé
python manage.py simuler --du 2026-01-01 --au 2026-01-07 --graine 2026
python manage.py simuler --annuler 3
python manage.py simuler --mesurer-clients 2025
"""
from datetime import date

from django.core.management.base import BaseCommand, CommandError

from simulation import calendrier as K
from simulation.population import SEGMENTS, TAUX, TAUX_JOUR_INSCRIPTION, mesurer_depuis_la_base
from simulation.acceleration import accelerer
from simulation.moteur import SimulationRefusee, annuler, nom_base, premier_jour_a_simuler, simuler


class Command(BaseCommand):
    help = "Simule l'activité 2026 de la boutique."

    def add_arguments(self, parser):
        parser.add_argument("--du", type=date.fromisoformat, help="par défaut : le lendemain du dernier jour simulé")
        parser.add_argument("--au", type=date.fromisoformat, default=K.FIN)
        parser.add_argument("--graine", type=int, default=2026)
        parser.add_argument("--total", type=int, default=K.TOTAL_CIBLE,
                            help="commandes visées sur l'année 2026")
        parser.add_argument("--a-blanc", action="store_true", help="affiche le plan sans rien écrire")
        parser.add_argument("--mesurer-clients", type=int, metavar="ANNEE", nargs="?", const=2025,
                            help="mesure les taux de retour des clients sur une année du dataset")
        parser.add_argument("--annuler", type=int, metavar="EXECUTION",
                            help="efface une exécution (base d'essai seulement)")

    def handle(self, *args, **o):
        ecrire = lambda m: self.stdout.write(m)
        try:
            if o["mesurer_clients"]:
                self.mesurer(o["mesurer_clients"])
                return
            if o["annuler"]:
                annuler(o["annuler"], ecrire)
                return
            self.stdout.write(f"Base : {nom_base()}")
            if not o["a_blanc"]:
                accelerer()
            ex = simuler(o["du"] or premier_jour_a_simuler(), o["au"], o["graine"], o["total"], o["a_blanc"], ecrire)
            if ex:
                self.stdout.write(self.style.SUCCESS(
                    f"Exécution {ex.execution_id} terminée : {ex.sessions} sessions du {ex.du:%d/%m/%Y} au {ex.au:%d/%m/%Y}."))
        except SimulationRefusee as e:
            raise CommandError(str(e))

    def mesurer(self, annee):
        mesures, taux_insc = mesurer_depuis_la_base(annee)
        self.stdout.write(f"Taux de retour des clients mesurés sur {annee} (base {nom_base()})")
        self.stdout.write(f"{'segment':8} {'commandes':>10} {'clients-jours':>14} {'taux mesuré':>12} {'taux utilisé':>13}")
        for s in SEGMENTS:
            c, j, t = mesures[s]
            self.stdout.write(f"{s:8} {c:10d} {j:14d} {t:12.6f} {TAUX[s]:13.6f}")
        self.stdout.write(f"Commande le jour de l'inscription : {taux_insc:.4f} (utilisé : {TAUX_JOUR_INSCRIPTION})")
