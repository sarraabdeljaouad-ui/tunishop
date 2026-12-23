# -*- coding: utf-8 -*-
"""Configuration commune des tests : le module tunishop_analytics est dans commun.

Lancement (depuis le dossier 07_analyses_ml) :  python -m pytest -q tests
Les tests n'utilisent NI SQL Server NI les fichiers du projet : ils travaillent sur de petites
données fabriquées et sur des bases SQLite temporaires. Ils durent quelques secondes.
"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "commun"))


@pytest.fixture(autouse=True)
def photo_fixe(monkeypatch):
    """Tous les tests travaillent sur la photo du 16/12/2026, sans lire le DWH
    (features.mois_complets et la demande en ont besoin)."""
    from tunishop_analytics import config
    monkeypatch.setenv("TUNISHOP_DATE_PHOTO", "2026-12-16")
    monkeypatch.setattr(config, "_date_photo", None)


@pytest.fixture
def base_test(tmp_path, monkeypatch):
    """Base de publication temporaire (SQLite) : rien n'est écrit dans TuniShop_ANALYTICS."""
    from tunishop_analytics import config, publication
    monkeypatch.setenv("TUNISHOP_SQLITE_TEST", str(tmp_path / "bi_test.sqlite"))
    monkeypatch.setenv("TUNISHOP_PUBLIER_SQL", "1")
    monkeypatch.setattr(config, "PUBLIER_SQL", True)
    monkeypatch.setenv("TUNISHOP_DATE_PHOTO", "2026-12-16")
    monkeypatch.setenv("TUNISHOP_VERSION", "2026.12.22.1200")
    monkeypatch.setattr(config, "_date_photo", None)
    monkeypatch.setattr(config, "DOSSIER_METADATA", tmp_path / "metadata")
    publication.fermer_connexion()
    publication._connexion = None
    yield publication
    publication.fermer_connexion()
    publication._connexion = None
