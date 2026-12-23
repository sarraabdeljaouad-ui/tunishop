"""
Recherche tolérante aux fautes.

1. On normalise le texte : minuscules, sans accents, sans ponctuation.
2. Chaque mot tapé est comparé au vocabulaire du catalogue (noms, marques,
   sous-catégories). Un mot inconnu est remplacé par le mot le plus proche
   (« bleutooth » devient « bluetooth »), grâce à rapidfuzz.
3. Un produit répond si chacun des mots (corrigés) commence un de ses mots.
   S'il n'y en a aucun, on accepte les produits qui ont au moins un mot.
"""
import re
import unicodedata

from django.core.cache import cache
from rapidfuzz import fuzz, process

SEUIL_CORRECTION = 75     # similarité minimale (sur 100) pour corriger un mot
DUREE_CACHE = 300


def normaliser(texte):
    texte = unicodedata.normalize("NFKD", texte or "")
    texte = "".join(c for c in texte if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z0-9]+", " ", texte).strip()


def mots(texte):
    return [m for m in normaliser(texte).split() if len(m) >= 2]


def _racine(m):
    """« enceintes » cherche aussi « enceinte »."""
    return m[:-1] if len(m) > 4 and m.endswith("s") else m


def index(cartes_actives):
    """{produit_id: (mots du nom, mots marque/catégorie)} et le vocabulaire."""
    def calcul():
        fiches = {}
        for c in cartes_actives:
            nom = set(mots(c["nom"]))
            autres = set(mots(c["marque"])) | set(mots(c["sous_categorie"])) | set(mots(c["produit"].categorie.categorie))
            fiches[c["id"]] = (nom, autres)
        vocabulaire = sorted({m for nom, autres in fiches.values() for m in nom | autres})
        return fiches, vocabulaire
    return cache.get_or_set("boutique:index_recherche", calcul, DUREE_CACHE)


def corriger(requete, vocabulaire):
    """Renvoie la liste des mots corrigés, et True si un mot a changé."""
    corriges, change = [], False
    for m in mots(requete):
        if m in vocabulaire or any(v.startswith(m) for v in vocabulaire if len(m) >= 3):
            corriges.append(m)
            continue
        trouve = process.extractOne(m, vocabulaire, scorer=fuzz.ratio, score_cutoff=SEUIL_CORRECTION)
        if trouve:
            corriges.append(trouve[0]); change = True
        else:
            corriges.append(m)
    return corriges, change


def _contient(mots_produit, m):
    r = _racine(m)
    return any(p.startswith(r) for p in mots_produit)


def chercher(requete, cartes_actives, exact=False):
    """
    Renvoie (cartes trouvées triées, mots utilisés, requête corrigée ou None).
    exact=True : pas de correction (« Rechercher exactement »).
    """
    fiches, vocabulaire = index(cartes_actives)
    if exact:
        termes, change = mots(requete), False
    else:
        termes, change = corriger(requete, vocabulaire)
    if not termes:
        return [], [], None

    par_id = {c["id"]: c for c in cartes_actives}

    def score(pid):
        nom, autres = fiches[pid]
        tout = nom | autres
        presents = [m for m in termes if _contient(tout, m)]
        return len(presents), sum(2 if _contient(nom, m) else 1 for m in presents)

    notes = {pid: score(pid) for pid in fiches}
    tous_les_mots = [pid for pid, (n, _) in notes.items() if n == len(termes)]
    retenus = tous_les_mots or [pid for pid, (n, _) in notes.items() if n > 0]
    retenus.sort(key=lambda pid: (-notes[pid][0], -notes[pid][1], -par_id[pid]["ventes"]))
    return [par_id[pid] for pid in retenus], termes, (" ".join(termes) if change else None)


def suggestions(requete, cartes_actives, limite=4):
    """Propositions de la liste déroulante : la requête, puis la requête + une marque."""
    trouvees, termes, _ = chercher(requete, cartes_actives)
    if not trouvees:
        return [], []
    base = " ".join(termes)
    propositions = [(base, len(trouvees))]
    marques = {}
    for c in trouvees:
        marques[c["marque"]] = marques.get(c["marque"], 0) + 1
    for marque, n in sorted(marques.items(), key=lambda x: -x[1])[:limite - 1]:
        if normaliser(marque) not in termes:
            propositions.append((f"{base} {normaliser(marque)}", n))
    return propositions, trouvees[:3]


# ------------------------------------------------------------------ 7.6 : recherches populaires
POPULAIRES_JOURS = 30
POPULAIRES_NOMBRE = 8


def populaires(jours=POPULAIRES_JOURS, nombre=POPULAIRES_NOMBRE):
    """Les termes les plus cherchés des `jours` derniers jours, lus dans les événements de la boutique.

    Une recherche compte sous sa forme corrigée (« bleutooth » compte pour « bluetooth ») ; les recherches
    sans résultat ne sont pas proposées. Renvoie [(terme, nombre de recherches), ...], le plus cherché d'abord.
    """
    from datetime import timedelta

    from evenements.models import Evenement
    from tunishop.horloge import maintenant

    def calcul():
        depuis = maintenant() - timedelta(days=jours)
        comptes = {}
        for d in Evenement.objects.filter(type_evenement="recherche", horodatage__gte=depuis).values_list(
                "details", flat=True).iterator():
            if not isinstance(d, dict) or not d.get("resultats"):
                continue
            terme = " ".join(mots(d.get("texte_corrige") or d.get("texte")))
            if terme:
                comptes[terme] = comptes.get(terme, 0) + 1
        return sorted(comptes.items(), key=lambda x: (-x[1], x[0]))[:nombre]
    return cache.get_or_set(f"boutique:recherches_populaires:{jours}:{nombre}", calcul, 600)
