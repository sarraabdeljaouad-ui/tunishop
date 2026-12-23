"""
Filtres et tri du catalogue d'un rayon.

Le rayon compte au plus 140 produits : on filtre en Python, ce qui permet
de calculer le nombre de produits de chaque case à cocher en tenant compte
des AUTRES filtres (comme sur la maquette « Catalogue et filtres »).
"""
from collections import Counter
from decimal import Decimal, InvalidOperation

TRIS = [
    ("ventes", "Meilleures ventes"),
    ("prix_croissant", "Prix croissant"),
    ("prix_decroissant", "Prix décroissant"),
    ("note", "Meilleures notes"),
    ("nouveautes", "Nouveautés"),
]
PAR_PAGE = 24


def _decimal(texte):
    try:
        return Decimal(texte.replace(",", ".")) if texte else None
    except InvalidOperation:
        return None


def lire_filtres(get):
    """Lit les filtres dans l'adresse (?sc=CAT04&marque=Sonaro&prix_max=450...)."""
    note = get.get("note")
    tri = get.get("tri", "ventes")
    return {
        "sc": get.getlist("sc"),
        "marque": get.getlist("marque"),
        "prix_min": _decimal(get.get("prix_min", "")),
        "prix_max": _decimal(get.get("prix_max", "")),
        "note": int(note) if note in ("3", "4") else None,
        "en_stock": get.get("en_stock") == "1",
        "livraison_offerte": get.get("livraison_offerte") == "1",
        "tri": tri if tri in dict(TRIS) else "ventes",
    }


def _garde(c, f, sauf):
    if sauf != "sc" and f["sc"] and c["categorie_id"] not in f["sc"]:
        return False
    if sauf != "marque" and f["marque"] and c["marque"] not in f["marque"]:
        return False
    if f["prix_min"] is not None and c["prix"] < f["prix_min"]:
        return False
    if f["prix_max"] is not None and c["prix"] > f["prix_max"]:
        return False
    if sauf != "note" and f["note"] and (c["note"] or 0) < f["note"]:
        return False
    if sauf != "dispo":
        if f["en_stock"] and not c["en_stock"]:
            return False
        if f["livraison_offerte"] and not c["livraison_offerte"]:
            return False
    return True


def appliquer(cartes, f, sauf=None):
    return [c for c in cartes if _garde(c, f, sauf)]


def trier(cartes, tri):
    cles = {
        "ventes": lambda c: -c["ventes"],
        "prix_croissant": lambda c: c["prix"],
        "prix_decroissant": lambda c: -c["prix"],
        "note": lambda c: (-(c["note"] or 0), -c["nb_avis"]),
        "nouveautes": lambda c: c["date_lancement"],
    }
    return sorted(cartes, key=cles[tri], reverse=(tri == "nouveautes"))


def facettes(cartes, f):
    """Nombre de produits par case, les autres filtres étant appliqués."""
    pour_sc = appliquer(cartes, f, sauf="sc")
    pour_marque = appliquer(cartes, f, sauf="marque")
    pour_note = appliquer(cartes, f, sauf="note")
    pour_dispo = appliquer(cartes, f, sauf="dispo")
    sous_cats = {}
    for c in cartes:
        sous_cats.setdefault(c["categorie_id"], c["sous_categorie"])
    n_sc = Counter(c["categorie_id"] for c in pour_sc)
    n_marque = Counter(c["marque"] for c in pour_marque)
    toutes_marques = Counter(c["marque"] for c in cartes)
    return {
        "sous_categories": [(cid, nom, n_sc.get(cid, 0)) for cid, nom in sorted(sous_cats.items(), key=lambda x: x[1])],
        "marques": [(m, n_marque.get(m, 0)) for m, _ in toutes_marques.most_common()],
        "note_4": sum(1 for c in pour_note if (c["note"] or 0) >= 4),
        "note_3": sum(1 for c in pour_note if (c["note"] or 0) >= 3),
        "en_stock": sum(1 for c in pour_dispo if c["en_stock"]),
        "livraison_offerte": sum(1 for c in pour_dispo if c["livraison_offerte"]),
    }


def pastilles(f, noms_sc):
    """Filtres actifs, affichés en pastilles avec une croix pour les retirer."""
    p = [("sc", v, noms_sc.get(v, v)) for v in f["sc"]]
    p += [("marque", v, v) for v in f["marque"]]
    if f["prix_min"] is not None or f["prix_max"] is not None:
        p.append(("prix", "", f"{f['prix_min'] or 0} à {f['prix_max'] or '…'} DT"))
    if f["note"]:
        p.append(("note", str(f["note"]), f"{f['note']} étoiles et plus"))
    if f["en_stock"]:
        p.append(("en_stock", "1", "En stock"))
    if f["livraison_offerte"]:
        p.append(("livraison_offerte", "1", "Livraison offerte"))
    return p


def url_sans(get, cle, valeur):
    """Adresse de la page sans un filtre donné (croix d'une pastille)."""
    q = get.copy()
    q.pop("page", None)
    if cle == "prix":
        q.pop("prix_min", None); q.pop("prix_max", None)
    elif cle in ("sc", "marque"):
        q.setlist(cle, [v for v in q.getlist(cle) if v != valeur])
    else:
        q.pop(cle, None)
    return "?" + q.urlencode()
