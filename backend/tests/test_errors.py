import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.errors import (
    ConflictError,
    NotFoundError,
    RepositoryError,
    register_exception_handlers,
)
from app.main import app as real_app


def make_client() -> TestClient:
    app = FastAPI()
    register_exception_handlers(app)

    @app.get("/missing")
    def missing():
        raise NotFoundError()

    @app.get("/conflict")
    def conflict():
        raise ConflictError("Slot is full")

    @app.get("/conflict-default")
    def conflict_default():
        raise ConflictError()

    @app.get("/upstream")
    def upstream():
        raise RepositoryError("PGRST 500: relation secret_table leaked password=hunter2")

    return TestClient(app)


client = make_client()


def test_not_found_maps_to_404():
    r = client.get("/missing")
    assert r.status_code == 404
    assert r.json() == {"detail": "Not found"}


def test_conflict_maps_to_409_with_detail():
    r = client.get("/conflict")
    assert r.status_code == 409
    assert r.json() == {"detail": "Slot is full"}


def test_conflict_default_detail():
    assert client.get("/conflict-default").json() == {"detail": "Conflict"}


def test_repository_error_maps_to_502_without_internals(caplog):
    with caplog.at_level(logging.ERROR):
        r = client.get("/upstream")
    assert r.status_code == 502
    assert r.json() == {"detail": "Upstream error"}
    assert "hunter2" not in r.text
    # the real reason is kept for operators, in the logs only
    assert any("hunter2" in str(getattr(rec, "error", "")) for rec in caplog.records)


@pytest.mark.parametrize("exc", [NotFoundError, ConflictError, RepositoryError])
def test_errors_share_a_base_class(exc):
    from app.core.errors import AppError

    assert issubclass(exc, AppError)


def test_handlers_registered_on_real_app():
    for exc in (NotFoundError, ConflictError, RepositoryError):
        assert exc in real_app.exception_handlers
