"""Every price one item has sold at, as plain numbers (`/preview/item-prices.json`, COI-5743).

The item page lists each sale price with nothing sampled, deduped or capped, and charts
the same numbers. The reply carries no player, store or currency name: a number, and the
cycle it belongs to. Each source is one group, newest cycle first, so the page can label
and filter by cycle.

Two sources feed it. The live ledger is the current cycle, detailed rows only: hourly
rollup rows carry no item or price, so `rollupTrades` says how many merged trades that
leaves out. The history file (`data/eco_trades_prices.json.gz`, built from #eco-trades by
`scripts/trades_prices.py`) holds every earlier sale. The current cycle's part of it is cut
off where the ledger's detail window begins, so a sale in both is listed once.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import statistics
import time
from functools import cache
from typing import Any

import httpx
from cachetools import TTLCache

from . import norms
from .crafting import _normalize_admin_base, _now_iso
from .items import _fetch_world_clock
from .recipes import _bundled_data_path
from .trades import fetch_parsed_trades

CACHE_TTL_S = float(os.environ.get("ECO_ITEM_PRICES_CACHE_TTL", "60"))
_cache: TTLCache[str, dict[str, Any]] = TTLCache(maxsize=128, ttl=CACHE_TTL_S)

# Unit prices are a currency amount over a count, so float division leaves noise past this.
DECIMALS = 4


def _key(base_url: str, api_key: str | None, item: str) -> str:
    token = hashlib.sha256((api_key or "").encode()).hexdigest()[:12]
    return f"{base_url}|{token}|{item}"


def live_group(cycle: int | None, trades: list[Any]) -> dict[str, Any]:
    """The current cycle's sales of one item, newest first, as the ledger holds them."""
    ordered = sorted(trades, key=lambda t: t.time_s, reverse=True)
    prices = [round(t.unit_price, DECIMALS) for t in ordered if t.unit_price is not None]
    return {
        "cycle": cycle,
        "source": "live",
        "tradeCount": len(ordered),
        "prices": prices,
    }


@cache
def _history() -> dict[str, Any] | None:
    path = _bundled_data_path("eco_trades_prices.json.gz")
    if path is None:
        return None
    return json.loads(gzip.decompress(path.read_bytes()))


def typical_cycle_sales(item: str, live_cycle: int | None) -> int | None:
    """The item's usual sales in one past cycle: the median over the earlier cycles it sold in.

    None when no earlier cycle sold it, or the history file is missing. The item page reads
    it to pick which end of the price list to lead with (COI-5841)."""
    data = _history()
    table = norms.load()
    name = table.key(item) if table else None
    if data is None or name is None or name not in data["items"]:
        return None
    counts = [
        len(rows)
        for cycle, rows in data["items"][name].items()
        if rows and (live_cycle is None or int(cycle) < live_cycle)
    ]
    return round(statistics.median(counts)) if counts else None


def history_groups(
    item: str, live_cycle: int | None, ledger_start_epoch: float | None
) -> list[dict[str, Any]]:
    """Every earlier cycle's sales of one item, newest cycle first, newest sale first.

    The live cycle's own rows count only up to `ledger_start_epoch`, where the ledger's
    detailed rows begin. Without that time they are left out rather than risk a double."""
    data = _history()
    table = norms.load()
    name = table.key(item) if table else None
    if data is None or name is None or name not in data["items"]:
        return []
    groups = []
    for cycle, rows in sorted(data["items"][name].items(), key=lambda kv: -int(kv[0])):
        number = int(cycle)
        if live_cycle is not None and number > live_cycle:
            continue
        if number == live_cycle:
            if ledger_start_epoch is None:
                continue
            rows = [r for r in rows if r[0] < ledger_start_epoch]
        prices = [r[1] for r in reversed(rows)]
        if prices:
            groups.append(
                {"cycle": number, "source": "history", "tradeCount": len(prices), "prices": prices}
            )
    return groups


def build_payload(
    item: str, groups: list[dict[str, Any]], *, fetched_at_iso: str, rollup_trades: int
) -> dict[str, Any]:
    """`groups` run newest cycle first. `total` is every price in them."""
    return {
        "item": item,
        "fetchedAtISO": fetched_at_iso,
        "groups": groups,
        "total": sum(len(g["prices"]) for g in groups),
        "rollupTrades": rollup_trades,
    }


async def fetch_item_prices(
    item: str,
    cycle: int | None,
    base_url: str | None = None,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    key = _key(_normalize_admin_base(base_url), api_key, f"{item}|{cycle}")
    cached = _cache.get(key) if CACHE_TTL_S > 0 else None
    if cached is not None:
        return cached
    fetch = await fetch_parsed_trades(base_url=base_url, api_key=api_key, client=client)
    sales = [t for t in fetch.parsed if not t.is_rollup and t.item == item]
    payload = build_payload(
        item,
        [
            live_group(cycle, sales),
            *history_groups(item, cycle, await _ledger_start(fetch, base_url, api_key, client)),
        ],
        fetched_at_iso=_now_iso(),
        rollup_trades=sum(t.event_count for t in fetch.parsed if t.is_rollup),
    )
    if CACHE_TTL_S > 0:
        _cache[key] = payload
    return payload


async def _ledger_start(
    fetch: Any, base_url: str | None, api_key: str | None, client: httpx.AsyncClient | None
) -> float | None:
    """When the oldest detailed trade happened, in epoch seconds, from the world clock."""
    detailed = [t.time_s for t in fetch.parsed if not t.is_rollup]
    if not detailed:
        return None
    http = client or httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))
    try:
        headers = {"X-API-Key": api_key} if api_key else {}
        clock = await _fetch_world_clock(http, _normalize_admin_base(base_url), headers)
    finally:
        if client is None:
            await http.aclose()
    return None if clock is None else time.time() - clock + min(detailed)


def clear_cache() -> None:
    _cache.clear()
    _history.cache_clear()
