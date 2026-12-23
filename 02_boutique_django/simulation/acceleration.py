"""
Deux réglages qui ne valent que pendant `python manage.py simuler`.

1. Le mot de passe des comptes simulés. Django le chiffre avec PBKDF2 en
   1 500 000 tours : c'est voulu, pour ralentir un pirate, mais la simulation crée
   ou réactive des milliers de comptes. Pendant la simulation, le même algorithme
   tourne 1 000 fois. Le mot de passe reste salé et chiffré ; il est tiré au
   hasard (14 caractères) et personne ne le connaît. Si un jour quelqu'un se
   connecte avec, Django le rechiffre aussitôt au niveau normal.

2. Le journal des requêtes. Avec DEBUG = True, Django garde en mémoire chaque
   requête SQL du processus : des millions sur une année simulée. On l'éteint
   (DEBUG = False pour ce processus seulement ; le site, lui, ne change pas).
"""
from django.conf import settings
from django.contrib.auth.hashers import PBKDF2PasswordHasher


class PBKDF2Simulation(PBKDF2PasswordHasher):
    """Même algorithme (« pbkdf2_sha256 »), moins de tours : vérifié par le hacheur normal."""
    iterations = 1_000


def accelerer():
    from django.contrib.auth import hashers
    settings.PASSWORD_HASHERS = ["simulation.acceleration.PBKDF2Simulation"] + [
        h for h in settings.PASSWORD_HASHERS if not h.endswith("PBKDF2Simulation")]
    hashers.get_hashers.cache_clear()
    hashers.get_hashers_by_algorithm.cache_clear()
    settings.DEBUG = False
    # sans DEBUG, Django n'accepte plus « localhost » d'office : c'est l'hôte du navigateur simulé
    if "localhost" not in settings.ALLOWED_HOSTS:
        settings.ALLOWED_HOSTS = list(settings.ALLOWED_HOSTS) + ["localhost"]
