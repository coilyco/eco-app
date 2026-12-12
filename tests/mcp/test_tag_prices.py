"""One read prices a whole tag (COI-4532), matching offers to items exactly."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from eco_mcp_app import norms, tag_prices
from eco_mcp_app.http_app import create_app
from eco_mcp_app.logistics import parse_live_stores


def _line(item: str, price: float, quantity: float = 10, buying: bool = False) -> dict[str, Any]:
    return {"itemTypeName": item, "price": price, "quantity": quantity, "buying": buying}


SHELF = parse_live_stores(
    [
        {
            "name": "Kitchen",
            "owner": "Ann",
            "currency": "Ann Credit",
            "offers": [
                _line("CharredCornItem", 0.2),
                _line("CornItem", 0.9),
                _line("WheatItem", 0.1, quantity=0),
                _line("WheatItem", 0.1, buying=True),
                _line("WheatSeedItem", 0.05),
            ],
        },
        {"name": "Stall", "owner": "Bo", "offers": [_line("CornItem", 0.7, quantity=5)]},
    ]
)


@pytest.fixture(autouse=True)
def shelf(monkeypatch: pytest.MonkeyPatch) -> None:
    async def live(*_: Any) -> tuple[list[Any], list[str], dict[str, Any]]:
        return SHELF, [], {}

    tag_prices._clear_cache()
    monkeypatch.setattr(tag_prices, "_fetch_live_offers", live)


async def _member(item: str) -> dict[str, Any]:
    payload = await tag_prices.fetch_tag_prices("Crop")
    assert payload is not None
    return next(m for m in payload["members"] if m["item"] == item)


async def test_corn_does_not_count_charred_corn() -> None:
    corn = await _member("CornItem")
    assert corn["offer"] == {"price": 0.7, "currency": "", "store": "Bo's Stall"}
    assert corn["quantity"] == 15
    assert corn["stores"] == ["Ann's Kitchen", "Bo's Stall"]


async def test_an_empty_shelf_and_a_buy_order_are_not_on_sale() -> None:
    wheat = await _member("WheatItem")
    assert wheat["offer"] is None
    assert wheat["stores"] == []


def test_capitals_find_the_tag_and_every_member_is_listed() -> None:
    found = tag_prices.members_of("cROP")
    assert found is not None
    name, items = found
    assert name == "Crop"
    assert items["WheatItem"] == "Wheat"
    assert items["BeanSproutItem"] == "Bean Sprout"
    assert tag_prices.members_of("NoSuchTag") is None


def test_the_route_carries_the_usual_price_and_names_an_unknown_tag() -> None:
    client = TestClient(create_app())
    payload = client.get("/preview/tag-prices.json?tag=crop").json()
    assert payload["tag"] == "Crop"
    assert payload["live"] is True
    assert all("norm" in m for m in payload["members"])
    assert norms.unnormed(payload) == []
    assert client.get("/preview/tag-prices.json?tag=NoSuchTag").status_code == 404
    assert client.get("/preview/tag-prices.json").status_code == 400
