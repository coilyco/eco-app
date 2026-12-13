"""Saving `/daily` days before the server merges them (COI-4544)."""

from __future__ import annotations

import asyncio
import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx
import pytest
from starlette.testclient import TestClient

from eco_mcp_app import daily, daily_keep, http_app, norms
from eco_mcp_app.daily import Craft
from eco_mcp_app.trades import ParsedTradeFetch, _ParsedTrade


def trade(
    time_s: float, item: str, *, count: int = 1, currency: str = "Ann Credit", seller: str = "1"
) -> _ParsedTrade:
    return _ParsedTrade(
        trade_type="CurrencyTrade",
        time_s=time_s,
        day=time_s / daily.DAY_S,
        buyer_id="2",
        seller_id=seller,
        shop_owner_id=seller,
        item=item,
        quantity=10,
        currency=currency,
        currency_amount=10.0 * count,
        unit_price=1.0,
        store="Store",
        location="1,2,3",
        direction="Buying",
        event_count=count,
        is_rollup=count > 1,
    )


class World:
    """The game server as the keeper reads it."""

    def __init__(self) -> None:
        self.trades: Sequence[_ParsedTrade] | None = []
        self.crafts: list[Craft] | None = []
        self.days_running = 0
        self.cycle = 16
        self.stopped = False
        self.wanted: list[dict[str, Any]] | None = []

    def read(self, root: Path) -> None:
        daily._reads.clear()
        asyncio.run(daily_keep.keep_once(root))

    def page(self, day: int) -> dict[str, Any]:
        daily._reads.clear()
        return asyncio.run(daily.build_day(day))


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> World:
    it = World()

    async def trades(api_key: str | None) -> ParsedTradeFetch | None:
        if it.trades is None:
            return None
        names = {"1": "Ann", "2": "Ben", "3": "Cy"}
        return ParsedTradeFetch("x", list(it.trades), names, {"CurrencyTrade": len(it.trades)})

    async def crafts(api_key: str | None) -> list[Craft] | None:
        return it.crafts

    async def info() -> dict[str, Any]:
        if it.stopped:
            raise httpx.ConnectError("no server")
        return {"DaysRunning": it.days_running, "Description": f"Eco | Cycle {it.cycle} | x"}

    async def wanted(api_key: str | None) -> list[dict[str, Any]] | None:
        return it.wanted

    async def context(server: str | None) -> norms.LiveContext:
        return norms.LiveContext(cycle=16, stage=None, currency_names={}, notes=())

    monkeypatch.setattr(daily, "_trades", trades)
    monkeypatch.setattr(daily, "_crafts", crafts)
    monkeypatch.setattr(daily, "_info", info)
    monkeypatch.setattr(daily, "_wanted", wanted)
    monkeypatch.setattr(daily, "_admin_key", lambda: None)
    monkeypatch.setattr(norms, "load", lambda: None)
    monkeypatch.setattr(norms, "live_context", context)
    monkeypatch.setenv(daily.VOLUME_ENV, str(tmp_path))
    daily._reads.clear()
    return it


def saved(root: Path, day: int = 1) -> dict[str, Any]:
    return json.loads(daily.saved_path(16, day, root).read_text(encoding="utf-8"))


def test_a_closed_day_keeps_every_row_the_server_later_merged(world: World, tmp_path: Path) -> None:
    world.trades = [trade(10, "HewnLogItem"), trade(20, "BoardItem")]
    world.crafts = [Craft(10, "AdobeItem", 1), Craft(11, "AdobeItem", 1)]
    world.wanted = [{"item": "RopeItem", "pretty": "Rope", "quantity": 1, "buyers": 1}]
    world.read(tmp_path)
    assert not daily.saved_path(16, 1, tmp_path).exists()

    # The first two crafts merge into one row, and two new ones arrive.
    world.crafts = [Craft(11, "AdobeItem", 2), Craft(50, "AdobeItem", 1), Craft(51, "RopeItem", 1)]
    world.wanted = []
    world.read(tmp_path)

    # The day closes after its trades have merged too.
    world.days_running = 1
    world.trades = [trade(20, "HewnLogItem", count=2)]
    world.crafts = [Craft(51, "AdobeItem", 4)]
    world.read(tmp_path)

    day = saved(tmp_path)
    assert (day["closed"], day["source"], day["trades"]["count"]) == (True, "live", 2)
    assert [r["item"] for r in day["topItems"]] == ["BoardItem", "HewnLogItem"]
    assert day["newShops"]["names"] == ["Ann"]
    assert [(r["item"], r["count"]) for r in day["crafted"]["items"]] == [
        ("AdobeItem", 3),
        ("RopeItem", 1),
    ]
    assert (day["crafted"]["count"], day["crafted"]["unattributed"]) == (4, 0)
    assert [r["item"] for r in day["wanted"]] == []

    page = world.page(1)
    assert (page["source"], page["today"]) == ("saved", 2)
    assert page["topItems"] == day["topItems"]


def test_a_closed_day_is_served_saved_while_its_trades_are_still_whole(
    world: World, tmp_path: Path
) -> None:
    world.trades = [trade(10, "HewnLogItem")]
    world.crafts = [Craft(10, "AdobeItem", 1)]
    world.read(tmp_path)
    world.days_running = 1
    world.crafts = [Craft(10, "BoardItem", 9)]
    world.read(tmp_path)
    page = world.page(1)
    assert page["source"] == "saved"
    assert [r["item"] for r in page["crafted"]["items"]] == ["AdobeItem", "BoardItem"]


def test_today_is_never_served_from_the_volume(world: World, tmp_path: Path) -> None:
    world.trades = [trade(10, "HewnLogItem")]
    world.read(tmp_path)
    assert world.page(1)["source"] == "live"


def test_a_day_merged_before_it_was_ever_read_is_not_saved(world: World, tmp_path: Path) -> None:
    world.days_running = 1
    world.trades = [trade(10, "HewnLogItem", count=40), trade(20, "BoardItem")]
    world.read(tmp_path)
    assert not daily.saved_path(16, 1, tmp_path).exists()


def test_an_unread_day_waits_for_the_next_round(world: World, tmp_path: Path) -> None:
    world.trades = [trade(10, "HewnLogItem")]
    world.read(tmp_path)
    world.days_running = 1
    world.crafts = None
    world.read(tmp_path)
    assert not daily.saved_path(16, 1, tmp_path).exists()
    world.crafts = []
    world.read(tmp_path)
    assert saved(tmp_path)["trades"]["count"] == 1


def test_a_row_seen_twice_is_one_row_and_keeps_its_currency_name() -> None:
    named = trade(10, "HewnLogItem")
    unnamed = trade(10, "HewnLogItem", currency="42")
    assert [t.currency for t in daily_keep.union_trades([named], [unnamed])] == ["Ann Credit"]
    # Two identical trades in one read are two trades.
    assert len(daily_keep.union_trades([named], [unnamed, unnamed])) == 2


def test_an_unreadable_working_file_is_set_aside(tmp_path: Path) -> None:
    path = daily_keep.working_path(tmp_path, 16, 1)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"not gzip")
    assert daily_keep.load(path)["trades"] == []
    assert path.with_name(path.name + ".bad").read_bytes() == b"not gzip"


@pytest.mark.parametrize("set_volume", [True, False])
def test_the_app_runs_the_keeper_only_with_a_volume(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, set_volume: bool
) -> None:
    started: list[Path] = []

    async def keeper(root: Path) -> None:
        started.append(root)
        await asyncio.sleep(3600)

    monkeypatch.setattr(http_app, "keep_forever", keeper)
    monkeypatch.delenv(daily.VOLUME_ENV, raising=False)
    if set_volume:
        monkeypatch.setenv(daily.VOLUME_ENV, str(tmp_path))
    with TestClient(http_app.create_app()) as client:
        assert client.get("/healthz").status_code == 200
    assert started == ([tmp_path] if set_volume else [])


DAY = daily.DAY_S


def first_made(page: dict[str, Any]) -> list[str] | None:
    found = page["crafted"]["firstMade"]
    return [r["item"] for r in found["items"]] if found["known"] else None


def sellers(page: dict[str, Any]) -> list[str] | None:
    return page["newSellers"]["names"] if page["newSellers"]["known"] else None


def two_days(world: World, tmp_path: Path) -> None:
    """Day 1 read whole, then merged by the server while day 2 runs."""
    world.trades = [trade(10, "HewnLogItem"), trade(20, "BoardItem")]
    world.crafts = [Craft(10, "AdobeItem", 1), Craft(11, "AdobeItem", 1)]
    world.read(tmp_path)
    world.days_running = 1
    world.read(tmp_path)
    world.trades = [
        trade(20, "HewnLogItem", count=2),
        trade(DAY + 1, "HewnLogItem"),
        trade(DAY + 2, "RopeItem", seller="3"),
    ]
    world.crafts = [
        Craft(11, "AdobeItem", 2),
        Craft(DAY + 1, "RopeItem", 1),
        Craft(DAY + 2, "AdobeItem", 1),
    ]


def test_day_two_reads_its_first_time_lists_from_the_held_day_one(
    world: World, tmp_path: Path
) -> None:
    two_days(world, tmp_path)
    page = world.page(2)
    assert (page["source"], page["trades"]["count"]) == ("live", 2)
    assert (sellers(page), first_made(page)) == (["Cy"], ["RopeItem"])

    world.read(tmp_path)
    world.days_running = 2
    world.read(tmp_path)
    day = saved(tmp_path, 2)
    assert (sellers(day), first_made(day)) == (["Cy"], ["RopeItem"])


def test_today_stays_whole_after_the_server_merges_part_of_it(world: World, tmp_path: Path) -> None:
    world.trades = [trade(10, "HewnLogItem"), trade(20, "BoardItem")]
    world.crafts = [Craft(10, "AdobeItem", 1), Craft(11, "RopeItem", 1)]
    world.read(tmp_path)
    world.trades = [trade(20, "HewnLogItem", count=2), trade(30, "RopeItem")]
    world.crafts = [Craft(11, "AdobeItem", 2)]
    page = world.page(1)
    assert (page["source"], page["trades"]["count"], page["trades"]["rolledUp"]) == ("live", 3, 0)
    assert [r["item"] for r in page["topItems"]] == ["BoardItem", "HewnLogItem", "RopeItem"]
    assert first_made(page) == ["AdobeItem", "RopeItem"]


def test_a_day_read_short_leaves_the_next_days_lists_untold(world: World, tmp_path: Path) -> None:
    world.trades = [trade(10, "HewnLogItem", count=40), trade(20, "BoardItem")]
    world.crafts = [Craft(10, "AdobeItem", 40)]
    world.days_running = 1
    world.read(tmp_path)
    world.trades = [*world.trades, trade(DAY + 1, "RopeItem", seller="3")]
    world.crafts = [*world.crafts, Craft(DAY + 1, "RopeItem", 1)]
    page = world.page(2)
    assert (sellers(page), first_made(page)) == (None, None)


def test_the_last_day_is_saved_once_the_server_names_a_later_cycle(
    world: World, tmp_path: Path
) -> None:
    two_days(world, tmp_path)
    world.read(tmp_path)
    assert not daily.saved_path(16, 2, tmp_path).exists()

    world.cycle, world.days_running, world.trades, world.crafts = 17, 0, [], []
    world.read(tmp_path)
    day = saved(tmp_path, 2)
    assert (day["cycle"], day["closed"], day["source"], day["trades"]["count"]) == (
        16,
        True,
        "live",
        2,
    )
    assert (sellers(day), first_made(day)) == (["Cy"], ["RopeItem"])


def test_a_later_cycle_says_untold_when_an_earlier_day_was_never_read(
    world: World, tmp_path: Path
) -> None:
    world.days_running = 1
    world.trades, world.crafts = [trade(DAY + 1, "RopeItem")], [Craft(DAY + 1, "RopeItem", 1)]
    world.read(tmp_path)
    world.cycle, world.days_running, world.trades, world.crafts = 17, 0, [], []
    world.read(tmp_path)
    day = saved(tmp_path, 2)
    assert (sellers(day), first_made(day)) == (None, None)


def age(root: Path, seconds: float) -> None:
    for path in (root / "working").iterdir():
        then = path.stat().st_mtime - seconds
        os.utime(path, (then, then))


def test_a_stopped_servers_last_day_is_saved_after_a_quiet_day(
    world: World, tmp_path: Path
) -> None:
    world.trades = [trade(10, "HewnLogItem")]
    world.read(tmp_path)
    world.stopped, world.trades, world.crafts = True, None, None
    age(tmp_path, DAY - 60)
    world.read(tmp_path)
    assert not daily.saved_path(16, 1, tmp_path).exists()
    age(tmp_path, 120)
    world.read(tmp_path)
    assert saved(tmp_path)["trades"]["count"] == 1


def test_a_day_saved_during_an_outage_is_saved_again_with_what_came_after(
    world: World, tmp_path: Path
) -> None:
    world.trades = [trade(10, "HewnLogItem")]
    world.read(tmp_path)
    world.stopped = True
    age(tmp_path, DAY + 60)
    world.read(tmp_path)
    age(tmp_path, 60)
    then = daily.saved_path(16, 1, tmp_path).stat().st_mtime - 60
    os.utime(daily.saved_path(16, 1, tmp_path), (then, then))

    world.stopped, world.trades = False, [trade(10, "HewnLogItem"), trade(20, "BoardItem")]
    world.read(tmp_path)
    world.days_running = 1
    world.read(tmp_path)
    assert saved(tmp_path)["trades"]["count"] == 2
