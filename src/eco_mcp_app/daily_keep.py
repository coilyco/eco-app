"""Save each day of `/daily` before the game server merges its detail (COI-4544).

With `ECO_DAILY_DIR` set, a task in the web app reads the server every ten minutes and
adds each unmerged row to `working/`. A closed day becomes `cycle-C-day-N.json`, which
`daily.with_saved` serves, and a day the server can't answer for is read from the held
rows. docs/daily.md.
"""

from __future__ import annotations

import asyncio
import gzip
import json
import logging
import os
import re
import tempfile
import time
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

import httpx
import sentry_sdk

from . import daily, norms
from .daily import Craft
from .trades import ParsedTradeFetch, _ParsedTrade

# uvicorn's logger, because the app's own loggers print nothing below a warning.
log = logging.getLogger("uvicorn.error")

INTERVAL_S = 600.0
_WORKING = re.compile(r"cycle-(\d+)-day-(\d+)\.json\.gz")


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


def fill_day(
    held: dict[str, Any], day: int, trades: list[_ParsedTrade], crafts: list[Craft]
) -> tuple[list[_ParsedTrade], list[Craft]]:
    """The server's rows, with `day` swapped for held and unmerged rows where together
    they are every event it counts. Otherwise its merged rows stay and mark the gap."""
    start, end = daily.window(day)
    here = [t for t in trades if start <= t.time_s < end]
    rows = union_trades(
        [_ParsedTrade(**t) for t in held["trades"]], [t for t in here if not t.is_rollup]
    )
    if len(rows) >= max(held["tradeTotal"], sum(t.event_count for t in here)):
        trades = [t for t in trades if not start <= t.time_s < end] + rows
    made = [c for c in crafts if start <= c.time_s < end]
    detail = Counter((c.time_s, c.item) for c in made if c.count == 1)
    before: Counter[tuple[float, str]] = Counter((t, item) for t, item in held["crafts"])
    both = before | detail
    if both.total() >= max(held["craftTotal"], sum(c.count for c in made)):
        crafts = [c for c in crafts if not start <= c.time_s < end]
        crafts += [Craft(t, item, 1) for t, item in both.elements()]
    return trades, crafts


def with_held(
    root: Path, cycle: int, days: range, trades: list[_ParsedTrade], crafts: list[Craft]
) -> tuple[list[_ParsedTrade], list[Craft], dict[str, str]]:
    """`fill_day` over `days`, and every name those days hold."""
    names: dict[str, str] = {}
    for day in days:
        held = load(working_path(root, cycle, day))
        trades, crafts = fill_day(held, day, trades, crafts)
        names |= held["names"]
    return trades, crafts, names


async def live_day(
    root: Path,
    day: int,
    today: int,
    info: dict[str, Any],
    fetch: ParsedTradeFetch | None,
    crafts: Sequence[Craft] | None,
) -> dict[str, Any]:
    """The page's payload for a day asked of the server, filled from the volume."""
    cycle = norms.cycle_from_info(info) or (await norms.live_context(None)).cycle
    trades = (fetch.parsed, fetch.name_map) if fetch else None
    if cycle is None:
        return await daily.compose_day(day, today, info, trades, crafts)
    held = await asyncio.to_thread(load, working_path(root, cycle, day))
    rows, made, names = await asyncio.to_thread(
        with_held,
        root,
        cycle,
        range(1, day + 1),
        list(fetch.parsed) if fetch else [],
        list(crafts or []),
    )
    return await daily.compose_day(
        day,
        today,
        info,
        (rows, names | fetch.name_map) if fetch else None,
        None if crafts is None else made,
        craft_floor=held["craftFloor"],
        craft_total=held["craftTotal"],
    )


async def kept_day(
    root: Path,
    cycle: int,
    day: int,
    today: int,
    info: dict[str, Any],
    trades: Sequence[_ParsedTrade],
    names: dict[str, str],
    crafts: Sequence[Craft],
    ctx: norms.LiveContext | None = None,
) -> dict[str, Any]:
    """The page's payload for `day`, folded from its held rows. Earlier days come from
    the server's rows, filled from the volume, so the first-time lists can answer."""
    start, _ = daily.window(day)
    held = load(working_path(root, cycle, day))
    before, made, earlier = with_held(
        root,
        cycle,
        range(1, day),
        [t for t in trades if t.time_s < start],
        [c for c in crafts if c.time_s < start],
    )
    own = [_ParsedTrade(**t) for t in held["trades"]]
    out = await daily.compose_day(
        day,
        today,
        info,
        (before + own, earlier | held["names"] | names),
        made + [Craft(t, i, 1) for t, i in held["crafts"]],
        craft_floor=held["craftFloor"],
        craft_total=held["craftTotal"],
        ctx=ctx,
    )
    out["cycle"] = cycle
    out["wanted"] = held["wanted"]
    if held["tradeTotal"] > len(own):
        out["source"] = "partial"
    return out


def _saved_since(final: Path, working: Path) -> bool:
    """Whether `final` was written after the last row went into `working`."""
    if not final.is_file():
        return False
    return not working.is_file() or final.stat().st_mtime >= working.stat().st_mtime


def _held_days(root: Path) -> list[tuple[int, int, Path]]:
    found = ((_WORKING.fullmatch(p.name), p) for p in (root / "working").glob("cycle-*"))
    return sorted((int(m[1]), int(m[2]), p) for m, p in found if m)


def _all_read(root: Path, cycle: int, days: range) -> tuple[bool, bool]:
    """Whether every one of `days` holds all its trades, and all its crafts."""
    trades = crafts = True
    for day in days:
        path = working_path(root, cycle, day)
        held = load(path)
        read = path.is_file()
        trades &= read and len(held["trades"]) >= held["tradeTotal"]
        crafts &= read and len(held["crafts"]) >= held["craftTotal"]
    return trades, crafts


async def close_cycles(root: Path, before: int | None) -> None:
    """Save the days no server will close: those of cycles older than `before`, or of
    any cycle when it is None because the server stopped. A saved day is left alone."""
    for cycle, day, _ in _held_days(root):
        final = daily.saved_path(cycle, day, root)
        if final.is_file() or (before is not None and cycle >= before):
            continue
        ctx = norms.LiveContext(stage=None, cycle=cycle, stage_known=False)
        payload = await kept_day(root, cycle, day, day + 1, {}, [], {}, [], ctx)
        # No server rows mark what an earlier day is missing, so the lists say so here.
        trades_read, crafts_read = _all_read(root, cycle, range(1, day))
        if not trades_read:
            for key in ("newShops", "newSellers"):
                payload[key] = {"known": False, "count": None, "names": []}
        if not crafts_read and payload["crafted"]:
            payload["crafted"]["firstMade"] = {"known": False, "count": None, "items": []}
        await _save(final, cycle, payload)


async def _save(final: Path, cycle: int, payload: dict[str, Any]) -> None:
    if why := daily.refusal(payload):
        log.warning("daily keep: cycle %s not saved: %s", cycle, why)
        return
    await asyncio.to_thread(_write, final, (json.dumps(payload, indent=2) + "\n").encode())
    log.info("daily keep: saved %s", final)


async def keep_once(root: Path) -> None:
    """One read of the server: add to every open day, save every day that closed."""
    api_key = daily._admin_key()
    fetch = await daily._read("trades", lambda: daily._trades(api_key))
    crafts = await daily._read("crafts", lambda: daily._crafts(api_key))
    try:
        info = await daily._info()
    except (httpx.HTTPError, ValueError) as e:
        log.warning("daily keep: /info unread, nothing kept: %s", e)
        newest = max((p.stat().st_mtime for _, _, p in _held_days(root)), default=None)
        # A whole server day with nothing new and no answer: it stopped, as at a meteor.
        if newest is not None and time.time() - newest >= daily.DAY_S:
            await close_cycles(root, None)
        return
    if named := norms.cycle_from_info(info):
        await close_cycles(root, named)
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
        working = working_path(root, cycle, day)
        held, _ = await asyncio.to_thread(
            update,
            working,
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
        if fetch is None or crafts is None or _saved_since(final, working):
            continue
        payload = await kept_day(
            root, cycle, day, today, info, fetch.parsed, fetch.name_map, crafts
        )
        await _save(final, cycle, payload)


async def keep_forever(root: Path, every: float = INTERVAL_S) -> None:
    log.info("daily keep: saving closed days to %s every %ss", root, every)
    while True:
        try:
            await keep_once(root)
        except Exception as e:  # one bad read must not end the task
            log.exception("daily keep: round failed")
            sentry_sdk.capture_exception(e)
        await asyncio.sleep(every)
