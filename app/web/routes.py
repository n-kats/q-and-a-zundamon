from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, File, Form, Request, UploadFile
from fastapi import HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.responses import Response

from ..core.config import Settings
from ..core.runs import (
    RunTimer,
    append_run_log,
    create_run,
    format_traceback,
    list_runs,
    record_exception,
    run_json_path,
    run_log_path,
    write_run,
)
from ..core.timeutil import now_jst_iso
from ..core.sessions import (
    ensure_session_dirs,
    get_session_paths,
    list_revisions,
    list_sessions,
    new_session_id,
    next_revision_number,
)
from ..domain.models import Script
from ..domain.validation import validate_script_for_render
from ..integrations.arxiv_api import fetch_arxiv_metadata
from ..paper_url import extract_arxiv_id
from ..rendering.pipeline import render_session_revision
from ..tools import pdf_tools


def create_app(settings: Settings) -> FastAPI:
    @asynccontextmanager
    async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
        Path(settings.sessions_dir).mkdir(parents=True, exist_ok=True)
        host = settings.app_host.strip()
        open_host = "localhost" if host in {"0.0.0.0", "::"} else host
        print(f"起動: コンテナ内 http://0.0.0.0:{settings.app_port}", flush=True)
        print(f"起動: ホスト側 http://{open_host}:{settings.app_port}", flush=True)
        yield

    app = FastAPI(title="論文Q&Aずんだもん", lifespan=_lifespan)
    templates = Jinja2Templates(directory="app/templates")

    sessions_root = Path(settings.sessions_dir).resolve()
    app.mount("/files", StaticFiles(directory=str(sessions_root), check_dir=False), name="files")

    def _safe_relpath(p: Path) -> str:
        p = p.resolve()
        if sessions_root not in p.parents:
            raise ValueError("path outside sessions")
        return str(p.relative_to(sessions_root))

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(request: Request, exc: HTTPException) -> Response:
        accept = (request.headers.get("accept") or "").lower()
        if "text/html" in accept:
            return templates.TemplateResponse(
                request,
                "error.html",
                {"request": request, "status_code": exc.status_code, "detail": exc.detail},
                status_code=exc.status_code,
            )
        return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/health/voicevox")
    async def health_voicevox() -> dict[str, str]:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(f"{settings.voicevox_url}/version")
            resp.raise_for_status()
            return {"voicevox_version": resp.text}

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "index.html",
            {"request": request, "sessions": list_sessions(settings=settings)},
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
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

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
    async def view_session(request: Request, session_id: str, rev: int = 1) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        revisions = list_revisions(paths)
        if revisions and rev not in revisions:
            rev = revisions[-1]
        script_path = paths.revision_dir(rev) / "script.json"
        script_json = script_path.read_text(encoding="utf-8") if script_path.exists() else ""
        runs = list_runs(paths, limit=10)
        latest_run = runs[0] if runs else None
        return templates.TemplateResponse(
            request,
            "session.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "revisions": revisions,
                "script_json": script_json,
                "runs": [r.model_dump() for r in runs],
                "latest_run": latest_run.model_dump() if latest_run is not None else None,
                "latest_run_json_path": (
                    _safe_relpath(run_json_path(paths, latest_run.run_id)) if latest_run is not None else None
                ),
                "latest_run_log_path": (
                    _safe_relpath(run_log_path(paths, latest_run.run_id)) if latest_run is not None else None
                ),
            },
        )

    @app.get("/sessions/{session_id}/scenes", response_class=HTMLResponse)
    async def edit_scenes(request: Request, session_id: str, rev: int = 1) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        revisions = list_revisions(paths)
        if revisions and rev not in revisions:
            rev = revisions[-1]
        script_path = paths.revision_dir(rev) / "script.json"
        if not script_path.exists():
            raise HTTPException(status_code=404, detail=f"revision {rev} が存在しません。")

        try:
            script = Script.model_validate_json(script_path.read_text(encoding="utf-8"))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"script.jsonが不正です: {e}") from e

        return templates.TemplateResponse(
            request,
            "scenes.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "revisions": revisions,
                "script": script.model_dump(),
                "speakers": ["zundamon", "metan", "tsumugi"],
            },
        )

    @app.post("/sessions/{session_id}/revisions")
    async def create_revision(session_id: str, script_json: str = Form(...)) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

        try:
            script = Script.model_validate_json(script_json)
            validate_script_for_render(script)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"script.jsonが不正です: {e}") from e

        rev = next_revision_number(paths)
        rev_dir = paths.revision_dir(rev)
        rev_dir.mkdir(parents=True, exist_ok=True)
        (rev_dir / "script.json").write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return RedirectResponse(url=f"/sessions/{session_id}?rev={rev}", status_code=303)

    @app.post("/sessions/{session_id}/scenes/save")
    async def save_scenes(session_id: str, script_json: str = Form(...)) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

        try:
            script = Script.model_validate_json(script_json)
            validate_script_for_render(script)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"script.jsonが不正です: {e}") from e

        rev = next_revision_number(paths)
        rev_dir = paths.revision_dir(rev)
        rev_dir.mkdir(parents=True, exist_ok=True)
        (rev_dir / "script.json").write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return RedirectResponse(url=f"/sessions/{session_id}/scenes?rev={rev}", status_code=303)

    @app.post("/cache/purge")
    async def purge_cache(
        mode: str = Form(...),
        confirm: str | None = Form(None),
        return_to: str | None = Form(None),
    ) -> RedirectResponse:
        if confirm != "yes":
            raise HTTPException(status_code=400, detail="確認のため「yes」にチェックしてください。")
        res = pdf_tools.dispatch_tool_call("purge_cache", {"mode": mode}, settings=settings)
        if not res.ok:
            raise HTTPException(status_code=500, detail=res.message or "cache purge failed")
        return RedirectResponse(url=return_to or "/", status_code=303)

    @app.post("/sessions/{session_id}/render")
    async def render_session(session_id: str, preview: int = 0, revision: int = 1) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        script_path = paths.revision_dir(revision) / "script.json"
        if not script_path.exists():
            raise HTTPException(status_code=404, detail=f"revision {revision} が存在しません。")

        run = create_run(paths, revision=revision, preview=bool(preview))
        write_run(paths, run)

        timer = RunTimer()
        run.status = "running"
        run.started_at = now_jst_iso()
        write_run(paths, run)

        def _log(msg: str) -> None:
            append_run_log(paths, run.run_id, f"[{now_jst_iso()}] {msg}")

        _log(f"start preview={run.preview} revision={run.revision}")
        try:
            out_path = paths.renders_dir / f"{run.run_id}.{'preview' if run.preview else 'final'}.mp4"
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path = await render_session_revision(
                paths,
                revision=revision,
                preview=bool(preview),
                cache_dir=settings.cache_dir,
                voicevox_url=settings.voicevox_url,
                out_path=out_path,
                log=_log,
            )
        except Exception as e:
            run.status = "failed"
            run.finished_at = now_jst_iso()
            run.duration_ms = timer.elapsed_ms()
            record_exception(run, e)
            write_run(paths, run)
            append_run_log(
                paths,
                run.run_id,
                f"[{run.finished_at}] failed: {run.error_type}: {run.error_message}",
            )
            append_run_log(paths, run.run_id, format_traceback().rstrip())
            return RedirectResponse(url=f"/sessions/{session_id}?rev={revision}", status_code=303)

        run.status = "succeeded"
        run.finished_at = now_jst_iso()
        run.duration_ms = timer.elapsed_ms()
        run.output_path = _safe_relpath(out_path)
        run.artifacts = [
            _safe_relpath(paths.revision_dir(revision) / "script.json"),
            _safe_relpath(paths.revision_dir(revision) / "build" / "slides.tex"),
            _safe_relpath(paths.revision_dir(revision) / "build" / "slides.pdf"),
            run.output_path,
            _safe_relpath(run_json_path(paths, run.run_id)),
            _safe_relpath(run_log_path(paths, run.run_id)),
        ]
        write_run(paths, run)
        append_run_log(paths, run.run_id, f"[{run.finished_at}] succeeded: {run.output_path} ({run.duration_ms}ms)")
        return RedirectResponse(url=f"/sessions/{session_id}?rev={revision}", status_code=303)

    @app.get("/sessions/{session_id}/status")
    async def session_status(session_id: str) -> dict:
        paths = get_session_paths(session_id, settings=settings)
        runs = list_runs(paths, limit=20)
        return {
            "session_id": session_id,
            "runs": [r.model_dump() for r in runs],
        }

    @app.get("/sessions/{session_id}/artifacts")
    async def session_artifacts(session_id: str) -> dict:
        paths = get_session_paths(session_id, settings=settings)
        artifacts: list[dict[str, str]] = []
        for run in list_runs(paths, limit=50):
            candidates: list[Path] = [run_json_path(paths, run.run_id), run_log_path(paths, run.run_id)]
            if run.output_path:
                candidates.append(Path(settings.sessions_dir) / run.output_path)
            for p in candidates:
                if p.exists():
                    rel = _safe_relpath(p)
                    artifacts.append({"path": rel, "url": f"/files/{rel}"})

        return {"session_id": session_id, "artifacts": artifacts}

    return app
