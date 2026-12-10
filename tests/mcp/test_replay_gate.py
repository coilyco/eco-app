"""/replay/api sits behind the page password, enforced on the server (COI-4434)."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eco_mcp_app import page_auth
from eco_mcp_app.http_app import create_app
from eco_replay import main as replay_main

PASSWORD = "correct-horse"
FEED = "/replay/api/v1/events/stats"
# Every route the mounted app serves, plus a path it doesn't have.
PATHS = [
    "/replay/api/v1/meta",
    "/replay/api/v1/events",
    FEED,
    "/replay/api/docs",
    "/replay/api/redoc",
    "/replay/api/openapi.json",
    "/replay/api/no-such-route",
]
REFUSAL = {
    "error": {
        "code": "page_password_required",
        "message": "Enter the page password to read the chronicle.",
    }
}


@pytest.fixture(autouse=True)
def mock_source(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(replay_main, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(replay_main, "ECO_REPLAY_UPSTREAM_URL", None)


def _client() -> TestClient:
    # https, or the client never sends the Secure cookie back.
    return TestClient(create_app(), base_url="https://testserver")


def _unlock(client: TestClient, password: str = PASSWORD) -> None:
    assert client.post("/page-auth", json={"password": password}).json() == {"ok": True}


@pytest.mark.parametrize("path", PATHS)
def test_refused_without_a_cookie(monkeypatch: pytest.MonkeyPatch, path: str) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    r = _client().get(path)
    assert r.status_code == 401
    assert r.json() == REFUSAL
    assert r.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("cookie", ["", "wrong", PASSWORD, "café"])
def test_refused_with_a_wrong_cookie(monkeypatch: pytest.MonkeyPatch, cookie: str) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    header = f"{page_auth.UNLOCK_COOKIE}={cookie}".encode("latin-1")
    r = _client().get(FEED, headers=[(b"cookie", header)])
    assert r.status_code == 401


def test_allowed_after_unlocking(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    client = _client()
    assert client.get("/page-auth").json() == {"required": True, "unlocked": False}
    _unlock(client)
    assert client.get("/page-auth").json() == {"required": True, "unlocked": True}
    for path in PATHS[:-1]:
        r = client.get(path)
        assert r.status_code == 200, path
        assert r.headers["cache-control"] == "no-store", path


def test_cookie_flags(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    r = _client().post("/page-auth", json={"password": PASSWORD})
    cookie = r.headers["set-cookie"].lower()
    for flag in ("httponly", "secure", "samesite=strict", "path=/", "max-age=2592000"):
        assert flag in cookie
    assert PASSWORD not in cookie


@pytest.mark.parametrize("attempt", ["battery-staple", "café", ""])
def test_a_wrong_password_sets_no_cookie(monkeypatch: pytest.MonkeyPatch, attempt: str) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    client = _client()
    r = client.post("/page-auth", json={"password": attempt})
    assert r.json() == {"ok": False}
    assert "set-cookie" not in r.headers
    assert client.get(FEED).status_code == 401


def test_changing_the_password_revokes_the_unlock(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECO_PAGE_PASSWORD", PASSWORD)
    client = _client()
    _unlock(client)
    assert client.get(FEED).status_code == 200
    monkeypatch.setenv("ECO_PAGE_PASSWORD", "rotated")
    assert client.get(FEED).status_code == 401


@pytest.mark.parametrize("source", ["ECO_REPLAY_FILE", "ECO_REPLAY_UPSTREAM_URL"])
def test_real_source_with_no_password_is_refused(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, source: str
) -> None:
    value = str(tmp_path / "EcoReplay.jsonl") if source == "ECO_REPLAY_FILE" else "http://x.test"
    monkeypatch.setattr(replay_main, source, value)
    client = _client()
    assert client.get("/page-auth").json() == {"required": True, "unlocked": False}
    assert client.post("/page-auth", json={"password": ""}).json() == {"ok": False}
    r = client.get(FEED)
    assert r.status_code == 401
    assert r.json() == REFUSAL


def test_mock_data_with_no_password_stays_open() -> None:
    client = _client()
    assert client.get("/page-auth").json() == {"required": False, "unlocked": True}
    assert client.get(FEED).status_code == 200
