"""
Réglages pour les tests sans SQL Server : base SQLite en mémoire, clé factice.
    python manage.py test backoffice --settings=tunishop.settings_test
"""
import os

os.environ.setdefault("DJANGO_SECRET_KEY", "cle-de-test-seulement")

from .settings import *  # noqa: E402,F401,F403

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": os.environ.get("TUNISHOP_SQLITE", ":memory:")}}
