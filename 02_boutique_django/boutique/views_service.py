"""
Service client et Paramètres de l'espace client.

Aucun e-mail n'est envoyé : la demande et sa réponse se lisent dans « Mes demandes ».
"""
from django import forms
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render

from evenements.journal import enregistrer
from sav import operations as SAV
from sav.models import DemandeClient
from tunishop.horloge import maintenant

from . import panier as P
from .comptes import chiffres_telephone
from .templatetags.boutique_extras import dt

NB_COMMANDES_PROPOSEES = 30


def _rendu(request, gabarit, client, onglet, **contexte):
    contexte.update({"client": client, "onglet": onglet})
    return render(request, f"boutique/espace/{gabarit}", contexte)


# ------------------------------------------------------------------ formulaires
class DemandeForm(forms.Form):
    commande = forms.ChoiceField(label="Commande concernée")
    motif = forms.ChoiceField(label="Motif", choices=[("", "Choisir")] + DemandeClient.MOTIFS)
    message = forms.CharField(label="Ta demande", max_length=SAV.LONGUEUR_MAX_MESSAGE,
                              widget=forms.Textarea(attrs={"rows": 6}),
                              help_text=f"{SAV.LONGUEUR_MAX_MESSAGE} caractères au plus. "
                                        "N'écris jamais de numéro de carte ni de mot de passe.")

    def __init__(self, *args, commandes, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["commande"].choices = [
            (c.commande_id, f"{c.commande_id} du {c.date_commande:%d/%m/%Y} · {dt(c.montant_total_ttc)}")
            for c in commandes]


class ProfilForm(forms.Form):
    telephone = forms.CharField(label="Téléphone", max_length=15, help_text="8 chiffres, ex. 91 778 955")
    opt_in_email = forms.BooleanField(label="J'accepte de recevoir les offres par email", required=False)
    opt_in_sms = forms.BooleanField(label="J'accepte de recevoir les offres par SMS", required=False)

    def clean_telephone(self):
        tel = chiffres_telephone(self.cleaned_data["telephone"])
        if len(tel) != 8:
            raise forms.ValidationError("Le numéro doit compter 8 chiffres.")
        return f"+216{tel}"


# ------------------------------------------------------------------ service client
def service_client(request):
    """Page publique : un client connecté va droit à ses demandes ; un visiteur est invité à se connecter."""
    if request.user.is_authenticated and P.client_de(request) is not None:
        return redirect("boutique:mes_demandes")
    return render(request, "boutique/service_client.html")


@login_required
def mes_demandes(request):
    client = P.client_de(request)
    if client is None:
        return render(request, "boutique/comptes/compte.html", {"client": None})
    demandes = client.demandes.select_related("commande").order_by("-date_demande")
    return _rendu(request, "demandes.html", client, "demandes", demandes=demandes)


@login_required
def nouvelle_demande(request):
    client = P.client_de(request)
    if client is None:
        return render(request, "boutique/comptes/compte.html", {"client": None})
    commandes = list(client.commandes.order_by("-date_commande")[:NB_COMMANDES_PROPOSEES])
    if not commandes:
        messages.info(request, "Le service client répond aux questions sur une commande : tu n'en as pas encore.")
        return redirect("boutique:mes_demandes")
    initial = {}
    voulue = request.GET.get("commande")
    if voulue:
        if voulue not in {c.commande_id for c in commandes}:
            c = client.commandes.filter(commande_id=voulue).first()
            if c is not None:                       # plus ancienne que la liste : on l'ajoute en tête
                commandes.insert(0, c)
        initial["commande"] = voulue
    form = DemandeForm(request.POST or None, commandes=commandes, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            dem = SAV.creer_demande(client, d["commande"], d["motif"], d["message"], maintenant())
        except SAV.DemandeImpossible as e:
            messages.info(request, str(e))
            return redirect("boutique:mes_demandes")
        # clé « motif_demande » et non « motif » : dans la chaîne, « motif » est lu comme un motif de retour
        enregistrer("demande_client", request, client=client, commande=dem.commande, motif_demande=dem.motif)
        messages.success(request, f"Ta demande {dem.demande_id} est envoyée. La réponse s'affichera ici.")
        return redirect("boutique:mes_demandes")
    return _rendu(request, "nouvelle_demande.html", client, "demandes", form=form)


# ------------------------------------------------------------------ paramètres
@login_required
def parametres(request):
    client = P.client_de(request)
    if client is None:
        return render(request, "boutique/comptes/compte.html", {"client": None})
    action = request.POST.get("action") if request.method == "POST" else None
    profil = ProfilForm(request.POST if action == "profil" else None, initial={
        "telephone": client.telephone, "opt_in_email": client.opt_in_email, "opt_in_sms": client.opt_in_sms})
    mdp = PasswordChangeForm(request.user, request.POST if action == "mot_de_passe" else None)

    if action == "profil" and profil.is_valid():
        d = profil.cleaned_data
        client.telephone, client.opt_in_email, client.opt_in_sms = d["telephone"], d["opt_in_email"], d["opt_in_sms"]
        client.save(update_fields=["telephone", "opt_in_email", "opt_in_sms"])
        messages.success(request, "Tes coordonnées sont enregistrées.")
        return redirect("boutique:parametres")
    if action == "mot_de_passe" and mdp.is_valid():
        utilisateur = mdp.save()
        update_session_auth_hash(request, utilisateur)      # reste connecté après le changement
        messages.success(request, "Ton mot de passe est changé.")
        return redirect("boutique:parametres")
    return _rendu(request, "parametres.html", client, "parametres", profil=profil, mdp=mdp)
