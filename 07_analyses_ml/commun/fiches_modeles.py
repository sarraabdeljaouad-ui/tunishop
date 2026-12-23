# -*- coding: utf-8 -*-
"""
fiches_modeles.py : une fiche Markdown par modèle (« model card »)
=================================================================================================

Lit les fiches d'identité JSON écrites par les notebooks (exports/modeles/fiches/*.json, module modeles.py)
et les tableaux de comparaison des modèles (exports/tables/ML_metriques_<cas>.csv, s'ils existent).
Écrit une fiche lisible par modèle dans fiches_modeles/<nom>.md, plus un sommaire INDEX.md.

N'invente rien : chaque chiffre vient d'un fichier ; ce qui manque est écrit « non renseigné ».
Les usages et limites par cas viennent du cadrage data science.

    python commun/fiches_modeles.py          (depuis 07_analyses_ml)
"""
from __future__ import annotations

import csv
import json
import sys
from datetime import datetime
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent                      # 07_analyses_ml
FICHES = RACINE / "exports" / "modeles" / "fiches"
TABLES = RACINE / "exports" / "tables"
SORTIE = RACINE / "fiches_modeles"

USAGE = {
    "churn": "Classer les clients actifs par risque de départ (déciles). Lu avec le comportement réel depuis la "
             "photo : un client qui a commandé après la photo n'est pas à relancer (voir l'écran Alertes).",
    "demande": "Prévoir la demande mensuelle par produit pour l'année suivante et repérer les ruptures sans "
               "réapprovisionnement (Dashboard, fiche produit). Modèle retenu : Gradient boosting Poisson.",
    "ventes": "Prévoir le CA mensuel par catégorie (Dashboard : réel contre prévu).",
    "retard": "Noter les colis en cours : probabilité de retard et alerte (fiche commande, Dashboard).",
    "segmentation": "Segmenter les clients (RFM, groupes K-means) pour les campagnes et la fidélité de la boutique.",
}
LIMITES = {
    "churn": ["Le score vieillit : il doit être relu avec la dernière commande réelle.",
              "La valeur client qui en découle classe bien les clients mais sous-estime le montant : "
              "elle est montrée en décile, le montant est un plancher."],
    "demande": ["Décembre 2026 est partiel : l'année de test va de janvier à novembre.",
                "Les ruptures prévues supposent l'absence de réapprovisionnement : c'est un signal, pas un plan d'achat."],
    "ventes": ["Le modèle retenu ne lit pas le calendrier commercial : un décalage du Ramadan d'une année à "
               "l'autre n'est pas pris en compte.", "Décembre 2026 est partiel."],
    "retard": ["Seuls les colis en cours à la date de la photo sont notés."],
    "segmentation": ["Les seuils sont fixés sur les photos d'apprentissage : à revoir si le comportement change."],
}
CAS_CSV = {"churn": "ML_metriques_churn", "demande": "ML_metriques_demande", "ventes": "ML_metriques_ventes",
           "retard": "ML_metriques_retard"}


def _nombre(v) -> str:
    if v is None or v == "":
        return "non renseigné"
    if isinstance(v, bool):
        return "oui" if v else "non"
    if isinstance(v, int):
        return f"{v:,}".replace(",", "\u202f")
    if isinstance(v, float):
        return f"{v:.3f}".replace(".", ",")
    return str(v)


def _comparaison(cas: str) -> str:
    """Tableau Markdown du CSV de comparaison des modèles du cas, s'il existe."""
    nom = CAS_CSV.get(cas)
    if not nom:
        return ""
    for chemin in (TABLES / f"{nom}.csv", RACINE / "exports" / f"{nom}.csv"):
        if chemin.exists():
            texte = chemin.read_text(encoding="utf-8-sig")
            sep = ";" if ";" in texte.splitlines()[0] else ","
            lignes = list(csv.reader(texte.splitlines(), delimiter=sep))
            if not lignes:
                return ""
            entete, corps = lignes[0], lignes[1:]
            md = ["| " + " | ".join(entete) + " |", "|" + "---|" * len(entete)]
            md += ["| " + " | ".join(c.replace("|", "/") for c in l) + " |" for l in corps]
            return f"\n## Comparaison des modèles\n\nSource : `{chemin.relative_to(RACINE).as_posix()}`.\n\n" + "\n".join(md) + "\n"
    return f"\n## Comparaison des modèles\n\nFichier `{nom}.csv` absent : lancer le notebook du cas.\n"


def fiche_md(f: dict) -> str:
    cas = f.get("cas") or "non renseigné"
    mesures = f.get("mesures") or {}
    versions = f.get("versions") or {}
    variables = f.get("variables") or []
    lignes = [
        f"# Fiche modèle · {f.get('nom')}",
        "",
        "*Générée par `commun/fiches_modeles.py` depuis la fiche JSON du modèle. Auteure : Sarra Abdeljaouad.*",
        "",
        "## Identité",
        "",
        "| Champ | Valeur |", "|---|---|",
        f"| Cas | {cas} |",
        f"| Rôle | {_nombre(f.get('role'))} |",
        f"| Version | {_nombre(f.get('version'))} |",
        f"| Appris le | {_nombre(f.get('appris_le'))} |",
        f"| Période d'apprentissage | {_nombre(f.get('periode_apprentissage'))} |",
        f"| Lignes d'apprentissage | {_nombre(f.get('lignes_apprentissage'))} |",
        f"| Taux de la cible | {_nombre(f.get('taux_cible'))} |",
        f"| Seuil | {_nombre(f.get('seuil'))} |",
        f"| Empreinte des données | `{_nombre(f.get('empreinte_donnees'))}` |",
        f"| Source | {_nombre(f.get('source'))} |",
        f"| Fichier | `{_nombre(f.get('fichier'))}` |",
        "",
        "## Usage prévu",
        "",
        USAGE.get(cas, "Non renseigné pour ce cas."),
        "",
        "## Mesures enregistrées",
        "",
    ]
    if mesures:
        lignes += ["| Mesure | Valeur |", "|---|---|"] + [f"| {k} | {_nombre(v)} |" for k, v in mesures.items()]
    else:
        lignes.append("Aucune mesure dans la fiche (modèle sans évaluation chiffrée, par exemple une segmentation).")
    lignes += ["", f"## Variables ({len(variables)})", ""]
    lignes.append(", ".join(f"`{v}`" for v in variables) if variables else "Non renseigné.")
    lignes += ["", "## Réglages", "", f"`{f.get('reglages') or 'non renseigné'}`"]
    lignes.append(_comparaison(cas))
    lignes += ["## Limites connues", ""] + [f"- {t}" for t in LIMITES.get(cas, ["Non renseigné pour ce cas."])]
    if f.get("notes"):
        lignes += ["", "## Notes", "", str(f["notes"])]
    lignes += ["", "## Environnement", "",
               ", ".join(f"{k} {v}" for k, v in versions.items()) if versions else "Non renseigné.", ""]
    return "\n".join(lignes)


def generer(dossier_fiches: Path = FICHES, sortie: Path = SORTIE) -> list[Path]:
    sortie.mkdir(parents=True, exist_ok=True)
    ecrits, index = [], []
    for chemin in sorted(dossier_fiches.glob("*.json")):
        f = json.loads(chemin.read_text(encoding="utf-8"))
        f.setdefault("nom", chemin.stem)
        cible = sortie / f"{chemin.stem}.md"
        cible.write_text(fiche_md(f), encoding="utf-8")
        ecrits.append(cible)
        index.append(f"| [{f['nom']}]({cible.name}) | {f.get('cas', '')} | {f.get('role', '')} | "
                     f"{f.get('version', '')} | {f.get('appris_le', '')} |")
    (sortie / "INDEX.md").write_text(
        "# Fiches des modèles\n\n"
        f"Générées le {datetime.now():%d/%m/%Y à %H:%M} depuis `exports/modeles/fiches`.\n"
        "Une fiche appris_le antérieur à la dernière exécution du ML est une fiche ancienne : à vérifier.\n\n"
        "| Modèle | Cas | Rôle | Version | Appris le |\n|---|---|---|---|---|\n" + "\n".join(index) + "\n",
        encoding="utf-8")
    return ecrits


if __name__ == "__main__":
    fichiers = generer()
    print(f"{len(fichiers)} fiches écrites dans {SORTIE}")
    sys.exit(0 if fichiers else 1)
