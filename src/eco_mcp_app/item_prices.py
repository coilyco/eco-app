"""Every price one item has sold at, as plain numbers (`/preview/item-prices.json`, COI-5743).

The item page lists each sale price with nothing sampled, deduped or capped, and charts
the same numbers. The reply carries no player, store or currency name: a number, and the
cycle it belongs to. Each source is one group, newest cycle first, so the page can label
and filter by cycle.

Two sources feed it. The live ledger is the current cycle, detailed rows only: hourly
rollup rows carry no item or price, so `rollupTrades` says how many merged trades that
leaves out. The history file (`data/eco_trades_prices.json.gz`, built from #eco-trades by
`scripts/trades_prices.py`) holds every sale it saw, the current cycle's too. The ledger
keeps few priced rows per item (older ones fold into rollups), so the file is the fuller
record of the current cycle. A ledger row is listed only when no file row pairs with it
(same price, closest in time within `PAIR_WINDOW_S`), so a sale in both is listed once and
a sale newer than the file still shows.

A server-side trade log (`ECO_TRADE_LOG`, docs/trade-log.md) keeps every sale's price from
now on, since the ledger folds most into unpriced rollups. When that file exists, its rows
are the live cycle from its first sale on, and the history file fills the part before it.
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
from .crafting import _normalize_admin_base, _now_iso, admin_headers
from .items import _fetch_world_clock
from .recipes import _bundled_data_path
from .trades import fetch_parsed_trades

CACHE_TTL_S = float(os.environ.get("ECO_ITEM_PRICES_CACHE_TTL", "60"))
_cache: TTLCache[str, dict[str, Any]] = TTLCache(maxsize=128, ttl=CACHE_TTL_S)

# Unit prices are a currency amount over a count, so float division leaves noise past this.
DECIMALS = 4

# Read-only path to the server's priced trade log (JSON lines, one sale each), set by the operator.
TRADE_LOG_ENV = "ECO_TRADE_LOG"

# The ledger clock and the Discord post time drift apart by up to an hour, as measured.
PAIR_WINDOW_S = 2 * 3600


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


_LOG_CACHE: dict[tuple[str, int, int], tuple[float | None, dict[str, list[list[float]]]]] = {}


def _read_trade_log() -> tuple[float | None, dict[str, list[list[float]]]]:
    """The trade log as (first sale's epoch, {item id: [[epoch, unit price], ...] oldest first}).

    Absent or unreadable, it is (None, {}) and the page behaves as without a log. A line that
    does not parse, or lacks a time, item or price, is skipped, so a half-written last line
    never fails the page."""
    path = (os.environ.get(TRADE_LOG_ENV) or "").strip()
    if not path:
        return None, {}
    try:
        stat = os.stat(path)
    except OSError:
        return None, {}
    key = (path, stat.st_mtime_ns, stat.st_size)
    cached = _LOG_CACHE.get(key)
    if cached is not None:
        return cached
    by_item: dict[str, list[list[float]]] = {}
    first: float | None = None
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                    when, item, price = float(row["t"]), str(row["item"]), float(row["p"])
                except (ValueError, KeyError, TypeError):
                    continue
                by_item.setdefault(item, []).append([when, round(price, DECIMALS)])
                first = when if first is None else min(first, when)
    except OSError:
        return None, {}
    for rows in by_item.values():
        rows.sort(key=lambda r: r[0])
    _LOG_CACHE.clear()
    _LOG_CACHE[key] = (first, by_item)
    return first, by_item


def _cycle_rows(item: str, cycle: str, live_cycle: int | None) -> list[list[float]]:
    """One cycle's priced sales, oldest first. The live cycle's are the trade log's, plus
    the history file's before the log's first sale."""
    rows = _history_rows(item).get(cycle, [])
    if live_cycle is None or cycle != str(live_cycle):
        return rows
    first, log = _read_trade_log()
    if first is None:
        return rows
    return [r for r in rows if r[0] < first] + log.get(item, [])


def _history_rows(item: str) -> dict[str, list[list[float]]]:
    data = _history()
    table = norms.load()
    name = table.key(item) if table else None
    if data is None or name is None:
        return {}
    return data["items"].get(name, {})


def history_groups(item: str, live_cycle: int | None) -> list[dict[str, Any]]:
    """Every cycle's sales of one item in the history file, newest cycle first, newest sale first.

    The live cycle's group is the file's own rows, and `unpaired_ledger` keeps the ledger from
    repeating them. A cycle newer than the live one is skipped."""
    groups = []
    cycles = set(_history_rows(item))
    if live_cycle is not None and item in _read_trade_log()[1]:
        cycles.add(str(live_cycle))
    for cycle in sorted(cycles, key=lambda c: -int(c)):
        number = int(cycle)
        if live_cycle is not None and number > live_cycle:
            continue
        rows = _cycle_rows(item, cycle, live_cycle)
        prices = [r[1] for r in reversed(rows)]
        if prices:
            groups.append(
                {"cycle": number, "source": "history", "tradeCount": len(prices), "prices": prices}
            )
    return groups


def unpaired_ledger(
    sales: list[Any], item: str, live_cycle: int | None, clock_offset: float | None
) -> list[Any]:
    """The ledger rows with no twin among the history file's rows for the live cycle.

    `clock_offset` is epoch seconds at world second 0. Without it only the price pairs."""
    pool = [(r[0], round(r[1], DECIMALS)) for r in _cycle_rows(item, str(live_cycle), live_cycle)]
    kept = []
    for sale in sorted(sales, key=lambda t: t.time_s, reverse=True):
        if sale.unit_price is None:
            kept.append(sale)
            continue
        price = round(sale.unit_price, DECIMALS)
        when = None if clock_offset is None else clock_offset + sale.time_s
        near = [
            (abs(ts - when) if when is not None else 0.0, i)
            for i, (ts, p) in enumerate(pool)
            if p == price and (when is None or abs(ts - when) <= PAIR_WINDOW_S)
        ]
        if near:
            pool.pop(min(near)[1])
        else:
            kept.append(sale)
    return kept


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
    if sales and _cycle_rows(item, str(cycle), cycle):
        offset = await _clock_offset(base_url, api_key, client)
        sales = unpaired_ledger(sales, item, cycle, offset)
    payload = build_payload(
        item,
        [live_group(cycle, sales), *history_groups(item, cycle)],
        fetched_at_iso=_now_iso(),
        rollup_trades=sum(t.event_count for t in fetch.parsed if t.is_rollup),
    )
    if CACHE_TTL_S > 0:
        _cache[key] = payload
    return payload


async def _clock_offset(
    base_url: str | None, api_key: str | None, client: httpx.AsyncClient | None
) -> float | None:
    """Epoch seconds at world second 0, from the world clock, or None without one."""
    http = client or httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))
    try:
        base = _normalize_admin_base(base_url)
        headers = admin_headers(base, api_key)
        clock = await _fetch_world_clock(http, base, headers)
    finally:
        if client is None:
            await http.aclose()
    return None if clock is None else time.time() - clock


def clear_cache() -> None:
    _cache.clear()
    _history.cache_clear()
    _LOG_CACHE.clear()
