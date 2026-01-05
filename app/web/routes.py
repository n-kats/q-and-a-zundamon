from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, Request, UploadFile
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
    SessionPaths,
)
from ..core.paper_pdf import downloaded_pdf_cache_path, persistent_uploaded_pdf_path, ensure_paper_pdf_available
from ..core.qa_autogen import resolve_qa_autogen_base_revision
from ..domain.models import Scene, SceneTag, Script, Timing
from ..domain.scene_order import reorder_scenes_by_ids
from ..domain.validation import validate_script_for_render
from ..integrations.arxiv_api import fetch_arxiv_metadata
from ..integrations.llm_client import OpenAIResponsesClient
from ..paper_url import extract_arxiv_id
from ..qa.controls import GenerationBudget, GenerationControlsBundle, GenerationInstrumentation
from ..qa.inference_costs import build_cost_report, load_inference_costs_config
from ..qa.strategies.a_single_pass_images import ImageSinglePassParams, PageImage, run_a_single_pass_images
from ..qa.strategies.a_single_pass_images_answers import (
    ImageSinglePassAnswersParams,
    run_a_single_pass_images_answers,
)
from ..qa.video_script import (
    apply_author_answers_to_script,
    build_script_for_qa_overview_questions_hints,
    build_script_for_qa_questions_hints,
)
from ..rendering.pdf_assets import render_pdf_page
from ..rendering.pipeline import render_session_revision
from ..rendering.voicevox import resolve_speaker_id_with_base_url, synthesize_wav_with_base_url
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

    def _session_input_path(paths: SessionPaths) -> Path:
        return paths.meta_dir / "input.json"

    def _load_session_input(paths: SessionPaths) -> dict:
        """
        Read session input metadata saved at session creation time.

        This is the source of truth before any revision/script.json exists.
        """
        p = _session_input_path(paths)
        if not p.exists():
            raise HTTPException(status_code=404, detail="meta/input.json がありません。セッション作成が不完全です。")
        try:
            obj = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"meta/input.json が不正です: {e}") from e
        if not isinstance(obj, dict):
            raise HTTPException(status_code=400, detail="meta/input.json の形式が不正です。")
        return obj

    def _base_script_from_session_input(paths: SessionPaths) -> Script:
        obj = _load_session_input(paths)
        paper = obj.get("paper") if isinstance(obj.get("paper"), dict) else {}
        title = str(paper.get("title") or "").strip()
        authors = str(paper.get("authors") or "").strip()
        url = str(paper.get("url") or "").strip()
        if not title or not authors:
            raise HTTPException(status_code=422, detail="meta/input.json の paper.title / paper.authors が空です。")
        return Script.model_validate(
            {
                "paper": {"title": title, "authors": authors, "url": url},
                "assets": {},
                "scenes": [
                    {
                        "id": "base",
                        "speaker": "zundamon",
                        "dialogue": "（まだ自動生成していないのだ）",
                        "body_tex": r"\centering {\LARGE 論文Q\&A}\par\bigskip {\large まずは自動質問生成を実行するのだ。}",
                    }
                ],
                "segments": {"preview_until_scene_id": "base"},
            }
        )

    SPEAKERS: list[dict[str, str]] = [
        {"value": "zundamon", "label": "ずんだもん"},
        {"value": "metan", "label": "四国めたん"},
        {"value": "tsumugi", "label": "春日部つむぎ"},
    ]
    SPEAKER_LABEL = {s["value"]: s["label"] for s in SPEAKERS}
    SCENE_TAGS: list[dict[str, str]] = [
        {"value": "導入", "label": "導入"},
        {"value": "概要", "label": "概要"},
        {"value": "出題", "label": "出題"},
        {"value": "考慮時間", "label": "考慮時間"},
        {"value": "模範解答", "label": "模範解答"},
        {"value": "閉め", "label": "閉め"},
    ]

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

        paper_url_raw = (url or "").strip()
        paper_url = norm(url)
        pdf_path: Path
        if paper_url_raw:
            pdf_path = downloaded_pdf_cache_path(settings.cache_dir, session_id)
        else:
            pdf_path = persistent_uploaded_pdf_path(paths)
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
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

        (_session_input_path(paths)).write_text(
            json.dumps(
                {
                    "created_at": now_jst_iso(),
                    "paper": {"title": paper_title, "authors": paper_authors, "url": paper_url or ""},
                    "source": {
                        "kind": "url" if paper_url_raw else "upload",
                        "input_url": paper_url_raw or "",
                        "upload_filename": (pdf.filename if pdf is not None else None),
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        return RedirectResponse(url=f"/sessions/{session_id}", status_code=303)

    @app.get("/sessions/{session_id}", response_class=HTMLResponse)
    async def view_session(
        request: Request,
        background_tasks: BackgroundTasks,
        session_id: str,
        rev: int | None = None,
    ) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        revisions = [r for r in list_revisions(paths) if (paths.revision_dir(r) / "script.json").exists()]
        if not revisions:
            rev = 0
        else:
            if rev is None:
                rev = revisions[-1]
            rev, revisions = _resolve_revision(paths, rev)

        script_json = ""
        qa_autogen_json = ""
        qa_answers_json = ""
        qa_costs_json = ""
        if rev and rev >= 1:
            script_path = paths.revision_dir(rev) / "script.json"
            script_json = script_path.read_text(encoding="utf-8") if script_path.exists() else ""

            qa_autogen_path = paths.revision_dir(rev) / "qa_autogen_questions.json"
            qa_autogen_json = qa_autogen_path.read_text(encoding="utf-8") if qa_autogen_path.exists() else ""
        qa_autogen_obj: dict | None = None
        if qa_autogen_json:
            try:
                qa_autogen_obj = json.loads(qa_autogen_json)
            except Exception:
                qa_autogen_obj = None

        if rev and rev >= 1:
            qa_answers_path = paths.revision_dir(rev) / "qa_autogen_answers.json"
            qa_answers_json = qa_answers_path.read_text(encoding="utf-8") if qa_answers_path.exists() else ""
        qa_answers_obj: dict | None = None
        if qa_answers_json:
            try:
                qa_answers_obj = json.loads(qa_answers_json)
            except Exception:
                qa_answers_obj = None

        if rev and rev >= 1:
            qa_costs_path = paths.revision_dir(rev) / "qa_autogen_costs.json"
            qa_costs_json = qa_costs_path.read_text(encoding="utf-8") if qa_costs_path.exists() else ""
        qa_costs_obj: dict | None = None
        if qa_costs_json:
            try:
                qa_costs_obj = json.loads(qa_costs_json)
            except Exception:
                qa_costs_obj = None

        script_obj: Script | None = None
        if script_json.strip():
            try:
                script_obj = Script.model_validate_json(script_json)
            except Exception:
                script_obj = None

        author_answers_prefill: dict[str, str] = {}
        if qa_autogen_obj and isinstance(qa_autogen_obj.get("questions"), list) and script_obj is not None:
            for q in qa_autogen_obj["questions"]:
                qid = (q.get("id") or "").strip()
                if not qid:
                    continue
                author_scene = next(
                    (
                        s
                        for s in script_obj.scenes
                        if s.speaker == "tsumugi" and s.id.startswith(f"qa_{qid}_author")
                    ),
                    None,
                )
                if author_scene is not None and author_scene.dialogue:
                    author_answers_prefill[qid] = author_scene.dialogue

        show_slide_thumbs = bool(qa_autogen_obj) or bool(qa_answers_obj)
        if script_obj is not None:
            show_slide_thumbs = show_slide_thumbs or any(s.tag for s in script_obj.scenes) or len(script_obj.scenes) > 1

        preview_poll = False
        preview_status: dict = {}
        if show_slide_thumbs and rev and rev >= 1:
            preview_poll = _needs_thumb_generation(paths, rev)
            await _schedule_revision_thumbs(background_tasks, paths=paths, rev=rev)
            preview_status = _read_thumb_status(paths, rev)
            preview_poll = preview_poll or bool(preview_status.get("running"))

        runs = list_runs(paths, limit=10)
        latest_run = runs[0] if runs else None
        latest_question_video_run = next(
            (
                r
                for r in runs
                if (
                    r.status == "succeeded"
                    and bool(r.preview)
                    and r.output_path
                    and int(r.revision) == int(rev)
                )
            ),
            None,
        )
        latest_full_video_run = next(
            (
                r
                for r in runs
                if (
                    r.status == "succeeded"
                    and (not bool(r.preview))
                    and r.output_path
                    and int(r.revision) == int(rev)
                )
            ),
            None,
        )
        first_scene_thumb_url = _slide_thumb_url(paths, rev, 1) if (show_slide_thumbs and rev and rev >= 1) else None
        run_status = None
        if latest_run is not None and latest_run.status == "running":
            run_status = {
                "running": True,
                "run_id": latest_run.run_id,
                "preview": bool(latest_run.preview),
                "revision": int(latest_run.revision),
                "log_url": f"/files/{_safe_relpath(run_log_path(paths, latest_run.run_id))}",
            }
        return templates.TemplateResponse(
            request,
            "session.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "revisions": revisions,
                "script_json": script_json,
                "has_revision": bool(revisions),
                "qa_autogen_json": qa_autogen_json,
                "qa_autogen_obj": qa_autogen_obj,
                "qa_answers_json": qa_answers_json,
                "qa_answers_obj": qa_answers_obj,
                "qa_costs_json": qa_costs_json,
                "qa_costs_obj": qa_costs_obj,
                "author_answers_prefill": author_answers_prefill,
                "runs": [r.model_dump() for r in runs],
                "latest_run": latest_run.model_dump() if latest_run is not None else None,
                "latest_question_video_run": (
                    latest_question_video_run.model_dump() if latest_question_video_run is not None else None
                ),
                "latest_full_video_run": (
                    latest_full_video_run.model_dump() if latest_full_video_run is not None else None
                ),
                "first_scene_thumb_url": first_scene_thumb_url,
                "run_status": run_status,
                "run_poll": bool(run_status),
                "preview_status": preview_status,
                "preview_poll": preview_poll,
                "latest_run_json_path": (
                    _safe_relpath(run_json_path(paths, latest_run.run_id)) if latest_run is not None else None
                ),
                "latest_run_log_path": (
                    _safe_relpath(run_log_path(paths, latest_run.run_id)) if latest_run is not None else None
                ),
            },
        )

    @app.get("/sessions/{session_id}/qa/panel", response_class=HTMLResponse)
    async def view_qa_panel(
        request: Request,
        session_id: str,
        rev: int | None = None,
    ) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        revisions = list_revisions(paths)
        if rev is None:
            rev = revisions[-1] if revisions else 1
        rev, _ = _resolve_revision(paths, rev)

        qa_autogen_path = paths.revision_dir(rev) / "qa_autogen_questions.json"
        qa_autogen_json = qa_autogen_path.read_text(encoding="utf-8") if qa_autogen_path.exists() else ""
        qa_autogen_obj: dict | None = None
        if qa_autogen_json:
            try:
                qa_autogen_obj = json.loads(qa_autogen_json)
            except Exception:
                qa_autogen_obj = None

        qa_answers_path = paths.revision_dir(rev) / "qa_autogen_answers.json"
        qa_answers_json = qa_answers_path.read_text(encoding="utf-8") if qa_answers_path.exists() else ""
        qa_answers_obj: dict | None = None
        if qa_answers_json:
            try:
                qa_answers_obj = json.loads(qa_answers_json)
            except Exception:
                qa_answers_obj = None

        qa_costs_path = paths.revision_dir(rev) / "qa_autogen_costs.json"
        qa_costs_json = qa_costs_path.read_text(encoding="utf-8") if qa_costs_path.exists() else ""
        qa_costs_obj: dict | None = None
        if qa_costs_json:
            try:
                qa_costs_obj = json.loads(qa_costs_json)
            except Exception:
                qa_costs_obj = None

        script_path = paths.revision_dir(rev) / "script.json"
        script_json = script_path.read_text(encoding="utf-8") if script_path.exists() else ""
        script_obj: Script | None = None
        if script_json.strip():
            try:
                script_obj = Script.model_validate_json(script_json)
            except Exception:
                script_obj = None

        author_answers_prefill: dict[str, str] = {}
        if qa_autogen_obj and isinstance(qa_autogen_obj.get("questions"), list) and script_obj is not None:
            for q in qa_autogen_obj["questions"]:
                qid = (q.get("id") or "").strip()
                if not qid:
                    continue
                author_scene = next(
                    (
                        s
                        for s in script_obj.scenes
                        if s.speaker == "tsumugi" and s.id.startswith(f"qa_{qid}_author")
                    ),
                    None,
                )
                if author_scene is not None and author_scene.dialogue:
                    author_answers_prefill[qid] = author_scene.dialogue

        return templates.TemplateResponse(
            request,
            "_qa_autogen_panel.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "qa_autogen_json": qa_autogen_json,
                "qa_autogen_obj": qa_autogen_obj,
                "qa_answers_json": qa_answers_json,
                "qa_answers_obj": qa_answers_obj,
                "qa_costs_json": qa_costs_json,
                "qa_costs_obj": qa_costs_obj,
                "author_answers_prefill": author_answers_prefill,
            },
        )

    @app.post("/sessions/{session_id}/qa/author_answers")
    async def save_author_answers(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        rev: int = Form(1),
    ) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)

        script = _load_script_for_revision(paths, rev)
        q_path = paths.revision_dir(rev) / "qa_autogen_questions.json"
        if not q_path.exists():
            raise HTTPException(status_code=422, detail="qa_autogen_questions.json がありません。先に自動生成してください。")

        qs_obj = json.loads(q_path.read_text(encoding="utf-8"))
        questions = qs_obj.get("questions") if isinstance(qs_obj, dict) else None
        if not isinstance(questions, list):
            raise HTTPException(status_code=422, detail="qa_autogen_questions.json の形式が不正です。")

        form = await request.form()
        answers: dict[str, str] = {}
        for q in questions:
            if not isinstance(q, dict):
                continue
            qid = (q.get("id") or "").strip()
            if not qid:
                continue
            val = str(form.get(f"author_{qid}", "")).strip()
            if val:
                answers[qid] = val

        updated_script = apply_author_answers_to_script(script=script, author_answers=answers)
        try:
            validate_script_for_render(updated_script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        out_rev = next_revision_number(paths)
        _write_script_to_revision(paths, out_rev, updated_script)
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        return RedirectResponse(url=f"/sessions/{session_id}/scenes?rev={out_rev}", status_code=303)

    def _load_script_for_revision(paths: SessionPaths, revision: int) -> Script:
        script_path = paths.revision_dir(revision) / "script.json"
        if not script_path.exists():
            raise HTTPException(status_code=404, detail=f"revision {revision} が存在しません。")
        try:
            return Script.model_validate_json(script_path.read_text(encoding="utf-8"))
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"script.jsonが不正です: {e}") from e

    def _write_script_to_revision(paths: SessionPaths, revision: int, script: Script) -> None:
        rev_dir = paths.revision_dir(revision)
        rev_dir.mkdir(parents=True, exist_ok=True)
        (rev_dir / "script.json").write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def _update_script_in_revision(
        request: Request,
        *,
        session_id: str,
        paths: SessionPaths,
        rev: int,
        updater: Callable[[Script], Script],
    ) -> Response:
        script = _load_script_for_revision(paths, rev)
        updated = updater(script)
        try:
            validate_script_for_render(updated)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e
        _write_script_to_revision(paths, rev, updated)
        return _save_response(request, session_id=session_id, out_rev=rev)

    def _resolve_revision(paths: SessionPaths, rev: int) -> tuple[int, list[int]]:
        revisions = list_revisions(paths)
        # Hide/skip broken revisions (e.g., directory exists but script.json is missing).
        revisions = [r for r in revisions if (paths.revision_dir(r) / "script.json").exists()]
        if revisions and rev not in revisions:
            rev = revisions[-1]
        return rev, revisions

    def _slide_thumb_url(paths: SessionPaths, rev: int, idx: int) -> str | None:
        thumb_path = paths.revision_dir(rev) / "build" / f"slide_{idx:04d}.png"
        if not thumb_path.exists():
            return None
        return f"/files/{_safe_relpath(thumb_path)}"

    def _rev_preview_view(paths: SessionPaths, rev: int) -> tuple[dict, bool]:
        script_path = paths.revision_dir(rev) / "script.json"
        current_mtime_ns = script_path.stat().st_mtime_ns if script_path.exists() else None
        status = _read_thumb_status(paths, rev)
        running = bool(status.get("running"))
        error = (status.get("error") or "").strip() if isinstance(status.get("error"), str) else ""
        done = int(status.get("done") or 0)
        total = int(status.get("total") or 0)
        status_mtime_ns = status.get("script_mtime_ns")
        status_mtime_ns = int(status_mtime_ns) if isinstance(status_mtime_ns, (int, float, str)) and str(status_mtime_ns).isdigit() else None

        if error:
            state = "error"
        elif running:
            state = "running"
        elif total and done == total and current_mtime_ns is not None and status_mtime_ns == current_mtime_ns:
            state = "ready"
        elif done == 0:
            state = "missing"
        else:
            state = "stale"

        return (
            {
                "state": state,
                "running": running,
                "error": error or None,
                "done": done,
                "total": total,
                "status_script_mtime_ns": status_mtime_ns,
                "current_script_mtime_ns": current_mtime_ns,
            },
            running,
        )

    def _thumb_status_path(paths: SessionPaths, rev: int) -> Path:
        return paths.revision_dir(rev) / "build" / "thumbs_status.json"

    def _thumb_lock_path(paths: SessionPaths, rev: int) -> Path:
        return paths.revision_dir(rev) / "build" / "thumbs.lock"

    def _read_thumb_status(paths: SessionPaths, rev: int) -> dict:
        p = _thumb_status_path(paths, rev)
        status: dict = {}
        if p.exists():
            try:
                status = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                status = {}

        def _compute_progress() -> tuple[int, int]:
            try:
                script = _load_script_for_revision(paths, rev)
            except Exception:
                return 0, 0
            total = len(script.scenes)
            done = 0
            for idx in range(1, total + 1):
                if _slide_thumb_url(paths, rev, idx) is not None:
                    done += 1
            return done, total

        if "total" not in status or "done" not in status:
            done, total = _compute_progress()
            status.setdefault("running", False)
            status["done"] = done
            status["total"] = total
            return status

        if (not status.get("running")) and (int(status.get("total") or 0) == 0):
            done, total = _compute_progress()
            status["done"] = done
            status["total"] = total
        return status

    def _write_thumb_status(paths: SessionPaths, rev: int, data: dict) -> None:
        p = _thumb_status_path(paths, rev)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def _needs_thumb_generation(paths: SessionPaths, rev: int) -> bool:
        script_path = paths.revision_dir(rev) / "script.json"
        if not script_path.exists():
            return False
        script = _load_script_for_revision(paths, rev)
        status = _read_thumb_status(paths, rev)
        if status.get("running"):
            return False
        script_mtime = script_path.stat().st_mtime_ns
        if status.get("script_mtime_ns") != script_mtime:
            return True
        for idx in range(1, len(script.scenes) + 1):
            if _slide_thumb_url(paths, rev, idx) is None:
                return True
        return False

    def _generate_revision_thumbs(
        paths: SessionPaths,
        *,
        rev: int,
        cache_dir: str | Path,
        assets_store_dir: str | Path,
        assets_registry_path: str | Path,
    ) -> None:
        import asyncio
        import shutil
        import time

        from ..core.assets_registry import index_assets_registry_by_name, load_assets_registry
        from ..core.speaker_faces import speaker_face_asset_name
        from ..domain.models import ImageAsset, PdfCropAsset
        from ..rendering.fallback_assets import write_dummy_png
        from ..rendering.pdf_assets import crop_pdf_bbox_to_png, render_pdf_page
        from ..rendering.tex_slides import compile_lualatex, write_slides_tex

        lock_path = _thumb_lock_path(paths, rev)
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        try:
            lock_path.open("x").close()
        except FileExistsError:
            return

        try:
            rev_dir = paths.revision_dir(rev)
            script_path = rev_dir / "script.json"
            script = _load_script_for_revision(paths, rev)
            total = len(script.scenes)
            _write_thumb_status(
                paths,
                rev,
                {
                    "running": True,
                    "done": 0,
                    "total": total,
                    "started_at": int(time.time()),
                    "script_mtime_ns": script_path.stat().st_mtime_ns if script_path.exists() else None,
                },
            )

            registry = load_assets_registry(assets_registry_path)
            registry_by_name = index_assets_registry_by_name(registry)

            needed_face_names: set[str] = set()
            for scene in script.scenes:
                needed_face_names.add(speaker_face_asset_name(scene.speaker))
                if scene.left_character is not None:
                    needed_face_names.add(speaker_face_asset_name(scene.left_character))
                if scene.right_character is not None:
                    needed_face_names.add(speaker_face_asset_name(scene.right_character))

            updated_assets = dict(script.assets)
            for name in sorted(needed_face_names):
                if name not in registry_by_name:
                    raise ValueError(f"missing face asset in assets registry: {name}")
                _, item = registry_by_name[name]
                updated_assets.setdefault(name, ImageAsset(type="image", path=item.path))
            script = script.model_copy(update={"assets": updated_assets})

            revision_assets_dir = rev_dir / "assets"
            revision_assets_dir.mkdir(parents=True, exist_ok=True)
            uploaded_pdf = asyncio.run(
                ensure_paper_pdf_available(paths=paths, cache_dir=cache_dir, script=script, timeout_s=30.0)
            )

            for name, asset in script.assets.items():
                asset_png_path = revision_assets_dir / f"{name}.png"
                if isinstance(asset, PdfCropAsset):
                    try:
                        crop_pdf_bbox_to_png(
                            pdf_path=uploaded_pdf,
                            page=asset.page,
                            bbox=asset.bbox,
                            out_path=asset_png_path,
                        )
                    except Exception as e:
                        write_dummy_png(asset_png_path, text=f"PDF asset failed: {name}\n{e}")
                elif isinstance(asset, ImageAsset):
                    assets_root = Path(assets_store_dir).resolve()
                    src_path = Path(asset.path)
                    if not src_path.is_absolute():
                        src_path = (Path.cwd() / src_path).resolve()
                    else:
                        src_path = src_path.resolve()
                    if assets_root not in src_path.parents and src_path != assets_root:
                        raise ValueError(f"image asset path must be under {assets_root}: {src_path}")
                    if src_path.exists():
                        shutil.copy2(src_path, asset_png_path)
                    else:
                        write_dummy_png(asset_png_path, text=f"Missing asset: {name}\n{src_path}")

            build_dir = rev_dir / "build"
            build_dir.mkdir(parents=True, exist_ok=True)
            tmp_build_dir = build_dir / "_thumbs_tmp"
            if tmp_build_dir.exists():
                shutil.rmtree(tmp_build_dir)
            (tmp_build_dir / "assets").mkdir(parents=True, exist_ok=True)
            for src in revision_assets_dir.glob("*.png"):
                shutil.copy2(src, tmp_build_dir / "assets" / src.name)

            tex_path = tmp_build_dir / "slides.tex"
            write_slides_tex(script, tex_path=tex_path)
            pdf_path = compile_lualatex(tex_path=tex_path, out_dir=tmp_build_dir)

            for idx in range(1, total + 1):
                img = render_pdf_page(pdf_path=pdf_path, page=idx, dpi=200)
                out_thumb = build_dir / f"slide_{idx:04d}.png"
                img.save(out_thumb, format="PNG")
                status = _read_thumb_status(paths, rev)
                status.update({"running": True, "done": idx, "total": total})
                _write_thumb_status(paths, rev, status)

            status = _read_thumb_status(paths, rev)
            status.update({"running": False, "done": total, "total": total, "finished_at": int(time.time())})
            _write_thumb_status(paths, rev, status)
        except Exception as e:
            status = _read_thumb_status(paths, rev)
            status.update(
                {
                    "running": False,
                    "error": f"{type(e).__name__}: {e}",
                    "failed_at": int(time.time()),
                }
            )
            _write_thumb_status(paths, rev, status)
        finally:
            try:
                lock_path.unlink()
            except Exception:
                pass

    async def _schedule_revision_thumbs(
        background_tasks: BackgroundTasks,
        *,
        paths: SessionPaths,
        rev: int,
    ) -> None:
        import asyncio

        if os.environ.get("DISABLE_PREVIEW_AUTOGEN") == "1" or os.environ.get("PYTEST_CURRENT_TEST"):
            return
        if not _needs_thumb_generation(paths, rev):
            return

        async def _run() -> None:
            await asyncio.to_thread(
                _generate_revision_thumbs,
                paths,
                rev=rev,
                cache_dir=settings.cache_dir,
                assets_store_dir=settings.assets_dir,
                assets_registry_path=settings.assets_registry_path,
            )

        background_tasks.add_task(_run)

    @app.get("/sessions/{session_id}/scenes", response_class=HTMLResponse)
    async def scenes_index(
        request: Request,
        background_tasks: BackgroundTasks,
        session_id: str,
        rev: int = 1,
    ) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, revisions = _resolve_revision(paths, rev)

        script = _load_script_for_revision(paths, rev)
        preview_poll = _needs_thumb_generation(paths, rev)
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=rev)
        preview_status = _read_thumb_status(paths, rev)
        preview_poll = preview_poll or bool(preview_status.get("running"))

        scenes_view: list[dict[str, str | int | None]] = []
        for idx, scene in enumerate(script.scenes, start=1):
            thumb_url = _slide_thumb_url(paths, rev, idx)
            scenes_view.append(
                {
                    "index": idx,
                    "id": scene.id,
                    "tag": scene.tag,
                    "speaker": scene.speaker,
                    "speaker_label": SPEAKER_LABEL.get(scene.speaker, scene.speaker),
                    "dialogue": scene.dialogue,
                    "dialogue_preview": (scene.dialogue[:120] + "…") if len(scene.dialogue) > 120 else scene.dialogue,
                    "thumb_url": thumb_url,
                    "enabled": scene.enabled,
                }
            )

        return templates.TemplateResponse(
            request,
            "scenes.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "revisions": revisions,
                "scenes": scenes_view,
                "preview_status": preview_status,
                "preview_poll": preview_poll,
            },
        )

    @app.get("/sessions/{session_id}/previews/status")
    async def previews_status(session_id: str, rev: int = 1) -> dict:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)
        script = _load_script_for_revision(paths, rev)
        status = _read_thumb_status(paths, rev)
        total = len(script.scenes)
        done = 0
        for idx in range(1, total + 1):
            if _slide_thumb_url(paths, rev, idx) is not None:
                done += 1
        started_at = status.get("started_at")
        error = status.get("error") if isinstance(status.get("error"), str) else None
        script_mtime_ns = status.get("script_mtime_ns")
        return {
            "rev": rev,
            "running": bool(status.get("running")),
            "error": error,
            "done": done,
            "total": total,
            "started_at": int(started_at)
            if isinstance(started_at, (int, float, str)) and str(started_at).isdigit()
            else None,
            "script_mtime_ns": int(script_mtime_ns)
            if isinstance(script_mtime_ns, (int, float, str)) and str(script_mtime_ns).isdigit()
            else None,
        }

    @app.post("/sessions/{session_id}/previews/purge")
    async def purge_previews(
        session_id: str,
        scope: str = Form(...),
        rev: int = Form(1),
        confirm: str | None = Form(None),
        return_to: str | None = Form(None),
    ) -> RedirectResponse:
        if confirm != "yes":
            raise HTTPException(status_code=400, detail="確認のため「yes」にチェックしてください。")

        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

        def _purge_rev(r: int) -> None:
            lock_path = _thumb_lock_path(paths, r)
            if lock_path.exists():
                raise HTTPException(status_code=409, detail="プレビュー生成中のため削除できません。")
            build_dir = paths.revision_dir(r) / "build"
            if not build_dir.exists():
                return
            for p in build_dir.glob("slide_*.png"):
                p.unlink()
            for p in [build_dir / "thumbs_status.json"]:
                if p.exists():
                    p.unlink()
            tmp_dir = build_dir / "_thumbs_tmp"
            if tmp_dir.exists():
                import shutil

                shutil.rmtree(tmp_dir)

        if scope == "rev":
            _purge_rev(int(rev))
        elif scope == "all":
            for r in list_revisions(paths):
                _purge_rev(int(r))
        else:
            raise HTTPException(status_code=422, detail="scope must be 'rev' or 'all'")

        return RedirectResponse(url=return_to or f"/sessions/{session_id}?rev={rev}", status_code=303)

    @app.post("/sessions/{session_id}/scenes/{scene_id}/toggle")
    async def toggle_scene_enabled(request: Request, session_id: str, scene_id: str, rev: int = 1) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)

        def _updater(script: Script) -> Script:
            found = False
            new_scenes: list[Scene] = []
            for s in script.scenes:
                if s.id == scene_id:
                    found = True
                    new_scenes.append(s.model_copy(update={"enabled": not s.enabled}))
                else:
                    new_scenes.append(s)
            if not found:
                raise HTTPException(status_code=404, detail=f"scene {scene_id} が存在しません。")
            return script.model_copy(update={"scenes": new_scenes})

        return _update_script_in_revision(request, session_id=session_id, paths=paths, rev=rev, updater=_updater)

    @app.post("/sessions/{session_id}/scenes/{scene_id}/delete")
    async def delete_scene(request: Request, session_id: str, scene_id: str, rev: int = 1) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)

        def _updater(script: Script) -> Script:
            new_scenes = [s for s in script.scenes if s.id != scene_id]
            if len(new_scenes) == len(script.scenes):
                raise HTTPException(status_code=404, detail=f"scene {scene_id} が存在しません。")
            return script.model_copy(update={"scenes": new_scenes})

        return _update_script_in_revision(request, session_id=session_id, paths=paths, rev=rev, updater=_updater)

    @app.post("/sessions/{session_id}/scenes/{scene_id}/move")
    async def move_scene(
        request: Request,
        session_id: str,
        scene_id: str,
        direction: str = Form(...),
        rev: int = 1,
    ) -> Response:
        if direction not in {"up", "down"}:
            raise HTTPException(status_code=422, detail="direction must be 'up' or 'down'")

        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)

        def _updater(script: Script) -> Script:
            idx = next((i for i, s in enumerate(script.scenes) if s.id == scene_id), None)
            if idx is None:
                raise HTTPException(status_code=404, detail=f"scene {scene_id} が存在しません。")
            if direction == "up":
                if idx == 0:
                    return script
                swap_with = idx - 1
            else:
                if idx == len(script.scenes) - 1:
                    return script
                swap_with = idx + 1
            new_scenes = list(script.scenes)
            new_scenes[idx], new_scenes[swap_with] = new_scenes[swap_with], new_scenes[idx]
            return script.model_copy(update={"scenes": new_scenes})

        return _update_script_in_revision(request, session_id=session_id, paths=paths, rev=rev, updater=_updater)

    @app.post("/sessions/{session_id}/scenes/reorder/save")
    async def save_scene_order(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        order_json: str = Form(...),
        mode: Literal["new", "update"] = Form("new"),
        rev: int = Form(1),
    ) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

        load_rev, _ = _resolve_revision(paths, rev)
        script = _load_script_for_revision(paths, load_rev)

        try:
            order = json.loads(order_json)
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"order_json が不正です: {e}") from e
        if not isinstance(order, list) or not all(isinstance(x, str) for x in order):
            raise HTTPException(status_code=422, detail="order_json は文字列配列である必要があります。")

        try:
            new_scenes = reorder_scenes_by_ids(scenes=script.scenes, ordered_ids=order)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        updated = script.model_copy(update={"scenes": new_scenes})
        try:
            validate_script_for_render(updated)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        if mode == "update":
            out_rev = load_rev
            rev_dir = paths.revision_dir(out_rev)
            if not rev_dir.exists():
                raise HTTPException(status_code=404, detail=f"revision {out_rev} が存在しません。")
        else:
            out_rev = next_revision_number(paths)

        _write_script_to_revision(paths, out_rev, updated)
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        return _save_response(request, session_id=session_id, out_rev=out_rev)

    @app.get("/sessions/{session_id}/scenes/{scene_id}/edit", response_class=HTMLResponse)
    async def edit_scene(request: Request, session_id: str, scene_id: str, rev: int = 1) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, revisions = _resolve_revision(paths, rev)
        script = _load_script_for_revision(paths, rev)
        scene_idx = None
        scene = None
        for idx, s in enumerate(script.scenes, start=1):
            if s.id == scene_id:
                scene_idx = idx
                scene = s
                break
        if scene is None or scene_idx is None:
            raise HTTPException(status_code=404, detail=f"scene {scene_id} が存在しません。")

        rev_preview, rev_preview_poll = _rev_preview_view(paths, rev)
        return templates.TemplateResponse(
            request,
            "scene_edit.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "revisions": revisions,
                "scene": scene.model_dump(),
                "speakers": SPEAKERS,
                "scene_tags": SCENE_TAGS,
                "form_action": f"/sessions/{session_id}/scenes/{scene_id}/save",
                "preview_action": f"/sessions/{session_id}/scenes/{scene_id}/slide/preview",
                "is_new": False,
                "thumb_url": _slide_thumb_url(paths, rev, scene_idx),
                "rev_preview": rev_preview,
                "rev_preview_poll": rev_preview_poll,
            },
        )

    @app.post("/sessions/{session_id}/previews/generate")
    async def generate_previews(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        rev: int = Form(...),
        return_to: str | None = Form(None),
    ) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)

        lock_path = _thumb_lock_path(paths, rev)
        if lock_path.exists():
            raise HTTPException(status_code=409, detail="プレビュー生成中です。")

        build_dir = paths.revision_dir(rev) / "build"
        if build_dir.exists():
            for p in build_dir.glob("slide_*.png"):
                p.unlink()
            status_path = build_dir / "thumbs_status.json"
            if status_path.exists():
                status_path.unlink()
            tmp_dir = build_dir / "_thumbs_tmp"
            if tmp_dir.exists():
                import shutil

                shutil.rmtree(tmp_dir)

        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=rev)
        wants_json = "application/json" in (request.headers.get("accept") or "")
        if wants_json:
            return JSONResponse({"ok": True, "rev": rev})
        return RedirectResponse(url=return_to or f"/sessions/{session_id}/scenes?rev={rev}", status_code=303)

    @app.get("/sessions/{session_id}/scenes/new", response_class=HTMLResponse)
    async def new_scene(
        request: Request,
        session_id: str,
        rev: int = 1,
        before: str | None = None,
        after: str | None = None,
    ) -> HTMLResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, revisions = _resolve_revision(paths, rev)
        script = _load_script_for_revision(paths, rev)

        insert_before = (before or "").strip() or None
        insert_after = (after or "").strip() or None
        if insert_before and insert_after:
            raise HTTPException(status_code=422, detail="before/after cannot both be set")
        scene_ids = [s.id for s in script.scenes]
        if insert_before and insert_before not in scene_ids:
            raise HTTPException(status_code=404, detail=f"scene {insert_before} が存在しません。")
        if insert_after and insert_after not in scene_ids:
            raise HTTPException(status_code=404, detail=f"scene {insert_after} が存在しません。")

        suggested_id = f"s{len(script.scenes) + 1}"
        if insert_before or insert_after:
            base_id = insert_before or insert_after
            assert base_id is not None
            base_scene = next((s for s in script.scenes if s.id == base_id), None)
            if base_scene is None:
                raise HTTPException(status_code=404, detail=f"scene {base_id} が存在しません。")
            scene = base_scene.model_copy(update={"id": suggested_id}).model_dump()
        else:
            scene = Scene(
                id=suggested_id,
                left_character=None,
                right_character="zundamon",
                enabled=True,
                show_sidebar_card=True,
                sidebar_headline="",
                speaker="zundamon",
                dialogue="",
                body_tex="",
                timing=Timing(pre_ms=200, post_ms=300),
            ).model_dump()
        rev_preview, rev_preview_poll = _rev_preview_view(paths, rev)
        return templates.TemplateResponse(
            request,
            "scene_edit.html",
            {
                "request": request,
                "session_id": session_id,
                "rev": rev,
                "revisions": revisions,
                "scene": scene,
                "speakers": SPEAKERS,
                "scene_tags": SCENE_TAGS,
                "form_action": f"/sessions/{session_id}/scenes/new/save",
                "preview_action": f"/sessions/{session_id}/scenes/slide/preview",
                "is_new": True,
                "thumb_url": None,
                "thumb_force_url": "",
                "insert_before": insert_before,
                "insert_after": insert_after,
                "rev_preview": rev_preview,
                "rev_preview_poll": rev_preview_poll,
            },
        )

    def _accepts_json(request: Request) -> bool:
        accept = (request.headers.get("accept") or "").lower()
        return "application/json" in accept

    def _save_response(request: Request, *, session_id: str, out_rev: int) -> Response:
        url = f"/sessions/{session_id}/scenes?rev={out_rev}"
        if _accepts_json(request):
            return JSONResponse(status_code=200, content={"ok": True, "rev": out_rev, "redirect_url": url})
        return RedirectResponse(url=url, status_code=303)

    def _parse_int_field(value: str, *, field: str) -> int:
        try:
            return int(value.strip())
        except Exception as e:
            raise HTTPException(status_code=422, detail=f"{field} は整数である必要があります。") from e

    def _parse_optional_speaker(value: str) -> str | None:
        raw = (value or "").strip()
        if not raw:
            return None
        if raw not in SPEAKER_LABEL:
            raise HTTPException(status_code=422, detail=f"speaker が不正です: {raw}")
        return raw

    def _parse_optional_scene_tag(value: str) -> SceneTag | None:
        raw = (value or "").strip()
        if not raw:
            return None
        allowed = {t["value"] for t in SCENE_TAGS}
        if raw not in allowed:
            raise HTTPException(status_code=422, detail=f"tag が不正です: {raw}")
        return raw  # type: ignore[return-value]

    async def _render_draft_scene_preview(
        *,
        paths: SessionPaths,
        rev: int,
        script: Script,
        scene: Scene,
        out_png_path: Path,
    ) -> None:
        import asyncio
        import shutil
        import time

        from ..rendering.pipeline import render_scene_preview_png

        preview_dir = out_png_path.parent
        tmp_dir = preview_dir / "_tmp"
        if tmp_dir.exists():
            shutil.rmtree(tmp_dir)
        tmp_dir.mkdir(parents=True, exist_ok=True)
        tmp_png = preview_dir / f"slide_{int(time.time() * 1000)}.png"

        await asyncio.to_thread(
            render_scene_preview_png,
            paths,
            rev,
            script=script,
            scene=scene,
            cache_dir=settings.cache_dir,
            assets_store_dir=settings.assets_dir,
            assets_registry_path=settings.assets_registry_path,
            work_dir=tmp_dir,
            out_png_path=tmp_png,
        )
        tmp_png.replace(out_png_path)

    @app.post("/sessions/{session_id}/scenes/{scene_id}/slide/preview")
    async def preview_existing_scene(
        session_id: str,
        scene_id: str,
        rev: int = Form(...),
        id: str = Form(...),
        tag: str = Form(""),
        speaker: str = Form(...),
        left_character: str = Form(""),
        right_character: str = Form(""),
        enabled: str = Form("on"),
        show_sidebar_card: str = Form(""),
        sidebar_headline: str = Form(""),
        dialogue: str = Form(""),
        body_tex: str = Form(""),
        pre_ms: str = Form("200"),
        post_ms: str = Form("300"),
    ) -> Response:
        import time

        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)
        script = _load_script_for_revision(paths, rev)
        base_scene = next((s for s in script.scenes if s.id == scene_id), None)
        if base_scene is None:
            raise HTTPException(status_code=404, detail=f"scene {scene_id} が存在しません。")

        updated_id = id.strip()
        if not updated_id:
            raise HTTPException(status_code=422, detail="id が空です。")
        updated_timing = base_scene.timing.model_copy(
            update={
                "pre_ms": _parse_int_field(pre_ms, field="pre_ms"),
                "post_ms": _parse_int_field(post_ms, field="post_ms"),
            }
        )
        updated_scene = base_scene.model_copy(
            update={
                "id": updated_id,
                "tag": _parse_optional_scene_tag(tag),
                "left_character": _parse_optional_speaker(left_character),
                "right_character": _parse_optional_speaker(right_character),
                "enabled": enabled == "on",
                "show_sidebar_card": show_sidebar_card == "on",
                "sidebar_headline": sidebar_headline,
                "speaker": speaker,
                "dialogue": dialogue,
                "body_tex": body_tex,
                "timing": updated_timing,
            }
        )
        updated_script = script.model_copy(update={"scenes": [updated_scene if s.id == scene_id else s for s in script.scenes]})
        try:
            validate_script_for_render(updated_script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        out_dir = paths.meta_dir / "draft_previews" / f"rev_{rev}" / f"scene_{scene_id}"
        out_png_path = out_dir / "slide.png"
        try:
            await _render_draft_scene_preview(paths=paths, rev=rev, script=updated_script, scene=updated_scene, out_png_path=out_png_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"draft preview failed: {e}") from e
        url = f"/files/{_safe_relpath(out_png_path)}?t={int(time.time() * 1000)}"
        return JSONResponse({"ok": True, "png_url": url})

    @app.post("/sessions/{session_id}/scenes/slide/preview")
    async def preview_new_scene(
        session_id: str,
        rev: int = Form(...),
        id: str = Form(...),
        tag: str = Form(""),
        speaker: str = Form(...),
        left_character: str = Form(""),
        right_character: str = Form(""),
        enabled: str = Form("on"),
        show_sidebar_card: str = Form(""),
        sidebar_headline: str = Form(""),
        dialogue: str = Form(""),
        body_tex: str = Form(""),
        pre_ms: str = Form("200"),
        post_ms: str = Form("300"),
    ) -> Response:
        import time

        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)
        base_script = _load_script_for_revision(paths, rev)

        updated_id = id.strip()
        if not updated_id:
            raise HTTPException(status_code=422, detail="id が空です。")

        scene = Scene.model_validate(
            {
                "id": updated_id,
                "tag": _parse_optional_scene_tag(tag),
                "left_character": _parse_optional_speaker(left_character),
                "right_character": _parse_optional_speaker(right_character),
                "enabled": enabled == "on",
                "show_sidebar_card": show_sidebar_card == "on",
                "sidebar_headline": sidebar_headline,
                "speaker": speaker,
                "dialogue": dialogue,
                "body_tex": body_tex,
                "timing": {
                    "pre_ms": _parse_int_field(pre_ms, field="pre_ms"),
                    "post_ms": _parse_int_field(post_ms, field="post_ms"),
                },
            }
        )
        script = base_script.model_copy(update={"scenes": [scene]})
        try:
            validate_script_for_render(script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        out_dir = paths.meta_dir / "draft_previews" / f"rev_{rev}" / "new_scene"
        out_png_path = out_dir / "slide.png"
        try:
            await _render_draft_scene_preview(paths=paths, rev=rev, script=script, scene=scene, out_png_path=out_png_path)
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"draft preview failed: {e}") from e
        url = f"/files/{_safe_relpath(out_png_path)}?t={int(time.time() * 1000)}"
        return JSONResponse({"ok": True, "png_url": url})

    @app.post("/sessions/{session_id}/scenes/new/save")
    async def save_new_scene(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        id: str = Form(...),
        tag: str = Form(""),
        speaker: str = Form(...),
        left_character: str = Form(""),
        right_character: str = Form(""),
        enabled: str = Form("on"),
        show_sidebar_card: str = Form(""),
        sidebar_headline: str = Form(""),
        insert_before: str = Form(""),
        insert_after: str = Form(""),
        dialogue: str = Form(""),
        body_tex: str = Form(""),
        pre_ms: str = Form("200"),
        post_ms: str = Form("300"),
        mode: Literal["new", "update"] = Form("new"),
        rev: int | None = Form(None),
    ) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        target_rev = rev
        load_rev, _ = _resolve_revision(paths, (target_rev or 1))
        script = _load_script_for_revision(paths, load_rev)

        updated_id = id.strip()
        if not updated_id:
            raise HTTPException(status_code=422, detail="id が空です。")

        new_scene = {
            "id": updated_id,
            "tag": _parse_optional_scene_tag(tag),
            "left_character": _parse_optional_speaker(left_character),
            "right_character": _parse_optional_speaker(right_character),
            "enabled": enabled == "on",
            "show_sidebar_card": show_sidebar_card == "on",
            "sidebar_headline": sidebar_headline,
            "speaker": speaker,
            "dialogue": dialogue,
            "body_tex": body_tex,
            "timing": {
                "pre_ms": _parse_int_field(pre_ms, field="pre_ms"),
                "post_ms": _parse_int_field(post_ms, field="post_ms"),
            },
        }
        before_id = (insert_before or "").strip() or None
        after_id = (insert_after or "").strip() or None
        if before_id and after_id:
            raise HTTPException(status_code=422, detail="insert_before/insert_after cannot both be set")
        scene_ids = [s.id for s in script.scenes]
        if before_id and before_id not in scene_ids:
            raise HTTPException(status_code=404, detail=f"scene {before_id} が存在しません。")
        if after_id and after_id not in scene_ids:
            raise HTTPException(status_code=404, detail=f"scene {after_id} が存在しません。")

        new_scene_obj = Scene.model_validate(new_scene)
        if before_id is not None:
            insert_idx = next(i for i, s in enumerate(script.scenes) if s.id == before_id)
            new_scenes = [*script.scenes[:insert_idx], new_scene_obj, *script.scenes[insert_idx:]]
        elif after_id is not None:
            insert_idx = next(i for i, s in enumerate(script.scenes) if s.id == after_id)
            new_scenes = [*script.scenes[: insert_idx + 1], new_scene_obj, *script.scenes[insert_idx + 1 :]]
        else:
            new_scenes = [*script.scenes, new_scene_obj]
        updated_script = script.model_copy(update={"scenes": new_scenes})
        try:
            validate_script_for_render(updated_script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        if mode == "update":
            if target_rev is None:
                raise HTTPException(status_code=400, detail="rev が必要です。")
            out_rev = target_rev
            rev_dir = paths.revision_dir(out_rev)
            if not rev_dir.exists():
                raise HTTPException(status_code=404, detail=f"revision {out_rev} が存在しません。")
        else:
            out_rev = next_revision_number(paths)
        _write_script_to_revision(paths, out_rev, updated_script)
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        return _save_response(request, session_id=session_id, out_rev=out_rev)

    @app.post("/sessions/{session_id}/scenes/{scene_id}/save")
    async def save_scene(
        request: Request,
        session_id: str,
        scene_id: str,
        background_tasks: BackgroundTasks,
        id: str = Form(...),
        tag: str = Form(""),
        speaker: str = Form(...),
        left_character: str = Form(""),
        right_character: str = Form(""),
        enabled: str = Form("on"),
        show_sidebar_card: str = Form(""),
        sidebar_headline: str = Form(""),
        dialogue: str = Form(""),
        body_tex: str = Form(""),
        pre_ms: str = Form("200"),
        post_ms: str = Form("300"),
        mode: Literal["new", "update"] = Form("new"),
        rev: int | None = Form(None),
    ) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        target_rev = rev
        load_rev, _ = _resolve_revision(paths, (target_rev or 1))

        script = _load_script_for_revision(paths, load_rev)
        scene = next((s for s in script.scenes if s.id == scene_id), None)
        if scene is None:
            raise HTTPException(status_code=404, detail=f"scene {scene_id} が存在しません。")

        updated_id = id.strip()
        if not updated_id:
            raise HTTPException(status_code=422, detail="id が空です。")

        updated_timing = scene.timing.model_copy(
            update={
                "pre_ms": _parse_int_field(pre_ms, field="pre_ms"),
                "post_ms": _parse_int_field(post_ms, field="post_ms"),
            }
        )
        updated_scene = scene.model_copy(
            update={
                "id": updated_id,
                "tag": _parse_optional_scene_tag(tag),
                "left_character": _parse_optional_speaker(left_character),
                "right_character": _parse_optional_speaker(right_character),
                "enabled": enabled == "on",
                "show_sidebar_card": show_sidebar_card == "on",
                "sidebar_headline": sidebar_headline,
                "speaker": speaker,
                "dialogue": dialogue,
                "body_tex": body_tex,
                "timing": updated_timing,
            }
        )

        new_scenes = [updated_scene if s.id == scene_id else s for s in script.scenes]
        segments = script.segments.model_copy()
        if updated_id != scene_id:
            for attr in [
                "preview_from_scene_id",
                "preview_until_scene_id",
                "final_from_scene_id",
                "final_until_scene_id",
            ]:
                v = getattr(segments, attr)
                if v == scene_id:
                    setattr(segments, attr, updated_id)

        updated_script = script.model_copy(update={"scenes": new_scenes, "segments": segments})
        try:
            validate_script_for_render(updated_script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        if mode == "update":
            if target_rev is None:
                raise HTTPException(status_code=400, detail="rev が必要です。")
            out_rev = target_rev
            rev_dir = paths.revision_dir(out_rev)
            if not rev_dir.exists():
                raise HTTPException(status_code=404, detail=f"revision {out_rev} が存在しません。")
        else:
            out_rev = next_revision_number(paths)
        _write_script_to_revision(paths, out_rev, updated_script)
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        return _save_response(request, session_id=session_id, out_rev=out_rev)

    @app.post("/sessions/{session_id}/revisions")
    async def create_revision(background_tasks: BackgroundTasks, session_id: str, script_json: str = Form(...)) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

        try:
            script = Script.model_validate_json(script_json)
            validate_script_for_render(script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"script.jsonが不正です: {e}") from e
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"script.jsonが不正です: {e}") from e

        rev = next_revision_number(paths)
        rev_dir = paths.revision_dir(rev)
        rev_dir.mkdir(parents=True, exist_ok=True)
        (rev_dir / "script.json").write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=rev)
        return RedirectResponse(url=f"/sessions/{session_id}?rev={rev}", status_code=303)

    @app.post("/sessions/{session_id}/scenes/save")
    async def save_scenes(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        script_json: str = Form(...),
        mode: Literal["new", "update"] = Form("new"),
        rev: int | None = Form(None),
    ) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)

        try:
            script = Script.model_validate_json(script_json)
            validate_script_for_render(script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=f"script.jsonが不正です: {e}") from e
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"script.jsonが不正です: {e}") from e

        if mode == "update":
            if rev is None:
                raise HTTPException(status_code=400, detail="rev が必要です。")
            rev_dir = paths.revision_dir(rev)
            if not rev_dir.exists():
                raise HTTPException(status_code=404, detail=f"revision {rev} が存在しません。")
            out_rev = rev
        else:
            out_rev = next_revision_number(paths)
            rev_dir = paths.revision_dir(out_rev)
        rev_dir.mkdir(parents=True, exist_ok=True)
        (rev_dir / "script.json").write_text(
            json.dumps(script.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        return _save_response(request, session_id=session_id, out_rev=out_rev)

    @app.post("/sessions/{session_id}/scenes/voice/preview")
    async def preview_scene_voice(session_id: str, speaker: str = Form(...), dialogue: str = Form(...)) -> Response:
        try:
            speaker_id = await resolve_speaker_id_with_base_url(speaker, base_url=settings.voicevox_url)
            wav_bytes = await synthesize_wav_with_base_url(
                dialogue,
                speaker_id=speaker_id,
                base_url=settings.voicevox_url,
            )
        except Exception as e:
            raise HTTPException(status_code=503, detail=f"VOICEVOXが利用できません: {e}") from e
        return Response(content=wav_bytes, media_type="audio/wav")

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
    async def render_session(
        session_id: str,
        background_tasks: BackgroundTasks,
        preview: int = 0,
        revision: int = 1,
    ) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        script_path = paths.revision_dir(revision) / "script.json"
        if not script_path.exists():
            raise HTTPException(status_code=404, detail=f"revision {revision} が存在しません。")

        run = create_run(paths, revision=revision, preview=bool(preview))
        run.status = "running"
        run.started_at = now_jst_iso()
        write_run(paths, run)

        async def _execute_render_run() -> None:
            timer = RunTimer()

            def _log(msg: str) -> None:
                append_run_log(paths, run.run_id, f"[{now_jst_iso()}] {msg}")

            _log(f"start preview={run.preview} revision={run.revision}")
            try:
                out_path = paths.renders_dir / f"{run.run_id}.mp4"
                out_path.parent.mkdir(parents=True, exist_ok=True)
                out_path = await render_session_revision(
                    paths,
                    revision=revision,
                    preview=bool(preview),
                    cache_dir=settings.cache_dir,
                    assets_store_dir=settings.assets_dir,
                    assets_registry_path=settings.assets_registry_path,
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
                return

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

        background_tasks.add_task(_execute_render_run)
        return RedirectResponse(url=f"/sessions/{session_id}?rev={revision}", status_code=303)

    def _unique_scene_id(existing_ids: set[str], base: str) -> str:
        candidate = base
        i = 2
        while candidate in existing_ids:
            candidate = f"{base}_{i}"
            i += 1
        existing_ids.add(candidate)
        return candidate

    def _ensure_tagged_structure(scenes: list[Scene]) -> list[Scene]:
        existing_ids = {s.id for s in scenes}

        def _find_first(tag: SceneTag) -> int | None:
            for i, s in enumerate(scenes):
                if s.tag == tag:
                    return i
            return None

        closing_idx = _find_first("閉め")
        if closing_idx is None:
            closing_id = _unique_scene_id(existing_ids, "closing")
            scenes.append(
                Scene(
                    id=closing_id,
                    tag="閉め",
                    speaker="zundamon",
                    dialogue="最後まで見てくれてありがとうなのだ。",
                    body_tex="",
                )
            )
            closing_idx = len(scenes) - 1

        consider_idx = _find_first("考慮時間")
        if consider_idx is None:
            consider_id = _unique_scene_id(existing_ids, "consideration")
            consider_scene = Scene(
                id=consider_id,
                tag="考慮時間",
                speaker="zundamon",
                dialogue="少し考えてみるのだ。",
                body_tex="",
            )
            scenes.insert(closing_idx, consider_scene)
        return scenes

    @app.post("/sessions/{session_id}/qa/autogen")
    async def autogen_questions_a(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        rev: int = Form(1),
        max_pages: int = Form(10),
        dpi: int = Form(200),
        timeout_s: float | None = Form(None),
        model_mode: str = Form("debug"),
        generate_answers: str | None = Form(None),
        generate_video: str | None = Form(None),
        auto_render_preview: str | None = Form(None),
        ajax: int = 0,
    ) -> Response:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        revisions = [r for r in list_revisions(paths) if (paths.revision_dir(r) / "script.json").exists()]
        if not revisions:
            rev = 0
        else:
            rev, _ = _resolve_revision(paths, rev)
        base_rev = resolve_qa_autogen_base_revision(paths, rev)

        def _enabled(v: str | None) -> bool:
            if v is None:
                return False
            return str(v).strip().lower() in {"1", "true", "yes", "on"}

        want_answers = _enabled(generate_answers)
        want_video = _enabled(generate_video)
        want_auto_render = _enabled(auto_render_preview)

        script = _load_script_for_revision(paths, base_rev) if base_rev >= 1 else _base_script_from_session_input(paths)
        try:
            pdf_path = await ensure_paper_pdf_available(paths=paths, cache_dir=settings.cache_dir, script=script, timeout_s=30.0)
        except Exception as e:
            raise HTTPException(status_code=404, detail=str(e)) from e
        paper_title = script.paper.title

        pages_dir = Path(settings.cache_dir) / "qa_pages" / session_id / str(base_rev)
        pages_dir.mkdir(parents=True, exist_ok=True)

        rendered_pages: list[PageImage] = []
        for page in range(1, max_pages + 1):
            out_path = pages_dir / f"page_{page:03d}.png"
            if not out_path.exists():
                try:
                    img = render_pdf_page(pdf_path=pdf_path, page=page, dpi=dpi)
                except Exception:
                    break
                img.save(out_path, format="PNG")
            rendered_pages.append(PageImage(page=page, path=out_path))

        if not rendered_pages:
            raise HTTPException(status_code=422, detail="ページ画像を作成できませんでした（DPIやPDFを確認してください）。")

        try:
            mode = (model_mode or "").strip().lower()
            if mode == "debug":
                debug_model = (os.environ.get("OPENAI_MODEL_DEBUG") or "").strip() or "gpt-5-mini"
                llm = OpenAIResponsesClient.from_env(model_override=debug_model)
            elif mode == "main":
                main_model = (os.environ.get("OPENAI_MODEL_MAIN") or "").strip() or None
                llm = OpenAIResponsesClient.from_env(model_override=main_model)
            else:
                raise ValueError("model_mode must be 'debug' or 'main'")
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        controls = GenerationControlsBundle(
            budget=GenerationBudget(
                max_total_image_bytes=25_000_000,
                max_output_tokens=None,
                timeout_s=timeout_s,
            ),
            instrumentation=GenerationInstrumentation(trace_id=None),
        )
        params = ImageSinglePassParams(max_pages=max_pages)

        usage_events: list[dict] = []
        cost_report: dict | None = None
        try:
            qs = run_a_single_pass_images(
                paper_title=paper_title,
                pages=rendered_pages,
                params=params,
                controls=controls,
                llm=llm,
            )
            if hasattr(llm, "take_usage_events"):
                try:
                    usage_events.extend(llm.take_usage_events())  # type: ignore[attr-defined]
                except Exception:
                    pass
        except TimeoutError as e:
            raise HTTPException(
                status_code=504,
                detail=f"OpenAIがタイムアウトしました: {e}（timeout_sを大きくするか、max_pages/DPIを下げてください）",
            ) from e
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        answer_set = None
        answers_error: str | None = None
        if want_answers:
            ans_params = ImageSinglePassAnswersParams(max_pages=max_pages)
            try:
                answer_set = run_a_single_pass_images_answers(
                    paper_title=paper_title,
                    question_set=qs,
                    pages=rendered_pages,
                    params=ans_params,
                    controls=controls,
                    llm=llm,
                )
                if hasattr(llm, "take_usage_events"):
                    try:
                        usage_events.extend(llm.take_usage_events())  # type: ignore[attr-defined]
                    except Exception:
                        pass
            except TimeoutError as e:
                answers_error = f"OpenAIがタイムアウトしました: {e}"
                answer_set = None
            except ValueError as e:
                answers_error = str(e)
                answer_set = None

        if usage_events:
            try:
                config = load_inference_costs_config(settings.costs_config_path)
                cost_report = build_cost_report(events=usage_events, config=config)
            except Exception:
                cost_report = None

        preview_run_id: str | None = None
        updated_script: Script | None = None
        if want_video:
            if answer_set is not None:
                updated_script = build_script_for_qa_overview_questions_hints(
                    base_script=script,
                    question_set=qs,
                    answer_set=answer_set,
                )
            else:
                updated_script = build_script_for_qa_questions_hints(base_script=script, question_set=qs)
            try:
                validate_script_for_render(updated_script)
            except ValueError as e:
                raise HTTPException(status_code=422, detail=str(e)) from e

        # Create a new revision for each autogen run (LLM/VLM call = revision bump).
        out_rev = next_revision_number(paths)
        out_dir = paths.revision_dir(out_rev)
        out_dir.mkdir(parents=True, exist_ok=True)

        (out_dir / "qa_autogen_meta.json").write_text(
            json.dumps(
                {
                    "requested_rev": rev,
                    "base_rev": base_rev,
                    "generated_at": now_jst_iso(),
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )

        (out_dir / "qa_autogen_questions.json").write_text(
            json.dumps(qs.model_dump(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        if answer_set is not None:
            (out_dir / "qa_autogen_answers.json").write_text(
                json.dumps(answer_set.model_dump(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if usage_events:
            (out_dir / "qa_autogen_usage.json").write_text(
                json.dumps({"events": usage_events}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        if cost_report is not None:
            (out_dir / "qa_autogen_costs.json").write_text(
                json.dumps(cost_report, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

        _write_script_to_revision(paths, out_rev, updated_script or script)

        if want_video and want_auto_render:
            # Render "question video" (until preview_until_scene_id, typically the last hint scene).
            run = create_run(paths, revision=out_rev, preview=True)
            write_run(paths, run)
            preview_run_id = run.run_id

            async def _execute_preview() -> None:
                timer = RunTimer()
                run.status = "running"
                run.started_at = now_jst_iso()
                write_run(paths, run)

                def _log(msg: str) -> None:
                    append_run_log(paths, run.run_id, f"[{now_jst_iso()}] {msg}")

                _log(f"start preview={run.preview} revision={run.revision} (qa/autogen)")
                try:
                    out_path = paths.renders_dir / f"{run.run_id}.mp4"
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path = await render_session_revision(
                        paths,
                        revision=out_rev,
                        preview=True,
                        cache_dir=settings.cache_dir,
                        assets_store_dir=settings.assets_dir,
                        assets_registry_path=settings.assets_registry_path,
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
                    return

                run.status = "succeeded"
                run.finished_at = now_jst_iso()
                run.duration_ms = timer.elapsed_ms()
                run.output_path = _safe_relpath(out_path)
                run.artifacts = [
                    _safe_relpath(paths.revision_dir(out_rev) / "script.json"),
                    _safe_relpath(paths.revision_dir(out_rev) / "build" / "slides.tex"),
                    _safe_relpath(paths.revision_dir(out_rev) / "build" / "slides.pdf"),
                    run.output_path,
                    _safe_relpath(run_json_path(paths, run.run_id)),
                    _safe_relpath(run_log_path(paths, run.run_id)),
                ]
                write_run(paths, run)
                append_run_log(
                    paths,
                    run.run_id,
                    f"[{run.finished_at}] succeeded: {run.output_path} ({run.duration_ms}ms)",
                )

            background_tasks.add_task(_execute_preview)

        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        is_ajax = bool(ajax) or request.headers.get("X-Requested-With") == "fetch"
        redirect_url = f"/sessions/{session_id}?rev={out_rev}"
        if is_ajax:
            return JSONResponse(
                status_code=200,
                content={
                    "ok": True,
                    "out_rev": out_rev,
                    "redirect_url": redirect_url,
                    "preview_run_id": preview_run_id,
                    "answers_error": answers_error,
                },
            )
        return RedirectResponse(url=redirect_url, status_code=303)

    @app.post("/sessions/{session_id}/qa/add")
    async def add_qa_to_new_revision(
        request: Request,
        session_id: str,
        background_tasks: BackgroundTasks,
        rev: int = Form(1),
        question: str = Form(""),
        author_answer: str = Form(""),
    ) -> RedirectResponse:
        paths = get_session_paths(session_id, settings=settings)
        ensure_session_dirs(paths)
        rev, _ = _resolve_revision(paths, rev)
        script = _load_script_for_revision(paths, rev)

        q = (question or "").strip()
        if not q:
            raise HTTPException(status_code=422, detail="質問が空です。")
        a = (author_answer or "").strip()
        if not a:
            raise HTTPException(status_code=422, detail="投稿者解答が空です。")

        scenes = list(script.scenes)
        scenes = _ensure_tagged_structure(scenes)

        existing_ids = {s.id for s in scenes}
        base = f"qa{sum(1 for s in scenes if (s.tag == '模範解答' and s.id.startswith('qa'))) + 1}"
        q_id = _unique_scene_id(existing_ids, f"{base}_q")
        ai_id = _unique_scene_id(existing_ids, f"{base}_ai")
        author_id = _unique_scene_id(existing_ids, f"{base}_author")

        ai_placeholder = "（AI解答のプレースホルダ）\n結論: ...\n理由: ...\n注意点: ..."

        new_scenes = [
            Scene(id=q_id, tag="模範解答", speaker="zundamon", dialogue=f"質問なのだ。{q}", body_tex=""),
            Scene(id=ai_id, tag="模範解答", speaker="zundamon", dialogue=f"AIの解答例なのだ。{ai_placeholder}", body_tex=""),
            Scene(id=author_id, tag="模範解答", speaker="zundamon", dialogue=f"投稿者の解答例なのだ。{a}", body_tex=""),
        ]

        closing_idx = next((i for i, s in enumerate(scenes) if s.tag == "閉め"), None)
        if closing_idx is None:
            scenes.extend(new_scenes)
        else:
            scenes = [*scenes[:closing_idx], *new_scenes, *scenes[closing_idx:]]

        segments = script.segments.model_copy()
        consider_scene = next((s for s in scenes if s.tag == "考慮時間"), None)
        if consider_scene is not None:
            segments.preview_until_scene_id = consider_scene.id

        updated_script = script.model_copy(update={"scenes": scenes, "segments": segments})
        try:
            validate_script_for_render(updated_script)
        except ValueError as e:
            raise HTTPException(status_code=422, detail=str(e)) from e

        out_rev = next_revision_number(paths)
        _write_script_to_revision(paths, out_rev, updated_script)
        await _schedule_revision_thumbs(background_tasks, paths=paths, rev=out_rev)
        return RedirectResponse(url=f"/sessions/{session_id}/scenes?rev={out_rev}", status_code=303)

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
