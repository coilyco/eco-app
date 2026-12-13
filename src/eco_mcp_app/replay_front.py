"""The public half of /replay: what anyone may know before signing in (COI-4486).

Cycle, day, player counts and how much the replay holds. Counts and one timestamp
only, never a name or an event, since those sit behind `http_app.ReplayGate`.
"""

from __future__ import annotations

import logging
import time
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse

from .norms import cycle_from_info
from .server import fetch_eco_info

log = logging.getLogger(__name__)

# The page is public, so visitors share one read of the game server and the feed.
TTL_S = 60.0
_cache: tuple[float, dict[str, Any]] | None = None


def _int(info: dict[str, Any], key: str) -> int | None:
    value = info.get(key)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


async def _server() -> dict[str, Any]:
    try:
        info = await fetch_eco_info(None)
    except Exception as error:  # an unreachable server must not take the sign-in down
        log.warning("replay front door: server info unavailable: %s", type(error).__name__)
        info = {}
    return {
        "cycle": cycle_from_info(info),
        "day": _int(info, "DaysRunning"),
        "playersOnline": _int(info, "OnlinePlayers"),
        "playersTotal": _int(info, "TotalPlayers"),
    }


async def _coverage() -> dict[str, Any] | None:
    from eco_replay import main as replay

    try:
        total = (await replay.fetch_stats())["total"]
        newest = await replay.fetch_events(limit=1)
    except replay.ReplayUpstreamUnavailableError:
        return None
    stamp = newest[0].get("unixTime") if newest else None
    return {
        "events": total,
        "latestUnixTime": stamp if isinstance(stamp, int) else None,
        "mockData": replay.using_mock(),
    }


async def route(_: Request) -> JSONResponse:
    """`GET /preview/replay-front.json`."""
    global _cache
    if _cache is None or time.monotonic() - _cache[0] >= TTL_S:
        payload = {**await _server(), "replay": await _coverage()}
        _cache = (time.monotonic(), payload)
    return JSONResponse(_cache[1], headers={"Cache-Control": "no-store"})
