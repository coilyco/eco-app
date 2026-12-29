"""find_trade with a store, for a model, leads with per-store totals and stays small (COI-6095).

A 142-line shelf came back at 75 KB. Echo's harness cut it at 16 KB, so the summary never
reached the model and it retried. Fictional stores and owners in the live DTO shape.
"""

from __future__ import annotations

import json
import re
from typing import Any

import mcp.types as mt
import pytest

from eco_mcp_app import server as eco_server
from eco_mcp_app.logistics import build_logistics, parse_live_stores
from eco_mcp_app.recipes import resolve_tag
from eco_mcp_app.server import TAG_VIEW_BUDGET_BYTES, build_server
from eco_mcp_app.transport import MODEL_CALL


def _line(item_id: str, price: float, qty: float, *, buying: bool = False) -> dict[str, Any]:
    return {
        "itemTypeName": item_id,
        "item": item_id.removesuffix("Item"),
        "price": price,
        "quantity": qty,
        "buying": buying,
    }


def _big_shelf() -> list[dict[str, Any]]:
    tag = resolve_tag("food")
    assert tag is not None
    members = tag[1][:142]
    offers = [
        _line(item, 0.1 + (i % 9) * 0.25, 0 if i % 5 == 0 else 10 + i * 7, buying=i % 4 == 0)
        for i, item in enumerate(members)
    ]
    return [
        {
            "name": "<color=#B72FC1>Big</color> Pantry",
            "owner": "Owner One",
            "currency": "Credit",
            "offers": offers,
        },
        {
            "name": "Corner Shop",
            "owner": "Owner Two",
            "currency": "Credit",
            "offers": [_line("BeetItem", 0.1, 5)],
        },
    ]


async def _find_trade(
    monkeypatch: pytest.MonkeyPatch,
    arguments: dict[str, Any],
    *,
    model: bool = True,
    shelves: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], str, str]:
    offers = parse_live_stores(shelves if shelves is not None else _big_shelf())

    async def _fetch(**kwargs: Any) -> Any:
        return build_logistics(
            offers,
            item=kwargs.get("item"),
            item_ids=kwargs.get("item_ids"),
            store=kwargs.get("store"),
            currency=kwargs.get("currency"),
        )

    monkeypatch.setattr(eco_server, "fetch_logistics", _fetch)
    handler = build_server().request_handlers[mt.CallToolRequest]
    token = MODEL_CALL.set(model)
    try:
        result = await handler(
            mt.CallToolRequest(
                method="tools/call",
                params=mt.CallToolRequestParams(name="find_trade", arguments=arguments),
            )
        )
    finally:
        MODEL_CALL.reset(token)
    raw = result.root.content[-1].text
    return json.loads(raw), result.root.content[0].text, raw


@pytest.mark.asyncio
async def test_a_big_shelf_stays_under_the_byte_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, markdown, raw = await _find_trade(monkeypatch, {"store": "Big Pantry"})

    assert len(raw.encode()) + len(markdown.encode()) < TAG_VIEW_BUDGET_BYTES
    summary = payload["byStore"]
    assert summary == [
        {
            "store": "Owner One's Big Pantry",
            "listings": 142,
            "inStock": summary[0]["inStock"],
            "soldOut": summary[0]["soldOut"],
            "wanted": summary[0]["wanted"],
            "currencies": ["Credit"],
        }
    ]
    assert summary[0]["inStock"] + summary[0]["soldOut"] + summary[0]["wanted"] <= 142
    assert payload["forSaleShown"] == f"25 of {summary[0]['inStock']}"
    assert all(row["quantity"] > 0 for row in payload["forSale"])
    quantities = [row["quantity"] for row in payload["forSale"]]
    assert quantities == sorted(quantities, reverse=True)
    assert "store=<store> item=<item>" in payload["next"]


@pytest.mark.asyncio
async def test_the_summary_leads_the_result(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, markdown, _ = await _find_trade(monkeypatch, {"store": "Big Pantry"})

    keys = list(payload)
    assert keys.index("byStore") < keys.index("forSale") < keys.index("wanted")
    assert keys.index("warnings") < keys.index("byStore")
    assert payload["warnings"][0].startswith("store shelf: Owner One's Big Pantry: 142 listings")
    assert markdown.startswith("**Store shelf.** Owner One's Big Pantry: 142 listings")
    for board in ("cheapest", "resale", "marketSummaries", "stores"):
        assert board not in payload


@pytest.mark.asyncio
async def test_a_store_miss_still_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    _, markdown, _ = await _find_trade(monkeypatch, {"store": "qqqq zzzz"})

    assert "no store matched 'qqqq zzzz'" in markdown


def test_the_spa_over_rest_keeps_the_full_shelf(monkeypatch: pytest.MonkeyPatch) -> None:
    from fastapi.testclient import TestClient

    from eco_mcp_app.http_app import create_app

    offers = parse_live_stores(_big_shelf())

    async def _fetch(**kwargs: Any) -> Any:
        return build_logistics(offers, store=kwargs.get("store"))

    monkeypatch.setattr(eco_server, "fetch_logistics", _fetch)
    monkeypatch.setenv("ECO_ADMIN_API_KEY", "k")
    r = TestClient(create_app()).get("/preview/logistics.json?store=Big%20Pantry&limit=0")
    assert r.status_code == 200
    payload = r.json()
    assert "byStore" not in payload
    assert payload["stores"][0]["shelf"]


def _owner_shelves() -> list[dict[str, Any]]:
    """One owner with three stores, and a fourth of someone else (COI-6354)."""

    def shop(name: str, owner: str, lines: int) -> dict[str, Any]:
        return {
            "name": name,
            "owner": owner,
            "currency": "Credit",
            "offers": [_line(f"Thing{i}Item", 0.5, 100 + i) for i in range(lines)],
        }

    return [
        shop("Depot", "Jaxx", 40),
        shop("Store", "Jaxx", 30),
        shop("Store Annex", "Jaxx", 3),
        shop("Other", "Someone", 5),
    ]


@pytest.mark.asyncio
async def test_an_owner_handle_matching_several_stores_names_each_one(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, markdown, _ = await _find_trade(
        monkeypatch, {"store": "Jaxx"}, shelves=_owner_shelves()
    )

    assert payload["storesMatched"] == 3
    assert payload["storeChoices"] == ["Jaxx's Depot", "Jaxx's Store", "Jaxx's Store Annex"]
    first = payload["warnings"][0]
    assert first.startswith("store='Jaxx' matched 3 stores:")
    assert "not any one store's shelf" in first
    assert '"Jaxx\'s Store"' in first
    assert "storeChoices" in payload["next"]
    assert markdown.startswith("**Store shelf.**")
    assert "**3 stores matched.**" in markdown
    # A model passes a tool's own words on to the member, so none addresses a caller.
    lead = next(m for m in markdown.split("\n") if "3 stores matched" in m)
    ours = [first, payload["next"], lead]
    for text in ours:
        assert not re.search(r"\b(call|use|set|ask|try|drop)\b", text, re.IGNORECASE), text
    assert all("store" in row for row in payload["forSale"])


@pytest.mark.asyncio
async def test_a_name_that_is_exactly_one_store_returns_that_stores_whole_shelf(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, _, _ = await _find_trade(monkeypatch, {"store": "Store"}, shelves=_owner_shelves())

    assert payload["storesMatched"] == 1
    assert [row["store"] for row in payload["byStore"]] == ["Jaxx's Store"]
    assert "storeChoices" not in payload
    assert payload["forSaleShown"] == "25 of 30"
    assert "store" not in payload["forSale"][0]
    assert payload["warnings"][-1].startswith("store='Store' is also part of other store names")


@pytest.mark.asyncio
async def test_a_full_store_name_from_the_choices_reads_that_one_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, _, _ = await _find_trade(
        monkeypatch, {"store": "Jaxx's Store"}, shelves=_owner_shelves()
    )

    assert [row["store"] for row in payload["byStore"]] == ["Jaxx's Store"]
    assert payload["storesMatched"] == 1


@pytest.mark.asyncio
async def test_a_lone_match_is_left_as_it_was(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, _, _ = await _find_trade(monkeypatch, {"store": "Corner Shop"})

    assert payload["storesMatched"] == 1
    assert "storeChoices" not in payload
    assert len(payload["warnings"]) == 2
    assert payload["next"].startswith("Lists are the 25 in-stock")


def test_the_spa_over_rest_still_gets_every_matched_store(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from fastapi.testclient import TestClient

    from eco_mcp_app.http_app import create_app

    offers = parse_live_stores(_owner_shelves())

    async def _fetch(**kwargs: Any) -> Any:
        return build_logistics(offers, store=kwargs.get("store"))

    monkeypatch.setattr(eco_server, "fetch_logistics", _fetch)
    monkeypatch.setenv("ECO_ADMIN_API_KEY", "k")
    r = TestClient(create_app()).get("/preview/logistics.json?store=Jaxx&limit=0")
    assert r.status_code == 200
    payload = r.json()
    assert payload["storesMatched"] == 3
    assert len(payload["stores"]) == 3
    assert "storeChoices" not in payload
