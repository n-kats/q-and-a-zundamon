from __future__ import annotations

from dataclasses import dataclass
from collections.abc import Mapping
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


@dataclass(frozen=True)
class Settings:
    sessions_dir: str
    cache_dir: str
    assets_dir: str
    assets_registry_path: str
    costs_config_path: str
    voicevox_url: str
    app_port: int
    # Host-side published address (docker compose "ports"). Bind inside container is always 0.0.0.0.
    app_host: str


DEFAULT_SETTINGS = Settings(
    sessions_dir="_data/prod/storage",
    cache_dir="_cache",
    assets_dir="_data/assets",
    assets_registry_path="configs/assets.json",
    costs_config_path="configs/inference_costs.json",
    voicevox_url="http://localhost:50021",
    app_port=8000,
    app_host="127.0.0.1",
)


def load_settings(environ: Mapping[str, str] | None = None) -> Settings:
    environ_map: Mapping[str, str] = os.environ if environ is None else environ
    data_dir = (environ_map.get("DATA_DIR") or "").strip() or "_data"

    sessions_dir_raw = (environ_map.get("SESSIONS_DIR") or "").strip()
    sessions_dir = sessions_dir_raw or str(Path(data_dir) / "prod" / "storage")
    if Path(sessions_dir).name == "sessions":
        raise ValueError(
            "SESSIONS_DIR points to a deprecated non-underscore directory. "
            "Set SESSIONS_DIR=_data/prod/storage (or another '_' prefixed path)."
        )

    cache_dir = (environ_map.get("CACHE_DIR") or "").strip() or DEFAULT_SETTINGS.cache_dir
    assets_dir = (environ_map.get("ASSETS_DIR") or "").strip() or str(Path(data_dir) / "assets")
    assets_registry_path = (
        environ_map.get("ASSETS_REGISTRY_PATH") or ""
    ).strip() or DEFAULT_SETTINGS.assets_registry_path
    costs_config_path = (environ_map.get("COSTS_CONFIG_PATH") or "").strip() or DEFAULT_SETTINGS.costs_config_path
    voicevox_url = (environ_map.get("VOICEVOX_URL") or DEFAULT_SETTINGS.voicevox_url).rstrip("/")
    app_port = _env_int("APP_PORT", DEFAULT_SETTINGS.app_port)
    app_host = (environ_map.get("APP_HOST") or DEFAULT_SETTINGS.app_host).strip()

    return Settings(
        sessions_dir=sessions_dir,
        cache_dir=cache_dir,
        assets_dir=assets_dir,
        assets_registry_path=assets_registry_path,
        costs_config_path=costs_config_path,
        voicevox_url=voicevox_url,
        app_port=app_port,
        app_host=app_host,
    )
