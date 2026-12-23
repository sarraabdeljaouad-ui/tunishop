from django.db import models


class CompteurIdentifiant(models.Model):
    """
    Dernier numéro attribué pour chaque préfixe d'identifiant (CMD, LIG, PAY...).

    Les nouveaux enregistrements gardent le format du jeu de données :
    CMD0066269 suit CMD0066268. La ligne du compteur est verrouillée pendant
    la transaction qui crée l'enregistrement : deux commandes passées au même
    instant ne peuvent pas recevoir le même numéro.
    """
    prefixe = models.CharField("préfixe", max_length=5, primary_key=True)
    dernier_numero = models.PositiveIntegerField("dernier numéro attribué")
    largeur = models.PositiveSmallIntegerField("nombre de chiffres")
    table_cible = models.CharField("table", max_length=40)

    class Meta:
        db_table = "compteur_identifiant"
        verbose_name = "compteur d'identifiants"
        verbose_name_plural = "compteurs d'identifiants"
        constraints = [
            models.CheckConstraint(condition=models.Q(largeur__gte=4) & models.Q(largeur__lte=10),
                                   name="ck_compteur_largeur"),
        ]

    def __str__(self):
        return f"{self.prefixe} : {self.prefixe}{self.dernier_numero:0{self.largeur}d}"


class Panier(models.Model):
    """
    Panier en base (et non en session seule) : l'entonnoir de conversion
    doit pouvoir compter les paniers abandonnés.

    Un visiteur anonyme a un panier rattaché à sa session ; à la connexion,
    ce panier est fusionné dans celui du client.
    """
    STATUTS = [("actif", "Actif"), ("commande", "Transformé en commande"), ("fusionne", "Fusionné")]

    panier_id = models.BigAutoField("identifiant", primary_key=True)
    session_cle = models.CharField("session", max_length=40, null=True, blank=True)
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, null=True, blank=True,
                               related_name="paniers")
    statut = models.CharField(max_length=10, choices=STATUTS, default="actif")
    code_coupon = models.ForeignKey("marketing.Coupon", on_delete=models.SET_NULL, null=True, blank=True,
                                    db_column="code_coupon", related_name="paniers")
    cree_le = models.DateTimeField("créé le")
    modifie_le = models.DateTimeField("modifié le")

    class Meta:
        db_table = "panier"
        indexes = [models.Index(fields=["session_cle", "statut"], name="ix_panier_session"),
                   models.Index(fields=["client", "statut"], name="ix_panier_client")]

    def __str__(self):
        return f"Panier {self.panier_id} ({self.get_statut_display()})"


class LignePanier(models.Model):
    ligne_panier_id = models.BigAutoField("identifiant", primary_key=True)
    panier = models.ForeignKey(Panier, on_delete=models.CASCADE, related_name="lignes")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT, related_name="lignes_panier")
    taille = models.CharField(max_length=5, null=True, blank=True)
    quantite = models.PositiveSmallIntegerField("quantité")
    ajoute_le = models.DateTimeField("ajouté le")

    class Meta:
        db_table = "ligne_panier"
        ordering = ["ajoute_le"]
        constraints = [
            models.UniqueConstraint(fields=["panier", "produit", "taille"], name="uq_ligne_panier_produit_taille"),
            # 20 au plus : plafond des professionnels ; 10 pour les particuliers, vérifié par la boutique
            models.CheckConstraint(condition=models.Q(quantite__gte=1) & models.Q(quantite__lte=20),
                                   name="ck_ligne_panier_quantite_1_20"),
        ]


class Favori(models.Model):
    favori_id = models.BigAutoField("identifiant", primary_key=True)
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, related_name="favoris")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.CASCADE, related_name="favoris")
    ajoute_le = models.DateTimeField("ajouté le")

    class Meta:
        db_table = "favori"
        ordering = ["-ajoute_le"]
        constraints = [models.UniqueConstraint(fields=["client", "produit"], name="uq_favori_client_produit")]
