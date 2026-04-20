"""Shared test fixtures: isolate each test run to a temporary data dir."""

from __future__ import annotations

import importlib
import os
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Force config to use a fresh temp directory for every test."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("DB_PATH", str(tmp_path / "scrapfather.db"))
    monkeypatch.setenv("RAW_DIR", str(tmp_path / "raw"))

    # Reset the cached settings / modules that read them.
    from scrapfather import config as cfg_mod

    cfg_mod.get_settings.cache_clear()  # type: ignore[attr-defined]

    # repo holds no module-level state we need to reset other than via the
    # per-call connect() helper, but reload to be safe if other tests poked it.
    from scrapfather.db import repo as repo_mod

    importlib.reload(repo_mod)
    repo_mod.init_db()
    yield
    cfg_mod.get_settings.cache_clear()  # type: ignore[attr-defined]
