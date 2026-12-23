"""
Application achats : le réapprovisionnement auprès des fournisseurs.
Commandes fournisseurs (10 370) et leurs lignes (11 793).
"""
from django.db import models
from django.db.models import F, Q


class CommandeFournisseur(models.Model):

    STATUTS = [
        ("en_cours", "En cours"),
        ("partiellement_receptionnee", "Partiellement réceptionnée"),
        ("receptionnee", "Réceptionnée"),
    ]

    commande_fournisseur_id = models.CharField("identifiant", max_length=12, primary_key=True)
    fournisseur = models.ForeignKey("referentiel.Fournisseur", on_delete=models.PROTECT,
                                    db_column="fournisseur_id", related_name="commandes_fournisseur")
    entrepot = models.ForeignKey("referentiel.Entrepot", on_delete=models.PROTECT,
                                 db_column="entrepot_id", related_name="commandes_fournisseur",
                                 verbose_name="entrepôt de livraison")
    date_commande = models.DateTimeField("date de commande")
    date_livraison_prevue = models.DateField("livraison prévue")
    date_reception = models.DateTimeField("date de réception", null=True, blank=True)
    statut = models.CharField(max_length=30, choices=STATUTS)
    montant_total_ht = models.DecimalField("montant total HT (DT)", max_digits=14, decimal_places=3)

    class Meta:
        db_table = "commande_fournisseur"
        ordering = ["commande_fournisseur_id"]
        verbose_name = "commande fournisseur"
        verbose_name_plural = "commandes fournisseurs"
        constraints = [
            # On ne reçoit pas une marchandise avant de l'avoir commandée
            models.CheckConstraint(
                condition=Q(date_reception__isnull=True) | Q(date_reception__gte=F("date_commande")),
                name="ck_cf_reception_apres_commande",
            ),
        ]

    def __str__(self):
        return self.commande_fournisseur_id


class LigneCommandeFournisseur(models.Model):

    ligne_cf_id = models.CharField("identifiant", max_length=12, primary_key=True)
    commande_fournisseur = models.ForeignKey(CommandeFournisseur, on_delete=models.CASCADE,
                                             db_column="commande_fournisseur_id", related_name="lignes",
                                             verbose_name="commande fournisseur")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT,
                                db_column="produit_id", related_name="lignes_achat")
    quantite_commandee = models.PositiveIntegerField("quantité commandée")
    # Vide tant que rien n'a été reçu
    quantite_recue = models.PositiveIntegerField("quantité reçue", null=True, blank=True)
    cout_unitaire_ht = models.DecimalField("coût unitaire HT (DT)", max_digits=12, decimal_places=3)
    montant_ligne_ht = models.DecimalField("montant HT (DT)", max_digits=14, decimal_places=3)

    class Meta:
        db_table = "ligne_commande_fournisseur"
        ordering = ["commande_fournisseur_id", "ligne_cf_id"]
        verbose_name = "ligne de commande fournisseur"
        verbose_name_plural = "lignes de commande fournisseur"
        constraints = [
            # Un produit apparaît une seule fois par commande fournisseur
            models.UniqueConstraint(fields=["commande_fournisseur", "produit"], name="uq_lcf_commande_produit"),
            # On ne reçoit jamais plus que ce qui a été commandé
            models.CheckConstraint(
                condition=Q(quantite_recue__isnull=True) | Q(quantite_recue__lte=F("quantite_commandee")),
                name="ck_lcf_recue_inferieure_commandee",
            ),
        ]

    def __str__(self):
        return self.ligne_cf_id
