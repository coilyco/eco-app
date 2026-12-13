"""get_trades by a store's name, and the one-line answer to "what sold the most" (COI-3407)."""

from __future__ import annotations

import json
from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import mcp.types as mt
import pytest

from eco_mcp_app import trade_history
from eco_mcp_app.reply_templates import REPLY_TEMPLATES, render_reply
from eco_mcp_app.server import build_server
from eco_mcp_app.store_match import RosterStore, resolve_stores
from eco_mcp_app.trade_history import store_trades_reply
from eco_mcp_app.trades import _ParsedTrade
from eco_mcp_app.vocab import window_vocabulary

ROSTER = [
    RosterStore(name="Fern & Co", owner="Mossbank", location="10,20,30"),
    RosterStore(name="Quill Corner", owner="Tamsin", location="40,50,60"),
    RosterStore(name="Quill Annex", owner="Odalys", location="70,80,90"),
]
NAMES = {"1": "Mossbank", "2": "Rechim", "3": "Netty"}
WINDOW = {"label": "the last 2 server days (days 20 to 22)", "requested": {"days": 2}}


def _trade(item: str, quantity: float, buyer: str, seller: str, owner: str = "1") -> _ParsedTrade:
    return _ParsedTrade(
        trade_type="CurrencyTrade",
        time_s=0.0,
        day=21.0,
        buyer_id=buyer,
        seller_id=seller,
        shop_owner_id=owner,
        item=item,
        quantity=quantity,
        currency="Embers",
        currency_amount=1.0,
        unit_price=1.0,
        store="Store",
        location="(10, 20, 30)",
        direction="",
        event_count=1,
        is_rollup=False,
    )


def _reply(trades: list[_ParsedTrade], query: str = "Fern & Co", live: bool = True) -> str | None:
    return store_trades_reply(resolve_stores(query, ROSTER), trades, NAMES, WINDOW, live=live)


def test_what_the_store_sold_is_told_apart_from_what_it_bought() -> None:
    trades = [
        _trade("CompostItem", 2000, buyer="2", seller="1"),
        _trade("StoneItem", 50, buyer="3", seller="1"),
        _trade("IronOreItem", 900, buyer="1", seller="3"),
    ]

    assert _reply(trades) == (
        "Fern & Co, the last 2 server days (days 20 to 22). Sold: 2,000 Compost, 50 Stone. "
        "Bought: 900 Iron Ore. Top customer: Rechim, 2,000 units."
    )


def test_a_long_list_is_cut_to_fit_one_line() -> None:
    trades = [_trade(f"VeryLongNamedComponent{n}Item", 10 - n, "2", "1") for n in range(9)]

    line = _reply(trades)

    assert line is not None and len(line) <= 280
    assert "more" in line


def test_a_quiet_window_is_said_only_for_a_store_the_live_list_placed() -> None:
    assert _reply([]) == (
        "No detailed trades are recorded at Fern & Co for the last 2 server days (days 20 to 22)."
    )
    assert _reply([], live=False) is None


@pytest.mark.parametrize("query", ["Quill", "Fern and Co.", "Nowhere Emporium"])
def test_a_tie_a_near_name_or_a_miss_is_left_to_the_model(query: str) -> None:
    assert _reply([_trade("StoneItem", 1, "2", "1")], query) is None


def test_every_get_trades_template_renders_the_line_and_skips_a_null() -> None:
    args = {"store": "Fern & Co", "item": "Stone", "days": "2"}

    assert render_reply(REPLY_TEMPLATES["get_trades"], {"reply": "a line"}, args) == "a line"
    assert render_reply(REPLY_TEMPLATES["get_trades"], {"reply": None}, args) is None
    assert render_reply(REPLY_TEMPLATES["get_trades"], {"reply": "a line"}, {"item": "x"}) is None


def test_window_phrases_name_a_count_of_days() -> None:
    by_days = {e["name"]: e["aliases"] for e in window_vocabulary()}

    assert {"last 2 day", "two day", "couple of days"} <= set(by_days["2"])
    assert "this week" in by_days["7"]


def _serve_one_sale(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _parsed(**_: Any) -> SimpleNamespace:
        return SimpleNamespace(
            parsed=[_trade("CompostItem", 7, buyer="2", seller="1")],
            name_map=NAMES,
            per_type_counts={},
            warnings=[],
            normalized_base_url="http://eco.invalid",
        )

    async def _live(*_: Any) -> list[dict[str, Any]]:
        return [{"name": "Fern & Co", "owner": "Mossbank", "location": "(10, 20, 30)"}]

    async def _clock(*_: Any) -> Any:
        from eco_mcp_app.ledger_freshness import WorldClock

        return WorldClock(days_running=21, trades_total=None)

    monkeypatch.setattr(trade_history, "fetch_parsed_trades", _parsed)
    monkeypatch.setattr(trade_history, "_live_stores", _live)
    monkeypatch.setattr(trade_history, "_trades_cache", {})
    monkeypatch.setattr("eco_mcp_app.server._world_clock", _clock)


@pytest.mark.asyncio
async def test_get_trades_by_store_and_a_string_day_count_carries_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _serve_one_sale(monkeypatch)
    handler = build_server().request_handlers[mt.CallToolRequest]

    result = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(
                name="get_trades", arguments={"store": "Fern & Co", "days": "2"}
            ),
        )
    )

    payload = json.loads(result.root.content[-1].text)
    assert payload["reply"].startswith("Fern & Co, the last 2 server days")
    assert "Sold: 7 Compost. Bought: nothing." in payload["reply"]


@pytest.mark.asyncio
async def test_get_trades_for_a_name_nothing_has_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    _serve_one_sale(monkeypatch)
    handler = build_server().request_handlers[mt.CallToolRequest]

    result = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(
                name="get_trades", arguments={"store": "Nowhere Emporium", "days": "2"}
            ),
        )
    )

    payload = json.loads(result.root.content[-1].text)
    assert payload["reply"].startswith('No store or trader named "Nowhere Emporium"')
    assert result.root.content[0].text.startswith(payload["reply"])


def _unplaced_world(monkeypatch: pytest.MonkeyPatch, live: list[dict[str, Any]]) -> None:
    """One sale at Mossbank's shop on a world whose trades carry no location."""
    _serve_one_sale(monkeypatch)
    sale = replace(_trade("CompostItem", 7, buyer="2", seller="1"), location="")

    async def _parsed(**_: Any) -> SimpleNamespace:
        return SimpleNamespace(
            parsed=[sale],
            name_map=NAMES,
            per_type_counts={},
            warnings=[],
            normalized_base_url="http://eco.invalid",
        )

    async def _live(*_: Any) -> list[dict[str, Any]]:
        return live

    monkeypatch.setattr(trade_history, "fetch_parsed_trades", _parsed)
    monkeypatch.setattr(trade_history, "_live_stores", _live)


@pytest.mark.asyncio
async def test_a_trade_with_no_location_is_placed_by_its_owner(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _unplaced_world(
        monkeypatch, [{"name": "Fern & Co", "owner": "Mossbank", "location": "(10, 20, 30)"}]
    )

    ledger = await trade_history.fetch_trade_history(store="Fern & Co")

    assert ledger.reply is not None and "Sold: 7 Compost." in ledger.reply


@pytest.mark.asyncio
async def test_unplaced_trades_of_a_two_store_owner_get_no_one_line_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _unplaced_world(
        monkeypatch,
        [
            {"name": "Fern & Co", "owner": "Mossbank", "location": "(10, 20, 30)"},
            {"name": "Moss Annex", "owner": "Mossbank", "location": "(11, 20, 30)"},
        ],
    )

    ledger = await trade_history.fetch_trade_history(store="Fern & Co")

    assert ledger.reply is None
    assert any("more than one store" in w for w in ledger.warnings)
