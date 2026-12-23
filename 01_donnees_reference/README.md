# Données de référence

Toutes les données sont fictives. Elles couvrent l'activité du 01/01/2023 au 31/12/2025.

| Élément | Contenu | Usage |
|---|---|---|
| `reference/` | 22 tables propres et cohérentes | Historique de la boutique, valeurs de contrôle des indicateurs |
| `referentiels/dim_calendrier.csv` | Calendrier de 2023 à 2027 | Dimension date |
| `extrait_sale/` | Les mêmes données, avec leurs anomalies | Test automatique du nettoyage |
| `generateur/` | Code qui produit ces données | Les refaire à l'identique |
| `regles_metier.md` | Fonctionnement de l'entreprise simulée | Comprendre les données |
| `empreintes.csv` | SHA-256 de chaque fichier | Prouver que rien n'a changé |

## Contrôler

```powershell
python 01_donnees_reference\controler_donnees.py
```

Le script vérifie les fichiers, les volumes, 22 clés primaires et 37 clés étrangères. Il ne modifie rien.

## Refaire les données

```powershell
pip install numpy pandas
python 01_donnees_reference\generateur\generer_tunishop.py
```

Le résultat arrive dans `generateur/tunishop_dataset/`, qui n'est pas publié. Essai du 23/12/2026 : les 22 tables de `reference/` sont refaites à l'octet près. L'extrait sale aussi, sauf son calendrier, prolongé ensuite jusqu'à fin 2026.

## À savoir

- `reference/dim_calendrier.csv` s'arrête à fin 2025. La chaîne utilise celui de `referentiels/`, qui contient les mêmes jours et les deux années suivantes.
- Le générateur produit aussi la liste des anomalies injectées. Elle n'est pas publiée : c'est le corrigé du test.
