"""
Comptes clients de la boutique : inscription, connexion, réactivation.

Règles :
- l'identifiant de connexion est l'email, en minuscules ;
- une nouvelle inscription exige un email qui n'existe nulle part ;
- un client historique (sans compte) réactive son espace avec
  son email et son téléphone ; si son email est partagé par plusieurs
  clients (21 cas), la réactivation en ligne est refusée ;
- la réactivation passe par un lien envoyé à l'email du client (jeton signé, valable
  PASSWORD_RESET_TIMEOUT, une heure) ; le mot de passe n'est choisi qu'en ouvrant ce lien, ce qui prouve
  que la personne lit cette boîte mail. En démonstration, le message s'affiche dans la console.
"""
import re

from django import forms
from django.conf import settings
from django.core import signing
from django.core.mail import send_mail
from django.urls import reverse
from django.contrib.auth import get_user_model, password_validation
from django.contrib.auth.forms import AuthenticationForm
from django.db import transaction

from clients.models import Client
from referentiel.models import Gouvernorat
from tunishop.horloge import maintenant

from .identifiants import prochain_identifiant

User = get_user_model()


def normaliser_email(email):
    return (email or "").strip().lower()


def chiffres_telephone(tel):
    """« +216 91 778 955 » et « 91778955 » donnent tous deux « 91778955 »."""
    chiffres = re.sub(r"\D", "", tel or "")
    return chiffres[-8:]


def clients_par_email(email):
    return Client.objects.filter(email__iexact=normaliser_email(email))


# ------------------------------------------------------------------ connexion
class ConnexionForm(AuthenticationForm):
    username = forms.EmailField(label="Email", widget=forms.EmailInput(attrs={"autofocus": True}))

    def clean_username(self):
        return normaliser_email(self.cleaned_data["username"])

    error_messages = {
        "invalid_login": "Email ou mot de passe incorrect.",
        "inactive": "Ce compte est désactivé.",
    }


# ------------------------------------------------------------------ mot de passe
class _MotDePasse(forms.Form):
    mot_de_passe = forms.CharField(label="Mot de passe", widget=forms.PasswordInput, strip=False,
                                   help_text="8 caractères au moins, pas seulement des chiffres.")
    confirmation = forms.CharField(label="Confirmation", widget=forms.PasswordInput, strip=False)

    def clean(self):
        d = super().clean()
        if d.get("mot_de_passe") and d.get("mot_de_passe") != d.get("confirmation"):
            self.add_error("confirmation", "Les deux mots de passe sont différents.")
        elif d.get("mot_de_passe"):
            try:
                password_validation.validate_password(d["mot_de_passe"])
            except forms.ValidationError as e:
                self.add_error("mot_de_passe", e)
        return d


# ------------------------------------------------------------------ inscription
# Règle de conception. Le jeu de données compte 3 clients inscrits à 16 ans (2022 et 2023) :
# écart de l'historique, signalé aux contrôles de qualité. Les inscrits de 2025 ont tous 19 ans au moins.
AGE_MINIMUM = 18
MATRICULE = re.compile(r"^\d{7}[A-Z]/[A-Z]/[A-Z]/\d{3}$")   # format du jeu de données, ex. 3483297X/B/M/000


def age_le(naissance, jour):
    return jour.year - naissance.year - ((jour.month, jour.day) < (naissance.month, naissance.day))


class InscriptionForm(_MotDePasse):
    """
    Particulier : date de naissance obligatoire, 18 ans au moins.
    Professionnel : raison sociale et matricule fiscal obligatoires, pas de date de naissance.
    C'est la règle du jeu de données : les 15 703 particuliers ont une date de naissance, les 297 professionnels non.
    """
    type_client = forms.ChoiceField(label="Tu es", choices=Client.TYPES, initial="particulier",
                                    widget=forms.RadioSelect)
    prenom = forms.CharField(label="Prénom", max_length=30)
    nom = forms.CharField(label="Nom", max_length=30)
    genre = forms.ChoiceField(label="Genre", choices=Client.GENRES, widget=forms.RadioSelect)
    date_naissance = forms.DateField(label="Date de naissance", required=False,
                                     widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                                     help_text="Particuliers : 18 ans au moins.")
    raison_sociale = forms.CharField(label="Raison sociale", max_length=60, required=False,
                                     help_text="Professionnels seulement.")
    matricule_fiscal = forms.CharField(label="Matricule fiscal", max_length=20, required=False,
                                       help_text="Professionnels seulement, ex. 1234567A/B/M/000")
    email = forms.EmailField(label="Email", max_length=80)
    telephone = forms.CharField(label="Téléphone", max_length=15, help_text="8 chiffres, ex. 91 778 955")
    gouvernorat = forms.ModelChoiceField(label="Gouvernorat", queryset=Gouvernorat.objects.order_by("gouvernorat"),
                                         empty_label="Choisir")
    ville = forms.CharField(label="Ville", max_length=30)
    opt_in_email = forms.BooleanField(label="J'accepte de recevoir les offres par email", required=False)
    opt_in_sms = forms.BooleanField(label="J'accepte de recevoir les offres par SMS", required=False)

    field_order = ["type_client", "prenom", "nom", "genre", "date_naissance", "raison_sociale", "matricule_fiscal",
                   "email", "telephone", "gouvernorat", "ville", "mot_de_passe", "confirmation",
                   "opt_in_email", "opt_in_sms"]

    def clean(self):
        d = super().clean()
        if d.get("type_client") == "professionnel":
            d["date_naissance"] = None
            if not d.get("raison_sociale", "").strip():
                self.add_error("raison_sociale", "La raison sociale est obligatoire pour un professionnel.")
            mf = (d.get("matricule_fiscal") or "").strip().upper()
            if not MATRICULE.match(mf):
                self.add_error("matricule_fiscal", "Format attendu : 7 chiffres et une lettre, puis trois codes "
                                                   "séparés par /, ex. 1234567A/B/M/000.")
            d["matricule_fiscal"] = mf
        elif d.get("type_client") == "particulier":
            d["raison_sociale"] = d["matricule_fiscal"] = None
            naissance = d.get("date_naissance")
            if naissance is None:
                if "date_naissance" not in self.errors:
                    self.add_error("date_naissance", "La date de naissance est obligatoire pour un particulier.")
            elif age_le(naissance, maintenant().date()) < AGE_MINIMUM:
                self.add_error("date_naissance", f"Il faut avoir {AGE_MINIMUM} ans pour créer un compte.")
            elif naissance.year < 1900:
                self.add_error("date_naissance", "Vérifie l'année de naissance.")
        return d

    def clean_email(self):
        email = normaliser_email(self.cleaned_data["email"])
        if clients_par_email(email).exists():
            raise forms.ValidationError(
                "Cet email appartient déjà à un client TuniShop. Si tu as déjà commandé chez nous, "
                "réactive ton espace au lieu de créer un compte.", code="email_client")
        if User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("Un compte existe déjà avec cet email.", code="email_compte")
        return email

    def clean_telephone(self):
        tel = chiffres_telephone(self.cleaned_data["telephone"])
        if len(tel) != 8:
            raise forms.ValidationError("Le numéro doit compter 8 chiffres.")
        return f"+216{tel}"

    @transaction.atomic
    def creer(self, canal_inscription="acces_direct", campagne=None):
        """
        Le canal vaut « acces_direct » pour un vrai visiteur ; la simulation porte le sien.
        arrivé par une campagne, le client la reçoit comme campagne d'acquisition.
        """
        d = self.cleaned_data
        compte = User.objects.create_user(username=d["email"], email=d["email"], password=d["mot_de_passe"],
                                          first_name=d["prenom"], last_name=d["nom"])
        return Client.objects.create(
            client_id=prochain_identifiant("CLI"), type_client=d["type_client"],
            prenom=d["prenom"], nom=d["nom"], genre=d["genre"], date_naissance=d["date_naissance"],
            raison_sociale=d["raison_sociale"] or None, matricule_fiscal=d["matricule_fiscal"] or None,
            email=d["email"], telephone=d["telephone"],
            gouvernorat=d["gouvernorat"], ville=d["ville"], date_inscription=maintenant(),
            canal_inscription=canal_inscription, opt_in_email=d["opt_in_email"], opt_in_sms=d["opt_in_sms"],
            segment_fidelite="aucun", compte=compte, campagne_acquisition=campagne,
        )


# ------------------------------------------------------------------ réactivation (par lien)
SEL_REACTIVATION = "tunishop.boutique.reactivation"


def jeton_reactivation(client):
    """Jeton signé (SECRET_KEY) qui porte le client et son email : changer l'email l'annule."""
    return signing.dumps({"c": client.client_id, "e": normaliser_email(client.email)}, salt=SEL_REACTIVATION)


def client_du_jeton(jeton):
    """Le client à réactiver, ou None si le jeton est faux, expiré, déjà utilisé ou si l'email a changé."""
    try:
        d = signing.loads(jeton, salt=SEL_REACTIVATION, max_age=settings.PASSWORD_RESET_TIMEOUT)
    except signing.BadSignature:                       # SignatureExpired en hérite
        return None
    client = Client.objects.filter(client_id=d.get("c")).first()
    if client is None or client.compte_id or normaliser_email(client.email) != d.get("e"):
        return None
    if User.objects.filter(username__iexact=normaliser_email(client.email)).exists():
        return None
    return client


class ReactivationForm(forms.Form):
    """Email et téléphone ; si tout correspond, un lien part à cet email."""
    email = forms.EmailField(label="Email utilisé pour tes commandes", max_length=80)
    telephone = forms.CharField(label="Téléphone enregistré", max_length=15)

    def clean(self):
        d = super().clean()
        email, tel = d.get("email"), d.get("telephone")
        if not email or not tel:
            return d
        candidats = list(clients_par_email(email))
        if len(candidats) > 1:
            raise forms.ValidationError(
                "Cet email est enregistré sur plusieurs fiches clients. Pour protéger ces comptes, "
                "la réactivation en ligne n'est pas possible : contacte le service client.", code="email_partage")
        client = candidats[0] if candidats else None
        # Même message si l'email est inconnu ou si le téléphone ne correspond pas :
        # on ne révèle pas quels emails sont clients.
        if client is None or chiffres_telephone(client.telephone) != chiffres_telephone(tel):
            raise forms.ValidationError("Aucun client ne correspond à cet email et à ce téléphone.", code="inconnu")
        if client.compte_id:
            raise forms.ValidationError("Cet espace est déjà activé : connecte-toi.", code="deja_actif")
        if User.objects.filter(username__iexact=normaliser_email(email)).exists():
            raise forms.ValidationError("Un compte existe déjà avec cet email.", code="email_compte")
        self.client = client
        return d

    def envoyer_lien(self, request):
        c = self.client
        lien = request.build_absolute_uri(reverse("boutique:reactivation_confirmer", args=[jeton_reactivation(c)]))
        send_mail(
            "TuniShop : réactive ton espace client",
            f"Bonjour {c.prenom},\n\nPour réactiver ton espace TuniShop et choisir ton mot de passe, ouvre ce lien "
            f"(valable une heure) :\n{lien}\n\nSi tu n'as rien demandé, ignore ce message : rien ne change.\n",
            None, [c.email])


class ReactivationConfirmationForm(_MotDePasse):
    """Seconde étape, depuis le lien : choix du mot de passe, puis création du compte."""

    def __init__(self, client, *args, **kwargs):
        self.client = client
        super().__init__(*args, **kwargs)

    @transaction.atomic
    def activer(self):
        c = Client.objects.select_for_update().get(pk=self.client.pk)
        email = normaliser_email(c.email)
        if c.compte_id or User.objects.filter(username__iexact=email).exists():
            raise forms.ValidationError("Cet espace est déjà activé : connecte-toi.", code="deja_actif")
        compte = User.objects.create_user(username=email, email=email, password=self.cleaned_data["mot_de_passe"],
                                          first_name=c.prenom, last_name=c.nom)
        c.compte = compte
        c.save(update_fields=["compte"])
        return c
