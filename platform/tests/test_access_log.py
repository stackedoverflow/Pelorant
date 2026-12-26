"""What the access log keeps (order K)."""

import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pelorant_platform.core import access_log


def test_the_access_log_keeps_ids_and_nothing_a_person_typed(caplog: pytest.LogCaptureFixture) -> None:
    app = FastAPI()

    @app.get("/documents/{document_id}/versions/{version}")
    def read(document_id: str, version: str) -> None: ...

    app.add_middleware(access_log.AccessLog)
    access_log.install()
    access_log.log.addHandler(caplog.handler)
    document = "0199a3a4-1c2b-7def-8a90-0123456789ab"
    try:
        with caplog.at_level(logging.INFO, "pelorant.access"):
            client = TestClient(app)
            client.get(f"/documents/{document}/versions/Redundancy%20terms?q=severance+pay")
            client.get("/salaries-of/Ada%20Byron?title=secret")
    finally:
        access_log.log.removeHandler(caplog.handler)
    said = [r.getMessage().rsplit(" ", 1)[0] for r in caplog.records if r.name == "pelorant.access"]
    assert said == [
        f"GET /documents/{document}/versions/{{version}} 200",
        "GET (no such route) 404",
    ]
    assert logging.getLogger("uvicorn.access").disabled
