"""FastAPI app factory. Driving adapter for IncidentCommand; every router is a thin shell over core."""

from __future__ import annotations

import os
import threading
import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

import observability.otel as otel

from . import errors
from .routers import attribution, observability, platform, remediation, system

EXPOSED = ["Idempotent-Replay", "X-Request-Id", "X-DuiPata-Instance", "X-DuiPata-Upstream"]


def _cors_origins() -> list[str]:
    base = ["http://localhost:3001", "http://127.0.0.1:3001"]
    extra = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    return [*base, *(o for o in extra if o not in base)]


def _should_embed_worker() -> bool:
    flag = os.environ.get("DUIPATA_EMBED_WORKER", "").strip().lower()
    if flag in {"1", "true", "yes"}:
        return True
    if flag in {"0", "false", "no"}:
        return False
    return os.environ.get("RENDER", "").strip().lower() == "true"


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    worker = None
    thread = None
    if _should_embed_worker():
        import wiring
        from worker.main import Worker

        worker = Worker(wiring.get_app())
        thread = threading.Thread(target=worker.run, name="duipata-embedded-worker", daemon=True)
        thread.start()
    try:
        yield
    finally:
        if worker is not None:
            worker.stop = True
        if thread is not None:
            thread.join(timeout=2.0)


def create_app() -> FastAPI:
    app = FastAPI(
        title="DuiPata API",
        version="0.1.0",
        description="Bounded AI incident commander. Every error is {error, message, detail}.",
        lifespan=_lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors_origins(),
        allow_origin_regex=os.environ.get("CORS_ORIGIN_REGEX", r"https://.*\.vercel\.app"),
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=EXPOSED,
    )

    @app.middleware("http")
    async def request_id(request: Request, call_next):  # type: ignore[no-untyped-def]
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-Id"] = rid
        response.headers["X-DuiPata-Instance"] = os.environ.get("DUIPATA_INSTANCE", "local")
        return response

    errors.install(app)
    for r in (system.router, observability.router, attribution.router, remediation.router, platform.router):
        app.include_router(r)
    otel.setup(app)
    return app


app = create_app()
