# Qualité et dérive

| Élément | Rôle | État |
|---|---|---|
| `sql/01_exceptions.sql` | Cas historiques connus, chacun avec son motif | Fait |
| `sql/02_controles_nuit.sql` | 14 contrôles joués chaque nuit, avant les cubes | Fait |
| Suivi des modèles | Dérive des données et des scores | À venir |

Un contrôle bloquant en échec arrête la nuit : les cubes gardent les données de la veille. Un simple avertissement laisse passer.

```powershell
python 05_entrepot_dwh\charger_entrepot.py exceptions --suffixe _TEST   # une seule fois
python 05_entrepot_dwh\charger_entrepot.py nuit --suffixe _TEST
```
