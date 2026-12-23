"""Pages Panier et Favoris."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from catalogue.models import Produit
from evenements.journal import enregistrer
from tunishop.horloge import maintenant

from . import panier as P
from .fiche import TAILLES
from .indicateurs import cartes, prix_du_jour, produits_actifs
from .models import Favori, LignePanier


def _retour(request, defaut="boutique:panier"):
    url = request.POST.get("retour")
    if url and url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
        return redirect(url)
    return redirect(defaut)


def panier(request):
    p = P.panier_courant(request)
    client = P.client_de(request)
    d = P.detail(p, client)
    # « Complète ton panier » n'est pas affiché tant que son analyse n'est pas branchée : rien de factice.
    return render(request, "boutique/panier.html", {"d": d, "panier": p})


@require_POST
def ajouter(request, produit_id):
    produit = get_object_or_404(Produit.objects.select_related("categorie"), produit_id=produit_id,
                                statut_produit=Produit.Statut.ACTIF)
    c = cartes([produit])[0]
    try:
        quantite = max(1, min(P.quantite_max(P.client_de(request)), int(request.POST.get("quantite", 1))))
    except ValueError:
        quantite = 1
    taille = request.POST.get("taille") or None
    tailles = TAILLES.get(produit.categorie.sous_categorie)
    if tailles and taille not in tailles[1]:
        messages.error(request, f"Choisis une {tailles[0].lower()} avant d'ajouter au panier.")
        return redirect("boutique:produit", produit_id=produit_id)
    if not tailles:
        taille = None
    deja = 0
    p = P.panier_courant(request)
    if p:
        deja = sum(p.lignes.filter(produit=produit).values_list("quantite", flat=True))
    if deja + quantite > c["stock"]:
        messages.error(request, f"Stock insuffisant : il reste {c['stock']} article(s) de ce produit.")
        return redirect("boutique:produit", produit_id=produit_id)

    p = P.panier_courant(request, creer=True)
    finale = P.ajouter(p, produit, quantite, taille)
    enregistrer("ajout_panier", request, produit=produit, valeur=prix_du_jour(produit) * quantite,
                quantite=quantite, taille=taille, panier=p.panier_id)
    messages.success(request, f"{produit.nom_produit} ajouté au panier ({finale} au total).")
    return _retour(request)


def _ligne_du_visiteur(request, ligne_id):
    p = P.panier_courant(request)
    if p is None:
        return None
    return LignePanier.objects.filter(ligne_panier_id=ligne_id, panier=p).select_related("produit").first()


@require_POST
def modifier(request, ligne_id):
    ligne = _ligne_du_visiteur(request, ligne_id)
    if ligne:
        try:
            q = int(request.POST.get("quantite", ligne.quantite))
        except ValueError:
            q = ligne.quantite
        if q <= 0:
            return supprimer(request, ligne_id)
        stock = cartes([ligne.produit])[0]["stock"]
        maxi = P.quantite_max(P.client_de(request))
        ligne.quantite = max(1, min(maxi, q, stock))
        ligne.save(update_fields=["quantite"])
        if ligne.quantite < q:
            messages.info(request, f"Quantité limitée à {ligne.quantite} (stock ou maximum de {maxi}).")
    return redirect("boutique:panier")


@require_POST
def supprimer(request, ligne_id):
    ligne = _ligne_du_visiteur(request, ligne_id)
    if ligne:
        enregistrer("retrait_panier", request, produit=ligne.produit,
                    valeur=prix_du_jour(ligne.produit) * ligne.quantite,
                    quantite=ligne.quantite, panier=ligne.panier_id)
        ligne.delete()
    return redirect("boutique:panier")


@require_POST
def vider(request):
    """« Vider le panier » : chaque ligne laisse un retrait_panier, comme « Supprimer »."""
    panier = P.panier_courant(request, creer=False)
    if panier is not None:
        lignes = list(panier.lignes.select_related("produit"))
        for ligne in lignes:
            enregistrer("retrait_panier", request, produit=ligne.produit,
                        valeur=prix_du_jour(ligne.produit) * ligne.quantite,
                        quantite=ligne.quantite, panier=ligne.panier_id)
        panier.lignes.all().delete()
        if lignes:
            messages.success(request, "Ton panier est vide.")
    return redirect("boutique:panier")


@require_POST
def mettre_de_cote(request, ligne_id):
    """« Mettre de côté » : l'article quitte le panier et rejoint les favoris."""
    client = P.client_de(request)
    if client is None:
        messages.info(request, "Connecte-toi pour mettre un article de côté.")
        return redirect(f"{request.build_absolute_uri('/compte/connexion/')}?next=/panier/")
    ligne = _ligne_du_visiteur(request, ligne_id)
    if ligne:
        Favori.objects.get_or_create(client=client, produit=ligne.produit, defaults={"ajoute_le": maintenant()})
        return supprimer(request, ligne_id)
    return redirect("boutique:panier")


@require_POST
def appliquer_coupon(request):
    p = P.panier_courant(request)
    if p is None:
        return redirect("boutique:panier")
    d = P.detail(p, P.client_de(request))
    coupon, erreur = P.verifier_coupon(request.POST.get("code"), d["sous_total"], P.client_de(request))
    if erreur:
        messages.error(request, erreur)
    else:
        p.code_coupon = coupon
        p.save(update_fields=["code_coupon"])
        messages.success(request, f"Code {coupon.code_coupon} appliqué.")
    return redirect("boutique:panier")


@require_POST
def retirer_coupon(request):
    p = P.panier_courant(request)
    if p:
        p.code_coupon = None
        p.save(update_fields=["code_coupon"])
    return redirect("boutique:panier")


# ------------------------------------------------------------------ favoris
@login_required
def favoris(request):
    client = P.client_de(request)
    produits = [f.produit for f in Favori.objects.filter(client=client).select_related("produit__categorie")] \
        if client else []
    return render(request, "boutique/favoris.html", {"favoris": cartes(produits)})


@require_POST
def basculer_favori(request, produit_id):
    client = P.client_de(request)
    if client is None:
        messages.info(request, "Connecte-toi pour enregistrer tes favoris.")
        return redirect(f"/compte/connexion/?next=/produit/{produit_id}/")
    produit = get_object_or_404(Produit, produit_id=produit_id)
    f = Favori.objects.filter(client=client, produit=produit).first()
    if f:
        f.delete()
        messages.info(request, "Retiré de tes favoris.")
    else:
        Favori.objects.create(client=client, produit=produit, ajoute_le=maintenant())
        messages.success(request, "Ajouté à tes favoris.")
    return _retour(request, defaut="boutique:favoris")
