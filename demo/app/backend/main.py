"""ShelfGuard API.

    uvicorn demo.app.backend.main:create_app --factory --port 8000   # serves the built UI
    make app-dev                                      # API + Vite dev server

All routes are under /api; OpenAPI docs at /api/docs. Everything else serves the
React app from demo/app/frontend/dist (built with `npm run build`), with the SPA's
index.html for unknown paths so deep links work.
"""

from __future__ import annotations

import csv
import io
import logging
import re
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings, load_settings
from .runner import RunInProgress, Runner, list_datasets
from .schemas import (
    AppConfig,
    Dataset,
    Decision,
    DecisionIn,
    Document,
    ErrorBody,
    Health,
    Job,
    JobLog,
    Reports,
    Results,
    RunOptions,
)
from .store import Store
from .workflow import allowed, status_of

VERSION = "1.0.0"
SAFE_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
log = logging.getLogger("shelfguard.api")


class Services:
    """What the routes need, built once per app."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.store = Store(settings.state_dir)
        self.runner = Runner(settings, self.store)

    def dataset(self) -> str:
        return self.store.current_dataset() or self.settings.default_dataset

    def results(self) -> Results:
        r = self.store.load_results(self.dataset())
        if r is None:
            raise HTTPException(404, "no results yet: start a run first")
        return r


def _not_found(what: str) -> HTTPException:
    return HTTPException(404, f"{what} not found")


def build_router(svc: Services) -> APIRouter:
    api = APIRouter(prefix="/api", responses={404: {"model": ErrorBody}})

    @api.get("/health", response_model=Health, tags=["system"])
    def health() -> Health:
        has = svc.store.load_results(svc.dataset()) is not None
        return Health(
            status="ok", version=VERSION, results=has, job=svc.runner.job().state
        )

    @api.get("/config", response_model=AppConfig, tags=["system"])
    def config() -> AppConfig:
        s = svc.settings
        return AppConfig(company=s.company, model_enabled=s.use_model, version=VERSION)

    # data and results ---------------------------------------------------
    @api.get("/datasets", response_model=list[Dataset], tags=["data"])
    def datasets() -> list[Dataset]:
        return list_datasets(svc.settings.data_root)

    @api.get("/results", response_model=Results, tags=["results"])
    def results() -> Results:
        return svc.results()

    @api.get("/documents", response_model=list[str], tags=["data"])
    def documents() -> list[str]:
        folder = svc.settings.data_root / svc.dataset() / "agreements"
        return sorted(p.stem for p in folder.glob("*.md")) if folder.exists() else []

    @api.get("/documents/{doc_id}", response_model=Document, tags=["data"])
    def document(doc_id: str) -> Document:
        if not SAFE_ID.match(doc_id):
            raise _not_found("document")
        f = svc.settings.data_root / svc.dataset() / "agreements" / f"{doc_id}.md"
        if not f.is_file():
            raise _not_found("document")
        return Document(id=doc_id, text=f.read_text(encoding="utf-8"))

    @api.get("/reports", response_model=Reports, tags=["results"])
    def reports() -> Reports:
        def read(name: str) -> str:
            p = svc.settings.root / "research" / name
            return p.read_text(encoding="utf-8") if p.exists() else ""

        return Reports(
            scorecard=read("scorecard.md"),
            comparison=read("comparison.md"),
            decision_note=read("decision_note.md"),
        )

    # decisions ----------------------------------------------------------
    @api.get("/decisions", response_model=dict[str, list[Decision]], tags=["decisions"])
    def decisions() -> dict[str, list[Decision]]:
        return svc.store.decisions(svc.dataset())

    @api.post(
        "/deductions/{deduction_id}/decisions",
        response_model=Decision,
        status_code=201,
        responses={409: {"model": ErrorBody}},
        tags=["decisions"],
    )
    def decide(deduction_id: str, body: DecisionIn) -> Decision:
        res = svc.results()
        row = next((r for r in res.rows if r.id == deduction_id), None)
        if row is None:
            raise _not_found("deduction")
        history = svc.store.decisions(res.meta.dataset).get(deduction_id, [])
        ok = allowed(row, history)
        if body.action not in ok:
            raise HTTPException(
                409,
                f"cannot '{body.action}' a line that is {status_of(row, history)}; "
                f"allowed: {', '.join(sorted(ok)) or 'nothing'}",
            )
        entry = svc.store.add_decision(
            res.meta.dataset, deduction_id, body.action, body.note, body.user
        )
        log.info("decision %s %s by %s", deduction_id, body.action, entry.user)
        return entry

    @api.get("/deductions/{deduction_id}/pack", tags=["decisions"])
    def pack(deduction_id: str) -> PlainTextResponse:
        row = next((r for r in svc.results().rows if r.id == deduction_id), None)
        if row is None or not row.pack:
            raise _not_found("dispute pack")
        return PlainTextResponse(
            row.pack,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="dispute_{deduction_id}.md"'
            },
        )

    @api.get("/exports/disputes.csv", tags=["decisions"])
    def export_disputes() -> Response:
        res = svc.results()
        dec = svc.store.decisions(res.meta.dataset)
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["deduction_id", "retailer", "agreements", "finding", "reason",
                    "deducted_inr", "disputable_inr", "route", "status", "deadline",
                    "last_decision_by", "note"])  # fmt: skip
        for r in res.rows:
            hist = dec.get(r.id, [])
            st = status_of(r, hist)
            if st == "earned":
                continue
            last = hist[-1] if hist else None
            w.writerow([r.id, r.retailer_name, " ".join(r.agreements), r.finding, r.reason,
                        r.amount, r.disputable, r.route, st, r.deadline,
                        last.user if last else "", last.note if last else ""])  # fmt: skip
        return Response(
            buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="disputes_{res.meta.dataset}.csv"'
            },
        )

    # runs ---------------------------------------------------------------
    @api.post(
        "/runs",
        response_model=Job,
        status_code=202,
        responses={409: {"model": ErrorBody}},
        tags=["runs"],
    )
    def start_run(options: RunOptions) -> Job:
        try:
            return svc.runner.start(options)
        except RunInProgress as exc:
            raise HTTPException(409, str(exc)) from exc

    @api.get("/runs/current", response_model=Job, tags=["runs"])
    def current_run() -> Job:
        return svc.runner.job()

    @api.get("/runs/current/log", response_model=JobLog, tags=["runs"])
    def current_log(since: int = Query(0, ge=0)) -> JobLog:
        return svc.runner.log_since(since)

    return api


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.exists():
        log.warning("frontend not built (%s missing): API only", index)
        return
    if (dist / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise HTTPException(404, "unknown endpoint")
        f = (dist / path).resolve()
        if path and f.is_file() and dist.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or load_settings()
    svc = Services(settings)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        first = settings.data_root / settings.default_dataset / "deductions.csv"
        if (
            settings.autorun
            and svc.store.load_results(svc.dataset()) is None
            and first.exists()
        ):
            log.info("no results yet: running the use case once on %s", svc.dataset())
            svc.runner.start(RunOptions(dataset=svc.dataset()))
        yield
        svc.store.close()

    app = FastAPI(
        title="ShelfGuard API",
        version=VERSION,
        description="Checks retailer promotion deductions against agreements and "
        "proof of execution, files disputes and keeps the analyst's decisions.",
        docs_url="/api/docs",
        redoc_url=None,
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.services = svc
    app.add_middleware(GZipMiddleware, minimum_size=1024)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(settings.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Content-Type"],
        )

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error: %s", exc)
        return JSONResponse({"detail": "internal error"}, status_code=500)

    app.include_router(build_router(svc))
    _mount_frontend(app, settings.frontend_dist)
    return app
