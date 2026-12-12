"""Save each day of `/daily` before the game server merges its detail (COI-4544).

With `ECO_DAILY_DIR` set, a task in the web app reads the server every ten minutes and
adds each unmerged row to `working/`. A closed day becomes `cycle-C-day-N.json`, which
`daily.with_saved` serves. docs/daily.md.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import tempfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import sentry_sdk

from . import daily, norms
from .daily import Craft
from .trades import ParsedTradeFetch, _ParsedTrade

# uvicorn's logger, because the app's own loggers print nothing below a warning.
log = logging.getLogger("uvicorn.error")

INTERVAL_S = 600.0


def working_path(root: Path, cycle: int, day: int) -> Path:
    return root / "working" / f"cycle-{cycle}-day-{day}.json.gz"


def _empty() -> dict[str, Any]:
    return {
        "trades": [],
        "tradeTotal": 0,
        "names": {},
        "crafts": [],
        "craftFloor": {},
        "craftTotal": 0,
        "wanted": None,
    }


def _write(path: Path, data: bytes) -> None:
    """Whole file or nothing, and two pods writing never share a temp name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, suffix=".tmp") as tmp:
        tmp.write(data)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name, path)


def load(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return _empty()
    try:
        return {**_empty(), **json.loads(gzip.decompress(path.read_bytes()))}
    except (OSError, EOFError, ValueError):
        # Set aside, never overwritten: it may be the only copy of merged rows.
        log.exception("daily keep: unreadable %s, set aside", path)
        os.replace(path, path.with_name(path.name + ".bad"))
        return _empty()


def _identity(t: _ParsedTrade) -> tuple[Any, ...]:
    """What makes a row the same row next read. Currency is left out because its
    name comes from a second read that can fail."""
    return (
        t.trade_type,
        t.time_s,
        t.buyer_id,
        t.seller_id,
        t.shop_owner_id,
        t.item,
        t.quantity,
        t.currency_amount,
    )


def union_trades(held: Sequence[_ParsedTrade], seen: Sequence[_ParsedTrade]) -> list[_ParsedTrade]:
    """Every row in either, and twice only where one read showed it twice."""
    rows: dict[tuple[Any, ...], list[_ParsedTrade]] = defaultdict(list)
    for t in held:
        rows[_identity(t)].append(t)
    new: dict[tuple[Any, ...], list[_ParsedTrade]] = defaultdict(list)
    for t in seen:
        new[_identity(t)].append(t)
    for key, fresh in new.items():
        old = rows[key]
        for i, t in enumerate(fresh[: len(old)]):
            if t.currency.isdigit() and not old[i].currency.isdigit():
                fresh[i] = replace(t, currency=old[i].currency)
        rows[key] = fresh + old[len(fresh) :]
    return sorted((t for group in rows.values() for t in group), key=lambda t: t.time_s)


def absorb(
    held: dict[str, Any],
    day: int,
    fetch: ParsedTradeFetch | None,
    crafts: Sequence[Craft] | None,
    wanted: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """`held` plus what this read adds to `day`. Nothing held is ever removed."""
    start, end = daily.window(day)
    out = dict(held)
    if fetch is not None:
        rows = [t for t in fetch.parsed if start <= t.time_s < end]
        kept = union_trades(
            [_ParsedTrade(**t) for t in held["trades"]], [t for t in rows if not t.is_rollup]
        )
        out["trades"] = [asdict(t) for t in kept]
        out["tradeTotal"] = max(held["tradeTotal"], sum(t.event_count for t in rows))
        parties = {c for t in kept for c in (t.buyer_id, t.seller_id, t.shop_owner_id) if c}
        names = {**held["names"], **fetch.name_map}
        out["names"] = {c: names[c] for c in sorted(parties) if c in names}
    if crafts is not None:
        made = [c for c in crafts if start <= c.time_s < end]
        detail = Counter((c.time_s, c.item) for c in made if c.count == 1)
        before: Counter[tuple[float, str]] = Counter((t, item) for t, item in held["crafts"])
        union = before | detail
        out["crafts"] = sorted([t, item] for t, item in union.elements())
        # A merged row still proves one of the item it names.
        floor = Counter(held["craftFloor"]) | Counter(c.item for c in made)
        out["craftFloor"] = dict(sorted(floor.items()))
        out["craftTotal"] = max(held["craftTotal"], sum(c.count for c in made))
    if wanted is not None:
        out["wanted"] = wanted
    return out


def update(
    path: Path,
    day: int,
    fetch: ParsedTradeFetch | None,
    crafts: Sequence[Craft] | None,
    wanted: list[dict[str, Any]] | None,
) -> tuple[dict[str, Any], bool]:
    """Add one read to the day's working file, and whether that changed it."""
    held = load(path)
    new = absorb(held, day, fetch, crafts, wanted)
    if new != held:
        _write(path, gzip.compress(json.dumps(new).encode()))
    return new, new != held


async def kept_day(
    held: dict[str, Any],
    day: int,
    today: int,
    info: dict[str, Any],
    fetch: ParsedTradeFetch,
    crafts: Sequence[Craft],
) -> dict[str, Any]:
    """The page's payload for `day`, folded from the held rows. Rows before the day
    stay live, so the first-time lists know what they knew on the page."""
    start, _ = daily.window(day)
    trades = [_ParsedTrade(**t) for t in held["trades"]]
    out = await daily.compose_day(
        day,
        today,
        info,
        ([t for t in fetch.parsed if t.time_s < start] + trades, held["names"] | fetch.name_map),
        [c for c in crafts if c.time_s < start] + [Craft(t, i, 1) for t, i in held["crafts"]],
        craft_floor=held["craftFloor"],
        craft_total=held["craftTotal"],
    )
    out["wanted"] = held["wanted"]
    if held["tradeTotal"] > len(trades):
        out["source"] = "partial"
    return out


async def keep_once(root: Path) -> None:
    """One read of the server: add to every open day, save every day that closed."""
    api_key = daily._admin_key()
    fetch = await daily._read("trades", lambda: daily._trades(api_key))
    crafts = await daily._read("crafts", lambda: daily._crafts(api_key))
    info = await daily._info()
    running = info.get("DaysRunning")
    # Only the server's own day count may close a day.
    if not isinstance(running, int):
        log.warning("daily keep: /info names no DaysRunning, nothing kept")
        return
    today = running + 1
    cycle = norms.cycle_from_info(info) or (await norms.live_context(None)).cycle
    if cycle is None:
        log.warning("daily keep: no cycle number, nothing kept")
        return
    wanted = await daily._read("wanted", lambda: daily._wanted(api_key))

    for day in range(1, today + 1):
        final = daily.saved_path(cycle, day, root)
        if day < today - 1 and final.is_file():
            continue
        held, changed = await asyncio.to_thread(
            update,
            working_path(root, cycle, day),
            day,
            fetch,
            crafts,
            wanted if day == today else None,
        )
        if day == today:
            log.info(
                "daily keep: cycle %s day %s holds %s of %s trades, %s of %s crafts",
                cycle,
                day,
                len(held["trades"]),
                held["tradeTotal"],
                len(held["crafts"]),
                held["craftTotal"],
            )
            continue
        if fetch is None or crafts is None or (not changed and final.is_file()):
            continue
        payload = await kept_day(held, day, today, info, fetch, crafts)
        if why := daily.refusal(payload):
            log.warning("daily keep: cycle %s not saved: %s", cycle, why)
            continue
        await asyncio.to_thread(_write, final, (json.dumps(payload, indent=2) + "\n").encode())
        log.info("daily keep: saved %s", final)


async def keep_forever(root: Path, every: float = INTERVAL_S) -> None:
    log.info("daily keep: saving closed days to %s every %ss", root, every)
    while True:
        try:
            await keep_once(root)
        except Exception as e:  # one bad read must not end the task
            log.exception("daily keep: round failed")
            sentry_sdk.capture_exception(e)
        await asyncio.sleep(every)
