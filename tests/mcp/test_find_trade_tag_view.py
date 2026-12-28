"""find_trade's tag view keeps for-sale and wanted apart, and stays small (COI-6095 part 3).

Echo read item=food as a list of everything on shelves. A buy-only item (Heart Of Palm) came
back as for sale, a store's buy price read as a sale price, and the 20 KB result was cut
mid-JSON. The fixture is the live `/api/v1/stores` DTO shape (rich-text names, `buying`,
0-stock lines), with fictional stores and owners.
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


def _line(item_id: str, price: float, qty: float, *, buying: bool = False) -> dict[str, Any]:
    pretty = item_id.removesuffix("Item")
    return {
        "itemTypeName": item_id,
        "item": pretty,
        "price": price,
        "quantity": qty,
        "buying": buying,
    }


SMALL_STORES: list[dict[str, Any]] = [
    {
        "name": "<color=green>Green Acres</color>",
        "owner": "Farmer One",
        "currency": "Credit",
        "offers": [
            _line("BeetItem", 0.1, 400),
            _line("CornItem", 0.12, 0),  # sold out: not for sale
            _line("HeartOfPalmItem", 0.1, 999, buying=True),
            _line("SpoiledFoodItem", 0.01, 50),
        ],
    },
    {
        "name": "Cook House",
        "owner": "Chef Two",
        "currency": "Credit",
        "offers": [
            _line("BakedRoastItem", 9.0, 12),
            _line("YeastItem", 2.06, 40, buying=True),
            _line("GiantCactusFruitItem", 0.1, 100, buying=True),
            _line("PreparedMeatItem", 1.1, 0, buying=True),  # buying 0: not wanted
        ],
    },
]


def _big_stores() -> list[dict[str, Any]]:
    """Every Food member on 17 shelves, sold and bought, the size the live server returned."""
    tag = resolve_tag("food")
    assert tag is not None
    members = tag[1]
    stores = []
    for n in range(17):
        offers = [
            _line(item, 0.1 + (i % 7) * 0.3, 10 + (i * n) % 500, buying=(i + n) % 3 == 0)
            for i, item in enumerate(members)
            if (i + n) % 2 == 0
        ]
        stores.append(
            {
                "name": f"<color=#B72FC1>Stall</color> {n}",
                "owner": f"Owner {n}",
                "currency": "Credit",
                "offers": offers,
            }
        )
    return stores


async def _find_trade(
    monkeypatch: pytest.MonkeyPatch, stores: list[dict[str, Any]], arguments: dict[str, Any]
) -> tuple[dict[str, Any], str, str]:
    offers = parse_live_stores(stores)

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
    result = await handler(
        mt.CallToolRequest(
            method="tools/call",
            params=mt.CallToolRequestParams(name="find_trade", arguments=arguments),
        )
    )
    raw = result.root.content[-1].text
    return json.loads(raw), result.root.content[0].text, raw


@pytest.mark.asyncio
async def test_buy_only_items_are_wanted_never_for_sale(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, markdown, _ = await _find_trade(monkeypatch, SMALL_STORES, {"item": "food"})

    for_sale = {row["item"] for row in payload["forSale"]}
    wanted = {row["item"] for row in payload["wanted"]}
    assert for_sale == {"Beet", "BakedRoast"}
    assert wanted == {"HeartOfPalm", "Yeast", "GiantCactusFruit"}
    assert not for_sale & wanted
    assert {row["side"] for row in payload["forSale"]} == {"for sale"}
    assert {row["side"] for row in payload["wanted"]} == {"store buying"}
    assert payload["itemFilter"]["forSale"] == {"items": 2, "stores": 2}
    assert payload["itemFilter"]["wanted"] == {"items": 3, "stores": 2}
    assert "SpoiledFood" not in json.dumps(payload)
    lead = payload["warnings"][0]
    assert "For sale now: 2 items at 2 stores." in lead
    assert "Wanted (stores buying, not selling): 3 items at 2 stores." in lead
    assert "price is what the store pays, not a sale price" in markdown


@pytest.mark.asyncio
async def test_a_store_buy_price_never_sits_in_a_sale_list(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, _, _ = await _find_trade(monkeypatch, SMALL_STORES, {"item": "food"})

    yeast = next(row for row in payload["wanted"] if row["item"] == "Yeast")
    assert yeast["price"] == 2.06
    assert yeast["side"] == "store buying"
    for board in ("cheapest", "resale", "arbitrage", "supplyGaps", "marketSummaries"):
        assert board not in payload


@pytest.mark.asyncio
async def test_food_result_stays_under_the_byte_budget(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, markdown, raw = await _find_trade(monkeypatch, _big_stores(), {"item": "food"})

    assert payload["itemFilter"]["forSale"]["items"] > 100
    assert len(raw.encode()) + len(markdown.encode()) < TAG_VIEW_BUDGET_BYTES
    item_filter = payload["itemFilter"]
    assert sum(item_filter["forSaleByKind"].values()) == item_filter["forSale"]["items"]
    assert "item=<one item name>" in payload["next"]


@pytest.mark.asyncio
async def test_an_exact_item_keeps_full_rows(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, _, _ = await _find_trade(monkeypatch, SMALL_STORES, {"item": "Beet"})

    assert "itemFilter" not in payload
    assert [row["itemPretty"] for row in payload["marketSummaries"]] == ["Beet"]


TWO_SHELVES: list[dict[str, Any]] = [
    {
        "name": "<color=#B72FC1>Surf<color=Blue>Turf</color></color>",
        "owner": "Owner A",
        "currency": "Credit",
        "offers": [_line("ScrapMeatItem", 0.11, 50)],
    },
    {
        "name": "Big Larder",
        "owner": "Owner B",
        "currency": "Credit",
        "offers": [_line("ScrapMeatItem", 0.15, 1330)],
    },
]


@pytest.mark.asyncio
async def test_a_row_names_the_cheapest_stores_own_stock_beside_the_total(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, markdown, _ = await _find_trade(monkeypatch, TWO_SHELVES, {"item": "food"})

    row = payload["forSale"][0]
    assert row["item"] == "ScrapMeat"
    assert row["atStore"] == "Owner A's SurfTurf"
    assert row["atStoreQuantity"] == 50
    assert row["totalQuantity"] == 1380
    assert row["stores"] == 2
    assert "quantity" not in row
    assert "which has 50. 1,380 in stock across 2 store(s)" in markdown


@pytest.mark.asyncio
async def test_every_store_carries_its_own_distinct_item_count(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payload, markdown, _ = await _find_trade(monkeypatch, SMALL_STORES, {"item": "food"})

    by_store = {row["store"]: row for row in payload["byStore"]}
    assert by_store["Farmer One's Green Acres"] == {
        "store": "Farmer One's Green Acres",
        "forSaleItems": 1,
        "wantedItems": 1,
    }
    assert by_store["Chef Two's Cook House"]["forSaleItems"] == 1
    assert by_store["Chef Two's Cook House"]["wantedItems"] == 2
    assert "Most items for sale:" in payload["warnings"][0]
    assert "**Distinct items per store** (for sale, wanted):" in markdown


SEED_AND_STEW: list[dict[str, Any]] = [
    {
        "name": "Mixed Stall",
        "owner": "Owner C",
        "currency": "Credit",
        "offers": [
            _line("BeetItem", 0.1, 10),
            _line("FlaxSeedItem", 0.02, 3000),
            _line("AmanitaMushroomsItem", 0.5, 20),
            _line("CampfireStewItem", 1.2, 5),
        ],
    },
]


@pytest.mark.asyncio
async def test_food_means_edible_by_calories(monkeypatch: pytest.MonkeyPatch) -> None:
    payload, _, _ = await _find_trade(monkeypatch, SEED_AND_STEW, {"item": "food"})

    assert {row["item"] for row in payload["forSale"]} == {"Beet", "CampfireStew"}
    edible = payload["itemFilter"]["edible"]
    assert edible["droppedZeroCalories"] > 0
    assert edible["droppedNegativeCalories"] >= 1
    assert edible["addedUntagged"] >= 1
    assert payload["warnings"][0].startswith("item filter: item='food' read as edible items")


@pytest.mark.asyncio
async def test_the_installed_mods_calories_win_over_vanilla(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    from eco_mcp_app import recipes

    override = tmp_path / "UserCode" / "AutoGen" / "Food" / "FlaxSeed.override.cs"
    override.parent.mkdir(parents=True)
    override.write_text(
        "public partial class FlaxSeedItem : FoodItem\n{\n"
        "    public override float Calories => 200;\n}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ECO_MODS_DIR", str(tmp_path))
    recipes._clear_cache()
    try:
        payload, _, _ = await _find_trade(monkeypatch, SEED_AND_STEW, {"item": "food"})
    finally:
        recipes._clear_cache()

    assert {row["item"] for row in payload["forSale"]} == {"Beet", "FlaxSeed", "CampfireStew"}
