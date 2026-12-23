"""
Application referentiel : les données de base, qui changent rarement.
Gouvernorats, entrepôts, transporteurs et fournisseurs.

Les fournisseurs sont ici (et non dans les achats) pour que le catalogue
puisse pointer vers eux sans dépendance circulaire.
"""
from django.db import models


class Gouvernorat(models.Model):
    """Un des 24 gouvernorats tunisiens, rattaché à un entrepôt."""

    gouvernorat_id = models.CharField("identifiant", max_length=5, primary_key=True)
    gouvernorat = models.CharField("gouvernorat", max_length=30)
    region = models.CharField("région", max_length=20)
    # Référence croisée : l'entrepôt pointe aussi vers un gouvernorat.
    # null=True permet de créer les gouvernorats avant les entrepôts,
    # puis de renseigner le rattachement (voir importer_referentiel).
    entrepot_rattachement = models.ForeignKey(
        "Entrepot",
        on_delete=models.PROTECT,
        db_column="entrepot_rattachement_id",
        null=True,
        related_name="gouvernorats_rattaches",
        verbose_name="entrepôt de rattachement",
    )
    zone_livraison = models.CharField("zone de livraison", max_length=5)

    class Meta:
        db_table = "gouvernorat"
        ordering = ["gouvernorat_id"]
        verbose_name = "gouvernorat"
        verbose_name_plural = "gouvernorats"

    def __str__(self):
        return self.gouvernorat


class Entrepot(models.Model):
    """Un des 3 entrepôts de TuniShop."""

    entrepot_id = models.CharField("identifiant", max_length=5, primary_key=True)
    nom_entrepot = models.CharField("nom", max_length=50)
    ville = models.CharField(max_length=30)
    gouvernorat = models.ForeignKey(
        Gouvernorat,
        on_delete=models.PROTECT,
        db_column="gouvernorat_id",
        related_name="entrepots",
    )
    date_ouverture = models.DateField("date d'ouverture")
    surface_m2 = models.PositiveIntegerField("surface (m²)")

    class Meta:
        db_table = "entrepot"
        ordering = ["entrepot_id"]
        verbose_name = "entrepôt"
        verbose_name_plural = "entrepôts"

    def __str__(self):
        return self.nom_entrepot


class Transporteur(models.Model):
    """Un des 4 transporteurs partenaires."""

    transporteur_id = models.CharField("identifiant", max_length=5, primary_key=True)
    nom_transporteur = models.CharField("nom", max_length=30)
    couverture = models.CharField(max_length=30)
    cout_base_ht = models.DecimalField("coût de base HT (DT)", max_digits=8, decimal_places=3)
    ecart_delai_moyen_j = models.DecimalField("écart de délai moyen (jours)", max_digits=4, decimal_places=1)
    date_debut_contrat = models.DateField("début du contrat")

    class Meta:
        db_table = "transporteur"
        ordering = ["transporteur_id"]
        verbose_name = "transporteur"
        verbose_name_plural = "transporteurs"

    def __str__(self):
        return self.nom_transporteur


class Fournisseur(models.Model):
    """Un des 40 fournisseurs de TuniShop."""

    fournisseur_id = models.CharField("identifiant", max_length=10, primary_key=True)
    nom_fournisseur = models.CharField("nom", max_length=60)
    pays = models.CharField(max_length=30)
    delai_appro_moyen_j = models.PositiveSmallIntegerField("délai d'approvisionnement moyen (jours)")
    conditions_paiement = models.CharField("conditions de paiement", max_length=50)
    fiabilite_livraison = models.DecimalField("fiabilité de livraison annoncée", max_digits=5, decimal_places=4)
    email_contact = models.EmailField("email de contact", max_length=80)

    class Meta:
        db_table = "fournisseur"
        ordering = ["fournisseur_id"]
        verbose_name = "fournisseur"
        verbose_name_plural = "fournisseurs"

    def __str__(self):
        return f"{self.fournisseur_id} · {self.nom_fournisseur}"
