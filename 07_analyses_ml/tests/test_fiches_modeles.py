"""Une fiche Markdown par fiche JSON, sans chiffre inventé."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commun"))
import fiches_modeles as FM  # noqa: E402


def test_une_fiche_par_json_et_un_index(tmp_path):
    src = tmp_path / "fiches"
    src.mkdir()
    (src / "churn_production.json").write_text(json.dumps({
        "nom": "churn_production", "cas": "churn", "role": "production", "version": "2026.12.16.0100",
        "mesures": {"AUC_test": 0.8}, "variables": ["recence_j"], "seuil": 0.4}), encoding="utf-8")
    (src / "x.json").write_text(json.dumps({"cas": "inconnu"}), encoding="utf-8")
    ecrits = FM.generer(src, tmp_path / "md")
    assert [p.name for p in ecrits] == ["churn_production.md", "x.md"]
    texte = (tmp_path / "md" / "churn_production.md").read_text(encoding="utf-8")
    assert "| AUC_test | 0,800 |" in texte and "`recence_j`" in texte and "à relancer" in texte
    autre = (tmp_path / "md" / "x.md").read_text(encoding="utf-8")
    assert "Lignes d'apprentissage | non renseigné" in autre
    assert "churn_production.md" in (tmp_path / "md" / "INDEX.md").read_text(encoding="utf-8")
