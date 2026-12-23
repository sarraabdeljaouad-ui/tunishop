"""
Application marketing : campagnes, coupons et dépenses quotidiennes.

Le lien entre coupon et campagne est stocké une seule fois : le coupon
pointe vers sa campagne. Le code coupon d'une campagne se
retrouve par jointure.
"""
from django.db import models

CANAUX = [
    ("emailing", "Emailing"),
    ("facebook_ads", "Facebook Ads"),
    ("google_ads", "Google Ads"),
    ("influence", "Influence"),
    ("instagram_ads", "Instagram Ads"),
    ("sms", "SMS"),
    ("tiktok_ads", "TikTok Ads"),
]


class Campagne(models.Model):
    """Une campagne marketing (152 dans le jeu de données)."""

    OBJECTIFS = [("acquisition", "Acquisition"), ("conversion", "Conversion"), ("fidelisation", "Fidélisation")]
    THEMES = [
        ("bf", "Black Friday"), ("ete", "Été"), ("fin_annee", "Fin d'année"),
        ("permanent", "Permanent"), ("pre_fitr", "Avant l'Aïd el-Fitr"),
        ("ramadan", "Ramadan"), ("rentree", "Rentrée"), ("soldes", "Soldes"),
    ]

    campagne_id = models.CharField("identifiant", max_length=10, primary_key=True)
    nom_campagne = models.CharField("nom", max_length=80)
    canal = models.CharField(max_length=20, choices=CANAUX)
    objectif = models.CharField(max_length=20, choices=OBJECTIFS)
    theme = models.CharField("thème", max_length=20, choices=THEMES)
    categorie_ciblee = models.ForeignKey(
        "catalogue.Categorie",
        on_delete=models.PROTECT,
        db_column="categorie_ciblee_id",
        null=True,                               # 112 campagnes ne ciblent aucune catégorie
        blank=True,
        related_name="campagnes",
        verbose_name="catégorie ciblée",
    )
    date_debut = models.DateField("début")
    date_fin = models.DateField("fin")
    budget_ht = models.DecimalField("budget HT (DT)", max_digits=12, decimal_places=3)

    class Meta:
        db_table = "campagne"
        ordering = ["campagne_id"]
        verbose_name = "campagne"
        verbose_name_plural = "campagnes"

    def __str__(self):
        return f"{self.campagne_id} · {self.nom_campagne}"


class Coupon(models.Model):
    """Un code de réduction (68 dans le jeu de données). Le code lui-même est la clé."""

    TYPES = [("montant_fixe", "Montant fixe"), ("pourcentage", "Pourcentage")]

    code_coupon = models.CharField("code", max_length=20, primary_key=True)
    type_remise = models.CharField("type de remise", max_length=15, choices=TYPES)
    valeur = models.DecimalField(max_digits=8, decimal_places=2)
    montant_min_ttc = models.DecimalField("montant minimum TTC (DT)", max_digits=10, decimal_places=3)
    plafond_remise_ttc = models.DecimalField("plafond de remise TTC (DT)", max_digits=10, decimal_places=3,
                                             null=True, blank=True)
    date_debut = models.DateField("début")
    date_fin = models.DateField("fin", null=True, blank=True)      # vide = sans date de fin
    campagne = models.ForeignKey(
        Campagne,
        on_delete=models.PROTECT,
        db_column="campagne_id",
        null=True,
        blank=True,
        related_name="coupons",
    )
    reserve_premiere_commande = models.BooleanField("réservé à la première commande", default=False)

    class Meta:
        db_table = "coupon"
        ordering = ["code_coupon"]
        verbose_name = "coupon"
        verbose_name_plural = "coupons"

    def __str__(self):
        return self.code_coupon


class DepenseMarketing(models.Model):
    """La dépense et les résultats d'une campagne pour un jour (3 427 dans le jeu de données)."""

    depense_id = models.CharField("identifiant", max_length=10, primary_key=True)
    campagne = models.ForeignKey(
        Campagne,
        on_delete=models.CASCADE,
        db_column="campagne_id",
        related_name="depenses",
    )
    date = models.DateField()
    canal = models.CharField(max_length=20, choices=CANAUX)
    depense_ht = models.DecimalField("dépense HT (DT)", max_digits=12, decimal_places=3)
    impressions = models.PositiveIntegerField()
    clics = models.PositiveIntegerField()
    commandes_attribuees = models.PositiveSmallIntegerField("commandes attribuées")
    nouveaux_clients_attribues = models.PositiveSmallIntegerField("nouveaux clients attribués")
    ca_attribue_ttc = models.DecimalField("CA attribué TTC (DT)", max_digits=12, decimal_places=3)

    class Meta:
        db_table = "depense_marketing"
        ordering = ["campagne_id", "date"]
        verbose_name = "dépense marketing"
        verbose_name_plural = "dépenses marketing"
        constraints = [
            # Une seule ligne par campagne et par jour (vérifié sur le jeu de données : 0 doublon)
            models.UniqueConstraint(fields=["campagne", "date"], name="uq_depense_campagne_date"),
        ]

    def __str__(self):
        return f"{self.campagne_id} · {self.date}"


class Promotion(models.Model):
    """
    Un prix promotionnel, pour un produit et une période (soldes ou Black Friday).
    Le prix promo se calcule au moment de la vente : prix catalogue × (1 - taux), au « ,900 » inférieur
    (règle de l'historique, gen_part2.py), jamais au-dessus du prix catalogue.
    """

    THEMES = [("soldes", "Soldes"), ("bf", "Black Friday")]

    promotion_id = models.CharField("identifiant", max_length=10, primary_key=True)
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT, db_column="produit_id",
                                related_name="promotions")
    theme = models.CharField("thème", max_length=10, choices=THEMES)
    date_debut = models.DateField("début")
    date_fin = models.DateField("fin")
    taux_remise = models.DecimalField("taux de remise", max_digits=4, decimal_places=3)

    class Meta:
        db_table = "promotion"
        ordering = ["date_debut", "produit_id"]
        verbose_name = "promotion"
        verbose_name_plural = "promotions"
        constraints = [
            models.UniqueConstraint(fields=["produit", "date_debut"], name="uq_promotion_produit_debut"),
            models.CheckConstraint(condition=models.Q(taux_remise__gt=0) & models.Q(taux_remise__lt=1),
                                   name="ck_promotion_taux"),
            models.CheckConstraint(condition=models.Q(date_fin__gte=models.F("date_debut")),
                                   name="ck_promotion_dates"),
        ]

    def __str__(self):
        return f"{self.produit_id} · -{self.taux_remise:.0%} · {self.date_debut:%d/%m/%Y}"
