# Tableaux de bord

7 rapports Power BI au format `.pbip` : du texte, donc relu et suivi dans Git comme du code.

| Dossier | Contenu | Source |
|---|---|---|
| `synthese/` | 6 rapports de pilotage, TB-1 à TB-6, 14 pages | cubes de TuniShop_OLAP, en connexion directe |
| `analyses/` | TB-7, analyses et modèles, 7 pages | vues `courant` de TuniShop_ANALYTICS, en import |
| `descriptifs/` | une fiche par rapport : public, question, indicateurs, visuels | |
| `tests/` | contrôles sans Power BI | |

| Rapport | Question |
|---|---|
| [TB-1 Direction](descriptifs/TB1_Direction.md) | L'activité va-t-elle mieux ou moins bien que l'an dernier ? |
| [TB-2 Ventes](descriptifs/TB2_Ventes.md) | Qu'est-ce qui fait le chiffre d'affaires, et où perd-on des commandes ? |
| [TB-3 Stock](descriptifs/TB3_Stock.md) | Combien vaut le stock, et où manque-t-il ? |
| [TB-4 Achats](descriptifs/TB4_Achats.md) | Quels fournisseurs livrent ce qui est commandé, et à l'heure ? |
| [TB-5 Livraisons](descriptifs/TB5_Livraisons.md) | Les colis arrivent-ils à temps, et pourquoi reviennent-ils ? |
| [TB-6 Marketing et clients](descriptifs/TB6_Marketing_Clients.md) | Quelles campagnes rapportent, et les clients reviennent-ils ? |
| [TB-7 Analyses](descriptifs/TB7_Analyses.md) | Que disent les analyses et les modèles, et peut-on s'y fier ? |

## Aperçu

![TB-1 Direction](../12_recette/07_tableaux_de_bord/captures/01_direction_synthese.png)

![TB-5 Refus et cible de retour](../12_recette/07_tableaux_de_bord/captures/12_livraisons_refus_cible.png)

Les 21 pages sont dans la [recette](../12_recette/07_tableaux_de_bord).

## Ouvrir un rapport

1. Power BI Desktop, version de 2026 ou plus récente.
2. Traiter les cubes : `python 06_cubes_ssas/cubes.py traiter`.
3. Ouvrir le `.pbip` du rapport.
4. Actualiser.

Les cubes sont lus sur `localhost\DEV`. Pour une autre instance, changer `modelReference.json` dans chaque dossier `.SemanticModel`.
TB-7 lit SQL Server sur `localhost` : les paramètres `Serveur` et `Base` se changent dans Power BI.

## Règles communes

- Aucun calcul dans les rapports de synthèse : chaque chiffre vient d'une mesure du cube.
- Première ligne de cartes : la valeur. Deuxième ligne : l'évolution contre l'année précédente, à période comparable.
- Vert : mieux. Gris : stable. Rouge : moins bien. Bleu : sans jugement.
- L'année 2026 est choisie à l'ouverture.
- Les cartes portent un libellé français. Le nom de la mesure du cube est dans la fiche du rapport.

## Tester

```
python -m unittest discover -s 08_tableaux_de_bord/tests
```

Les tests vérifient que chaque champ affiché existe dans le cube ou dans le modèle, et que chaque rapport vise la bonne base.
