"""Runtime configuration and cross-platform path resolution for Specline."""

from __future__ import annotations

import os
from pathlib import Path

from platformdirs import user_data_dir

APP_NAME = "specline"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8420


def resolve_db_path(explicit_path: str | Path | None = None) -> Path:
    """Resolve the SQLite database path from CLI flag, env var, or OS user data dir."""
    if explicit_path is not None:
        path = Path(explicit_path).expanduser().resolve()
    elif env_path := os.environ.get("SPECLINE_DB_PATH"):
        path = Path(env_path).expanduser().resolve()
    else:
        path = Path(user_data_dir(APP_NAME, appauthor=False)) / "specline.db"
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def resolve_frontend_dist(explicit_path: str | Path | None = None) -> Path:
    """Resolve the built frontend static directory."""
    if explicit_path is not None:
        return Path(explicit_path).expanduser().resolve()
    if env_path := os.environ.get("SPECLINE_FRONTEND_DIST"):
        return Path(env_path).expanduser().resolve()
    # Repo layout: <repo>/src/specline/config.py -> <repo>/frontend/dist
    repo_root = Path(__file__).resolve().parents[2]
    return repo_root / "frontend" / "dist"
