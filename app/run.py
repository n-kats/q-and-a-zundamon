from __future__ import annotations

import os

import uvicorn
from uvicorn.config import LOGGING_CONFIG

from .core.config import load_settings


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def main() -> None:
    settings = load_settings()
    log_level = os.environ.get("APP_LOG_LEVEL", "warning")
    access_log_enabled = _env_bool("APP_ACCESS_LOG", default=True)
    log_config = dict(LOGGING_CONFIG)
    log_config["loggers"] = dict(LOGGING_CONFIG.get("loggers", {}))
    log_config["loggers"]["uvicorn.error"] = dict(LOGGING_CONFIG["loggers"]["uvicorn.error"])
    log_config["loggers"]["uvicorn.error"]["level"] = log_level.upper()
    log_config["loggers"]["uvicorn.access"] = dict(LOGGING_CONFIG["loggers"]["uvicorn.access"])
    log_config["loggers"]["uvicorn.access"]["level"] = "INFO" if access_log_enabled else "WARNING"

    uvicorn.run(
        "app.web.app:app",
        host="0.0.0.0",
        port=settings.app_port,
        reload=_env_bool("APP_RELOAD", default=False),
        access_log=access_log_enabled,
        log_config=log_config,
    )


if __name__ == "__main__":
    main()
