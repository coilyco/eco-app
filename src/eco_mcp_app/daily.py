"""One server day of the cycle: what traded, what got made, what is still wanted (COI-4536).

Day 1 is the first 86,400 seconds of the cycle, cut by the stamp on each exporter row,
so no wall-clock start time is involved. docs/daily.md.
"""

from __future__ import annotations

import json
import logging
import math
import os
import statistics
from collections import Counter, defaultdict
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from cachetools import TTLCache
from starlette.requests import Request
from starlette.responses import JSONResponse

from . import norms
from .crafting import (
    CRAFTED_ACTION_TYPE,
    _corrected_index,
    _normalize_admin_base,
    _stream_csv_rows,
    admin_headers,
    prettify_eco_name,
)
from .logistics import fetch_logistics
from .trades import ParsedTradeFetch, _ParsedTrade, fetch_parsed_trades

log = logging.getLogger(__name__)

DAY_S = 86_400
TOP = 8
MOVES = 6
# One trade is a price tag, not a price.
MOVE_MIN_TRADES = 2
SAVED_DIR = Path("data/daily")
# A directory that outlives the pod. Set, closed days are saved there (daily_keep.py).
VOLUME_ENV = "ECO_DAILY_DIR"
_reads: TTLCache[str, Any] = TTLCache(maxsize=4, ttl=60)


@dataclass(frozen=True)
class Craft:
    time_s: float
    item: str
    count: int


def window(day: int) -> tuple[float, float]:
    return (day - 1) * DAY_S, day * DAY_S


def parse_craft_rows(header: list[str], rows: Sequence[list[str]]) -> list[Craft]:
    col = {name: i for i, name in enumerate(header)}
    out: list[Craft] = []
    for row in rows:
        idx = _corrected_index(header, row)

        def pick(name: str, row: list[str] = row, idx: list[int] = idx) -> str:
            j = col.get(name)
            return row[idx[j]].strip() if j is not None and idx[j] < len(row) else ""

        try:
            time_s, count = float(pick("Time")), float(pick("Count") or "1")
        except ValueError:
            continue
        item = pick("ItemUsed")
        if item and not item.isdigit() and math.isfinite(time_s) and math.isfinite(count):
            out.append(Craft(time_s, item, max(int(count), 1)))
    return out


def _named(item: str) -> dict[str, str]:
    return {"item": item, "pretty": prettify_eco_name(item)}


def fold_trades(
    parsed: Sequence[_ParsedTrade],
    names: dict[str, str],
    day: int,
    typical: Callable[[str], float | None],
) -> dict[str, Any]:
    """The trade half of a day. A merged row counts toward totals and money only."""
    start, end = window(day)
    rows = [t for t in parsed if start <= t.time_s < end]
    detail = [t for t in rows if not t.is_rollup]
    earlier = [t for t in parsed if t.time_s < start]

    money: dict[str, float] = defaultdict(float)
    for t in rows:
        if t.currency and t.currency_amount:
            money[t.currency] += t.currency_amount

    by_item: dict[str, list[float]] = defaultdict(lambda: [0, 0.0])
    for t in detail:
        if t.item:
            by_item[t.item][0] += 1
            by_item[t.item][1] += t.quantity
    top = sorted(by_item.items(), key=lambda kv: (-kv[1][0], -kv[1][1], kv[0]))

    priced = [t for t in detail if t.item and t.currency and (t.unit_price or 0) > 0]
    main = Counter(t.currency for t in priced).most_common(1)
    currency = main[0][0] if main else None
    prices: dict[str, list[float]] = defaultdict(list)
    for t in priced:
        if t.currency == currency:
            prices[t.item].append(float(t.unit_price or 0))
    moves: list[dict[str, Any]] = []
    for item, seen in prices.items():
        usual = typical(item)
        if len(seen) < MOVE_MIN_TRADES or not usual or usual <= 0:
            continue
        price = statistics.median(seen)
        moves.append(
            {
                **_named(item),
                "price": round(price, 4),
                "typical": round(usual, 4),
                "ratio": round(price / usual, 2),
                "trades": len(seen),
            }
        )
    moves = [m for m in moves if m["ratio"] > 0 and m["ratio"] != 1]
    moves.sort(key=lambda m: (-abs(math.log(m["ratio"])), m["item"]))

    def fresh(who: Callable[[_ParsedTrade], str | None]) -> dict[str, Any]:
        """Ids doing something for the first time this cycle, unknowable once
        an earlier row has been merged."""
        known = not any(t.is_rollup for t in earlier)
        before: set[str] = {who(t) or "" for t in earlier}
        here: set[str] = {who(t) or "" for t in detail}
        ids: list[str] = sorted(here - before - {""}, key=lambda c: str(names.get(c, c)).lower())
        found = [names.get(c, f"Citizen #{c}") for c in ids]
        return {
            "known": known,
            "count": len(found) if known else None,
            "names": found[:TOP] if known else [],
        }

    parties = {c for t in detail for c in (t.buyer_id, t.seller_id) if c}
    return {
        "trades": {
            "count": sum(t.event_count for t in rows),
            "rolledUp": sum(t.event_count for t in rows if t.is_rollup),
            "units": round(sum(t.quantity for t in rows)),
            "items": len(by_item),
            "people": len(parties),
            "shops": len({t.shop_owner_id for t in detail if t.shop_owner_id}),
            "volume": [
                {"currency": c, "amount": round(a, 2)}
                for c, a in sorted(money.items(), key=lambda kv: -kv[1])
            ],
        },
        "topItems": [
            {**_named(i), "trades": int(n), "units": round(units)} for i, (n, units) in top[:TOP]
        ],
        "moves": {"currency": currency, "rows": moves[:MOVES]},
        "newShops": fresh(lambda t: t.shop_owner_id),
        "newSellers": fresh(lambda t: t.seller_id),
    }


def move_norm(
    table: norms.Norms,
    ctx: norms.LiveContext,
    move: dict[str, Any],
    currency: str,
    other_money: bool,
) -> dict[str, Any]:
    """The norm a move's price renders with. In another cycle's money it names only
    the typical price the ratio used, so one row never shows two baselines."""
    found = table.lookup(move["item"], move["price"], currency, ctx)
    if not other_money:
        return {**table.context(ctx), **found}
    kept = {k: found[k] for k in ("basis", "n", "cycles", "referencePrice") if k in found}
    return {**kept, "typicalOnly": True}


def fold_crafts(
    crafts: Sequence[Craft],
    day: int,
    floor: dict[str, int] | None = None,
    total: int = 0,
) -> dict[str, Any]:
    """The craft half. A merged row (count above 1) proves one of its item, the
    one whose label it kept, and says nothing about the rest (eco-app#131).
    `floor` and `total` are what a saved day saw of rows it no longer holds."""
    start, end = window(day)
    rows = [c for c in crafts if start <= c.time_s < end]
    made: Counter[str] = Counter(c.item for c in rows) | Counter(floor or {})
    total = max(total, sum(c.count for c in rows))
    first: dict[str, float] = {}
    for c in crafts:
        first[c.item] = min(c.time_s, first.get(c.item, c.time_s))
    for item in floor or {}:
        first.setdefault(item, start)
    new = sorted((i for i in made if first[i] >= start), key=lambda i: (first[i], i))
    known = not any(c.count > 1 and c.time_s < start for c in crafts)
    return {
        "count": total,
        "unattributed": total - sum(made.values()),
        "items": [
            {**_named(i), "count": n}
            for i, n in sorted(made.items(), key=lambda kv: (-kv[1], kv[0]))[:TOP]
        ],
        "firstMade": {
            "known": known,
            "count": len(new) if known else None,
            "items": [_named(i) for i in new[:TOP]] if known else [],
        },
    }


def fold_wanted(gaps: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Open buy orders nobody sells, one row per item across currencies."""
    rows: dict[str, dict[str, Any]] = {}
    for gap in gaps:
        if gap.get("reason") != "no_supply":
            continue
        row = rows.setdefault(gap["item"], {**_named(gap["item"]), "quantity": 0, "buyers": 0})
        row["quantity"] += round(gap.get("demandQty") or 0)
        row["buyers"] = max(row["buyers"], gap.get("buyerCount") or 0)
    ranked = sorted(rows.values(), key=lambda r: (-r["buyers"], -r["quantity"], r["item"]))
    return ranked[:TOP]


def anonymized(payload: dict[str, Any]) -> dict[str, Any]:
    """The day without player names, fit to commit to a public repository."""
    out = dict(payload)
    for key in ("newShops", "newSellers"):
        if out.get(key):
            out[key] = {**out[key], "names": []}
    return out


def saved_path(cycle: int | None, day: int, root: Path = SAVED_DIR) -> Path:
    return root / f"cycle-{cycle}-day-{day}.json"


def refusal(day: dict[str, Any]) -> str | None:
    """Why this day must not be saved, or None. A saved file is served as the whole day."""
    if not day.get("closed"):
        return f"day {day.get('day')} is still under way"
    if day.get("source") != "live":
        return f"day {day.get('day')} is {day.get('source')}, not a full live read"
    if not day.get("trades") or day.get("crafted") is None:
        return "trades or crafting could not be read"
    return None


def volume_dir() -> Path | None:
    raw = os.environ.get(VOLUME_ENV, "").strip()
    return Path(raw) if raw else None


def with_saved(
    live: dict[str, Any], root: Path = SAVED_DIR, volume: Path | None = None
) -> dict[str, Any]:
    """The saved copy of a day the server has merged, else live. With a `volume`,
    any closed day is served saved: crafts merge long before trades do."""
    trades = live.get("trades")
    merged = bool(trades and trades["rolledUp"])
    if not merged and not (volume and live.get("closed")):
        return live
    for where in (volume, root):
        if where is None:
            continue
        path = saved_path(live["cycle"], live["day"], where)
        if not path.is_file():
            continue
        try:
            held = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            log.exception("unreadable saved day %s", path)
        else:
            return {**held, "today": live["today"], "closed": True, "source": "saved"}
    if not merged:
        return live
    assert trades
    detail = trades["count"] - trades["rolledUp"]
    return {**live, "source": "partial" if detail else "aged-out"}


async def _craft_rows(client: httpx.AsyncClient, base: str, headers: dict[str, str]) -> list[Craft]:
    url = f"{base}/api/v1/exporter/actions?actionName={CRAFTED_ACTION_TYPE}"
    header: list[str] | None = None
    rows: list[list[str]] = []
    async for row in _stream_csv_rows(client, url, headers):
        if header is None:
            header = row
        elif row:
            rows.append(row)
    return parse_craft_rows(header, rows) if header else []


def _admin_key() -> str | None:
    from .server import ADMIN_API_KEY_ENV, _get_admin_token

    return os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()


async def _info() -> dict[str, Any]:
    from .server import fetch_eco_info

    return await fetch_eco_info(None)


async def _read(key: str, fetch: Callable[[], Any]) -> Any:
    if key not in _reads:
        _reads[key] = await fetch()
    return _reads[key]


async def _trades(api_key: str | None) -> ParsedTradeFetch | None:
    fetch = await fetch_parsed_trades(api_key=api_key)
    # An action the fetch could not read leaves no rows, which would print as zero.
    return None if "CurrencyTrade" not in fetch.per_type_counts else fetch


async def _crafts(api_key: str | None) -> list[Craft] | None:
    base = _normalize_admin_base(None)
    headers = admin_headers(base, api_key)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0)) as client:
            return await _craft_rows(client, base, headers)
    except httpx.HTTPError as e:
        log.warning("daily: crafts unread: %s", e)
        return None


async def _wanted(api_key: str | None) -> list[dict[str, Any]] | None:
    try:
        report = await fetch_logistics(api_key=api_key, live_only=True)
    except httpx.HTTPError as e:
        log.warning("daily: demand unread: %s", e)
        return None
    return fold_wanted(report.supply_gaps) if report.live else None


class NoSuchDayError(ValueError):
    """A day outside the cycle so far."""


async def build_day(day: int | None) -> dict[str, Any]:
    """`day` of the live cycle, today when None."""
    api_key = _admin_key()
    fetch = await _read("trades", lambda: _trades(api_key))
    try:
        info = await _info()
    except Exception:  # the clock is a convenience, the rows carry their own time
        log.warning("daily: /info unread", exc_info=True)
        info = {}
    running = info.get("DaysRunning")
    if isinstance(running, int):
        today = running + 1
    elif fetch and fetch.parsed:
        today = int(max(t.time_s for t in fetch.parsed) // DAY_S) + 1
    else:
        raise httpx.HTTPError("the game server did not answer")
    day = today if day is None else day
    if not 1 <= day <= today:
        raise NoSuchDayError(f"day {day} is not part of this cycle yet, today is day {today}")

    crafts = await _read("crafts", lambda: _crafts(api_key))
    volume = volume_dir()
    if volume:
        from . import daily_keep  # it imports this module

        out = await daily_keep.live_day(volume, day, today, info, fetch, crafts)
    else:
        trades = (fetch.parsed, fetch.name_map) if fetch else None
        out = await compose_day(day, today, info, trades, crafts)
    # Buy orders are a shelf as it stands now, so only today can say what is wanted.
    if day == today:
        out["wanted"] = await _read("wanted", lambda: _wanted(api_key))
    return with_saved(out, volume=volume)


async def compose_day(
    day: int,
    today: int,
    info: dict[str, Any],
    trades: tuple[Sequence[_ParsedTrade], dict[str, str]] | None,
    crafts: Sequence[Craft] | None,
    *,
    craft_floor: dict[str, int] | None = None,
    craft_total: int = 0,
    ctx: norms.LiveContext | None = None,
) -> dict[str, Any]:
    """The page's payload for `day` from rows already read, without `wanted`. `ctx`
    prices a cycle other than the live one."""
    table = norms.load()
    ctx = ctx or await norms.live_context(None)
    other_money = bool(table and table.basket_index(ctx)[1])

    def typical(item: str) -> float | None:
        if table is None:
            return None
        return table.lookup(item, None, None, ctx).get("referencePrice")

    out: dict[str, Any] = {
        "day": day,
        "today": today,
        "cycle": norms.cycle_from_info(info) or ctx.cycle,
        "closed": day < today,
        "source": "live",
        "fetchedAtISO": datetime.now(UTC).isoformat(),
        "trades": None,
        "topItems": [],
        "moves": {"currency": None, "rows": []},
        "newShops": None,
        "newSellers": None,
        "crafted": None,
        "wanted": None,
        "warnings": [],
    }
    if trades:
        out.update(fold_trades(trades[0], trades[1], day, typical))
    else:
        out["warnings"].append("Trades could not be read from the game server.")
    out["moves"]["typicalIsOtherCycle"] = other_money
    if table:
        for move in out["moves"]["rows"]:
            move["norm"] = move_norm(table, ctx, move, out["moves"]["currency"], other_money)

    if crafts is None:
        out["warnings"].append("Crafting could not be read from the game server.")
    else:
        out["crafted"] = fold_crafts(crafts, day, craft_floor, craft_total)
    return out


async def daily_json(request: Request) -> JSONResponse:
    """`/preview/daily.json?day=N`, the `/daily` page's data."""
    raw = request.query_params.get("day", "").strip()
    if raw and not (raw.isascii() and raw.isdigit() and len(raw) < 5):
        return JSONResponse({"error": "day is a number, such as 1"}, status_code=400)
    try:
        return JSONResponse(await build_day(int(raw) if raw else None))
    except NoSuchDayError as e:
        return JSONResponse({"error": str(e)}, status_code=404)
    except httpx.HTTPError as e:
        return JSONResponse({"error": str(e)}, status_code=502)
