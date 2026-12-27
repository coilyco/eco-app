"""Every price one item has sold at, as plain numbers (`/preview/item-prices.json`, COI-5743).

The item page lists each sale price with nothing sampled, deduped or capped, and charts
the same numbers. The reply carries no player, store or currency name: a number, and the
cycle it belongs to. Each source is one group, newest cycle first, so the page can label
and filter by cycle.

The live ledger is the current cycle. Hourly rollup rows carry no item or price, so they
never enter a group, and `rollupTrades` says how many merged trades that leaves out.
"""

from __future__ import annotations

import hashlib
import os
from typing import Any

import httpx
from cachetools import TTLCache

from .crafting import _normalize_admin_base, _now_iso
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
        [live_group(cycle, sales)],
        fetched_at_iso=_now_iso(),
        rollup_trades=sum(t.event_count for t in fetch.parsed if t.is_rollup),
    )
    if CACHE_TTL_S > 0:
        _cache[key] = payload
    return payload


def clear_cache() -> None:
    _cache.clear()
