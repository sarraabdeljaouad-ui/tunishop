"""
Application commandes : le cœur des ventes.
Commandes (66 268), lignes de commande (115 903) et paiements (64 493).
"""
from django.db import models

MODES_PAIEMENT = [
    ("carte_bancaire", "Carte bancaire"),
    ("carte_prepayee", "Carte prépayée"),
    ("paiement_a_la_livraison", "Paiement à la livraison"),
    ("portefeuille_mobile", "Portefeuille mobile"),
    ("virement", "Virement"),
]


def montant(libelle):
    """Montant en dinars, avec 3 décimales (millimes)."""
    return models.DecimalField(libelle, max_digits=12, decimal_places=3)


class Commande(models.Model):

    CANAUX = [("application_mobile", "Application mobile"), ("reseaux_sociaux", "Réseaux sociaux"),
              ("site_web", "Site web")]
    APPAREILS = [("mobile", "Mobile"), ("ordinateur", "Ordinateur"), ("tablette", "Tablette")]
    STATUTS = [
        ("en_preparation", "En préparation"),
        ("expediee", "Expédiée"),
        ("livree", "Livrée"),
        ("livraison_echouee", "Livraison échouée"),
        ("partiellement_retournee", "Partiellement retournée"),
        ("retournee", "Retournée"),
        ("annulee", "Annulée"),
        ("paiement_echoue", "Paiement échoué"),
    ]
    MOTIFS_ANNULATION = [("annulation_client", "Annulation par le client"), ("rupture_stock", "Rupture de stock")]

    commande_id = models.CharField("identifiant", max_length=12, primary_key=True)
    client = models.ForeignKey("clients.Client", on_delete=models.PROTECT,
                               db_column="client_id", related_name="commandes")
    date_commande = models.DateTimeField("date de commande")
    canal = models.CharField(max_length=20, choices=CANAUX)
    appareil = models.CharField(max_length=12, choices=APPAREILS)
    gouvernorat_livraison = models.ForeignKey("referentiel.Gouvernorat", on_delete=models.PROTECT,
                                              db_column="gouvernorat_livraison_id",
                                              related_name="commandes",
                                              verbose_name="gouvernorat de livraison")
    ville_livraison = models.CharField("ville de livraison", max_length=30)
    # Facultatif : 2 206 commandes n'ont jamais été affectées à un entrepôt
    entrepot = models.ForeignKey("referentiel.Entrepot", on_delete=models.PROTECT,
                                 db_column="entrepot_id", null=True, blank=True,
                                 related_name="commandes", verbose_name="entrepôt")
    campagne = models.ForeignKey("marketing.Campagne", on_delete=models.PROTECT,
                                 db_column="campagne_id", null=True, blank=True,
                                 related_name="commandes")
    coupon = models.ForeignKey("marketing.Coupon", on_delete=models.PROTECT,
                               db_column="code_coupon", null=True, blank=True,
                               related_name="commandes")
    mode_paiement = models.CharField("mode de paiement", max_length=25, choices=MODES_PAIEMENT)
    nb_lignes = models.PositiveSmallIntegerField("nombre de lignes")
    nb_articles = models.PositiveSmallIntegerField("nombre d'articles")
    sous_total_ttc = montant("sous-total TTC (DT)")
    remise_coupon_ttc = montant("remise coupon TTC (DT)")
    frais_livraison_ttc = montant("frais de livraison TTC (DT)")
    montant_total_ttc = montant("montant total TTC (DT)")
    statut_commande = models.CharField("statut", max_length=25, choices=STATUTS)
    motif_annulation = models.CharField("motif d'annulation", max_length=20, choices=MOTIFS_ANNULATION,
                                        null=True, blank=True)
    date_annulation = models.DateTimeField("date d'annulation", null=True, blank=True)
    est_premiere_commande = models.BooleanField("première commande du client", default=False)
    # Commandes passées en boutique ; vide pour l'historique.
    adresse = models.ForeignKey("clients.Adresse", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="commandes", verbose_name="adresse de livraison")

    class Meta:
        db_table = "commande"
        ordering = ["commande_id"]
        verbose_name = "commande"
        verbose_name_plural = "commandes"

    def __str__(self):
        return self.commande_id


class LigneCommande(models.Model):
    """Un produit dans une commande. Prix et coût sont figés au moment de la vente."""

    ligne_id = models.CharField("identifiant", max_length=12, primary_key=True)
    commande = models.ForeignKey(Commande, on_delete=models.CASCADE,
                                 db_column="commande_id", related_name="lignes")
    num_ligne = models.PositiveSmallIntegerField("n° de ligne")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT,
                                db_column="produit_id", related_name="lignes_commande")
    quantite = models.PositiveSmallIntegerField("quantité")
    prix_catalogue_ttc = montant("prix catalogue TTC (DT)")
    remise_promo_unitaire_ttc = montant("remise promo unitaire TTC (DT)")
    prix_unitaire_ttc = montant("prix unitaire TTC (DT)")
    taux_tva = models.PositiveSmallIntegerField("taux de TVA (%)")
    montant_ligne_ttc = montant("montant TTC (DT)")
    montant_ligne_ht = montant("montant HT (DT)")
    montant_tva = montant("montant TVA (DT)")
    cout_achat_unitaire_ht = montant("coût d'achat unitaire HT (DT)")
    # Taille ou pointure choisie, sans stock par taille.
    taille = models.CharField(max_length=5, null=True, blank=True)

    class Meta:
        db_table = "ligne_commande"
        ordering = ["commande_id", "num_ligne"]
        verbose_name = "ligne de commande"
        verbose_name_plural = "lignes de commande"
        constraints = [
            models.UniqueConstraint(fields=["commande", "num_ligne"], name="uq_ligne_commande_num"),
        ]

    def __str__(self):
        return self.ligne_id


class Paiement(models.Model):
    """Une tentative de paiement (jusqu'à 3 par commande)."""

    STATUTS = [("reussi", "Réussi"), ("encaisse", "Encaissé"), ("echoue", "Échoué")]
    CODES_ERREUR = [
        ("authentification_3ds_echouee", "Authentification 3-D Secure échouée"),
        ("carte_expiree", "Carte expirée"),
        ("delai_depasse", "Délai dépassé"),
        ("fonds_insuffisants", "Fonds insuffisants"),
        ("refus_banque", "Refus de la banque"),
    ]

    paiement_id = models.CharField("identifiant", max_length=12, primary_key=True)
    commande = models.ForeignKey(Commande, on_delete=models.CASCADE,
                                 db_column="commande_id", related_name="paiements")
    num_tentative = models.PositiveSmallIntegerField("n° de tentative")
    mode_paiement = models.CharField("mode de paiement", max_length=25, choices=MODES_PAIEMENT)
    montant_ttc = montant("montant TTC (DT)")
    statut_paiement = models.CharField("statut", max_length=10, choices=STATUTS)
    code_erreur = models.CharField("code d'erreur", max_length=30, choices=CODES_ERREUR, null=True, blank=True)
    date_paiement = models.DateTimeField("date de paiement")
    prestataire = models.CharField(max_length=30)
    reference_transaction = models.CharField("référence de transaction", max_length=20, unique=True)
    date_reversement = models.DateField("date de reversement", null=True, blank=True)

    class Meta:
        db_table = "paiement"
        ordering = ["commande_id", "num_tentative"]
        verbose_name = "paiement"
        verbose_name_plural = "paiements"
        constraints = [
            models.UniqueConstraint(fields=["commande", "num_tentative"], name="uq_paiement_tentative"),
        ]

    def __str__(self):
        return self.paiement_id
