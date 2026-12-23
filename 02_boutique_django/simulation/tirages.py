"""
Tirages aléatoires de la simulation, tous issus d'une seule graine : deux
lancements avec la même graine produisent exactement la même année.
"""
import random
from datetime import datetime, time

# Canal et appareil tirés ensemble : l'application et les réseaux sociaux sont
# toujours sur mobile dans le jeu de données. Commandes 2025 (Mesures_jeu de données.sql, M4).
CANAL_APPAREIL = [
    (("application_mobile", "mobile"), 14020),
    (("reseaux_sociaux", "mobile"), 3630),
    (("site_web", "mobile"), 6183),
    (("site_web", "ordinateur"), 5580),
    (("site_web", "tablette"), 622),
]

# Poids des heures, repris du générateur (gen_part2.py)
POIDS_HEURE = [1, .6, .3, .2, .1, .1, .3, .8, 1.5, 2.2, 2.8, 3, 3.2, 3.4, 3, 2.8, 2.8, 3, 3.4, 3.8, 4.4, 4.8, 4, 2.4]
POIDS_HEURE_RAMADAN = list(POIDS_HEURE)
for h in range(12, 19):
    POIDS_HEURE_RAMADAN[h] *= 0.55
POIDS_HEURE_RAMADAN[19] *= 0.4
for h in range(21, 24):
    POIDS_HEURE_RAMADAN[h] *= 1.6
for h in range(0, 2):
    POIDS_HEURE_RAMADAN[h] *= 2.2

NAVIGATEUR = {
    "mobile": "Mozilla/5.0 (Linux; Android 14) Mobile TuniShopSim",
    "ordinateur": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) TuniShopSim",
    "tablette": "Mozilla/5.0 (iPad; CPU OS 17_0) TuniShopSim",
}


class Tirages:
    def __init__(self, graine):
        self.rng = random.Random(graine)

    def pondere(self, couples):
        valeurs, poids = zip(*couples)
        return self.rng.choices(valeurs, weights=poids, k=1)[0]

    def canal_appareil(self):
        return self.pondere(CANAL_APPAREIL)

    def instant(self, jour, ramadan=False):
        """Heure de début d'une session dans la journée, selon le profil horaire de l'historique."""
        poids = POIDS_HEURE_RAMADAN if ramadan else POIDS_HEURE
        h = self.rng.choices(range(24), weights=poids, k=1)[0]
        return datetime.combine(jour, time(h, self.rng.randrange(60), self.rng.randrange(60)))
