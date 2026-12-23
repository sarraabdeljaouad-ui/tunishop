"""
Les 9 rayons de la boutique, dans l'ordre du menu des maquettes.

Un rayon = une valeur de la colonne categorie.categorie (ex. « Mode »),
qui regroupe plusieurs sous-catégories (Mode Femme, Mode Homme, Chaussures).
Chaque rayon a ses couleurs ; chaque sous-catégorie a son pictogramme
(« Visuel illustré », comme sur les maquettes).
"""
from django.utils.text import slugify

# (nom exact en base, libellé du menu, fond, couleur du pictogramme)
RAYONS = [
    ("Électronique & High-Tech", "Électronique & High-Tech", "#E4ECF8", "#1E5BB8"),
    ("Mode", "Mode", "#F7E6EC", "#A23A62"),
    ("Maison & Cuisine", "Maison & Cuisine", "#E4F1E7", "#2D6B3D"),
    ("Électroménager", "Électroménager", "#E7EBF1", "#3C4A64"),
    ("Beauté & Santé", "Beauté & Santé", "#F7EEE4", "#B5773F"),
    ("Épicerie fine", "Épicerie fine", "#FBE6D6", "#B8471D"),
    ("Bébé & Enfants", "Bébé & Enfants", "#EDE7F7", "#5B4A9E"),
    ("Fournitures & Livres", "Fournitures & Livres", "#FBF1CF", "#8A6411"),
    ("Sport & Loisirs", "Sport & Loisirs", "#DFF1EC", "#1E6E5E"),
]

# Sous-catégorie -> pictogramme (fichier boutique/templates/boutique/pictos/<nom>.svg)
PICTOS = {
    "Smartphones": "smartphone",
    "Accessoires téléphone": "chargeur",
    "Informatique": "ordinateur",
    "Audio & Casques": "enceinte",
    "TV & Vidéo": "television",
    "Petit électroménager": "blender",
    "Gros électroménager": "refrigerateur",
    "Climatisation & Chauffage": "radiateur",
    "Mode Femme": "vetement",
    "Mode Homme": "vetement",
    "Chaussures": "chaussure",
    "Parfums & Cosmétiques": "flacon",
    "Parapharmacie": "flacon",
    "Cuisine & Arts de la table": "tasse",
    "Décoration & Linge": "coussin",
    "Produits du terroir": "bouteille",
    "Puériculture & Jouets": "jouet",
    "Sport & Plein air": "ballon",
    "Fournitures scolaires & Livres": "livre",
}

# Pictogramme de chaque rayon sur l'accueil
PICTO_RAYON = {
    "Électronique & High-Tech": "chargeur", "Mode": "chaussure", "Maison & Cuisine": "tasse",
    "Électroménager": "blender", "Beauté & Santé": "flacon", "Épicerie fine": "bouteille",
    "Bébé & Enfants": "jouet", "Fournitures & Livres": "livre", "Sport & Loisirs": "ballon",
}


def _construire():
    return [
        {"nom": nom, "libelle": libelle, "slug": slugify(nom), "fond": fond, "encre": encre,
         "picto": PICTO_RAYON[nom]}
        for nom, libelle, fond, encre in RAYONS
    ]


# calculés une fois (slugify coûtait 14 s par journée simulée, appelé pour chaque carte produit)
_RAYONS = _construire()
_PAR_NOM = {r["nom"]: r for r in _RAYONS}
_PAR_SLUG = {r["slug"]: r for r in _RAYONS}


def rayon_par_nom(nom):
    """Le rayon d'une catégorie. À lire seulement : le même dictionnaire sert à toutes les cartes."""
    return _PAR_NOM.get(nom)


def rayon_par_slug(slug):
    return _PAR_SLUG.get(slug)


def liste_rayons():
    """Une copie, que l'appelant peut compléter."""
    return [dict(r) for r in _RAYONS]
