"""Configuration: settings.yaml for tunables, environment variables for secrets and connections."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def _load_dotenv() -> None:
    """Minimal .env loader so we avoid an extra dependency. Existing env vars win."""
    env_file = ROOT / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


@lru_cache(maxsize=1)
def settings() -> dict[str, Any]:
    _load_dotenv()
    with open(ROOT / "config" / "settings.yaml") as f:
        return yaml.safe_load(f)


def database_url() -> str:
    _load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Copy .env.example to .env and run `make db`.")
    return url


def git_sha() -> str:
    _load_dotenv()
    return os.environ.get("GIT_SHA") or "unknown"
