"""Recent trades outweigh old ones in the reference price (COI-5330).

Fixture trades only, no ledger and no player names. Ten basket items trade at 2.0
live against a past level of 1.0, so the live cycle's basketIndex is 2.0.
"""

from __future__ import annotations

from typing import Any

import pytest

from eco_mcp_app import norms

BASKET = [f"Basket {i}" for i in range(norms.LIVE_INDEX_MIN_ITEMS)]
COIN = "77"  # the live currency's id, as the ledger carries it
NAMES = {COIN: "Coins"}
# Captured at import, before the autouse fixture in conftest pins it.
REAL_LIVE_CONTEXT = norms.live_context


def _s(n: int, median: float) -> dict[str, float]:
    return {"n": n, "median": median, "p25": median, "p75": median}


def _table(lumber_cycles: dict[str, float] | None = None) -> norms.Norms:
    """Cycles 12 to 14 at basketIndex 1.0. Lumber's per-cycle medians are given."""
    lumber_cycles = lumber_cycles or {"14": 1.0}
    cycles = [{"cycle": c, "primaryCurrency": f"C{c}", "basketIndex": 1.0} for c in (12, 13, 14)]
    items: dict[str, Any] = {
        name: {"cycles": {"14": {"byCurrency": {"C14": _s(20, 1.0)}, "stages": {}}}}
        for name in BASKET
    }
    items["Lumber"] = {
        "cycles": {
            c: {"byCurrency": {f"C{c}": _s(20, m)}, "stages": {}} for c, m in lumber_cycles.items()
        }
    }
    for entry in items.values():
        entry["crossCycle"] = {}
    data = {"source": {"basket": BASKET}, "cycles": cycles, "items": items}
    return norms.Norms(data, {"LumberItem": "Lumber"})


def _basket_trades(day: float = 30.0) -> list[norms.LiveTrade]:
    return [
        norms.LiveTrade(name, 2.0, COIN, day)
        for name in BASKET
        for _ in range(norms.BASKET_MIN_OBS)
    ]


def _ctx(table: norms.Norms, trades: list[norms.LiveTrade]) -> norms.LiveContext:
    market = table.live_market(trades, NAMES)
    return norms.LiveContext(stage=None, cycle=16, currency_names=NAMES, market=market)


def test_recent_trades_outweigh_more_numerous_old_ones() -> None:
    table = _table()
    # Ten trades on day 2 at the old price, three on day 30 at triple it.
    old = [norms.LiveTrade("LumberItem", 2.0, COIN, 2.0) for _ in range(10)]
    new = [norms.LiveTrade("LumberItem", 6.0, COIN, 30.0) for _ in range(3)]
    ctx = _ctx(table, _basket_trades() + old + new)
    assert ctx.market is not None and ctx.market.index == 2.0

    n = table.lookup("Lumber", None, None, ctx)
    # Unweighted, 10 of 13 trades sit at 2.0. Weighted, each old trade is four half-lives
    # back (28 days / 7), so the three recent ones carry the median.
    assert n["live"]["median"] == 6.0
    old_weight = 10 * 0.5 ** (28 / norms.LIVE_HALF_LIFE_DAYS)
    weight = 3 + old_weight
    assert n["live"]["weight"] == round(weight, 2)
    share = weight / (weight + norms.PRIOR_WEIGHT)
    # Live 3.0 basket units, history 1.0, then back into Coins at the live index of 2.0.
    assert n["referencePrice"] == pytest.approx((share * 3.0 + (1 - share) * 1.0) * 2.0, abs=1e-4)

    # The same trades with no recency weighting would price the old level.
    flat = [norms.LiveTrade("LumberItem", 2.0, COIN, 30.0) for _ in range(10)] + new
    flat_n = table.lookup("Lumber", None, None, _ctx(table, _basket_trades() + flat))
    assert flat_n["live"]["median"] == 2.0
    assert n["referencePrice"] > flat_n["referencePrice"]


def test_thin_live_data_leaves_past_cycles_in_charge() -> None:
    table = _table()
    one = [norms.LiveTrade("LumberItem", 20.0, COIN, 30.0)]
    n = table.lookup("Lumber", None, None, _ctx(table, _basket_trades() + one))
    # One trade at 10x history moves the price, but history still holds most of it.
    assert n["live"]["share"] < 0.2
    assert n["referencePrice"] < 0.5 * 20.0


def test_no_live_index_until_enough_basket_items_trade() -> None:
    table = _table()
    few = _basket_trades()[: norms.BASKET_MIN_OBS * 3]
    trades = few + [norms.LiveTrade("LumberItem", 6.0, COIN, 30.0) for _ in range(5)]
    ctx = _ctx(table, trades)
    assert ctx.market is not None and ctx.market.index is None
    n = table.lookup("Lumber", None, None, ctx)
    # Typical-cycle credits, from history alone, as on day 0 (COI-4517).
    assert "live" not in n and n["referencePrice"] == 1.0
    assert table.context(ctx)["referenceBasis"] == "typical-cycle"


def test_newer_past_cycles_outweigh_older_ones() -> None:
    ctx = norms.LiveContext(stage=None, cycle=14)
    # Cycle 12 at 1.0 and cycle 14 at 3.0: a flat median of the two is 2.0, and
    # recency gives the newer cycle the larger weight, so it carries the median.
    two = _table({"12": 1.0, "14": 3.0})
    assert two.lookup("Lumber", None, None, ctx)["referencePrice"] == 3.0
    # Two older cycles agreeing still outweigh one newer one, so history is not
    # just the latest cycle.
    three = _table({"12": 1.0, "13": 1.0, "14": 3.0})
    assert three.lookup("Lumber", None, None, ctx)["referencePrice"] == 1.0


def test_live_prices_quote_in_the_live_currency_with_a_multiple() -> None:
    table = _table()
    lumber = [norms.LiveTrade("LumberItem", 4.0, COIN, 30.0) for _ in range(20)]
    ctx = _ctx(table, _basket_trades() + lumber)
    assert table.reference_currency(ctx) == "Coins"
    n = table.lookup("Lumber", 8.0, COIN, ctx)
    assert "multiple" in n
    assert (n["median"], n["currency"], n["cycle"], n["currencyN"]) == (4.0, "Coins", 16, 20)
    context = table.context(ctx)
    assert context["referenceBasis"] == "cycle" and context["live"]["currency"] == "Coins"


async def test_live_context_builds_the_market_from_the_ledger(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    table = _table()
    monkeypatch.setattr(norms, "load", lambda: table)
    rollup = norms.LiveTrade("LumberItem", None, COIN, 30.0)

    async def info(_: str | None) -> dict[str, Any]:
        return {"Description": "Eco | Cycle 16"}

    async def ledger(_: str | None) -> list[norms.LiveTrade]:
        return [*_basket_trades(), rollup]

    async def names(_: str | None) -> dict[str, str]:
        return NAMES

    norms._live_cache.clear()
    ctx = await REAL_LIVE_CONTEXT(
        None, fetch_info=info, fetch_items=ledger, fetch_currency_names=names
    )
    norms._live_cache.clear()
    assert ctx.market is not None and ctx.market.index == 2.0
    # The rollup row sets nothing: it has no single price.
    assert "Lumber" not in ctx.market.prices
