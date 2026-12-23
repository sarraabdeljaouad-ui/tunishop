"""Pages de compte : connexion, déconnexion, inscription, réactivation, mon compte."""
from django.contrib import messages
from django import forms
from django.contrib.auth import login, logout
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .campagnes import CANAL_INSCRIPTION, campagne_de_la_session, noter_arrivee
from .commande import session_simulee
from .comptes import (ConnexionForm, InscriptionForm, ReactivationConfirmationForm, ReactivationForm,
                      client_du_jeton)


class Connexion(LoginView):
    template_name = "boutique/comptes/connexion.html"
    authentication_form = ConnexionForm
    redirect_authenticated_user = True


@require_POST
def deconnexion(request):
    logout(request)
    messages.info(request, "Tu es déconnecté.")
    return redirect("boutique:accueil")



def _suite(request):
    suivant = request.POST.get("next") or request.GET.get("next")
    if suivant and url_has_allowed_host_and_scheme(suivant, allowed_hosts={request.get_host()}):
        return suivant
    return "boutique:compte"


def inscription(request):
    if request.user.is_authenticated:
        return redirect("boutique:compte")
    noter_arrivee(request)                            # « Crée ton compte » depuis une publicité
    form = InscriptionForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        sim = session_simulee(request)
        campagne = campagne_de_la_session(request)
        if campagne:
            client = form.creer(CANAL_INSCRIPTION[campagne.canal], campagne)
        else:
            client = form.creer(sim.get("canal_inscription", "acces_direct") if sim else "acces_direct")
        login(request, client.compte, backend="django.contrib.auth.backends.ModelBackend")
        messages.success(request, f"Bienvenue {client.prenom} ! Ton compte {client.client_id} est créé.")
        return redirect(_suite(request))
    return render(request, "boutique/comptes/inscription.html", {"form": form})


def reactivation(request):
    """La demande ne crée rien ; elle envoie un lien à l'email du client."""
    if request.user.is_authenticated:
        return redirect("boutique:compte")
    form = ReactivationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.envoyer_lien(request)
        return redirect("boutique:reactivation_envoyee")
    return render(request, "boutique/comptes/reactivation.html", {"form": form})


def reactivation_envoyee(request):
    return render(request, "boutique/comptes/reactivation_envoyee.html")


def reactivation_confirmer(request, jeton):
    """Le lien reçu par email : choix du mot de passe, puis connexion."""
    if request.user.is_authenticated:
        return redirect("boutique:compte")
    client = client_du_jeton(jeton)
    if client is None:
        return render(request, "boutique/comptes/reactivation_confirmer.html", {"lien_invalide": True}, status=400)
    form = ReactivationConfirmationForm(client, request.POST or None)
    if request.method == "POST" and form.is_valid():
        try:
            client = form.activer()
        except forms.ValidationError as e:
            form.add_error(None, e)
        else:
            login(request, client.compte, backend="django.contrib.auth.backends.ModelBackend")
            messages.success(request, f"Content de te revoir, {client.prenom} ! Ton espace est réactivé.")
            return redirect("boutique:compte")
    return render(request, "boutique/comptes/reactivation_confirmer.html", {"form": form, "client": client})
