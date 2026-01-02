from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    try:
        return int(raw)
    except ValueError as e:
        raise ValueError(f"{name} must be an integer, got: {raw!r}") from e


def _env_sessions_dir() -> str:
    raw = os.environ.get("SESSIONS_DIR")
    if raw is None or raw.strip() == "":
        return "/workspace/_data/prod/storage"
    value = raw.strip()
    if Path(value).name == "sessions":
        raise ValueError(
            "SESSIONS_DIR points to a deprecated non-underscore directory. "
            "Set SESSIONS_DIR=/workspace/_data/prod/storage (or another '_' prefixed path)."
        )
    return value


@dataclass(frozen=True)
class Settings:
    sessions_dir: str = _env_sessions_dir()
    cache_dir: str = os.environ.get("CACHE_DIR", "/workspace/_cache")
    voicevox_url: str = os.environ.get("VOICEVOX_URL", "http://localhost:50021").rstrip("/")
    app_port: int = _env_int("APP_PORT", 8000)
    # Host-side published address (docker compose "ports"). Bind inside container is always 0.0.0.0.
    app_host: str = os.environ.get("APP_HOST", "127.0.0.1").strip()


settings = Settings()
