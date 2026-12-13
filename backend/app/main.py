import logging
import time
import uuid
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from app.api.routes import (
    agents,
    appointments,
    calls,
    inbox,
    industries,
    me,
    status_records,
)
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging

settings = get_settings()
setup_logging()
log = logging.getLogger("app")



@asynccontextmanager
async def lifespan(app: FastAPI):
    # one pooled HTTP client for PostgREST (and later providers), closed on shutdown
    app.state.http = httpx.AsyncClient()
    try:
        yield
    finally:
        await app.state.http.aclose()


app = FastAPI(title="VoiceAgents API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["x-request-id"],
)
register_exception_handlers(app)


@app.middleware("http")
async def request_id(request: Request, call_next):
    rid = (request.headers.get("x-request-id") or uuid.uuid4().hex)[:64]
    request.state.request_id = rid
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["x-request-id"] = rid
    log.info(
        "request",
        extra={
            "request_id": rid,
            "method": request.method,
            "path": request.url.path,
            "status_code": response.status_code,
            "duration_ms": round((time.perf_counter() - start) * 1000),
        },
    )
    return response


@app.get("/health")
async def health():
    return {"status": "ok"}


app.include_router(me.router)
for r in (agents, appointments, calls, inbox, industries, status_records):
    app.include_router(r.router)
