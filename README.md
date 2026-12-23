# TuniShop · Plateforme data et e-commerce de bout en bout

**Sarra Abdeljaouad** · projet en construction

TuniShop est une enseigne tunisienne de vente en ligne **fictive**. Toutes les données sont **synthétiques**.

Le projet suit une commande de bout en bout : elle est passée dans une boutique, enregistrée dans une base vivante, contrôlée et rangée la nuit, puis retrouvée le lendemain dans les rapports, les modèles et les écrans métier.

![Architecture globale](docs/architecture/schemas/01_architecture_globale.png)

## Organisation

Le dépôt suit le chemin de la donnée.

| Dossier | Contenu | État |
|---|---|---|
| [00_cadrage](00_cadrage) | Note de cadrage, besoins, business case, registre des décisions | Fait |
| [01_donnees_reference](01_donnees_reference) | Données 2023 à 2025, extrait sale, générateur, contrôle | Fait |
| [02_boutique_django](02_boutique_django) | Boutique en ligne et base vivante | À venir |
| [03_simulation](03_simulation) | Activité simulée de 2026 | À venir |
| [04_staging](04_staging) | Lecture des changements, nettoyage, intégration | À venir |
| [05_entrepot_dwh](05_entrepot_dwh) | Entrepôt en étoile, chargement SSIS | À venir |
| [06_cubes_ssas](06_cubes_ssas) | 6 cubes multidimensionnels | À venir |
| [07_analyses_ml](07_analyses_ml) | Exploration, data mining, modèles | À venir |
| [08_tableaux_de_bord](08_tableaux_de_bord) | 7 rapports Power BI | À venir |
| [09_applications_streamlit](09_applications_streamlit) | Back-office et vue 360 | À venir |
| [10_automatisation](10_automatisation) | SQL Server Agent, Airflow | À venir |
| [11_qualite_derive](11_qualite_derive) | Contrôles de nuit, suivi de la dérive | À venir |
| [12_recette](12_recette) | Une recette par étape, puis de bout en bout | En cours |
| [docs](docs) | Architecture, dictionnaire, indicateurs, règles, lignage | Fait |
| [installation](installation) | Création des bases et des droits | À venir |

## Vérifier les données

```powershell
python 01_donnees_reference\controler_donnees.py
```

## Licence

Code sous licence MIT. Données synthétiques, sans personne ni entreprise réelle.
