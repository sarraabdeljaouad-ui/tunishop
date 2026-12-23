"""
Application logistique : l'expédition et la livraison des commandes
(61 793 livraisons dans le jeu de données, une par commande expédiée).
"""
from django.db import models


class Livraison(models.Model):

    STATUTS = [
        ("en_preparation", "En préparation"),
        ("en_transit", "En transit"),
        ("livree", "Livrée"),
        ("echec_retour_expediteur", "Échec, retour à l'expéditeur"),
    ]

    livraison_id = models.CharField("identifiant", max_length=12, primary_key=True)
    # OneToOneField : une commande a au plus une livraison (vérifié : 61 793 commandes distinctes)
    commande = models.OneToOneField("commandes.Commande", on_delete=models.CASCADE,
                                    db_column="commande_id", related_name="livraison")
    entrepot = models.ForeignKey("referentiel.Entrepot", on_delete=models.PROTECT,
                                 db_column="entrepot_id", related_name="livraisons",
                                 verbose_name="entrepôt")
    transporteur = models.ForeignKey("referentiel.Transporteur", on_delete=models.PROTECT,
                                     db_column="transporteur_id", related_name="livraisons")
    gouvernorat_destination = models.ForeignKey("referentiel.Gouvernorat", on_delete=models.PROTECT,
                                                db_column="gouvernorat_destination_id",
                                                related_name="livraisons",
                                                verbose_name="gouvernorat de destination")
    date_expedition = models.DateTimeField("date d'expédition", null=True, blank=True)
    date_livraison_prevue = models.DateField("date de livraison prévue")
    date_livraison_reelle = models.DateTimeField("date de livraison réelle", null=True, blank=True)
    date_dernier_evenement = models.DateTimeField("date du dernier événement", null=True, blank=True)
    statut_livraison = models.CharField("statut", max_length=25, choices=STATUTS)
    nb_tentatives = models.PositiveSmallIntegerField("nombre de tentatives", null=True, blank=True)
    poids_kg = models.DecimalField("poids (kg)", max_digits=8, decimal_places=3)
    cout_transport_ht = models.DecimalField("coût de transport HT (DT)", max_digits=12, decimal_places=3)

    class Meta:
        db_table = "livraison"
        ordering = ["livraison_id"]
        verbose_name = "livraison"
        verbose_name_plural = "livraisons"

    def __str__(self):
        return f"{self.livraison_id} · {self.commande_id}"

    @property
    def est_en_retard(self):
        """Vrai si la livraison est arrivée après la date prévue (calcul, pas une colonne)."""
        if self.date_livraison_reelle is None:
            return None
        return self.date_livraison_reelle.date() > self.date_livraison_prevue
