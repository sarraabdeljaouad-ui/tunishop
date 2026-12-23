"""
Application sav (service après-vente) : remboursements (8 815) et avis clients (9 314).
"""
from django.db import models


class Remboursement(models.Model):
    """Un remboursement : retour d'article, annulation ou geste commercial."""

    TYPES = [("retour", "Retour"), ("annulation", "Annulation"), ("geste_commercial", "Geste commercial")]
    MOTIFS = [
        ("annulation_client", "Annulation par le client"),
        ("changement_d_avis", "Changement d'avis"),
        ("colis_endommage", "Colis endommagé"),
        ("echec_livraison", "Échec de livraison"),
        ("erreur_de_preparation", "Erreur de préparation"),
        ("livraison_trop_tardive", "Livraison trop tardive"),
        ("ne_correspond_pas_a_la_description", "Ne correspond pas à la description"),
        ("produit_defectueux", "Produit défectueux"),
        ("qualite_decevante", "Qualité décevante"),
        ("retard_livraison", "Retard de livraison"),
        ("rupture_stock", "Rupture de stock"),
        ("taille_inadaptee", "Taille inadaptée"),
    ]
    MODES = [
        ("bon_achat", "Bon d'achat"),
        ("carte_bancaire", "Carte bancaire"),
        ("carte_prepayee", "Carte prépayée"),
        ("portefeuille_mobile", "Portefeuille mobile"),
        ("virement", "Virement"),
    ]
    STATUTS = [("en_cours", "En cours"), ("rembourse", "Remboursé"), ("refuse", "Refusé")]
    ETATS = [("revendable", "Revendable"), ("non_revendable", "Non revendable")]

    remboursement_id = models.CharField("identifiant", max_length=12, primary_key=True)
    commande = models.ForeignKey("commandes.Commande", on_delete=models.CASCADE,
                                 db_column="commande_id", related_name="remboursements")
    # Vide (1 507 cas) quand le remboursement porte sur toute la commande (annulation)
    ligne = models.ForeignKey("commandes.LigneCommande", on_delete=models.CASCADE,
                              db_column="ligne_id", null=True, blank=True,
                              related_name="remboursements", verbose_name="ligne de commande")
    type_remboursement = models.CharField("type", max_length=20, choices=TYPES)
    motif = models.CharField(max_length=40, choices=MOTIFS)
    quantite = models.PositiveSmallIntegerField("quantité", null=True, blank=True)
    montant_rembourse_ttc = models.DecimalField("montant remboursé TTC (DT)", max_digits=12, decimal_places=3)
    montant_demande_ttc = models.DecimalField("montant demandé TTC (DT)", max_digits=12, decimal_places=3)
    date_demande = models.DateTimeField("date de la demande")
    date_reception_retour = models.DateTimeField("réception du retour", null=True, blank=True)
    date_remboursement = models.DateTimeField("date du remboursement", null=True, blank=True)
    mode_remboursement = models.CharField("mode de remboursement", max_length=20, choices=MODES)
    statut = models.CharField(max_length=10, choices=STATUTS)
    etat_article = models.CharField("état de l'article", max_length=15, choices=ETATS, null=True, blank=True)

    class Meta:
        db_table = "remboursement"
        ordering = ["remboursement_id"]
        verbose_name = "remboursement"
        verbose_name_plural = "remboursements"
        constraints = [
            # Règle métier garantie par la base : on ne rembourse jamais plus que demandé
            models.CheckConstraint(
                condition=models.Q(montant_rembourse_ttc__lte=models.F("montant_demande_ttc")),
                name="ck_rembourse_inferieur_demande",
            ),
        ]

    def __str__(self):
        return self.remboursement_id


class Avis(models.Model):
    """L'avis d'un client sur un produit acheté (un avis par ligne de commande)."""

    avis_id = models.CharField("identifiant", max_length=12, primary_key=True)
    commande = models.ForeignKey("commandes.Commande", on_delete=models.CASCADE,
                                 db_column="commande_id", related_name="avis")
    ligne = models.OneToOneField("commandes.LigneCommande", on_delete=models.CASCADE,
                                 db_column="ligne_id", related_name="avis",
                                 verbose_name="ligne de commande")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.CASCADE,
                                db_column="produit_id", related_name="avis")
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE,
                               db_column="client_id", related_name="avis")
    date_avis = models.DateTimeField("date de l'avis")
    note = models.PositiveSmallIntegerField()
    commentaire = models.TextField(null=True, blank=True)
    achat_verifie = models.BooleanField("achat vérifié", default=True)

    class Meta:
        db_table = "avis"
        ordering = ["avis_id"]
        verbose_name = "avis"
        verbose_name_plural = "avis"
        constraints = [
            # La note va de 1 à 5 étoiles
            models.CheckConstraint(condition=models.Q(note__gte=1, note__lte=5), name="ck_avis_note_1_5"),
        ]

    def __str__(self):
        return f"{self.avis_id} · {self.note}/5"


class DemandeClient(models.Model):
    """
    Une demande au service client, liée à une commande.

    Le client l'écrit dans son espace ; le back-office y répond (lot C de la 6.2).
    Aucun e-mail n'est envoyé : le client lit la réponse dans « Mes demandes ».
    Le message et la réponse restent dans l'OLTP : le DWH ne reçoit que l'événement
    « demande_client » (date, commande, motif).
    """

    MOTIFS = [
        ("retard_livraison", "Retard de livraison"),
        ("article_abime", "Article abîmé ou non conforme"),
        ("remboursement", "Remboursement"),
        ("autre", "Autre question"),
    ]
    STATUTS = [("ouverte", "Ouverte"), ("repondue", "Répondue"), ("close", "Close")]

    demande_id = models.CharField("identifiant", max_length=12, primary_key=True)
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE,
                               db_column="client_id", related_name="demandes")
    commande = models.ForeignKey("commandes.Commande", on_delete=models.CASCADE,
                                 db_column="commande_id", related_name="demandes")
    motif = models.CharField(max_length=20, choices=MOTIFS)
    message = models.TextField()
    statut = models.CharField(max_length=10, choices=STATUTS, default="ouverte")
    date_demande = models.DateTimeField("date de la demande")
    reponse = models.TextField("réponse", null=True, blank=True)
    date_reponse = models.DateTimeField("date de la réponse", null=True, blank=True)
    nom_repondant = models.CharField("répondu par", max_length=150, null=True, blank=True)

    class Meta:
        db_table = "demande_client"
        ordering = ["-date_demande"]
        verbose_name = "demande au service client"
        verbose_name_plural = "demandes au service client"
        constraints = [
            models.CheckConstraint(condition=models.Q(statut__in=["ouverte", "repondue", "close"]),
                                   name="ck_demande_statut"),
        ]
        indexes = [models.Index(fields=["commande", "statut"], name="ix_demande_commande_statut")]

    def __str__(self):
        return f"{self.demande_id} · {self.commande_id} · {self.get_statut_display()}"
