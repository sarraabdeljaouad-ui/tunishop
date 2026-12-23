#!/usr/bin/env python
"""Django's command-line utility for administrative tasks."""

import os
import sys


# Ces commandes écrivent dans la base, ou ouvrent la boutique dessus : le nom de la base est affiché d'abord
COMMANDES_SUR_BASE = {"runserver", "migrate", "initialiser_compteurs", "creer_roles", "createsuperuser", "simuler"}


def main():
    """Run administrative tasks."""
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "tunishop.settings")
    try:
        from django.core.management import execute_from_command_line
    except ImportError as exc:
        raise ImportError(
            "Couldn't import Django. Are you sure it's installed and "
            "available on your PYTHONPATH environment variable? Did you "
            "forget to activate a virtual environment?"
        ) from exc
    if len(sys.argv) > 1 and sys.argv[1] in COMMANDES_SUR_BASE and os.environ.get("RUN_MAIN") != "true":
        for option in sys.argv:
            if option.startswith("--settings="):
                os.environ["DJANGO_SETTINGS_MODULE"] = option.split("=", 1)[1]
        from django.conf import settings
        print(f"Base utilisée : {settings.DATABASES['default']['NAME']}", file=sys.stderr)
    execute_from_command_line(sys.argv)


if __name__ == "__main__":
    main()
