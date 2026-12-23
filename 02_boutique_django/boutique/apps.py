from django.apps import AppConfig


class BoutiqueConfig(AppConfig):
    name = "boutique"
    verbose_name = "Boutique"

    def ready(self):
        from . import signaux  # noqa: F401  (branche la fusion du panier à la connexion)
