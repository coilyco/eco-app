"""find_trade with a store, for a model, leads with per-store totals and stays small (COI-6095).

A 142-line shelf came back at 75 KB. Echo's harness cut it at 16 KB, so the summary never
reached the model and it retried. Fictional stores and owners in the live DTO shape.
"""

from __future__ import annotations

import json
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
    monkeypatch: pytest.MonkeyPatch, arguments: dict[str, Any], *, model: bool = True
) -> tuple[dict[str, Any], str, str]:
    offers = parse_live_stores(_big_shelf())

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
