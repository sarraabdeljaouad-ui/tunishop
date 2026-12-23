import hashlib
from functools import lru_cache

from django import template
from django.contrib.staticfiles import finders
from django.templatetags.static import static
from django.template.loader import render_to_string
from django.utils.safestring import mark_safe

from boutique.rayons import PICTOS

register = template.Library()


@register.simple_tag
def picto(nom):
    """Insère le pictogramme SVG <nom> (couleur héritée du parent)."""
    return mark_safe(render_to_string(f"boutique/pictos/{nom}.svg"))


@register.simple_tag
def picto_sous_categorie(sous_categorie):
    return picto(PICTOS.get(sous_categorie, "livre"))


@register.filter
def dt(valeur):
    """52.9 -> « 52,900 DT » (3 décimales, comme les maquettes)."""
    if valeur is None:
        return ""
    entier, dec = f"{float(valeur):,.3f}".split(".")
    return f"{entier.replace(',', ' ')},{dec} DT"


@register.simple_tag
def etoiles(n):
    """n étoiles pleines sur 5."""
    n = int(n or 0)
    return mark_safe(f'<span class="etoiles" aria-label="{n} sur 5">{"★" * n}<span class="etoiles__vides">{"★" * (5 - n)}</span></span>')


@register.filter
def nombre(valeur):
    """9314 -> « 9 314 » (séparateur de milliers français)."""
    return f"{int(valeur or 0):,}".replace(",", " ")


@lru_cache(maxsize=None)
def _empreinte(chemin):
    fichier = finders.find(chemin)
    if not fichier:
        return "0"
    with open(fichier, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()[:10]


@register.simple_tag
def static_versionne(chemin):
    """URL d'un fichier statique suivie de l'empreinte de son contenu (?v=…), calculée une fois
    par démarrage. Le navigateur recharge le CSS dès qu'il change ; plus de numéro à tenir à la main."""
    return f"{static(chemin)}?v={_empreinte(chemin)}"
