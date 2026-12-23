"""
Application backoffice : le journal des actions du back-office Streamlit et les droits.

Chaque bouton du back-office passe par backoffice.journal.executer : contrôle du droit, appel de l'opération
métier (logistique, achats, stocks, marketing...) dans une transaction, puis une ligne dans ce journal, que
l'action réussisse, soit refusée ou échoue. Le journal n'est jamais modifié après coup.

Les droits sont des permissions de ce modèle, données aux 7 groupes (rôles) par la commande creer_roles.
"""
from django.conf import settings
from django.db import models


class JournalAction(models.Model):

    STATUTS = [("reussie", "Réussie"), ("refusee", "Refusée"), ("erreur", "Erreur")]

    horodatage = models.DateTimeField("horodatage")
    utilisateur = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                    related_name="actions_backoffice")
    nom_utilisateur = models.CharField("utilisateur", max_length=150)
    action = models.CharField(max_length=40)
    objet_type = models.CharField("type d'objet", max_length=30)
    objet_id = models.CharField("identifiant de l'objet", max_length=30)
    resume = models.CharField("résumé", max_length=300)
    avant = models.TextField("avant (JSON)", blank=True, default="")
    apres = models.TextField("après (JSON)", blank=True, default="")
    statut = models.CharField(max_length=10, choices=STATUTS)
    message = models.TextField(blank=True, default="")
    base = models.CharField("base", max_length=60)

    class Meta:
        db_table = "backoffice_journal_action"
        ordering = ["-horodatage", "-id"]
        verbose_name = "action du back-office"
        verbose_name_plural = "actions du back-office"
        default_permissions = ("view",)
        permissions = [
            ("agir_ventes", "Agir sur les commandes et les clients"),
            ("agir_logistique", "Agir sur les livraisons, retours et remboursements"),
            ("agir_achats", "Passer et réceptionner les commandes fournisseurs"),
            ("agir_stocks", "Ajuster les stocks"),
            ("agir_catalogue", "Créer et modifier les produits et les fournisseurs"),
            ("agir_marketing", "Créer les campagnes, coupons et promotions"),
            ("agir_finance", "Clôturer un mois"),
            ("administrer", "Gérer les utilisateurs et les paramètres"),
        ]

    def __str__(self):
        return f"{self.horodatage:%d/%m/%Y %H:%M} · {self.nom_utilisateur} · {self.action} · {self.objet_id}"


class ClotureMois(models.Model):
    """
    Un mois clos. Le relevé est figé au moment de la clôture (JSON) et ne se modifie plus :
    pas de réouverture. Le back-office le compare au même calcul refait aujourd'hui.
    """

    mois = models.DateField("mois (1er jour)", unique=True)
    cloture_le = models.DateTimeField("clôturé le")
    nom_utilisateur = models.CharField("clôturé par", max_length=150)
    base = models.CharField("base", max_length=60)
    photo_stock_prise = models.BooleanField("photo du stock prise à la clôture", default=False)
    releve = models.TextField("relevé figé (JSON)")

    class Meta:
        db_table = "backoffice_cloture_mois"
        ordering = ["mois"]
        verbose_name = "mois clos"
        verbose_name_plural = "mois clos"
        default_permissions = ("view",)

    def save(self, *args, **kwargs):
        if self.pk and ClotureMois.objects.filter(pk=self.pk).exists():
            raise ValueError("Un mois clos ne se modifie pas.")
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.mois:%m/%Y} clos le {self.cloture_le:%d/%m/%Y}"
