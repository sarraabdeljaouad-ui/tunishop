"""Le chemin du poste ne reste jamais dans un notebook publié."""
import json
import sys
from pathlib import Path, PureWindowsPath

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commun"))
import executer_analyse as ex  # noqa: E402


@pytest.mark.parametrize("depot", ["C:\\Dossiers\\depot", "/dossiers/depot"])
def test_chemins_masques(tmp_path, monkeypatch, depot):
    racine = PureWindowsPath(depot) / "07" if depot[1] == ":" else Path(depot) / "07"
    monkeypatch.setattr(ex, "RACINE", racine)
    f = tmp_path / "n.ipynb"
    lignes = [f"Fichier : {depot}", repr(depot), "sans chemin"]
    f.write_text(json.dumps({"cells": [{"outputs": [{"text": lignes}]}]}), encoding="utf-8")
    assert ex.masquer_chemins(f) == 2
    texte = json.loads(f.read_text(encoding="utf-8"))["cells"][0]["outputs"][0]["text"]
    assert texte == ["Fichier : tunishop", "'tunishop'", "sans chemin"]
    assert ex.masquer_chemins(f) == 0
