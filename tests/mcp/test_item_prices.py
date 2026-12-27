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
def test_the_history_file_fills_the_live_cycle_and_the_ledger_is_not_repeated(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    # Ledger rows: 1.0 at cycle second 100, 1.0 at 200, 0.6 at 300. The file has 0.6 and one
    # 1.0 close by, two sales the ledger folded into rollups, and a 1.0 a day away from any
    # ledger row. That far one cannot pair, so the second ledger 1.0 stays listed.
    base = time.time() - 305000
    rows = {
        "12": [[1_700_000_000, 0.5], [1_700_000_100, 0.7]],
        "14": [
            [base + 100 + 60, 0.6],
            [base + 200 - 60, 1.0],
            [base + 50, 3.3],
            [base + 60, 3.4],
            [base + 90_000, 1.0],
        ],
        "15": [[base + 999, 8.8]],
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
    # One ledger 1.0 has no twin within the pairing window.
    assert body["groups"][0]["prices"] == [1.0]
    assert sorted(body["groups"][1]["prices"]) == [0.6, 1.0, 1.0, 3.3, 3.4]
    assert body["groups"][2]["prices"] == [0.7, 0.5]
    assert body["total"] == 1 + 5 + 2
    assert 8.8 not in [p for g in body["groups"] for p in g["prices"]]


@respx.mock
def test_without_a_world_clock_ledger_rows_pair_with_the_file_by_price_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        item_prices,
        "_bundled_data_path",
        lambda _name: _history_file(tmp_path, {"14": [[1_700_000_000, 0.6], [1_700_000_001, 1.0]]}),
    )
    item_prices.clear_cache()
    _mock()
    respx.get(INFO_URL).mock(return_value=httpx.Response(500))
    body = (
        TestClient(create_app())
        .get("/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"})
        .json()
    )
    assert body["groups"][0]["prices"] == [1.0]
    assert sorted(body["groups"][1]["prices"]) == [0.6, 1.0]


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


def _trade_log(tmp: Path, lines: list[str]) -> Path:
    path = tmp / "trades.jsonl"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


@respx.mock
def test_the_trade_log_is_the_live_cycle_after_its_first_sale_and_the_file_fills_before(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    base = time.time() - 305000
    monkeypatch.setattr(
        item_prices,
        "_bundled_data_path",
        lambda _name: _history_file(tmp_path, {"14": [[base + 10, 0.4], [base + 5000, 7.7]]}),
    )
    log = _trade_log(
        tmp_path,
        [
            json.dumps({"v": 1, "t": base + 100, "item": "IronBarItem", "p": 0.6, "q": 20}),
            json.dumps({"v": 1, "t": base + 150, "item": "BeetItem", "p": 9.0, "q": 1}),
            "not json",
            json.dumps({"t": base + 160, "item": "IronBarItem"}),
            json.dumps({"v": 1, "t": base + 4000, "item": "IronBarItem", "p": 0.9, "q": 5}),
            '{"v": 1, "t": 1',
        ],
    )
    monkeypatch.setenv(item_prices.TRADE_LOG_ENV, str(log))
    item_prices.clear_cache()
    _mock()
    body = (
        TestClient(create_app())
        .get("/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"})
        .json()
    )
    live, history = body["groups"]
    # The ledger's 0.6 pairs with the log's 0.6 and the two ledger 1.0s have no twin. The
    # history file's 0.4 is before the log began and kept, its 7.7 after, so the log speaks.
    assert history["cycle"] == 14
    assert history["prices"] == [0.9, 0.6, 0.4]
    assert 7.7 not in history["prices"]
    assert sorted(live["prices"]) == [1.0, 1.0]


@respx.mock
def test_a_missing_or_unset_trade_log_changes_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv(item_prices.TRADE_LOG_ENV, str(tmp_path / "absent.jsonl"))
    item_prices.clear_cache()
    _mock()
    body = (
        TestClient(create_app())
        .get("/preview/item-prices.json", params={"server": BASE, "item": "IronBarItem"})
        .json()
    )
    assert [(g["source"], g["cycle"]) for g in body["groups"]] == [("live", 14)]
    assert body["groups"][0]["prices"] == [0.6, 1.0, 1.0]
