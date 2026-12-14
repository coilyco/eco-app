"""The Cloudflare beacon on served pages: present with a token, absent without one."""

from __future__ import annotations

import json
import logging
import shutil
import subprocess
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
def test_a_token_puts_one_beacon_loader_in_the_head(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    document = _serve(tmp_path, monkeypatch, f"{TOKEN}\n").get(path).text
    head, body = document.split("</head>")
    assert head.count(web_analytics.BEACON_SRC) == 1
    assert head.count("<script data-beacon-page>") == 1
    assert f"""'{{"token": "{TOKEN}"}}'""" in head
    assert "cloudflareinsights" not in body


# Runs the served loader once a visit, in one vm context each, over shared storage.
_VISITS = """
const vm = require("node:vm")
const [body, visits] = JSON.parse(require("node:fs").readFileSync(0, "utf8"))
const stored = new Map()
const localStorage = {
  getItem: (key) => stored.get(key) ?? null,
  setItem: (key, value) => stored.set(key, value),
  removeItem: (key) => stored.delete(key),
}
const counted = visits.map(([search, webdriver]) => {
  const added = []
  vm.runInNewContext(body, {
    URLSearchParams,
    localStorage,
    location: { search },
    navigator: { webdriver },
    document: {
      createElement: () => ({ dataset: {} }),
      head: { append: (tag) => added.push(tag) },
    },
  })
  return added.map((tag) => [tag.src, tag.dataset.cfBeacon])
})
console.log(JSON.stringify(counted))
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_a_browser_that_asked_is_left_out_until_it_asks_back() -> None:
    served = web_analytics.apply("<head></head>", TOKEN)
    body = served.split("<script data-beacon-page>")[1].split("</script>")[0]
    searches = ["", "?no-analytics=1", "", "?no-analytics=0", ""]
    visits = [[search, False] for search in searches] + [["", True]]
    done = subprocess.run(
        ["node", "-e", _VISITS],
        input=json.dumps([body, visits]),
        capture_output=True,
        text=True,
        check=True,
    )
    one = [[web_analytics.BEACON_SRC, f'{{"token": "{TOKEN}"}}']]
    assert json.loads(done.stdout) == [one, [], [], one, one, []]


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
