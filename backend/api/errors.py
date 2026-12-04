"""HTTP face of DomainError: every failure is {error, message, detail} (§12)."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core.models.errors import DomainError, ErrorBody


class NotBuilt(DomainError):
    code, status = "NOT_BUILT", 501


def _json(status: int, body: ErrorBody) -> JSONResponse:
    return JSONResponse(status_code=status, content=body.model_dump(mode="json"))


def install(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def _domain(_: Request, exc: DomainError) -> JSONResponse:
        return _json(exc.status, exc.body())

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        errs = exc.errors()
        first = errs[0] if errs else {}
        field = ".".join(str(p) for p in first.get("loc", ()) if p not in ("body", "query", "path"))
        return _json(
            422,
            ErrorBody(
                error="VALIDATION_FAILED",
                message=first.get("msg", "invalid request"),
                detail={
                    "field": field,
                    "errors": [{"loc": list(e["loc"]), "msg": e["msg"]} for e in errs[:10]],
                },
            ),
        )


def not_built(track: int, what: str) -> NotBuilt:
    return NotBuilt(
        f"{what} is owned by Track {track} and is not built yet", owner=f"T{track}", endpoint=what
    )
