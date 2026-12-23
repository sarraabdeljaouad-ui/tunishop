"""Livraison et paiement, paiement simulé, confirmation."""
import random

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render

from clients.models import Adresse
from commandes.models import Commande, Paiement
from evenements.journal import enregistrer
from referentiel.models import Gouvernorat, Transporteur
from tunishop.horloge import maintenant

from . import commande as C
from . import panier as P
from .livraison_stats import MIN_LIVRAISONS, ponctualite

LIBELLES_MODES = {
    "paiement_a_la_livraison": ("Paiement à la livraison", "En espèces au livreur."),
    "carte_bancaire": ("Carte bancaire", "Visa, Mastercard, carte nationale"),
    "carte_prepayee": ("Carte prépayée", ""),
    "portefeuille_mobile": ("Portefeuille mobile", "Paiement depuis ton téléphone"),
    "virement": ("Virement bancaire", "Professionnels : à réception de la facture, après la livraison."),
}
SEUIL_ALERTE_RETARD = 25        # %, au-delà on conseille un autre transporteur
CODES_ERREUR = [c for c, _ in Paiement.CODES_ERREUR]


class AdresseForm(forms.ModelForm):
    class Meta:
        model = Adresse
        fields = ["nom_complet", "telephone", "ligne_adresse", "ville", "gouvernorat"]
        labels = {"ligne_adresse": "Adresse (rue, numéro, immeuble)"}

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.fields["gouvernorat"].queryset = Gouvernorat.objects.order_by("gouvernorat")


def _client_ou_redirection(request):
    client = P.client_de(request)
    if client is None:
        messages.info(request, "Ce compte n'est lié à aucun client : connecte-toi avec un compte client.")
    return client


def _mode_habituel(client):
    r = (client.commandes.filter(mode_paiement__in=C.modes_proposes(client)).values("mode_paiement")
         .annotate(n=Count("commande_id")).order_by("-n").first())
    return r["mode_paiement"] if r else "paiement_a_la_livraison"


@login_required
def adresse_nouvelle(request):
    client = _client_ou_redirection(request)
    if client is None:
        return redirect("boutique:compte")
    initial = {"nom_complet": f"{client.prenom} {client.nom}", "telephone": client.telephone,
               "ville": client.ville, "gouvernorat": client.gouvernorat_id}
    form = AdresseForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        a = form.save(commit=False)
        a.client, a.cree_le = client, maintenant()
        a.est_principale = not client.adresses.exists()
        a.save()
        if request.GET.get("retour") == "adresses":          # ajoutée depuis « Mes adresses »
            messages.success(request, "Adresse enregistrée.")
            return redirect("boutique:mes_adresses")
        return redirect(f"/commande/?adresse={a.adresse_id}")
    return render(request, "boutique/commande/adresse.html", {"form": form})


@login_required
def livraison_paiement(request):
    client = _client_ou_redirection(request)
    if client is None:
        return redirect("boutique:compte")
    p = P.panier_courant(request)
    d = P.detail(p, client)
    if not d["lignes"]:
        return redirect("boutique:panier")
    adresses = list(client.adresses.select_related("gouvernorat"))
    if not adresses:
        return redirect("boutique:commande_adresse")
    choisie = next((a for a in adresses if str(a.adresse_id) == request.GET.get("adresse")), adresses[0])

    stats = {s["transporteur"]: s for s in ponctualite(choisie.gouvernorat.region)}
    fiables = [s for s in stats.values() if s["livrees"] >= MIN_LIVRAISONS]
    recommande = min(fiables, key=lambda s: s["taux_retard"])["transporteur"] if fiables else None
    transporteurs = []
    for t in Transporteur.objects.order_by("transporteur_id"):
        s = stats.get(t.transporteur_id)
        transporteurs.append({"id": t.transporteur_id, "nom": t.nom_transporteur, "stats": s,
                              "fiable": bool(s and s["livrees"] >= MIN_LIVRAISONS),
                              "recommande": t.transporteur_id == recommande})
    transporteurs.sort(key=lambda t: (not t["recommande"], t["stats"]["taux_retard"] if t["stats"] else 100))

    if request.method == "POST":
        adresse = get_object_or_404(Adresse, adresse_id=request.POST.get("adresse"), client=client)
        tr, mode = request.POST.get("transporteur"), request.POST.get("mode_paiement")
        if tr not in {t["id"] for t in transporteurs} or mode not in C.modes_proposes(client):
            messages.error(request, "Choisis un mode de livraison et un mode de paiement.")
            return redirect(f"/commande/?adresse={adresse.adresse_id}")
        enregistrer("choix_livraison", request, valeur=d["total"], transporteur=tr, mode_paiement=mode,
                    gouvernorat=adresse.gouvernorat_id, panier=p.panier_id)
        if mode in C.MODES_DIFFERES:
            return _finaliser(request, client, adresse, tr, mode, [])
        request.session["paiement_en_cours"] = {"adresse": adresse.adresse_id, "transporteur": tr,
                                                "mode": mode, "tentatives": [], "panier": p.panier_id}
        return redirect("boutique:commande_paiement")

    enregistrer("debut_commande", request, valeur=d["total"], panier=p.panier_id, nb_articles=d["nb_articles"])
    return render(request, "boutique/commande/livraison_paiement.html", {
        "d": d, "adresses": adresses, "choisie": choisie, "transporteurs": transporteurs,
        "recommande": recommande, "seuil_alerte": SEUIL_ALERTE_RETARD, "annee": 2025,
        "modes": [(m, *LIBELLES_MODES[m]) for m in C.modes_proposes(client)], "habituel": _mode_habituel(client),
    })


def _finaliser(request, client, adresse, transporteur, mode, tentatives):
    try:
        commande = C.creer_commande(request, client, adresse, transporteur, mode, tentatives)
    except C.CommandeImpossible as e:
        messages.error(request, str(e))
        return redirect("boutique:panier")
    request.session.pop("paiement_en_cours", None)
    if commande.statut_commande == "paiement_echoue":
        messages.error(request, f"Paiement refusé {len(tentatives)} fois : la commande {commande.commande_id} "
                                "n'a pas abouti. Ton panier est conservé.")
        return redirect("boutique:panier")
    enregistrer("commande_confirmee", request, commande=commande, valeur=commande.montant_total_ttc,
                mode_paiement=mode, nb_articles=commande.nb_articles)
    return redirect("boutique:confirmation", commande_id=commande.commande_id)


@login_required
def paiement(request):
    """Écran de paiement simulé : aucun numéro de carte n'est demandé ni stocké."""
    client = _client_ou_redirection(request)
    en_cours = request.session.get("paiement_en_cours")
    if client is None or not en_cours:
        return redirect("boutique:panier")
    adresse = get_object_or_404(Adresse, adresse_id=en_cours["adresse"], client=client)
    d = P.detail(P.panier_courant(request), client)

    if request.method == "POST":
        action = request.POST.get("action")
        tentatives = [tuple(t) for t in en_cours["tentatives"]]
        if action == "abandonner":
            request.session.pop("paiement_en_cours", None)
            if tentatives:
                return _finaliser(request, client, adresse, en_cours["transporteur"], en_cours["mode"], tentatives)
            return redirect("boutique:panier")
        if action == "accepter":
            tentatives.append(("reussi", None))
            enregistrer("paiement_tente", request, valeur=d["total"], mode_paiement=en_cours["mode"],
                        tentative=len(tentatives), resultat="reussi")
            return _finaliser(request, client, adresse, en_cours["transporteur"], en_cours["mode"], tentatives)
        code = request.POST.get("code_erreur")
        if code not in CODES_ERREUR:
            code = random.choice(CODES_ERREUR)
        tentatives.append(("echoue", code))
        enregistrer("paiement_tente", request, valeur=d["total"], mode_paiement=en_cours["mode"],
                    tentative=len(tentatives), resultat="echoue")
        enregistrer("paiement_refuse", request, valeur=d["total"], mode_paiement=en_cours["mode"],
                    tentative=len(tentatives), code_erreur=code)
        if len(tentatives) >= C.TENTATIVES_MAX:
            return _finaliser(request, client, adresse, en_cours["transporteur"], en_cours["mode"], tentatives)
        en_cours["tentatives"] = tentatives
        request.session["paiement_en_cours"] = en_cours
        messages.error(request, f"Paiement refusé : {dict(Paiement.CODES_ERREUR)[code]}. "
                                f"Il te reste {C.TENTATIVES_MAX - len(tentatives)} essai(s).")
        return redirect("boutique:commande_paiement")

    return render(request, "boutique/commande/paiement.html", {
        "d": d, "mode": LIBELLES_MODES[en_cours["mode"]][0], "essai": len(en_cours["tentatives"]) + 1,
        "max": C.TENTATIVES_MAX, "codes": Paiement.CODES_ERREUR,
    })


@login_required
def confirmation(request, commande_id):
    client = P.client_de(request)
    commande = get_object_or_404(Commande.objects.select_related("adresse", "livraison__transporteur"),
                                 commande_id=commande_id, client=client)
    lignes = commande.lignes.select_related("produit__categorie").order_by("num_ligne")
    return render(request, "boutique/commande/confirmation.html", {
        "commande": commande, "lignes": lignes, "livraison": getattr(commande, "livraison", None),
        "mode": LIBELLES_MODES.get(commande.mode_paiement, (commande.get_mode_paiement_display(),))[0],
    })
