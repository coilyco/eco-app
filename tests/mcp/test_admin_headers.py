"""The admin key goes only to a host the deployment names (COI-6429)."""

from __future__ import annotations

import logging
from typing import Any

import httpx
import pytest

from eco_mcp_app import crafting, labor_board, trades
from eco_mcp_app.crafting import admin_headers

CONFIGURED = "eco.coilysiren.me"
SECRET = "sekrit-admin-key"


@pytest.fixture(autouse=True)
def _configured_base(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crafting, "DEFAULT_BASE_URL", f"http://{CONFIGURED}:3001")
    monkeypatch.delenv("ECO_INFO_URL", raising=False)
    monkeypatch.delenv("ECO_MAP_BASE_URL", raising=False)
    labor_board._cache.clear()


def test_the_configured_host_gets_the_key_in_every_spelling() -> None:
    spellings = (
        None,
        CONFIGURED,
        f"{CONFIGURED}:3001",
        f"http://{CONFIGURED}:3001/info",
        "ECO.COILYSIREN.ME",
    )
    for base in spellings:
        assert admin_headers(base, SECRET) == {"X-API-Key": SECRET}, base


def test_a_foreign_host_never_gets_the_key() -> None:
    foreign = (
        "evil.example",
        "evil.example:3001",
        "http://10.0.0.5:3001",
        "eco.coilysiren.me.evil.example",
    )
    for base in foreign:
        assert admin_headers(base, SECRET) == {}, base


def test_no_key_is_no_header_on_any_host() -> None:
    assert admin_headers(None, None) == {}
    assert admin_headers("evil.example", None) == {}


def test_each_call_logs_its_host_and_never_the_key(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.INFO, logger="eco_mcp_app.crafting"):
        admin_headers(None, SECRET)
        admin_headers("evil.example", SECRET)
    text = "\n".join(record.getMessage() for record in caplog.records)
    assert f"host={CONFIGURED} key_sent=True" in text
    assert "host=evil.example key_sent=False" in text
    assert SECRET not in text


def test_each_call_records_its_host_on_the_span_without_the_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    events: list[tuple[str, dict[str, Any]]] = []

    class _Span:
        def add_event(self, name: str, attributes: dict[str, Any]) -> None:
            events.append((name, attributes))

    monkeypatch.setattr(crafting.trace, "get_current_span", lambda: _Span())
    admin_headers("evil.example", SECRET)
    attributes = {"eco.admin.host": "evil.example", "eco.admin.key_sent": False}
    assert events == [("eco.admin_call", attributes)]
    assert SECRET not in repr(events)


async def test_a_foreign_server_on_a_preview_fetch_gets_no_key() -> None:
    seen: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.host, request.headers.get("x-api-key")))
        return httpx.Response(200, json=[])

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    await labor_board.fetch_labor_board("evil.example", SECRET, client=client, cache_ttl_s=0)
    assert seen
    assert {host for host, _ in seen} == {"evil.example"}
    assert [key for _, key in seen] == [None] * len(seen)


async def test_a_foreign_server_on_a_trades_fetch_gets_no_key() -> None:
    seen: list[str | None] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.headers.get("x-api-key"))
        return httpx.Response(404)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    await trades.fetch_parsed_trades(base_url="evil.example", api_key=SECRET, client=client)
    assert seen
    assert set(seen) == {None}
