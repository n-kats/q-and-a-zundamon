from __future__ import annotations

import shutil
from pathlib import Path

import httpx

from ..paper_url import extract_arxiv_id
from ..domain.models import Script
from .sessions import SessionPaths


def persistent_uploaded_pdf_path(paths: SessionPaths) -> Path:
    return paths.meta_dir / "paper.pdf"


def downloaded_pdf_cache_path(cache_dir: str | Path, session_id: str) -> Path:
    return Path(cache_dir) / "downloads" / session_id / "paper.pdf"


def legacy_uploaded_pdf_cache_path(cache_dir: str | Path, session_id: str) -> Path:
    return Path(cache_dir) / "uploads" / session_id / "paper.pdf"


def _paper_pdf_url(paper_url: str) -> str | None:
    url = (paper_url or "").strip()
    if not url:
        return None
    arxiv_id = extract_arxiv_id(url)
    if arxiv_id:
        return f"https://arxiv.org/pdf/{arxiv_id}.pdf"
    if url.lower().endswith(".pdf"):
        return url
    return None


def migrate_legacy_pdf_cache_if_needed(
    *,
    paths: SessionPaths,
    cache_dir: str | Path,
    script: Script,
) -> None:
    """
    Migrate legacy `_cache/uploads/<session_id>/paper.pdf` into the new layout:
    - If `script.paper.url` is empty: treat as manual upload and move to `sessions/<sid>/meta/paper.pdf`
    - Else: treat as downloadable and move to `_cache/downloads/<sid>/paper.pdf`
    """
    legacy = legacy_uploaded_pdf_cache_path(cache_dir, paths.session_id)
    if not legacy.exists():
        return

    if (script.paper.url or "").strip():
        dest = downloaded_pdf_cache_path(cache_dir, paths.session_id)
    else:
        dest = persistent_uploaded_pdf_path(paths)

    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(legacy), str(dest))


async def ensure_paper_pdf_available(
    *,
    paths: SessionPaths,
    cache_dir: str | Path,
    script: Script,
    timeout_s: float = 30.0,
) -> Path:
    """
    Return a readable PDF path for this session.

    Policy:
    - Manual upload PDFs are stored persistently under `sessions/<sid>/meta/paper.pdf` and are never deleted by cache purge.
    - URL-based PDFs live under `_cache/downloads/<sid>/paper.pdf` and can be purged; if missing, we re-download from `script.paper.url`.
    - Legacy sessions may still have `_cache/uploads/<sid>/paper.pdf`; we migrate it on first use.
    """
    migrate_legacy_pdf_cache_if_needed(paths=paths, cache_dir=cache_dir, script=script)

    uploaded = persistent_uploaded_pdf_path(paths)
    if uploaded.exists():
        return uploaded

    cached = downloaded_pdf_cache_path(cache_dir, paths.session_id)
    if cached.exists():
        return cached

    pdf_url = _paper_pdf_url(script.paper.url)
    if not pdf_url:
        raise FileNotFoundError(
            "PDFが見つかりません。URL指定のセッションなら再ダウンロードできますが、"
            "paper.url が .pdf / arXiv に対応していないか、手動アップロードPDFが削除されています。"
        )

    cached.parent.mkdir(parents=True, exist_ok=True)
    async with httpx.AsyncClient(timeout=timeout_s, follow_redirects=True) as client:
        resp = await client.get(pdf_url)
        resp.raise_for_status()
        cached.write_bytes(resp.content)
    return cached
