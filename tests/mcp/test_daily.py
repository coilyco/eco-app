"""The `/daily` day fold and its link preview (COI-4536)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from eco_mcp_app import daily, link_preview_pages
from eco_mcp_app.trades import _ParsedTrade


def trade(
    time_s: float,
    item: str,
    price: float = 1.0,
    *,
    buyer: str = "2",
    seller: str = "1",
    count: int = 1,
    currency: str = "Ann Credit",
) -> _ParsedTrade:
    return _ParsedTrade(
        trade_type="CurrencyTrade",
        time_s=time_s,
        day=time_s / daily.DAY_S,
        buyer_id=buyer,
        seller_id=seller,
        shop_owner_id=seller,
        item=item,
        quantity=10,
        currency=currency,
        currency_amount=price * 10,
        unit_price=price,
        store="Store",
        location="1,2,3",
        direction="Buying",
        event_count=count,
        is_rollup=count > 1,
    )


NAMES = {"1": "Ann", "2": "Ben", "3": "Cy"}


def usual(item: str) -> float | None:
    return {"HewnLogItem": 0.25, "BoardItem": 4.0, "RopeItem": 1.0}.get(item)


def test_a_day_is_86400_seconds_of_the_cycle() -> None:
    rows = [trade(0, "HewnLogItem"), trade(86_399, "HewnLogItem"), trade(86_400, "BoardItem")]
    first = daily.fold_trades(rows, NAMES, 1, usual)
    second = daily.fold_trades(rows, NAMES, 2, usual)
    assert first["trades"]["count"] == 2
    assert [r["item"] for r in second["topItems"]] == ["BoardItem"]


def test_moves_need_two_trades_in_the_busiest_currency() -> None:
    rows = [
        trade(1, "HewnLogItem", 0.5),
        trade(2, "HewnLogItem", 0.5),
        trade(3, "BoardItem", 2.0),
        trade(4, "BoardItem", 2.0),
        trade(5, "BoardItem", 900.0, currency="Cy Credit"),
        trade(6, "RopeItem", 50.0),
    ]
    moves = daily.fold_trades(rows, NAMES, 1, usual)["moves"]
    assert moves["currency"] == "Ann Credit"
    assert [(m["item"], m["ratio"]) for m in moves["rows"]] == [
        ("BoardItem", 0.5),
        ("HewnLogItem", 2.0),
    ]


def test_first_time_sellers_are_those_unseen_before_the_day() -> None:
    rows = [trade(1, "HewnLogItem", seller="1"), trade(90_000, "HewnLogItem", seller="3")]
    rows.append(trade(90_001, "HewnLogItem", seller="1"))
    assert daily.fold_trades(rows, NAMES, 2, usual)["newSellers"]["names"] == ["Cy"]


def test_merged_rows_count_and_pay_but_name_nothing() -> None:
    rows = [trade(1, "HewnLogItem", count=40), trade(90_000, "BoardItem")]
    first = daily.fold_trades(rows, NAMES, 1, usual)
    assert (first["trades"]["count"], first["trades"]["rolledUp"]) == (40, 40)
    assert first["topItems"] == [] and first["trades"]["people"] == 0
    assert first["trades"]["volume"] == [{"currency": "Ann Credit", "amount": 10.0}]
    # With an earlier row merged, "first time" cannot be told.
    assert daily.fold_trades(rows, NAMES, 2, usual)["newShops"] == {
        "known": False,
        "count": None,
        "names": [],
    }


def test_crafts_count_merged_iterations_apart_from_items() -> None:
    header = ["WorldObjectItem", "Citizen", "ItemUsed", "Count", "Time"]
    rows = [
        ["Bench", "1", "BoardItem", "1", "10"],
        ["Bench", "1", "BoardItem", "1", "90000"],
        ["Bench", "1", "RopeItem", "1", "90001"],
        ["Bench", "1", "RopeItem", "30", "90002"],
    ]
    second = daily.fold_crafts(daily.parse_craft_rows(header, rows), 2)
    assert (second["count"], second["unattributed"]) == (32, 29)
    assert [(r["item"], r["count"]) for r in second["items"]] == [("RopeItem", 2), ("BoardItem", 1)]
    assert [r["item"] for r in second["firstMade"]["items"]] == ["RopeItem"]


def test_wanted_keeps_only_orders_nobody_sells() -> None:
    gaps = [
        {"item": "RopeItem", "reason": "no_supply", "demandQty": 5, "buyerCount": 1},
        {"item": "RopeItem", "reason": "no_supply", "demandQty": 7, "buyerCount": 2},
        {"item": "BoardItem", "reason": "thin_supply", "demandQty": 99, "buyerCount": 9},
    ]
    assert daily.fold_wanted(gaps) == [
        {"item": "RopeItem", "pretty": "Rope", "quantity": 12, "buyers": 2}
    ]


def _merged_day() -> dict[str, Any]:
    return {
        "cycle": 16,
        "day": 1,
        "today": 5,
        "source": "live",
        "trades": {"count": 40, "rolledUp": 40},
    }


def test_a_merged_day_serves_its_saved_copy(tmp_path: Path) -> None:
    assert daily.with_saved(_merged_day(), tmp_path)["source"] == "aged-out"
    held = {"cycle": 16, "day": 1, "today": 2, "source": "live", "trades": {"count": 40}}
    daily.saved_path(16, 1, tmp_path).write_text(json.dumps(held), encoding="utf-8")
    served = daily.with_saved(_merged_day(), tmp_path)
    assert (served["source"], served["today"], served["closed"]) == ("saved", 5, True)


def test_a_saved_day_carries_no_player_names() -> None:
    day = daily.fold_trades([trade(1, "HewnLogItem")], NAMES, 1, usual)
    kept = json.dumps(daily.anonymized(day))
    assert 'Ann"' not in kept and "Ben" not in kept
    assert daily.anonymized(day)["newSellers"]["count"] == 1
    assert day["newSellers"]["names"] == ["Ann"]


def _day(**over: Any) -> dict[str, Any]:
    return {
        "day": 1,
        "closed": False,
        "trades": {"count": 64, "items": 26, "units": 3779, "people": 6},
        "topItems": [{"item": "HewnLogItem", "pretty": "Hewn Log", "trades": 12, "units": 447}],
        "moves": {"rows": [{"pretty": "Tiki Torch", "ratio": 6.05}]},
        "crafted": {"items": [{"pretty": "Adobe"}]},
        "wanted": [{"pretty": "Rope"}],
        **over,
    }


def test_the_preview_carries_the_headline_numbers_and_its_day() -> None:
    async def fetch(url: str) -> Any:
        assert url == "/preview/daily.json"
        return _day()

    preview = asyncio.run(link_preview_pages.build(fetch, "/daily", {}))
    assert preview is not None
    assert preview.title == "Day 1 on Eco via Sirens so far: 64 trades in 26 items"
    assert "Tiki Torch at 6.05x its typical price" in preview.description
    assert "Wanted, none for sale: Rope" in preview.description
    assert preview.query == (("day", "1"),)


def test_an_unread_day_keeps_the_route_words() -> None:
    async def fetch(url: str) -> Any:
        return _day(trades=None)

    assert asyncio.run(link_preview_pages.build(fetch, "/daily", {"day": "1"})) is None
    assert asyncio.run(link_preview_pages.build(fetch, "/daily", {"day": "x"})) is None
