from __future__ import annotations

import re
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.sessions import get_session_paths
from app.web.routes import create_app
from tests._asgi import asgi_request


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        sessions_dir=str(tmp_path / "sessions"),
        cache_dir=str(tmp_path / "_cache"),
        assets_dir=str(tmp_path / "_data" / "assets"),
        assets_registry_path=str(tmp_path / "_data" / "assets" / "registry.json"),
        costs_config_path="configs/inference_costs.json",
        voicevox_url="http://localhost:50021",
        app_port=8000,
        app_host="127.0.0.1",
    )


def _multipart_body(*, boundary: str, fields: dict[str, str], file_field: str, filename: str, content_type: str, data: bytes) -> bytes:
    parts: list[bytes] = []
    b = boundary.encode("ascii")
    for k, v in fields.items():
        parts.append(b"--" + b + b"\r\n")
        parts.append(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode("utf-8"))
        parts.append(v.encode("utf-8"))
        parts.append(b"\r\n")

    parts.append(b"--" + b + b"\r\n")
    parts.append(
        f'Content-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'.encode("utf-8")
    )
    parts.append(f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"))
    parts.append(data)
    parts.append(b"\r\n")
    parts.append(b"--" + b + b"--\r\n")
    return b"".join(parts)


@pytest.mark.anyio
async def test_create_session_does_not_create_revision1_until_autogen(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings)

    boundary = "testboundary123"
    body = _multipart_body(
        boundary=boundary,
        fields={"title": "t", "authors": "a"},
        file_field="pdf",
        filename="paper.pdf",
        content_type="application/pdf",
        data=b"%PDF-1.4\n%fake\n",
    )
    status, headers, _ = await asgi_request(
        app,
        method="POST",
        url="/sessions",
        headers=[(b"content-type", f"multipart/form-data; boundary={boundary}".encode("ascii"))],
        body=body,
    )
    assert status == 303
    location = headers.get("location") or ""
    assert re.fullmatch(r"/sessions/\d{8}-\d{6}-[A-Z2-9]{6}", location)
    session_id = location.rsplit("/", 1)[-1]

    paths = get_session_paths(session_id, settings=settings)
    assert (paths.meta_dir / "input.json").exists()
    assert (paths.meta_dir / "paper.pdf").exists()
    assert paths.revisions_dir.exists()
    assert not any(paths.revisions_dir.iterdir())

    status, _, body = await asgi_request(app, method="GET", url=f"/sessions/{session_id}")
    assert status == 200
    assert b"revision <span class=\"mono\">0</span>" in body
    assert b"\xe6\x9c\xaa\xe7\x94\x9f\xe6\x88\x90" in body  # "未生成"
    assert b"/scenes?rev=" not in body

