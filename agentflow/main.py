"""FastAPI app: JSON API and Server-Sent Events under /api, and the built React UI at /."""

from __future__ import annotations

import json
import logging
import secrets
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__
from .config import Settings, get_settings
from .dag import DagError, Graph, stages, topological_order, validate
from .engine import BusyError, RunManager
from .models import WorkflowSpec
from .providers.base import Provider
from .providers.demo import DemoProvider
from .store import Store
from .templates import list_templates

log = logging.getLogger("agentflow")

SSE_HEARTBEAT_S = 15.0


class RunRequest(BaseModel):
    spec: WorkflowSpec
    input: str = Field(min_length=1)
    mode: Literal["demo", "claude"] = "demo"
    workflow_id: str | None = None
    access_code: str | None = None


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    store = Store(settings.db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        interrupted = store.mark_interrupted()
        if interrupted:
            log.warning("marked %d unfinished run(s) from a previous process as interrupted", interrupted)
        yield
        await manager.shutdown()
        store.close()

    app = FastAPI(
        title="AgentFlow",
        version=__version__,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    manager = RunManager(store, settings)
    app.state.settings = settings
    app.state.store = store
    app.state.manager = manager

    def _check(spec: WorkflowSpec) -> Graph:
        try:
            return validate(spec, settings.max_nodes)
        except DagError as exc:
            raise HTTPException(422, {"message": "The workflow is not valid.", "errors": exc.errors}) from exc

    def _provider(mode: str, access_code: str | None) -> Provider:
        if mode == "demo":
            return DemoProvider(delay_s=settings.demo_delay)
        if not settings.live_enabled:
            raise HTTPException(
                400, "Live mode is not configured on this server (no ANTHROPIC_API_KEY). Use demo mode."
            )
        if settings.live_access_code and not secrets.compare_digest(
            (access_code or "").encode(), settings.live_access_code.encode()
        ):
            raise HTTPException(403, "Live mode on this server needs a valid access code.")
        from .providers.claude import ClaudeProvider

        return ClaudeProvider(settings.model, settings.effort, settings.max_output_tokens)

    # ----- meta -----
    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    @app.get("/api/config")
    def config() -> dict:
        return {
            "live_enabled": settings.live_enabled,
            "live_requires_code": bool(settings.live_access_code),
            "model": settings.model,
            "max_nodes": settings.max_nodes,
            "max_parallel_nodes": settings.max_parallel_nodes,
            "version": __version__,
        }

    @app.get("/api/templates")
    def templates() -> list[dict]:
        return list_templates()

    # ----- workflows -----
    @app.post("/api/workflows/validate")
    def validate_workflow(spec: WorkflowSpec) -> dict:
        try:
            graph = validate(spec, settings.max_nodes)
        except DagError as exc:
            return {"valid": False, "errors": exc.errors, "order": [], "stages": []}
        return {"valid": True, "errors": [], "order": topological_order(graph), "stages": stages(graph)}

    @app.get("/api/workflows")
    def list_workflows() -> list[dict]:
        return store.list_workflows()

    @app.post("/api/workflows", status_code=201)
    def create_workflow(spec: WorkflowSpec) -> dict:
        _check(spec)
        return store.save_workflow(spec.model_dump())

    @app.get("/api/workflows/{workflow_id}")
    def get_workflow(workflow_id: str) -> dict:
        wf = store.get_workflow(workflow_id)
        if not wf:
            raise HTTPException(404, "workflow not found")
        return wf

    @app.put("/api/workflows/{workflow_id}")
    def update_workflow(workflow_id: str, spec: WorkflowSpec) -> dict:
        if not store.get_workflow(workflow_id):
            raise HTTPException(404, "workflow not found")
        _check(spec)
        return store.save_workflow(spec.model_dump(), workflow_id)

    @app.delete("/api/workflows/{workflow_id}", status_code=204)
    def delete_workflow(workflow_id: str) -> None:
        if not store.delete_workflow(workflow_id):
            raise HTTPException(404, "workflow not found")

    # ----- runs -----
    @app.post("/api/runs", status_code=201)
    async def create_run(req: RunRequest) -> dict:
        graph = _check(req.spec)
        text = req.input.strip()
        if not text:
            raise HTTPException(422, "The workflow input is empty.")
        if len(text) > settings.max_input_chars:
            raise HTTPException(422, f"The workflow input is longer than {settings.max_input_chars} characters.")
        provider = _provider(req.mode, req.access_code)
        try:
            return manager.start(req.spec, graph, text, provider, req.mode, req.workflow_id)
        except BusyError as exc:
            raise HTTPException(429, str(exc)) from exc

    @app.get("/api/runs")
    def list_runs(limit: int = 30, workflow_id: str | None = None) -> list[dict]:
        return store.list_runs(max(1, min(limit, 100)), workflow_id)

    @app.get("/api/runs/{run_id}")
    def get_run(run_id: str) -> dict:
        snap = manager.snapshot(run_id)
        if not snap:
            raise HTTPException(404, "run not found")
        return snap

    @app.post("/api/runs/{run_id}/cancel")
    def cancel_run(run_id: str) -> dict:
        if not manager.snapshot(run_id):
            raise HTTPException(404, "run not found")
        return {"cancelled": manager.cancel(run_id)}

    @app.get("/api/runs/{run_id}/events")
    async def run_events(run_id: str, request: Request, after: int = 0) -> StreamingResponse:
        """Server-Sent Events. Resumes after ``after`` or the browser's Last-Event-ID header."""
        if not manager.snapshot(run_id):
            raise HTTPException(404, "run not found")
        last_id = request.headers.get("last-event-id", "")
        if last_id.isdigit():
            after = max(after, int(last_id))

        async def stream() -> AsyncIterator[str]:
            yield "retry: 2000\n\n"
            async for event in manager.subscribe(run_id, after, heartbeat_s=SSE_HEARTBEAT_S):
                if event is None:
                    yield ": keep-alive\n\n"  # stops proxies from closing an idle connection
                    continue
                yield f"id: {event['seq']}\ndata: {json.dumps(event)}\n\n"
            yield "event: end\ndata: {}\n\n"

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
        )

    # ----- React UI -----
    static = settings.static_dir
    if (static / "index.html").is_file():
        if (static / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=static / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(404)
            candidate = (static / full_path).resolve()
            if full_path and candidate.is_relative_to(static.resolve()) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static / "index.html")
    else:

        @app.get("/", include_in_schema=False)
        def root() -> dict:
            return {"message": "AgentFlow API. The UI is not built; see /api/docs or build frontend/."}

    return app


app = create_app()
