"""Espace client et suivi de commande."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from evenements.journal import enregistrer

from logistique import operations as OP
from tunishop.horloge import maintenant

from . import apres_achat as A
from . import commande as C
from . import espace as E
from . import intelligence as I
from . import panier as P
from .indicateurs import cartes, prix_du_jour

PAR_PAGE = 20


def _rendu(request, gabarit, client, onglet, **contexte):
    contexte.update({"client": client, "onglet": onglet})
    return render(request, f"boutique/espace/{gabarit}", contexte)


def _sans_client(request):
    """Compte d'administration sans fiche client : page d'explication."""
    return render(request, "boutique/comptes/compte.html", {"client": None})


@login_required
def vue_ensemble(request):
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    enregistrer("page_vue", request, client=client, page="compte")
    dernieres = [E.ligne_tableau(c) for c in E.commandes_du_client(client)[:5]]
    return _rendu(request, "vue_ensemble.html", client, "ensemble",
                  en_cours=E.commande_en_cours(client), kpi=E.indicateurs(client),
                  commandes=dernieres, a_racheter=E.a_racheter(client), avis=E.dernier_avis(client))


@login_required
def commandes(request):
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    page = Paginator(E.commandes_du_client(client), PAR_PAGE).get_page(request.GET.get("page"))
    return _rendu(request, "commandes.html", client, "commandes",
                  page=page, commandes=[E.ligne_tableau(c) for c in page])


@login_required
def suivi(request, commande_id):
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    # Une commande d'un autre client répond 404 : on ne confirme même pas qu'elle existe.
    c = get_object_or_404(client.commandes.select_related("livraison__transporteur", "adresse", "gouvernorat_livraison"),
                          commande_id=commande_id)
    enregistrer("page_vue", request, client=client, commande=c, page="suivi")
    lignes = list(c.lignes.select_related("produit__categorie").order_by("num_ligne"))
    par_id = {x["id"]: x for x in cartes([l.produit for l in lignes])}
    retours = {}
    for r in c.remboursements.filter(type_remboursement="retour").order_by("date_demande"):
        retours.setdefault(r.ligne_id, []).append(r)
    return render(request, "boutique/espace/suivi.html", {
        "client": client, "s": E.suivi(c),
        "lignes": [{"l": l, "c": par_id[l.produit_id], "retours": retours.get(l.ligne_id, [])} for l in lignes],
        "peut_retourner": bool(A.lignes_retournables(c)), "limite_retour": A.date_limite_retour(c),
        "peut_noter": bool(A.lignes_sans_avis(c)),
    })


@login_required
def annuler(request, commande_id):
    """« Annuler ma commande » : une page de confirmation, puis l'annulation."""
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    c = get_object_or_404(client.commandes, commande_id=commande_id)
    if not C.annulable(c):
        messages.info(request, "Cette commande ne peut plus être annulée : elle a déjà été expédiée.")
        return redirect("boutique:suivi", commande_id=c.commande_id)
    paye_en_ligne = c.paiements.filter(statut_paiement="reussi").exists()
    if request.method == "POST":
        try:
            c = C.annuler_commande(c.commande_id, client)
        except C.CommandeImpossible as e:
            messages.info(request, str(e))
            return redirect("boutique:suivi", commande_id=c.commande_id)
        enregistrer("commande_annulee", request, client=client, commande=c, valeur=c.montant_total_ttc,
                    motif="annulation_client")
        messages.success(request, "Ta commande est annulée."
                         + (" Ton remboursement est en cours : il arrive sous 1 à 4 jours (simulé : aucun argent réel)."
                            if paye_en_ligne else ""))
        return redirect("boutique:suivi", commande_id=c.commande_id)
    return render(request, "boutique/espace/annuler.html", {
        "client": client, "c": c, "paye_en_ligne": paye_en_ligne,
        "lignes": c.lignes.select_related("produit").order_by("num_ligne"),
    })


@login_required
def retour(request, commande_id):
    """« Retourner un article »."""
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    c = get_object_or_404(client.commandes.select_related("livraison"), commande_id=commande_id)
    retournables = A.lignes_retournables(c)
    if not retournables:
        messages.info(request, "Cette commande ne peut pas être retournée : le retour se demande dans les "
                               f"{A.DELAI_RETOUR_JOURS} jours après la livraison.")
        return redirect("boutique:suivi", commande_id=c.commande_id)
    form = A.RetourForm(request.POST or None, commande=c, retournables=retournables)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            r = OP.demander_retour(c.commande_id, d["ligne"], d["quantite"], d["motif"], maintenant(), form.mode())
        except OP.OperationImpossible as e:
            messages.info(request, str(e))
            return redirect("boutique:suivi", commande_id=c.commande_id)
        enregistrer("retour_demande", request, client=client, commande=c, produit=r.ligne.produit,
                    valeur=r.montant_demande_ttc, motif=r.motif, quantite=r.quantite)
        messages.success(request, "Ta demande de retour est enregistrée. Dépose le colis chez le transporteur : "
                                  "le remboursement suit la réception et le contrôle de l'article.")
        return redirect("boutique:suivi", commande_id=c.commande_id)
    return render(request, "boutique/espace/retour.html", {
        "client": client, "c": c, "form": form, "limite": A.date_limite_retour(c)})


@login_required
def donner_avis(request, commande_id):
    """« Donner mon avis »."""
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    c = get_object_or_404(client.commandes, commande_id=commande_id)
    lignes = A.lignes_sans_avis(c)
    if not lignes:
        messages.info(request, "Tous les articles de cette commande ont déjà un avis, ou elle n'est pas encore livrée.")
        return redirect("boutique:suivi", commande_id=c.commande_id)
    form = A.AvisForm(request.POST or None, lignes=lignes)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            a = OP.donner_avis(c.commande_id, d["ligne"], d["note"], d["commentaire"], maintenant())
        except OP.OperationImpossible as e:
            messages.info(request, str(e))
            return redirect("boutique:suivi", commande_id=c.commande_id)
        enregistrer("avis_publie", request, client=client, commande=c, produit=a.produit, note=a.note)
        messages.success(request, "Merci pour ton avis !")
        return redirect("boutique:mes_avis")
    return render(request, "boutique/espace/donner_avis.html", {"client": client, "c": c, "form": form})


@login_required
@require_POST
def racheter(request, commande_id):
    client = P.client_de(request)
    if client is None:
        return redirect("boutique:compte")
    c = get_object_or_404(client.commandes, commande_id=commande_id)
    ok, refus = E.lignes_a_remettre(c)
    if ok:
        p = P.panier_courant(request, creer=True)
        for l in ok:
            P.ajouter(p, l.produit, l.quantite, l.taille)
            enregistrer("ajout_panier", request, produit=l.produit, valeur=prix_du_jour(l.produit) * l.quantite,
                        quantite=l.quantite, taille=l.taille, panier=p.panier_id, source="racheter", commande_origine=c.commande_id)
        messages.success(request, f"{len(ok)} article(s) de la commande {c.commande_id} remis dans ton panier.")
    for produit, raison in refus:
        messages.error(request, f"{produit.nom_produit} {raison} : il n'a pas été ajouté.")
    return redirect("boutique:panier")


@login_required
def adresses(request):
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    return _rendu(request, "adresses.html", client, "adresses",
                  adresses=client.adresses.select_related("gouvernorat").order_by("-est_principale", "adresse_id"))


@login_required
@require_POST
def adresse_principale(request, adresse_id):
    """« Définir comme adresse principale » : la ville et le gouvernorat du profil suivent."""
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    a = get_object_or_404(client.adresses.select_related("gouvernorat"), adresse_id=adresse_id)
    if E.definir_adresse_principale(client, a):
        messages.success(request, f"Adresse principale changée. Ton profil indique maintenant {a.ville}, "
                                  f"gouvernorat de {a.gouvernorat.gouvernorat}.")
    else:
        messages.success(request, "Adresse principale changée.")
    return redirect("boutique:mes_adresses")


@login_required
def mes_avis(request):
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    return _rendu(request, "avis.html", client, "avis",
                  avis=client.avis.select_related("produit").order_by("-date_avis"))


def a_venir(onglet, titre, quand):
    @login_required
    def vue(request):
        client = P.client_de(request)
        if client is None:
            return _sans_client(request)
        return _rendu(request, "a_venir.html", client, onglet, titre=titre, quand=quand)
    return vue


@login_required
def avantages(request):
    """niveau de fidélité (segment RFM du jour, lu dans TuniShop_ANALYTICS) et coupons utilisables."""
    client = P.client_de(request)
    if client is None:
        return _sans_client(request)
    enregistrer("page_vue", request, client=client, page="avantages")
    return _rendu(request, "avantages.html", client, "avantages",
                  fidelite=I.niveau_fidelite(client.client_id), coupons=P.coupons_utilisables(client))
