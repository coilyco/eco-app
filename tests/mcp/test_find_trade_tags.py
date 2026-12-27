"""find_trade reads an item word that names an Eco tag as that tag's members (COI-6095).

item=food used to match names containing "food", so it returned Spoiled Food, Food Scrap and
Food Sign, and a model told players no edible food was for sale while stores stocked it.
"""

from __future__ import annotations

import json
from typing import Any

import mcp.types as mt
import pytest

from eco_mcp_app import server as eco_server
from eco_mcp_app.logistics import ShelfOffer, build_logistics
from eco_mcp_app.recipes import resolve_tag
from eco_mcp_app.server import build_server


def _offer(store: str, item: str, display: str, price: float) -> ShelfOffer:
    return ShelfOffer(
        store_key=store,
        store_label=store,
        owner="",
        item=item,
        item_display=display,
        currency="Credit",
        side="sell",
        price=price,
        quantity=10.0,
        source="live",
    )


OFFERS = [
    _offer("Pantry", "SpoiledFoodItem", "Spoiled Food", 0.1),
    _offer("Pantry", "FoodScrapItem", "Food Scrap", 0.1),
    _offer("Signs", "FoodSignItem", "Food Sign", 5.0),
    _offer("Farm", "BeetItem", "Beet", 1.0),
    _offer("Bakery", "BreadItem", "Bread", 4.0),
    _offer("Bakery", "BakedRoastItem", "Baked Roast", 9.0),
    _offer("Smithy", "IronBarItem", "Iron Bar", 3.0),
]


async def _find_trade(
    monkeypatch: pytest.MonkeyPatch, arguments: dict[str, Any]
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    seen: dict[str, Any] = {}

    async def _fetch(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return build_logistics(
            OFFERS,
            item=kwargs.get("item"),
            item_ids=kwargs.get("item_ids"),
            store=kwargs.get("store"),
            currency=kwargs.get("currency"),
        )

    monkeypatch.setattr(eco_server, "fetch_logistics", _fetch)
    handler = build_server().request_handlers[mt.CallToolRequest]
    result = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(name="find_trade", arguments=arguments),
        )
    )
    return json.loads(result.root.content[-1].text), result.root.content[0].text, seen


def _items(payload: dict[str, Any]) -> set[str]:
    return {row["itemPretty"] for row in payload["marketSummaries"]}


def test_food_resolves_to_eco_food_tag_without_spoiled_food() -> None:
    tag = resolve_tag("food")
    assert tag is not None
    name, members = tag
    assert name == "Food"
    assert {"BeetItem", "BreadItem", "BakedRoastItem"} <= set(members)
    assert "SpoiledFoodItem" not in members
    assert resolve_tag("Raw Food") is not None
    assert resolve_tag("vegetables") == resolve_tag("Vegetable")
    assert resolve_tag("xyzzy") is None


@pytest.mark.asyncio
async def test_item_food_returns_edible_items_and_says_it_read_the_tag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, markdown, seen = await _find_trade(monkeypatch, {"item": "food"})

    assert {row["item"] for row in payload["forSale"]} == {"Beet", "Bread", "Baked Roast"}
    assert seen["item_ids"] and "SpoiledFoodItem" not in seen["item_ids"]
    item_filter = payload["itemFilter"]
    assert item_filter["matchedBy"] == "tag"
    assert item_filter["tag"] == "Food"
    assert item_filter["forSale"] == {"items": 3, "stores": 2}
    assert "_ids" not in item_filter
    assert payload["warnings"][0].startswith("item filter: item='food' read as the Eco tag Food")
    assert "read as the Eco tag Food" in markdown


@pytest.mark.asyncio
async def test_an_exact_item_name_is_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, _, seen = await _find_trade(monkeypatch, {"item": "Beet"})

    assert seen["item_ids"] is None
    assert "itemFilter" not in payload
    assert _items(payload) == {"Beet"}


@pytest.mark.asyncio
async def test_an_unknown_word_matches_names_and_says_so(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, _, seen = await _find_trade(monkeypatch, {"item": "iro"})

    assert seen["item_ids"] is None
    assert _items(payload) == {"Iron Bar"}
    assert payload["itemFilter"]["matchedBy"] == "name"
    assert "no Eco tag is named 'iro'" in payload["warnings"][0]


@pytest.mark.asyncio
async def test_the_frontend_call_without_item_is_unchanged(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, _, seen = await _find_trade(monkeypatch, {})

    assert seen["item_ids"] is None
    assert "itemFilter" not in payload
    assert not any(w.startswith("item filter:") for w in payload.get("warnings", []))
    assert seen["item"] is None
