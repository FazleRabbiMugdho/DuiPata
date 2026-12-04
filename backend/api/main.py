"""FastAPI app factory. Driving adapter for IncidentCommand; every router is a thin shell over core."""

from __future__ import annotations

import os
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

import observability.otel as otel

from . import errors
from .routers import attribution, observability, platform, remediation, system

EXPOSED = ["Idempotent-Replay", "X-Request-Id", "X-DuiPata-Instance", "X-DuiPata-Upstream"]


def create_app() -> FastAPI:
    app = FastAPI(
        title="DuiPata API",
        version="0.1.0",
        description="Bounded AI incident commander. Every error is {error, message, detail}.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3001", "http://127.0.0.1:3001"],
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
