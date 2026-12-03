"""The Cloudflare beacon on served pages: present with a token, absent without one."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eco_mcp_app import seo, web_analytics
from eco_mcp_app.http_app import create_app

SHELL = Path("frontend/index.html")
# Made up: the real token never enters this repository.
TOKEN = "0123456789abcdef" * 2
PAGES = ("/", "/trade", "/replay")


def _serve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, token: str | None) -> TestClient:
    seo._load.cache_clear()
    dist = tmp_path / "dist"
    dist.mkdir(exist_ok=True)
    (dist / "index.html").write_text(SHELL.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    if token is None:
        monkeypatch.delenv(web_analytics.ENV_VAR, raising=False)
    else:
        monkeypatch.setenv(web_analytics.ENV_VAR, token)
    return TestClient(create_app())


@pytest.mark.parametrize("path", PAGES)
def test_a_token_loads_one_deferred_beacon_in_the_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    document = _serve(tmp_path, monkeypatch, f"{TOKEN}\n").get(path).text
    head, body = document.split("</head>")
    assert head.count(web_analytics.BEACON_SRC) == 1
    assert f"""<script defer src="{web_analytics.BEACON_SRC}" data-cf-beacon=""" in head
    assert f"""'{{"token": "{TOKEN}"}}'""" in head
    assert "cloudflareinsights" not in body


@pytest.mark.parametrize("token", [None, "", "   "])
def test_no_token_renders_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, token: str | None
) -> None:
    client = _serve(tmp_path, monkeypatch, token)
    for path in PAGES:
        assert "cloudflareinsights" not in client.get(path).text


def test_a_malformed_token_is_dropped_and_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    broken = """x'"></script><script>alert(1)</script>"""
    with caplog.at_level(logging.WARNING, logger=web_analytics.__name__):
        client = _serve(tmp_path, monkeypatch, broken)
    document = client.get("/").text
    assert "cloudflareinsights" not in document
    assert "alert(1)" not in document
    assert web_analytics.ENV_VAR in caplog.text
    assert "alert(1)" not in caplog.text


def test_turning_the_beacon_on_changes_the_etag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A browser holding the old shell must not be answered 304 once the token arrives."""
    before = _serve(tmp_path, monkeypatch, None).get("/").headers["etag"]
    after = _serve(tmp_path, monkeypatch, TOKEN).get("/", headers={"If-None-Match": before})
    assert after.status_code == 200
    assert after.headers["etag"] != before
