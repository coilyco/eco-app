"""`get_replay`: summarised, bounded replay queries over a stubbed events endpoint (COI-2828).

No game server and no mod: the mod's `/api/v1/events` is a respx stub, so this proves the
query, the admin-key header and the bounding, and not the live call from a claude.ai client.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import mcp.types as mt
import pytest
import respx

from eco_mcp_app.replay_query import parse_position, row_position
from eco_mcp_app.server import MCP_ROW_LIMIT, build_server
from eco_replay import main as replay

EVENTS_URL = "http://fake/api/v1/events"


@pytest.fixture(autouse=True)
def replay_upstream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(replay, "ECO_REPLAY_FILE", None)
    monkeypatch.setattr(replay, "ECO_REPLAY_UPSTREAM_URL", EVENTS_URL)
    monkeypatch.setattr(replay, "UPSTREAM_API_KEY", None)
    monkeypatch.setenv("ECO_ADMIN_API_KEY", "admin-key")


def _row(index: int, citizen: str = "Ava", type_: str = "HarvestPlant") -> dict[str, Any]:
    return {
        "id": index,
        "unixTime": 1_000 + index,
        "gameTime": index,
        "type": type_,
        "citizen": citizen,
        "body": json.dumps({"position": f"({index % 7}, 64, -85)", "message": "private chat"}),
    }


async def _call(arguments: dict[str, Any]) -> tuple[mt.CallToolResult, str, dict[str, Any]]:
    handler = build_server().request_handlers[mt.CallToolRequest]
    outcome = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(name="get_replay", arguments=arguments),
        )
    )
    result = outcome.root
    assert isinstance(result, mt.CallToolResult)
    blocks = [b.text for b in result.content if isinstance(b, mt.TextContent)]
    return result, blocks[0], json.loads(blocks[1])


def _stub(rows: list[dict[str, Any]], total: int | None = None) -> tuple[Any, Any]:
    events = respx.get(EVENTS_URL).mock(
        return_value=httpx.Response(200, json={"events": rows, "count": len(rows)})
    )
    stats = respx.get(f"{EVENTS_URL}/stats").mock(
        return_value=httpx.Response(200, json={"ready": True, "total": total or len(rows)})
    )
    return events, stats


@pytest.mark.asyncio
@respx.mock
async def test_no_argument_call_is_summarised_and_fits_the_response_cap() -> None:
    rows = [_row(i, citizen="Ava" if i % 3 else "Bo") for i in range(1000, 0, -1)]
    _stub(rows, total=250_000)

    result, text, payload = await _call({})

    assert not result.isError
    assert len(payload["events"]) == MCP_ROW_LIMIT
    assert payload["scanned"] == 1000
    assert payload["recordedTotal"] == 250_000
    assert {r["citizen"]: r["count"] for r in payload["byCitizen"]} == {"Ava": 667, "Bo": 333}
    assert payload["byType"] == [{"type": "HarvestPlant", "count": 1000}]
    assert len(payload["byPosition"]) == 7
    assert any(w.startswith("events: showing 50 of 1,000") for w in payload["warnings"])
    assert len(json.dumps(payload)) + len(text) < 16_000
    assert result.structuredContent == payload


@pytest.mark.asyncio
@respx.mock
async def test_filters_and_the_admin_key_reach_the_mod_endpoint() -> None:
    events, stats = _stub([_row(5)])

    await _call({"citizen": "Ava", "type": "HarvestPlant", "since": 900, "beforeId": 77})

    params = events.calls.last.request.url.params
    assert dict(params) == {
        "limit": "1000",
        "citizen": "Ava",
        "type": "HarvestPlant",
        "since": "900",
        "beforeId": "77",
    }
    assert events.calls.last.request.headers["X-API-Key"] == "admin-key"
    assert stats.calls.last.request.headers["X-API-Key"] == "admin-key"


@pytest.mark.asyncio
@respx.mock
async def test_rows_carry_a_position_and_never_a_body() -> None:
    _stub([_row(3)])

    _, _, payload = await _call({})

    assert payload["events"] == [
        {
            "id": 3,
            "unixTime": 1003,
            "type": "HarvestPlant",
            "citizen": "Ava",
            "position": [3, 64, -85],
        }
    ]
    assert "private chat" not in json.dumps(payload)
    assert payload["byPosition"] == [{"position": [3, 64, -85], "count": 1}]


@pytest.mark.asyncio
@respx.mock
async def test_a_full_scan_hands_back_the_cursor_for_older_events() -> None:
    _stub([_row(i) for i in range(1500, 500, -1)])

    _, _, payload = await _call({"limit": 5})

    assert payload["nextBeforeId"] == 501
    assert len(payload["events"]) == 5
    assert any("beforeId" in w for w in payload["warnings"])


@pytest.mark.asyncio
@respx.mock
async def test_a_short_scan_has_no_cursor() -> None:
    _stub([_row(2), _row(1)])

    _, _, payload = await _call({})

    assert payload["nextBeforeId"] is None
    assert not payload["warnings"]


@pytest.mark.asyncio
@respx.mock
async def test_limit_zero_returns_every_scanned_row() -> None:
    _stub([_row(i) for i in range(300, 0, -1)])

    _, _, payload = await _call({"limit": 0})

    assert len(payload["events"]) == 300


@pytest.mark.asyncio
@respx.mock
async def test_no_match_says_so_instead_of_reading_as_a_failure() -> None:
    _stub([], total=42)

    result, text, payload = await _call({"citizen": "Nobody"})

    assert not result.isError
    assert payload["scanned"] == 0
    assert payload["recordedTotal"] == 42
    assert "No recorded events match" in text


@pytest.mark.asyncio
@respx.mock
async def test_an_unavailable_upstream_is_an_error_not_an_empty_answer() -> None:
    respx.get(EVENTS_URL).mock(return_value=httpx.Response(401))

    result, text, payload = await _call({})

    assert result.isError
    assert payload["view"] == "error"
    assert "unavailable" in text


@pytest.mark.asyncio
async def test_unknown_arguments_are_refused() -> None:
    handler = build_server().request_handlers[mt.CallToolRequest]
    outcome = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(name="get_replay", arguments={"password": "x"}),
        )
    )

    assert outcome.root.isError


@pytest.mark.asyncio
async def test_the_tool_is_listed_read_only_with_the_before_id_alias() -> None:
    handler = build_server().request_handlers[mt.ListToolsRequest]
    listed = await handler(mt.ListToolsRequest(method="tools/list"))
    tool = next(t for t in listed.root.tools if t.name == "get_replay")

    assert tool.annotations is not None and tool.annotations.readOnlyHint is True
    assert set(tool.inputSchema["properties"]) == {"citizen", "type", "since", "beforeId", "limit"}


def test_positions_parse_from_the_shapes_the_mod_writes() -> None:
    assert parse_position("(120, 64, -85)") == [120, 64, -85]
    assert parse_position("(1.6, 2.4, 3)") == [2, 2, 3]
    assert parse_position({"x": 1, "y": 2, "z": 3}) == [1, 2, 3]
    assert parse_position("(1, 2)") is None
    assert parse_position(None) is None
    assert row_position({"body": "not json"}) is None
    assert row_position({"body": json.dumps({"Position": "(4, 5, 6)"})}) == [4, 5, 6]
