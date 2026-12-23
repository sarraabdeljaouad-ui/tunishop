"""
Traces de la simulation.

Chaque lancement de « python manage.py simuler » est une exécution. Pour chaque
jour simulé, on garde le facteur du calendrier, la cible de commandes et le
nombre de sessions produites : c'est ce que contrôle analyser_annee.
"""
from django.db import models


class Execution(models.Model):
    STATUTS = [("en_cours", "En cours"), ("terminee", "Terminée"), ("annulee", "Annulée")]

    execution_id = models.BigAutoField("identifiant", primary_key=True)
    lancee_le = models.DateTimeField("lancée le (heure réelle)")
    du = models.DateField("premier jour simulé")
    au = models.DateField("dernier jour simulé")
    graine = models.PositiveIntegerField()
    total_cible = models.PositiveIntegerField("commandes visées du 01/01 au 10/12")
    base = models.CharField(max_length=60)
    statut = models.CharField(max_length=10, choices=STATUTS, default="en_cours")
    sessions = models.PositiveIntegerField(default=0)
    # Les compteurs d'identifiants au début et à la fin. Les lignes créées
    # par l'exécution sont celles dont le numéro tombe entre les deux (annulation).
    compteurs_debut = models.JSONField(null=True, blank=True)
    compteurs_fin = models.JSONField(null=True, blank=True)

    class Meta:
        db_table = "simulation_execution"
        ordering = ["-execution_id"]
        verbose_name = "exécution de la simulation"
        verbose_name_plural = "exécutions de la simulation"

    def __str__(self):
        return f"Simulation {self.execution_id} · {self.du:%d/%m/%Y} au {self.au:%d/%m/%Y}"


class Jour(models.Model):
    execution = models.ForeignKey(Execution, on_delete=models.CASCADE, related_name="jours")
    jour = models.DateField()
    facteur = models.DecimalField("facteur du calendrier", max_digits=6, decimal_places=4)
    periode = models.CharField("période commerciale", max_length=20)
    tags = models.CharField(max_length=80, blank=True)
    cible_commandes = models.PositiveIntegerField("commandes visées")
    sessions = models.PositiveIntegerField("sessions produites", default=0)
    inscriptions = models.PositiveIntegerField(default=0)
    reactivations = models.PositiveIntegerField("réactivations", default=0)
    acheteurs = models.PositiveIntegerField("clients venus pour commander", default=0)
    commandes = models.PositiveIntegerField("commandes créées", default=0)
    paiements_echoues = models.PositiveIntegerField("dont paiement échoué", default=0)
    impossibles = models.PositiveIntegerField("achats impossibles (panier vide, rupture)", default=0)
    abandons = models.PositiveIntegerField("paniers abandonnés", default=0)
    apres_commande = models.JSONField("après-commande du jour", null=True, blank=True)
    stocks = models.JSONField("stocks et achats du jour", null=True, blank=True)
    marketing = models.JSONField("marketing du jour", null=True, blank=True)

    class Meta:
        db_table = "simulation_jour"
        ordering = ["execution", "jour"]
        constraints = [models.UniqueConstraint(fields=["execution", "jour"], name="uq_simulation_jour")]

    def __str__(self):
        return f"{self.jour:%d/%m/%Y} · {self.cible_commandes} commandes visées"


class CompteSimule(models.Model):
    """
    Un client que la simulation a inscrit, ou un client historique qu'elle a
    réactivé. Sert à annuler une exécution sur la base d'essai.
    """
    ACTIONS = [("inscription", "Inscription"), ("reactivation", "Réactivation")]

    execution = models.ForeignKey(Execution, on_delete=models.CASCADE, related_name="comptes")
    client = models.ForeignKey("clients.Client", on_delete=models.CASCADE, db_column="client_id",
                               related_name="+")
    action = models.CharField(max_length=12, choices=ACTIONS)
    jour = models.DateField()

    class Meta:
        db_table = "simulation_compte"
        ordering = ["execution", "jour"]
        verbose_name = "compte créé par la simulation"
        verbose_name_plural = "comptes créés par la simulation"


class CommandeSimulee(models.Model):
    """Une commande passée par la simulation : sert à annuler une exécution."""
    execution = models.ForeignKey(Execution, on_delete=models.CASCADE, related_name="commandes")
    commande_id = models.CharField(max_length=12, unique=True)
    jour = models.DateField()

    class Meta:
        db_table = "simulation_commande"
        ordering = ["commande_id"]
        verbose_name = "commande passée par la simulation"
        verbose_name_plural = "commandes passées par la simulation"


class ModificationSimulee(models.Model):
    """
    L'état d'avant d'une ligne qui existait avant l'exécution et que l'après-commande
    a modifiée (une commande de 2025 livrée en janvier 2026, par exemple). L'annulation la remet telle quelle.
    """
    execution = models.ForeignKey(Execution, on_delete=models.CASCADE, related_name="modifications")
    modele = models.CharField(max_length=40)
    cle = models.CharField(max_length=20)
    avant = models.TextField("ligne avant (JSON Django)")

    class Meta:
        db_table = "simulation_modification"
        constraints = [models.UniqueConstraint(fields=["execution", "modele", "cle"], name="uq_simulation_modification")]
        verbose_name = "ligne modifiée par la simulation"
        verbose_name_plural = "lignes modifiées par la simulation"
