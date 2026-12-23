"""
Application clients : les clients de TuniShop (16 000 dans le jeu de données).

Un client peut avoir un compte de connexion à la boutique (modèle User de
Django). Les clients historiques n'en ont pas : ils en
obtiendront un en réactivant leur espace ; les nouveaux clients en créent
un à l'inscription.
"""
from django.conf import settings
from django.db import models


class Client(models.Model):

    TYPES = [("particulier", "Particulier"), ("professionnel", "Professionnel")]
    GENRES = [("F", "Femme"), ("M", "Homme")]
    CANAUX_INSCRIPTION = [
        ("acces_direct", "Accès direct"),
        ("application_mobile", "Application mobile"),
        ("moteur_recherche_payant", "Moteur de recherche payant"),
        ("parrainage", "Parrainage"),
        ("recherche_naturelle", "Recherche naturelle"),
        ("reseaux_sociaux", "Réseaux sociaux"),
    ]
    SEGMENTS = [("aucun", "Aucun"), ("bronze", "Bronze"), ("argent", "Argent"), ("or", "Or")]

    client_id = models.CharField("identifiant", max_length=10, primary_key=True)
    type_client = models.CharField("type", max_length=15, choices=TYPES)
    prenom = models.CharField("prénom", max_length=30)
    nom = models.CharField(max_length=30)
    genre = models.CharField(max_length=1, choices=GENRES)
    date_naissance = models.DateField("date de naissance", null=True, blank=True)
    # Pour les professionnels seulement : NULL pour les particuliers
    raison_sociale = models.CharField("raison sociale", max_length=60, null=True, blank=True)
    matricule_fiscal = models.CharField("matricule fiscal", max_length=20, null=True, blank=True)
    # Pas unique : le jeu de données contient quelques emails partagés par plusieurs clients
    email = models.EmailField(max_length=80, null=True, blank=True)
    telephone = models.CharField("téléphone", max_length=15)
    gouvernorat = models.ForeignKey(
        "referentiel.Gouvernorat",
        on_delete=models.PROTECT,
        db_column="gouvernorat_id",
        related_name="clients",
    )
    ville = models.CharField(max_length=30)
    date_inscription = models.DateTimeField("date d'inscription")
    canal_inscription = models.CharField("canal d'inscription", max_length=25, choices=CANAUX_INSCRIPTION)
    campagne_acquisition = models.ForeignKey(
        "marketing.Campagne",
        on_delete=models.PROTECT,
        db_column="campagne_acquisition_id",
        null=True,
        blank=True,
        related_name="clients_acquis",
        verbose_name="campagne d'acquisition",
    )
    opt_in_email = models.BooleanField("accepte les emails", default=False)
    opt_in_sms = models.BooleanField("accepte les SMS", default=False)
    segment_fidelite = models.CharField("segment de fidélité", max_length=10, choices=SEGMENTS, default="aucun")
    # Compte de connexion à la boutique : vide pour les clients historiques
    compte = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,               # supprimer le compte ne supprime pas le client
        null=True,
        blank=True,
        related_name="client",
        verbose_name="compte de connexion",
    )

    class Meta:
        db_table = "client"
        ordering = ["client_id"]
        verbose_name = "client"
        verbose_name_plural = "clients"

    def __str__(self):
        if self.type_client == "professionnel" and self.raison_sociale:
            return f"{self.client_id} · {self.raison_sociale}"
        return f"{self.client_id} · {self.prenom} {self.nom}"


class Adresse(models.Model):
    """
    Adresse de livraison d'un client. Donnée personnelle : elle
    sera masquée dans les écrans du back-office. Les clients historiques n'en
    ont pas : le jeu de données ne garde que le gouvernorat et la ville.
    """
    adresse_id = models.BigAutoField("identifiant", primary_key=True)
    client = models.ForeignKey(Client, on_delete=models.CASCADE, related_name="adresses")
    nom_complet = models.CharField("nom et prénom", max_length=70)
    telephone = models.CharField("téléphone", max_length=15)
    ligne_adresse = models.CharField("adresse", max_length=120)
    ville = models.CharField(max_length=30)
    gouvernorat = models.ForeignKey("referentiel.Gouvernorat", on_delete=models.PROTECT,
                                    db_column="gouvernorat_id", related_name="adresses")
    est_principale = models.BooleanField("adresse principale", default=False)
    cree_le = models.DateTimeField("créée le")

    class Meta:
        db_table = "adresse"
        ordering = ["-est_principale", "-cree_le"]
        verbose_name = "adresse"

    def __str__(self):
        return f"{self.nom_complet} · {self.ville}"
