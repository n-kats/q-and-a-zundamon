from __future__ import annotations

from pathlib import Path
import urllib.parse

import pytest

from app.core.config import Settings
from app.web.routes import create_app
from tests._asgi import asgi_request


def _settings(tmp_path: Path) -> Settings:
    settings = Settings(
        sessions_dir=str(tmp_path / "sessions"),
        cache_dir=str(tmp_path / "_cache"),
        assets_dir=str(tmp_path / "_data" / "assets"),
        assets_registry_path=str(tmp_path / "_data" / "assets" / "registry.json"),
        costs_config_path="configs/inference_costs.json",
        voicevox_url="http://localhost:50021",
        app_port=8000,
        app_host="127.0.0.1",
    )
    return settings


@pytest.mark.anyio
async def test_cache_purge_requires_confirm(tmp_path: Path) -> None:
    app = create_app(_settings(tmp_path))
    body = urllib.parse.urlencode({"mode": "pdf"}).encode()
    status, _, _ = await asgi_request(
        app,
        method="POST",
        url="/cache/purge",
        headers=[
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 400


@pytest.mark.anyio
async def test_cache_purge_pdf_deletes_downloads(tmp_path: Path) -> None:
    cache_dir = tmp_path / "_cache"
    downloads = cache_dir / "downloads"
    downloads.mkdir(parents=True)
    (downloads / "x.txt").write_text("x", encoding="utf-8")

    app = create_app(_settings(tmp_path))
    body = urllib.parse.urlencode({"mode": "pdf", "confirm": "yes", "return_to": "/"}).encode()
    status, headers, _ = await asgi_request(
        app,
        method="POST",
        url="/cache/purge",
        headers=[
            (b"content-type", b"application/x-www-form-urlencoded"),
            (b"content-length", str(len(body)).encode("ascii")),
        ],
        body=body,
    )
    assert status == 303
    assert headers.get("location") == "/"
    assert not downloads.exists()
