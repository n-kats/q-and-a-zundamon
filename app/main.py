from __future__ import annotations

import json
import os
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates


app = FastAPI(title="論文Q&Aずんだもん")
templates = Jinja2Templates(directory="app/templates")


from .config import settings  # noqa: E402
from .models import Script  # noqa: E402
from .paper_url import extract_arxiv_id  # noqa: E402
from .rendering.pipeline import render_session_revision  # noqa: E402
from .sessions import ensure_session_dirs, get_session_paths, list_sessions, new_session_id  # noqa: E402
from .arxiv_api import fetch_arxiv_metadata  # noqa: E402


def _safe_relpath(p: Path) -> str:
    p = p.resolve()
    sessions_root = Path(settings.sessions_dir).resolve()
    if sessions_root not in p.parents:
        raise ValueError("path outside sessions")
    return str(p.relative_to(sessions_root))


Path(settings.sessions_dir).mkdir(parents=True, exist_ok=True)
app.mount("/files", StaticFiles(directory=settings.sessions_dir), name="files")

@app.on_event("startup")
def _log_startup_urls() -> None:
    host = settings.app_host.strip()
    open_host = "localhost" if host in {"0.0.0.0", "::"} else host
    print(f"起動: コンテナ内 http://0.0.0.0:{settings.app_port}", flush=True)
    print(f"起動: ホスト側 http://{open_host}:{settings.app_port}", flush=True)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/voicevox")
async def health_voicevox() -> dict[str, str]:
    base_url = os.environ.get("VOICEVOX_URL", "http://localhost:50021").rstrip("/")
    async with httpx.AsyncClient(timeout=3.0) as client:
        resp = await client.get(f"{base_url}/version")
        resp.raise_for_status()
        return {"voicevox_version": resp.text}


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        "index.html", {"request": request, "sessions": list_sessions()}
    )


@app.post("/sessions")
async def create_session(
    pdf: UploadFile | None = File(None),
    title: str | None = Form(None),
    authors: str | None = Form(None),
    url: str | None = Form(None),
) -> RedirectResponse:
    def norm(s: str | None) -> str | None:
        if s is None:
            return None
        s = s.strip()
        return s if s else None

    session_id = new_session_id()
    paths = get_session_paths(session_id)
    ensure_session_dirs(paths)

    # Store uploaded PDF as cache (deletable)
    upload_dir = Path(settings.cache_dir) / "uploads" / session_id
    upload_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = upload_dir / "paper.pdf"
    paper_url = norm(url)
    paper_title = norm(title)
    paper_authors = norm(authors)

    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        if paper_url:
            arxiv_id = extract_arxiv_id(paper_url)
            if arxiv_id:
                meta = None
                try:
                    meta = await fetch_arxiv_metadata(arxiv_id)
                except Exception:
                    meta = None

                pdf_url = meta.pdf_url if meta is not None else f"https://arxiv.org/pdf/{arxiv_id}.pdf"
                resp = await client.get(pdf_url)
                resp.raise_for_status()
                pdf_path.write_bytes(resp.content)

                if meta is not None:
                    paper_title = paper_title or meta.title
                    paper_authors = paper_authors or ", ".join(meta.authors)
                    paper_url = meta.abs_url
            else:
                if paper_url.lower().endswith(".pdf"):
                    resp = await client.get(paper_url)
                    resp.raise_for_status()
                    pdf_path.write_bytes(resp.content)
                else:
                    raise HTTPException(
                        status_code=400,
                        detail="URL指定は arXiv または .pdf URL のみ対応しています（それ以外はPDFアップロードしてください）。",
                    )
        else:
            if pdf is None:
                raise HTTPException(status_code=400, detail="PDFアップロードまたはURL指定が必要です。")
            pdf_path.write_bytes(await pdf.read())

    if paper_title is None or paper_authors is None:
        raise HTTPException(
            status_code=400,
            detail="論文タイトル/著者が未入力です（URLから取得できない場合は手入力してください）。",
        )

    # Initial script (revision 1)
    rev = 1
    rev_dir = paths.revision_dir(rev)
    rev_dir.mkdir(parents=True, exist_ok=True)
    script = Script.model_validate(
        {
            "paper": {"title": paper_title, "authors": paper_authors, "url": paper_url or ""},
            "assets": {},
            "scenes": [
                {
                    "id": "intro",
                    "speaker": "zundamon",
                    "dialogue": "この論文をもとに、Q&Aをやっていくのだ。",
                    "body_tex": r"\centering {\LARGE 論文Q\&A}\par\bigskip {\large まずは概要からなのだ。}",
                }
            ],
            "segments": {"preview_until_scene_id": "intro"},
        }
    )
    (rev_dir / "script.json").write_text(
        json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    return RedirectResponse(url=f"/sessions/{session_id}", status_code=303)


@app.get("/sessions/{session_id}", response_class=HTMLResponse)
def view_session(request: Request, session_id: str) -> HTMLResponse:
    paths = get_session_paths(session_id)
    script_path = paths.revision_dir(1) / "script.json"
    script_json = script_path.read_text(encoding="utf-8") if script_path.exists() else ""
    preview = paths.renders_dir / "preview.mp4"
    final = paths.renders_dir / "final.mp4"
    return templates.TemplateResponse(
        "session.html",
        {
            "request": request,
            "session_id": session_id,
            "script_json": script_json,
            "preview_path": _safe_relpath(preview) if preview.exists() else None,
            "final_path": _safe_relpath(final) if final.exists() else None,
        },
    )


@app.post("/sessions/{session_id}/render")
async def render_session(session_id: str, preview: int = 0) -> RedirectResponse:
    paths = get_session_paths(session_id)
    await render_session_revision(paths, revision=1, preview=bool(preview))
    return RedirectResponse(url=f"/sessions/{session_id}", status_code=303)
