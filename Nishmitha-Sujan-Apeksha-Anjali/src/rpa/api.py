"""HTTP API and the web page. Answers can be streamed step by step as server-sent events."""

import hmac
import json
import logging
import queue
import secrets
import threading
import time
import traceback
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, ops
from .arxiv import find_ids
from .config import Settings, get_settings
from .index import INDEX_DOWN, IndexNotReady
from .llm import LLMError, LLMNotConfigured, connect_model
from .models import PaperMeta, Result
from .pages import PageView, view
from .service import MAX_QUESTION, Assistant, Mode
from .sessions import Session, Sessions
from .structure import FRONT_MATTER
from .tools import Toolbox
from .trace import Step, TraceRecord, load

_STATIC = Path(__file__).parent / "static"
_PAGE_HEADERS = {
    # Only the files shipped with the server run, so a script that slipped into an answer would not.
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "font-src 'self'; connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
    "frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}
_INDEX_DOWN = "the search index is not reachable; try again shortly"


class Stopped(Exception):
    """The reader pressed Stop."""


class PaperInfo(BaseModel):
    paper_id: str
    short: str
    title: str
    year: str
    url: str
    pages: int = 0
    sections: list[dict[str, Any]] = []


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION)
    mode: Mode = "auto"


def create_app(settings: Settings | None = None, assistant: Assistant | None = None) -> FastAPI:
    settings = settings or get_settings()
    slots = threading.BoundedSemaphore(settings.max_concurrent_questions)
    sessions = Sessions(settings)
    budget = ops.DailyBudget(settings.daily_budget_usd, settings.runs_dir)
    running: dict[str, tuple[str, threading.Event]] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        # Loading the models here, not on the first question, makes a bad setup fail at start-up.
        app.state.assistant = assistant or Assistant(settings)
        stop = threading.Event()
        threading.Thread(target=sessions.sweep, args=(stop,), daemon=True).start()
        if settings.trace_days:
            threading.Thread(
                target=ops.prune_daily, args=(settings.runs_dir, settings.trace_days, stop), daemon=True
            ).start()
        try:
            yield
        finally:
            stop.set()
            with sessions.lock:
                sessions.entries.clear()
            for _, signal in running.copy().values():
                signal.set()

    app = FastAPI(title="Research Paper Assistant", version=__version__, lifespan=lifespan)
    app.state.running = running

    def authorise(request: Request, authorization: Annotated[str, Header()] = "") -> None:
        keys = settings.api_key_set
        token = authorization.removeprefix("Bearer ").encode()
        if keys and not any(hmac.compare_digest(token, k.encode()) for k in keys):
            raise HTTPException(401, "missing or wrong API key", {"WWW-Authenticate": "Bearer"})
        request.state.session = sessions.get(request.headers.get("x-rpa-session", ""))

    def take_slot(request: Request) -> None:
        if wait := budget.wait():
            raise HTTPException(
                429, "today's spending limit is reached; it resets at midnight UTC", {"Retry-After": str(wait)}
            )
        if not slots.acquire(blocking=False):
            raise HTTPException(429, "too many questions at once; try again shortly", {"Retry-After": "10"})
        session: Session | None = request.state.session
        if session and not session.slots.acquire(blocking=False):
            slots.release()
            raise HTTPException(429, "Two questions are already running in this session.", {"Retry-After": "5"})

    def release(request: Request) -> None:
        if session := request.state.session:
            session.slots.release()
        slots.release()

    def answer(
        q: Question,
        request: Request,
        show: Callable[[Step], None] | None = None,
        begin: Callable[[Step], None] | None = None,
    ) -> Result:
        """Asks, and logs how it went without logging what was asked."""
        started = time.monotonic()
        key = ops.key_name(request.headers.get("authorization", "").removeprefix("Bearer "))

        def on_step(s: Step) -> None:
            budget.add(s.usage.cost_usd)
            if show:
                show(s)

        try:
            base: Assistant = request.app.state.assistant
            session: Session | None = request.state.session
            worker = base
            if session or settings.default_local:
                local = session is None or session.provider == "local"
                model = settings.model if local or not session else session.model
                config = settings.model_copy(update={"local_only": local, "model": model})
                llm = (
                    base.llm
                    if local or not session
                    else connect_model(
                        model, key=session.key, max_tokens=settings.max_output_tokens, timeout_s=settings.llm_timeout_s
                    )
                )
                worker = Assistant(config, box=base.box, llm=llm)
                worker.owner = session.owner if session else ""
            try:

                def on_start(step: Step) -> None:
                    if session and (session.revoked.is_set() or time.monotonic() >= session.expires):
                        raise Stopped("session ended")
                    if begin:
                        begin(step)

                r = worker.ask(q.question, q.mode, on_step, on_start)
            finally:
                if worker.llm is not base.llm and (close := getattr(worker.llm, "close", None)):
                    close()
        except Exception as e:
            seconds = round(time.monotonic() - started, 2)
            expected = isinstance(e, (LLMError, IndexNotReady, ValueError, Stopped))
            detail = {} if expected else {"trace": traceback.format_tb(e.__traceback__)}
            ops.event("failed", logging.ERROR, key=key, seconds=seconds, error=type(e).__name__, **detail)
            raise
        ops.event(
            "answered", key=key, run_id=r.run_id, mode=r.mode, status=r.answer.status, seconds=r.seconds,
            tool_calls=r.tool_calls, tokens=r.usage.total_tokens, cost_usd=round(r.usage.cost_usd, 4),
        )  # fmt: skip
        return r

    guarded = [Depends(authorise)]

    @app.post("/v1/session/{provider}", dependencies=guarded)
    def login(provider: str, request: Request) -> dict[str, str]:
        if request.state.session:
            raise HTTPException(409, "Sign out before changing providers.")
        if (
            provider != "local"
            and request.url.scheme != "https"
            and request.url.hostname not in ("localhost", "127.0.0.1", "::1")
        ):
            raise HTTPException(400, "Use HTTPS or localhost to connect a provider.")
        token, session = sessions.login(
            provider,
            request.headers.get("x-provider-key", "").strip(),
            request.client.host if request.client else "unknown",
        )
        return {"token": token, "provider": session.provider, "model": session.model}

    @app.delete("/v1/session", dependencies=guarded, status_code=204)
    def logout(request: Request) -> None:
        sessions.logout(request.headers.get("x-rpa-session", ""))

    @app.middleware("http")
    async def headers(request: Request, call_next: Any) -> Any:
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        if request.url.path.startswith("/v1/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(IndexNotReady)
    async def not_ready(_: Request, e: IndexNotReady) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 503)

    async def index_down(_: Request, e: Exception) -> JSONResponse:
        return JSONResponse({"detail": _INDEX_DOWN}, 503)

    for kind in INDEX_DOWN:
        app.add_exception_handler(kind, index_down)

    @app.exception_handler(LLMError)
    async def model_failed(_: Request, e: LLMError) -> JSONResponse:
        return JSONResponse({"detail": _model_message(e)}, 503 if isinstance(e, LLMNotConfigured) else 502)

    @app.exception_handler(ValueError)
    async def bad_value(_: Request, e: ValueError) -> JSONResponse:
        return JSONResponse({"detail": str(e)}, 422)

    @app.post("/v1/ask", dependencies=guarded)
    def ask(q: Question, request: Request) -> Result:
        take_slot(request)
        try:
            return answer(q, request)
        except Stopped as exc:
            raise HTTPException(410, "Session ended. Connect again.") from exc
        finally:
            release(request)

    @app.post("/v1/ask/stream", dependencies=guarded)
    def ask_stream(q: Question, request: Request) -> StreamingResponse:
        """Events: `open` with an ID for stopping, `start` and `step` as each step begins and ends, then one
        `result`, `error` or `stopped`."""
        take_slot(request)
        stream_id, stop = secrets.token_urlsafe(16), threading.Event()
        running[stream_id] = (getattr(request.state.session, "owner", ""), stop)
        events: queue.Queue[tuple[str, dict[str, Any]] | None] = queue.Queue()

        events.put(("open", {"id": stream_id}))

        def begin(s: Step) -> None:
            if stop.is_set():
                raise Stopped("stopped by the reader")
            events.put(("start", _brief(s)))

        def work() -> None:
            try:
                result = answer(q, request, lambda s: events.put(("step", _brief(s))), begin)
                events.put(("result", result.model_dump()))
            except Stopped:
                events.put(("stopped", {}))
            except LLMError as e:
                events.put(("error", {"detail": _model_message(e)}))
            except (IndexNotReady, ValueError) as e:
                events.put(("error", {"detail": str(e)}))
            except INDEX_DOWN:
                events.put(("error", {"detail": _INDEX_DOWN}))
            except Exception:  # already logged
                events.put(("error", {"detail": "something went wrong on the server; its log has the details"}))
            finally:
                running.pop(stream_id, None)
                release(request)  # The worker owns its slot until the final step exits.
                events.put(None)

        def stream() -> Iterator[str]:
            while True:
                try:
                    event = events.get(timeout=15)
                except queue.Empty:
                    yield ": still working\n\n"  # keeps proxies from closing a quiet connection
                    continue
                if event is None:
                    return
                yield f"event: {event[0]}\ndata: {json.dumps(event[1])}\n\n"

        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError as exc:
            running.pop(stream_id, None)
            release(request)
            raise HTTPException(503, "cannot start a question worker", {"Retry-After": "10"}) from exc
        return StreamingResponse(stream(), media_type="text/event-stream", headers={"X-Accel-Buffering": "no"})

    @app.post("/v1/ask/{stream_id}/stop", dependencies=guarded, status_code=204)
    def stop(stream_id: str, request: Request) -> None:
        """Ends a streamed question before its next step. The step in progress is finished and paid for."""
        if (active := running.get(stream_id)) and active[0] == getattr(request.state.session, "owner", ""):
            active[1].set()

    @app.get("/v1/capabilities", dependencies=guarded)
    def capabilities(request: Request) -> dict[str, bool | str]:
        session: Session | None = request.state.session
        return {
            "local_only": session.provider == "local" if session else settings.local_only or settings.default_local,
            "plain_pdf": settings.plain_pdf,
            "providers": not settings.local_only,
            "provider": session.provider if session else "",
            "model": session.model if session else "",
        }

    @app.get("/v1/papers", dependencies=guarded)
    def papers(request: Request) -> list[PaperInfo]:
        box = request.app.state.assistant.box
        return [_info(box, p) for p in box.papers.values()]

    @app.get("/v1/papers/{paper_id}", dependencies=guarded)
    def paper(paper_id: str, request: Request) -> PaperInfo:
        """Any paper on disk: an indexed one, or one the agent opened from arXiv."""
        box = request.app.state.assistant.box
        meta = box.papers.get(paper_id) or PaperMeta(paper_id=paper_id, title="")
        if find_ids(paper_id) != [paper_id] or not box.library.parsed(meta):
            raise HTTPException(404, "no such paper")
        return _info(box, meta)

    @app.get("/v1/papers/{paper_id}/pages/{page}", dependencies=guarded)
    def page_view(paper_id: str, page: int, request: Request, quote: str = Query("", max_length=1000)) -> PageView:
        """A picture of one page, with the quote's place on it."""
        library = request.app.state.assistant.box.library
        if find_ids(paper_id) != [paper_id] or not (pdf := library.pdf_path(paper_id)).exists():
            raise HTTPException(404, "the PDF is not on this server")
        return view(pdf, page, quote)

    @app.get("/v1/runs/{run_id}", dependencies=guarded)
    def run(run_id: str, request: Request) -> TraceRecord:
        record = load(run_id, settings.runs_dir)
        session: Session | None = request.state.session
        if record is None or record.owner != (session.owner if session else ""):
            raise HTTPException(404, "no such run")
        record.owner = ""
        # Keep detailed diagnostics in the local trace only.
        if record.error:
            record.error = "run failed"
        for step in record.steps:
            if step.error:
                step.error = "step failed"
        return record

    @app.get("/healthz")
    def healthy() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    def ready(request: Request) -> dict[str, Any]:
        index = request.app.state.assistant.box.index
        index.require()
        if not (count := index.count()):
            raise IndexNotReady("the index is empty; run `rpa ingest`")
        return {"status": "ready", "passages": count}

    @app.get("/", include_in_schema=False)
    def home() -> FileResponse:
        return FileResponse(_STATIC / "index.html", headers=_PAGE_HEADERS)

    app.mount("/assets", Assets(directory=_STATIC / "assets"), name="assets")

    return app


class Assets(StaticFiles):
    """File names carry a hash of their content, so browsers may keep them."""

    def file_response(self, *args: Any, **kwargs: Any) -> Any:
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def _info(box: Toolbox, meta: PaperMeta) -> PaperInfo:
    info = PaperInfo(paper_id=meta.paper_id, short=meta.short, title=meta.title, year=meta.published[:4], url=meta.url)
    if box.library.parsed(meta):
        parsed = box.library.get(meta)
        info.pages = parsed.pages
        info.title = meta.title or parsed.meta.title
        info.sections = [
            {"name": f"{s.number} {s.name}".strip(), "page": s.page}
            for s in parsed.sections
            if s.depth == 1 and s.name != FRONT_MATTER
        ]
    return info


def _model_message(error: LLMError) -> str:
    if isinstance(error, LLMNotConfigured):
        return "check your provider key and quota, then reconnect"
    return "the model could not answer; try again later"


def _brief(s: Step) -> dict[str, Any]:
    data = s.model_dump(include={"i", "kind", "name", "seconds", "input", "output", "error"})
    if s.error:
        data["error"] = "step failed"
    return data
