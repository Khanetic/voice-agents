"""Domain errors and their HTTP mapping.

Routes and the repository raise these instead of HTTPException, so the data layer
stays free of FastAPI. Clients get a short fixed message; internal reasons go to
the logs only.
"""

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

log = logging.getLogger(__name__)


class AppError(Exception):
    status_code = 500
    default_detail = "Internal error"

    def __init__(self, detail: str | None = None):
        self.detail = detail or self.default_detail
        super().__init__(self.detail)


class NotFoundError(AppError):
    """Row missing or owned by someone else (never reveal which)."""

    status_code = 404
    default_detail = "Not found"


class ConflictError(AppError):
    """Unique violation, full slot, or an invalid state change."""

    status_code = 409
    default_detail = "Conflict"


class RepositoryError(AppError):
    """Database / PostgREST failed. The message is internal and never sent to clients."""

    status_code = 502
    default_detail = "Upstream error"


async def _not_found(request: Request, exc: NotFoundError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=404)


async def _conflict(request: Request, exc: ConflictError) -> JSONResponse:
    return JSONResponse({"detail": exc.detail}, status_code=409)


async def _repository(request: Request, exc: RepositoryError) -> JSONResponse:
    log.error(
        "repository error",
        extra={
            "request_id": getattr(request.state, "request_id", None),
            "path": request.url.path,
            "error": str(exc),
        },
    )
    return JSONResponse({"detail": RepositoryError.default_detail}, status_code=502)


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(NotFoundError, _not_found)
    app.add_exception_handler(ConflictError, _conflict)
    app.add_exception_handler(RepositoryError, _repository)
