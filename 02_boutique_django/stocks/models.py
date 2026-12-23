"""
Application stocks : les mouvements de stock (140 184) et les inventaires
de fin de mois (56 562).

Le stock d'un produit dans un entrepôt est la somme de ses mouvements :
une entrée est positive, une sortie négative.
"""
from django.db import models
from django.db.models import Q

# Sens attendu de chaque type de mouvement (vérifié sur tout le jeu de données)
SORTIES = ["vente", "mise_au_rebut"]
ENTREES = ["stock_initial", "annulation_commande", "reception_fournisseur",
           "retour_echec_livraison", "retour_client", "retour_client_non_revendable"]


class MouvementStock(models.Model):

    TYPES = [
        ("stock_initial", "Stock initial"),
        ("vente", "Vente"),
        ("annulation_commande", "Annulation de commande"),
        ("reception_fournisseur", "Réception fournisseur"),
        ("retour_client", "Retour client"),
        ("retour_client_non_revendable", "Retour client non revendable"),
        ("retour_echec_livraison", "Retour après échec de livraison"),
        ("mise_au_rebut", "Mise au rebut"),
        ("ajustement_inventaire", "Ajustement d'inventaire"),
    ]

    mouvement_id = models.CharField("identifiant", max_length=12, primary_key=True)
    date_mouvement = models.DateTimeField("date du mouvement")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT,
                                db_column="produit_id", related_name="mouvements_stock")
    entrepot = models.ForeignKey("referentiel.Entrepot", on_delete=models.PROTECT,
                                 db_column="entrepot_id", related_name="mouvements_stock",
                                 verbose_name="entrepôt")
    type_mouvement = models.CharField("type", max_length=30, choices=TYPES)
    quantite = models.IntegerField("quantité")       # signée : + entrée, - sortie
    # Pièce d'origine (commande, réception, inventaire...) : plusieurs tables
    # possibles, donc pas de clé étrangère
    reference_id = models.CharField("référence", max_length=20)
    cout_unitaire_ht = models.DecimalField("coût unitaire HT (DT)", max_digits=12, decimal_places=3)

    class Meta:
        db_table = "mouvement_stock"
        ordering = ["date_mouvement", "mouvement_id"]
        verbose_name = "mouvement de stock"
        verbose_name_plural = "mouvements de stock"
        indexes = [
            # Accélère le calcul du stock d'un produit dans un entrepôt
            models.Index(fields=["produit", "entrepot", "date_mouvement"], name="ix_mvt_produit_entrepot"),
        ]
        constraints = [
            # Le signe de la quantité doit correspondre au type de mouvement
            models.CheckConstraint(
                condition=(Q(type_mouvement__in=SORTIES) & Q(quantite__lt=0))
                | (Q(type_mouvement__in=ENTREES) & Q(quantite__gt=0))
                | (Q(type_mouvement="ajustement_inventaire") & ~Q(quantite=0)),
                name="ck_mvt_signe_selon_type",
            ),
        ]

    def __str__(self):
        return f"{self.mouvement_id} · {self.type_mouvement} {self.quantite:+d}"


class InventaireMensuel(models.Model):
    """Le stock d'un produit dans un entrepôt au dernier jour du mois."""

    inventaire_id = models.CharField("identifiant", max_length=12, primary_key=True)
    date_inventaire = models.DateField("date d'inventaire")
    produit = models.ForeignKey("catalogue.Produit", on_delete=models.PROTECT,
                                db_column="produit_id", related_name="inventaires")
    entrepot = models.ForeignKey("referentiel.Entrepot", on_delete=models.PROTECT,
                                 db_column="entrepot_id", related_name="inventaires",
                                 verbose_name="entrepôt")
    stock_fin_mois = models.PositiveIntegerField("stock de fin de mois")   # jamais négatif
    quantite_en_commande = models.PositiveIntegerField("quantité en commande")
    cout_unitaire_ht = models.DecimalField("coût unitaire HT (DT)", max_digits=12, decimal_places=3)
    valeur_stock_ht = models.DecimalField("valeur du stock HT (DT)", max_digits=14, decimal_places=3)

    class Meta:
        db_table = "inventaire_mensuel"
        ordering = ["date_inventaire", "produit_id", "entrepot_id"]
        verbose_name = "inventaire mensuel"
        verbose_name_plural = "inventaires mensuels"
        constraints = [
            models.UniqueConstraint(fields=["produit", "entrepot", "date_inventaire"],
                                    name="uq_inventaire_produit_entrepot_date"),
        ]

    def __str__(self):
        return f"{self.produit_id} · {self.entrepot_id} · {self.date_inventaire}"
