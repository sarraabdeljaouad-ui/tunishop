"""
Application catalogue : les catégories et les produits de TuniShop.

Les champs reprennent exactement les colonnes du jeu de données TuniShop
(produits.csv, categories.csv, produits_prix_historique.csv), pour que
l'import de l'historique et le staging de l'historique restent simples.
"""
from django.db import models


class Categorie(models.Model):
    """Une sous-catégorie du catalogue (19 dans le jeu de données), rangée dans une catégorie (9)."""

    # Clé primaire = identifiant du jeu de données (CAT01...), pas un numéro automatique
    categorie_id = models.CharField("identifiant", max_length=10, primary_key=True)
    categorie = models.CharField("catégorie", max_length=50)
    sous_categorie = models.CharField("sous-catégorie", max_length=60)
    taux_tva = models.PositiveSmallIntegerField("taux de TVA (%)")
    taux_retour_cible = models.DecimalField("taux de retour cible", max_digits=5, decimal_places=4)
    marge_brute_cible = models.DecimalField("marge brute cible", max_digits=5, decimal_places=4)

    class Meta:
        db_table = "categorie"                  # nom de la table dans SQL Server
        ordering = ["categorie", "sous_categorie"]
        verbose_name = "catégorie"
        verbose_name_plural = "catégories"

    def __str__(self):
        # Texte affiché partout où Django montre une catégorie (listes, menus)
        return f"{self.categorie} · {self.sous_categorie}"


class Produit(models.Model):
    """Un produit vendu par TuniShop (596 dans le jeu de données)."""

    class Statut(models.TextChoices):
        # Valeur stockée en base, puis libellé affiché
        ACTIF = "actif", "Actif"
        ARRETE = "arrete", "Arrêté"

    produit_id = models.CharField("identifiant", max_length=10, primary_key=True)
    sku = models.CharField("SKU", max_length=20, unique=True)
    nom_produit = models.CharField("nom", max_length=120)
    categorie = models.ForeignKey(
        Categorie,
        on_delete=models.PROTECT,               # interdit de supprimer une catégorie qui a des produits
        db_column="categorie_id",               # nom de colonne identique au jeu de données
        related_name="produits",
        verbose_name="catégorie",
    )
    marque = models.CharField(max_length=50)
    # Champ ajouté après les produits. null=True : les 596 produits existaient déjà sans
    # fournisseur au moment de la migration ; l'import le renseigne ensuite.
    # blank=False : un formulaire exige quand même un fournisseur pour un
    # nouveau produit. Le contrôle SQL vérifie qu'aucun produit n'en manque.
    fournisseur = models.ForeignKey(
        "referentiel.Fournisseur",               # modèle d'une autre application
        on_delete=models.PROTECT,
        db_column="fournisseur_id",
        null=True,
        blank=False,
        related_name="produits",
    )
    prix_catalogue_ttc_actuel = models.DecimalField("prix TTC (DT)", max_digits=12, decimal_places=3)
    cout_achat_unitaire_ht_actuel = models.DecimalField("coût d'achat HT (DT)", max_digits=12, decimal_places=3)
    taux_tva = models.PositiveSmallIntegerField("taux de TVA (%)")
    poids_kg = models.DecimalField("poids (kg)", max_digits=7, decimal_places=3)
    date_lancement = models.DateField("date de lancement")
    date_arret = models.DateField("date d'arrêt", null=True, blank=True)
    statut_produit = models.CharField("statut", max_length=10, choices=Statut.choices, default=Statut.ACTIF)

    class Meta:
        db_table = "produit"
        ordering = ["produit_id"]
        verbose_name = "produit"
        verbose_name_plural = "produits"

    def __str__(self):
        return f"{self.produit_id} · {self.nom_produit}"


class PrixHistorique(models.Model):
    """Une période passée de prix et de coût d'un produit (1 601 dans le jeu de données).

    Le prix en cours est sur le produit lui-même ; cette table garde les
    anciens prix. Elle servira au sujet data SCD type 2.
    """

    prix_id = models.CharField("identifiant", max_length=10, primary_key=True)
    produit = models.ForeignKey(
        Produit,
        on_delete=models.CASCADE,                # l'historique disparaît avec son produit
        db_column="produit_id",
        related_name="prix_historique",
    )
    date_debut = models.DateField("début")
    date_fin = models.DateField("fin")
    prix_catalogue_ttc = models.DecimalField("prix TTC (DT)", max_digits=12, decimal_places=3)
    cout_achat_unitaire_ht = models.DecimalField("coût d'achat HT (DT)", max_digits=12, decimal_places=3)
    est_prix_actuel = models.BooleanField("prix actuel", default=False)

    class Meta:
        db_table = "prix_historique"
        ordering = ["produit_id", "date_debut"]
        verbose_name = "prix historique"
        verbose_name_plural = "historique des prix"

    def __str__(self):
        return f"{self.produit_id} · {self.date_debut} au {self.date_fin}"
