from django.db import models


class Evenement(models.Model):
    """
    Journal du parcours client dans la boutique : une ligne par action.

    C'est la matière première de l'entonnoir de conversion et du
    flux CDC. Une ligne n'est jamais modifiée ni supprimée.
    """
    TYPES = [
        ("page_vue", "Page vue"),
        ("recherche", "Recherche"),
        ("vue_produit", "Vue d'une fiche produit"),
        ("ajout_panier", "Ajout au panier"),
        ("retrait_panier", "Retrait du panier"),
        ("debut_commande", "Début de commande"),
        ("choix_livraison", "Choix de la livraison"),
        ("paiement_tente", "Paiement tenté"),
        ("paiement_refuse", "Paiement refusé"),
        ("commande_confirmee", "Commande confirmée"),
        ("commande_annulee", "Commande annulée"),
        ("retour_demande", "Retour demandé"),
        ("avis_publie", "Avis publié"),      
        ("demande_client", "Demande au service client"),
    ]

    evenement_id = models.BigAutoField("identifiant", primary_key=True)
    horodatage = models.DateTimeField()
    session_cle = models.CharField("session", max_length=40)
    client = models.ForeignKey("clients.Client", on_delete=models.SET_NULL, null=True, blank=True,
                               related_name="evenements")
    type_evenement = models.CharField("type", max_length=20, choices=TYPES)
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.SET_NULL, null=True, blank=True,
                                related_name="evenements")
    commande = models.ForeignKey("commandes.Commande", on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name="evenements")
    valeur = models.DecimalField("valeur (DT)", max_digits=12, decimal_places=3, null=True, blank=True)
    details = models.JSONField("détails", null=True, blank=True)

    class Meta:
        db_table = "evenement"
        verbose_name = "événement"
        ordering = ["-horodatage"]
        indexes = [
            models.Index(fields=["type_evenement", "horodatage"], name="ix_evt_type_date"),
            models.Index(fields=["session_cle", "horodatage"], name="ix_evt_session_date"),
        ]

    def __str__(self):
        return f"{self.horodatage:%d/%m/%Y %H:%M} · {self.get_type_evenement_display()}"
