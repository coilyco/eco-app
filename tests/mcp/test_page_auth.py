"""The page-password check for /replay and /social (eco-app#73, COI-4434)."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from eco_mcp_app.http_app import create_app


def test_status_reports_required_when_password_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", "hunter2")
    client = TestClient(create_app())
    r = client.get("/page-auth")
    assert r.status_code == 200
    assert r.json() == {"required": True, "unlocked": False}


def test_status_reports_not_required_when_unset() -> None:
    client = TestClient(create_app())
    r = client.get("/page-auth")
    assert r.status_code == 200
    assert r.json() == {"required": False, "unlocked": True}


def test_verify_accepts_the_right_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", "correct-horse")
    client = TestClient(create_app())
    r = client.post("/page-auth", json={"password": "correct-horse"})
    assert r.status_code == 200
    assert r.json() == {"ok": True}


def test_verify_rejects_the_wrong_password(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", "correct-horse")
    client = TestClient(create_app())
    r = client.post("/page-auth", json={"password": "battery-staple"})
    assert r.status_code == 200
    assert r.json() == {"ok": False}


def test_verify_is_false_when_no_password_configured() -> None:
    # Nothing set anywhere: the gate stays open on the frontend, and a POST
    # never matches (there's nothing to match against).
    client = TestClient(create_app())
    r = client.post("/page-auth", json={"password": "whatever"})
    assert r.json() == {"ok": False}


def test_verify_tolerates_a_missing_or_junk_body(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", "secret")
    client = TestClient(create_app())
    r = client.post("/page-auth", content=b"not json")
    assert r.status_code == 200
    assert r.json() == {"ok": False}
    r = client.post("/page-auth", json={})
    assert r.json() == {"ok": False}
