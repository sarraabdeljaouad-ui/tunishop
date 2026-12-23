from decimal import Decimal
from urllib.parse import urlencode

from django.core.paginator import Paginator
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, render

from catalogue.models import Produit
from evenements.journal import enregistrer

from .panier import quantite_max
from . import fiche, livraison_stats
from .campagnes import noter_arrivee
from . import filtres as F
from . import recherche as R
from .indicateurs import cartes, liste_produits_actifs, note_globale
from .models import Favori
from .rayons import liste_rayons, rayon_par_nom, rayon_par_slug

MIN_AVIS_POUR_CLASSER = 5   # une note sur 2 avis ne fait pas un « mieux noté »


def accueil(request):
    toutes = cartes(liste_produits_actifs())
    par_rayon = {}
    for c in toutes:
        par_rayon[c["produit"].categorie.categorie] = par_rayon.get(c["produit"].categorie.categorie, 0) + 1
    rayons = [dict(r, nb_produits=par_rayon.get(r["nom"], 0)) for r in liste_rayons()]

    en_stock = [c for c in toutes if c["en_stock"]]
    plus_vendus = sorted(en_stock, key=lambda c: -c["ventes"])[:4]
    if plus_vendus:
        plus_vendus[0] = dict(plus_vendus[0], badge="N°1 des ventes")

    terroir = [c for c in en_stock if c["produit"].categorie.categorie == "Épicerie fine"
               and c["nb_avis"] >= MIN_AVIS_POUR_CLASSER]
    terroir_mieux_notes = sorted(terroir, key=lambda c: (-(c["note"] or 0), -c["nb_avis"]))[:4]

    moyenne, nb_avis = note_globale()
    campagne = noter_arrivee(request)                 # arrivée par une publicité
    if campagne:
        enregistrer("page_vue", request, page="accueil", campagne=campagne)
    else:
        enregistrer("page_vue", request, page="accueil")
    return render(request, "boutique/accueil.html", {
        "rayons": rayons,
        "plus_vendus": plus_vendus,
        "terroir": terroir_mieux_notes,
        "vedette": terroir_mieux_notes[0] if terroir_mieux_notes else None,
        "nb_terroir": par_rayon.get("Épicerie fine", 0),
        "note_moyenne": moyenne,
        "nb_avis_total": nb_avis,
    })


def rayon(request, slug):
    r = rayon_par_slug(slug)
    if r is None:
        raise Http404("Rayon inconnu")

    toutes = cartes([p for p in liste_produits_actifs() if p.categorie.categorie == r["nom"]])
    f = F.lire_filtres(request.GET)
    retenues = F.trier(F.appliquer(toutes, f), f["tri"])

    # Badges : n°1 des ventes du rayon, livraison offerte
    if toutes:
        n1 = max(toutes, key=lambda c: c["ventes"])["id"]
        for c in retenues:
            c["badge"] = "N°1 des ventes" if c["id"] == n1 else ("Livraison offerte" if c["livraison_offerte"] else None)

    page = Paginator(retenues, F.PAR_PAGE).get_page(request.GET.get("page"))
    noms_sc = {c["categorie_id"]: c["sous_categorie"] for c in toutes}
    prix = [c["prix"] for c in toutes]
    pastilles = [(libelle, F.url_sans(request.GET, cle, val)) for cle, val, libelle in F.pastilles(f, noms_sc)]
    sans_page = request.GET.copy()
    sans_page.pop("page", None)

    enregistrer("page_vue", request, page="rayon", rayon=r["nom"], resultats=len(retenues))
    return render(request, "boutique/rayon.html", {
        "rayon": r, "rayon_actif": slug,
        "page": page, "nb_resultats": len(retenues), "nb_total": len(toutes),
        "f": f, "facettes": F.facettes(toutes, f), "tris": F.TRIS,
        "pastilles": pastilles, "parametres": sans_page.urlencode(),
        "prix_bornes": (min(prix), max(prix)) if prix else (0, 0),
        "nb_marques": len({c["marque"] for c in toutes}),
    })


def recherche(request):
    q = request.GET.get("q", "").strip()[:80]
    exact = request.GET.get("exact") == "1"
    actives = cartes(liste_produits_actifs())
    trouvees, termes, correction = R.chercher(q, actives, exact=exact) if q else ([], [], None)

    # Filtres rapides : marque, moins de 150 DT, livraison offerte
    f = F.lire_filtres(request.GET)
    affichees = F.appliquer(trouvees, f)
    marques = {}
    for c in trouvees:
        marques[c["marque"]] = marques.get(c["marque"], 0) + 1
    base = {"q": q, **({"exact": "1"} if exact else {})}
    rapides = [("Tout", len(trouvees), "?" + urlencode(base), not (f["marque"] or f["prix_max"] or f["livraison_offerte"]))]
    for m, n in sorted(marques.items(), key=lambda x: -x[1])[:3]:
        rapides.append((m, n, "?" + urlencode({**base, "marque": m}), m in f["marque"]))
    moins_150 = sum(1 for c in trouvees if c["prix"] < 150)
    rapides.append(("Moins de 150 DT", moins_150, "?" + urlencode({**base, "prix_max": "149.999"}),
                    f["prix_max"] == Decimal("149.999")))
    rapides.append(("Livraison offerte", len(trouvees) - moins_150, "?" + urlencode({**base, "livraison_offerte": "1"}),
                    f["livraison_offerte"]))

    if q:
        enregistrer("recherche", request, texte=q, texte_corrige=correction, exact=exact,
                    resultats=len(trouvees))
    return render(request, "boutique/recherche.html", {
        "q": q, "correction": correction, "exact": exact,
        "resultats": affichees[:48], "nb_resultats": len(affichees), "nb_total": len(trouvees),
        "rapides": rapides if trouvees else [],
        "rayons": liste_rayons(),
        "populaires": R.populaires() if not trouvees else [],      # page vide ou sans résultat
    })


def suggestions_recherche(request):
    """Liste déroulante sous la barre de recherche (appelée en JavaScript)."""
    q = request.GET.get("q", "").strip()[:80]
    if len(q) < 2:
        return JsonResponse({"suggestions": [], "produits": []})
    props, produits = R.suggestions(q, cartes(liste_produits_actifs()))
    return JsonResponse({
        "suggestions": [{"texte": t, "nb": n} for t, n in props],
        "produits": [{"id": c["id"], "nom": c["nom"], "prix": f"{c['prix']:.3f}".replace(".", ",") + " DT"}
                     for c in produits],
    })


def produit(request, produit_id):
    p = get_object_or_404(Produit.objects.select_related("categorie"), produit_id=produit_id)
    c = cartes([p])[0]
    r = rayon_par_nom(p.categorie.categorie)

    # Livraison : gouvernorat choisi, sinon celui du client connecté, sinon Tunis
    gouvs = livraison_stats.gouvernorats()
    par_id = {g["gouvernorat_id"]: g for g in gouvs}
    client = getattr(request.user, "client", None) if request.user.is_authenticated else None
    gouv_id = request.GET.get("gouv") or (client.gouvernorat_id if client else "G01")
    gouv = par_id.get(gouv_id) or par_id.get("G01") or (gouvs[0] if gouvs else None)
    meilleur = livraison_stats.plus_ponctuel(gouv["region"]) if gouv else None

    voisins = fiche.tu_aimeras_aussi(p)
    filtre_avis = request.GET.get("avis", "tous")
    avis, nb_avis_filtres = fiche.liste_avis(p, filtre_avis, request.GET.get("tous") == "1")
    taille = fiche.TAILLES.get(p.categorie.sous_categorie)

    campagne = noter_arrivee(request)                 # une publicité peut mener à un produit
    if campagne:
        enregistrer("vue_produit", request, produit=p, valeur=c["prix"], campagne=campagne)
    else:
        enregistrer("vue_produit", request, produit=p, valeur=c["prix"])
    return render(request, "boutique/produit.html", {
        "c": c, "p": p, "rayon": r, "rayon_actif": r["slug"] if r else None,
        "gouvernorats": gouvs, "gouv": gouv, "meilleur": meilleur,
        "repartition": fiche.repartition_notes(p),
        "avis": avis, "nb_avis_filtres": nb_avis_filtres, "filtre_avis": filtre_avis,
        "taille_libelle": taille[0] if taille else None, "tailles": taille[1] if taille else [],
        "voisins": voisins,
        "achetent_aussi": fiche.achetent_aussi(p, exclure=[v["id"] for v in voisins]),     # 7.6
        "actif": p.statut_produit == Produit.Statut.ACTIF,
        "est_favori": bool(client and Favori.objects.filter(client=client, produit=p).exists()),
        "quantite_max": quantite_max(client),
    })


def en_construction(titre, sous_etape=None, texte=None):
    def vue(request):
        return render(request, "boutique/en_construction.html",
                      {"titre": titre, "sous_etape": sous_etape, "texte": texte})
    return vue
