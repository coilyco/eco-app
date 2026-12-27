"""`/preview/item-prices.json`: every sale price of one item, as numbers only (COI-5743)."""

from __future__ import annotations

import gzip
import json
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx
from fastapi.testclient import TestClient

from eco_mcp_app import item_prices, norms
from eco_mcp_app import trades as trades_mod
from eco_mcp_app.http_app import create_app

BASE = "http://eco.example.com:3001"
CURRENCY_URL = f"{BASE}/api/v1/exporter/actions?actionName=CurrencyTrade"
BARTER_URL = f"{BASE}/api/v1/exporter/actions?actionName=BarterTrade"
CITIZENS_URL = f"{BASE}/api/v1/citizens"
INFO_URL = f"{BASE}/info"

_HEADER = (
    "BankAccount,Currency,CurrencyAmount,NumberOfItems,BoughtOrSold,ShopOwner,"
    "Buyer,Seller,WorldObjectItem,ItemUsed,Citizen,ActionLocation,Count,Time\n"
)


def _row(amount: float, qty: int, item: str, time_s: int, count: int = 1) -> str:
    return (
        f'"acct",PersonalCredit,{amount},{qty},33,129312,130409,129312,StoreItem,'
        f'{item},129312,"1,2,3",{count},{time_s}\n'
    )


# Three iron sales in one price repeated twice (kept, never deduped), one beet sale, and an
# hourly rollup that must not become a price.
_CURRENCY_CSV = (
    _HEADER
    + _row(20.0, 20, "IronBarItem", 100)
    + _row(24.0, 40, "IronBarItem", 300)
    + _row(20.0, 20, "IronBarItem", 200)
    + _row(20.0, 2, "BeetItem", 150)
    + _row(900.0, 90, "IronBarItem", 400, count=4)
)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    with tempfile.TemporaryDirectory() as tmp:
        monkeypatch.setenv("ECO_CACHE_DIR", tmp)
        # No history unless a test supplies one, so the shipped file never leaks into these cases.
        monkeypatch.setattr(item_prices, "_bundled_data_path", lambda _name: None)
        trades_mod._trades_cache.clear()
        item_prices.clear_cache()
        yield
        trades_mod._trades_cache.clear()
        item_prices.clear_cache()


def _mock(currency_csv: str = _CURRENCY_CSV) -> None:
    respx.get(CURRENCY_URL).mock(return_value=httpx.Response(200, text=currency_csv))
    respx.get(BARTER_URL).mock(
        return_value=httpx.Response(200, text="Buyer,Seller,ItemUsed,NumberOfItems,Count,Time\n")
    )
    respx.get(CITIZENS_URL).mock(
        return_value=httpx.Response(200, json=[{"id": 129312, "name": "someplayer"}])
    )
    respx.get(INFO_URL).mock(return_value=httpx.Response(200, json={"TimeSinceStart": 305000}))


@respx.mock
def test_every_sale_price_is_listed_newest_first_with_nothing_deduped() -> None:
    _mock()
    r = TestClient(create_app()).get(
        "/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"}
    )
    assert r.status_code == 200
    body = r.json()
    (group,) = body["groups"]
    assert group["source"] == "live"
    assert group["cycle"] == 14  # pinned by tests/conftest.py
    assert group["prices"] == [0.6, 1.0, 1.0]
    assert group["tradeCount"] == 3
    assert body["total"] == 3
    # The rollup is counted as left out, never priced.
    assert body["rollupTrades"] == 4


@respx.mock
def test_the_reply_carries_no_player_store_or_currency_name() -> None:
    _mock()
    r = TestClient(create_app()).get(
        "/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"}
    )
    for word in ("someplayer", "PersonalCredit", "StoreItem", "Citizen #"):
        assert word not in r.text


@respx.mock
def test_an_unsold_item_has_an_empty_group_not_an_error() -> None:
    _mock()
    r = TestClient(create_app()).get(
        "/preview/item-prices.json", params={"server": BASE, "item": "NopeItem"}
    )
    assert r.status_code == 200
    assert r.json()["groups"][0]["prices"] == []
    assert r.json()["total"] == 0


def test_an_item_is_required() -> None:
    assert TestClient(create_app()).get("/preview/item-prices.json").status_code == 400


def test_the_live_cycle_comes_from_the_norms_context(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fixed(server: str | None, **_: object) -> norms.LiveContext:
        return norms.LiveContext(stage=None, cycle=16, home=True)

    monkeypatch.setattr(norms, "live_context", fixed)
    with respx.mock:
        _mock()
        body = (
            TestClient(create_app())
            .get("/preview/item-prices.json", params={"server": BASE, "item": "BeetItem"})
            .json()
        )
    assert body["groups"][0]["cycle"] == 16
    assert body["groups"][0]["prices"] == [10.0]


def _history_file(tmp: Path, rows: dict[str, list[list[float]]]) -> Path:
    path = tmp / "eco_trades_prices.json.gz"
    path.write_bytes(gzip.compress(json.dumps({"items": {"Iron Bar": rows}}).encode()))
    return path


@respx.mock
def test_earlier_cycles_join_the_live_ones_and_the_live_cycle_is_listed_once(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # The ledger's oldest detailed trade is at cycle second 100, so a history sale before
    # that (cycle 14 is the live cycle in tests) is kept and one after it is the ledger's.
    window_start = time.time() - 305000 + 100
    rows = {
        "12": [[1_700_000_000, 0.5], [1_700_000_100, 0.7]],
        "14": [[window_start - 50, 0.9], [window_start + 50, 9.9]],
        "15": [[window_start + 999, 8.8]],
    }
    monkeypatch.setattr(
        item_prices, "_bundled_data_path", lambda _name: _history_file(tmp_path, rows)
    )
    item_prices.clear_cache()
    _mock()
    body = (
        TestClient(create_app())
        .get("/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"})
        .json()
    )
    assert [(g["source"], g["cycle"]) for g in body["groups"]] == [
        ("live", 14),
        ("history", 14),
        ("history", 12),
    ]
    assert body["groups"][1]["prices"] == [0.9]
    assert body["groups"][2]["prices"] == [0.7, 0.5]
    assert body["total"] == 3 + 1 + 2
    assert 9.9 not in [p for g in body["groups"] for p in g["prices"]]


@respx.mock
def test_without_a_world_clock_the_live_cycles_history_is_left_out(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        item_prices,
        "_bundled_data_path",
        lambda _name: _history_file(tmp_path, {"14": [[1_700_000_000, 0.9]], "12": [[1, 0.5]]}),
    )
    item_prices.clear_cache()
    _mock()
    respx.get(INFO_URL).mock(return_value=httpx.Response(500))
    body = (
        TestClient(create_app())
        .get("/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"})
        .json()
    )
    assert [(g["source"], g["cycle"]) for g in body["groups"]] == [("live", 14), ("history", 12)]


def test_typical_cycle_sales_is_the_median_of_earlier_cycles(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows = {
        "10": [[1, 0.5]] * 4,
        "11": [[1, 0.5]] * 60,
        "12": [[1, 0.5]] * 10,
        "13": [[1, 0.5]] * 500,  # the live cycle never counts toward its own typical
    }
    monkeypatch.setattr(
        item_prices, "_bundled_data_path", lambda _name: _history_file(tmp_path, rows)
    )
    item_prices.clear_cache()
    assert item_prices.typical_cycle_sales("IronBarItem", 13) == 10
    assert item_prices.typical_cycle_sales("IronBarItem", None) == 35
    assert item_prices.typical_cycle_sales("NopeItem", 13) is None


@respx.mock
def test_the_item_pivot_carries_the_typical_cycle_sales(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    rows = {"10": [[1, 0.5]] * 3, "11": [[1, 0.5]] * 5, "12": [[1, 0.5]] * 9}
    monkeypatch.setattr(
        item_prices, "_bundled_data_path", lambda _name: _history_file(tmp_path, rows)
    )
    item_prices.clear_cache()
    _mock()
    for url in (
        f"{BASE}/api/v1/exporter/actions?actionName={a}"
        for a in ("ItemCraftedAction", "HarvestOrHunt", "ChopTree", "DigOrMine")
    ):
        respx.get(url).mock(return_value=httpx.Response(200, text=""))
    respx.get(f"{BASE}/api/v1/stores").mock(return_value=httpx.Response(404))
    pivot = (
        TestClient(create_app())
        .get("/preview/item.json", params={"server": BASE, "item": "IronBarItem"})
        .json()
    )
    assert pivot["typicalCycleSales"] == 5
