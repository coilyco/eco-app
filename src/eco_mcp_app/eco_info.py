"""`/preview/eco-info.json`: the facts DiscordLink's Server Status embed shows, as JSON.

Echo's #eco-info text widget reads this so DiscordLink's embed can retire (COI-5436).
Three sources, each optional: `/info` (clock, meteor, who is online), the civic
endpoints (settlement leaders, elections), and the jobs mod's `/api/v1/status`
(session times, admin flags, active citizens, influence), which mirrors
DiscordLink's own in-process rules. A source that fails
leaves its fields null and adds a warning, so one slow endpoint never blanks
the widget.

The clock matches the game's own: day N starts N-1 days after the world did, and
DiscordLink read "Day 9 00:21" when `TimeSinceStart` was 8 days and 1,269 seconds.
"""

from __future__ import annotations

import asyncio
import os
from collections.abc import Awaitable
from datetime import UTC, datetime
from typing import Any

import httpx

from .server import (
    ADMIN_API_KEY_ENV,
    _build_eco_url,
    _get_admin_token,
    fetch_eco_government,
    fetch_eco_info,
)

SECONDS_PER_DAY = 86400


def _hhmm(seconds: float) -> str:
    """Hours and minutes, hours unbounded, as DiscordLink prints session times."""
    minutes = int(seconds) // 60
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def _to_minute(now: datetime, seconds_left: float) -> int:
    """now + seconds_left on a minute boundary.

    /info reports TimeLeft at fetch time, so the raw sum drifts by the fetch delay on every read
    and Echo would re-edit its post for no change.
    """
    return round((now.timestamp() + seconds_left) / 60) * 60


def _discord_relative(unix: int) -> str:
    return f"<t:{unix}:R>"


def clock(time_since_start: Any) -> dict[str, Any] | None:
    if not isinstance(time_since_start, int | float) or time_since_start < 0:
        return None
    day = int(time_since_start // SECONDS_PER_DAY) + 1
    time = _hhmm(time_since_start % SECONDS_PER_DAY)
    return {"day": day, "time": time, "text": f"Day {day} {time}"}


def meteor(info: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """The impact moment, or None when the world has no meteor coming."""
    left = info.get("TimeLeft")
    if not info.get("HasMeteor") or not isinstance(left, int | float) or left <= 0:
        return None
    unix = _to_minute(now, left)
    return {
        "impactUnix": unix,
        "impactISO": datetime.fromtimestamp(unix, UTC).isoformat(),
        "discord": _discord_relative(unix),
    }


def _label(name: str, is_admin: bool | None) -> str:
    return f"[Admin]{name}" if is_admin else name


def online_players(info: dict[str, Any], status: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Everyone /info lists as online, with the mod's session and admin facts when it has them."""
    by_name = {p.get("name"): p for p in (status or {}).get("players") or [] if p.get("name")}
    rows = []
    for name in sorted(info.get("OnlinePlayersNames") or [], key=str.lower):
        found = by_name.get(name) or {}
        is_admin = found.get("isAdmin")
        session_s = found.get("sessionSeconds")
        session = _hhmm(session_s) if isinstance(session_s, int | float) else None
        label = _label(name, is_admin)
        rows.append(
            {
                "name": name,
                "isAdmin": is_admin,
                "sessionSeconds": session_s,
                "session": session,
                "label": label,
                "line": f"{label} - {session}" if session else label,
            }
        )
    return rows


def _leaders_from_titles(titles: list[dict[str, Any]]) -> dict[str, str]:
    """Settlement name -> its leader title's first occupant, from "<Settlement> <Role>" titles."""
    leaders: dict[str, str] = {}
    for title in titles:
        scope, _, _ = (title.get("Name") or "").rpartition(" ")
        occupants = title.get("OccupantNames") or []
        if scope and occupants and scope not in leaders:
            leaders[scope] = str(occupants[0])
    return leaders


def _settlement_line(row: dict[str, Any]) -> str:
    """Never null, so a template that refuses nulls still renders. Unknown parts are dropped."""
    facts = []
    if row["activeCitizens"] is not None:
        facts.append(f"{row['activeCitizens']} citizens")
    if row["influence"] is not None:
        facts.append(f"{row['influence']} influence")
    parts = [row["name"]]
    if facts:
        parts.append(", ".join(facts))
    if row["leaderLabel"]:
        parts.append(f"leader {row['leaderLabel']}")
    return " - ".join(parts)


def settlements(
    government: dict[str, Any] | None, status: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Active settlements, from the mod when it answers, else named by the civic titles.

    An empty list when neither source answered, because Echo's widget freezes on a null list.
    """
    rows: list[dict[str, Any]] = []
    if status and isinstance(status.get("settlements"), list):
        for s in status["settlements"]:
            if not s.get("name"):
                continue
            # The mod sends the recursive culture total, which DiscordLink labels influence.
            citizens, influence = s.get("activeCitizens"), s.get("culture")
            leader = s.get("leader")
            rows.append(
                {
                    "name": s["name"],
                    "activeCitizens": citizens,
                    "influence": round(influence) if isinstance(influence, int | float) else None,
                    "leader": leader,
                    "leaderLabel": _label(leader, s.get("leaderIsAdmin")) if leader else None,
                }
            )
    elif government is not None:
        for name, leader in _leaders_from_titles(government.get("titles") or []).items():
            rows.append(
                {
                    "name": name,
                    "activeCitizens": None,
                    "influence": None,
                    "leader": leader,
                    "leaderLabel": leader,
                }
            )
    for row in rows:
        row["line"] = _settlement_line(row)
    return rows


def elections(government: dict[str, Any] | None, now: datetime) -> list[dict[str, Any]]:
    """Open elections, an empty list when the civic endpoints did not answer."""
    rows = []
    for e in (government or {}).get("elections") or []:
        left = e.get("TimeLeft")
        ends = _to_minute(now, left) if isinstance(left, int | float) and left > 0 else None
        name = e.get("Name") or e.get("TitleName") or "Election"
        discord = _discord_relative(ends) if ends else None
        rows.append(
            {
                "name": name,
                "endsUnix": ends,
                "discord": discord,
                "line": f"{name} - ends {discord}" if discord else name,
            }
        )
    return rows


def to_payload(
    info: dict[str, Any],
    government: dict[str, Any] | None,
    status: dict[str, Any] | None,
    now: datetime,
    warnings: list[str],
) -> dict[str, Any]:
    online = info.get("OnlinePlayers")
    total = info.get("TotalPlayers")
    return {
        "view": "eco_info",
        "fetchedAtISO": now.isoformat(),
        "playerCount": {
            "online": online,
            "total": total,
            "text": f"{online} Online / {total} Total",
        },
        "clock": clock(info.get("TimeSinceStart")),
        "meteor": meteor(info, now),
        "onlinePlayers": online_players(info, status),
        "settlements": settlements(government, status),
        "elections": elections(government, now),
        "warnings": warnings,
    }


def _why(error: BaseException) -> str:
    return f"{type(error).__name__}: {error}" if str(error) else type(error).__name__


async def _fetch_status(
    server: str | None, transport: httpx.AsyncBaseTransport | None = None
) -> dict[str, Any]:
    # The mod's routes sit behind Eco's web API key, so an anonymous read is a 401.
    key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
    headers = {"X-API-Key": key} if key else {}
    async with httpx.AsyncClient(timeout=5.0, transport=transport) as client:
        r = await client.get(_build_eco_url(server, "/api/v1/status"), headers=headers)
        r.raise_for_status()
        payload: dict[str, Any] = r.json()
        return payload


async def _optional(
    label: str, fetch: Awaitable[dict[str, Any]], warnings: list[str]
) -> dict[str, Any] | None:
    try:
        return await fetch
    except (httpx.HTTPError, ValueError) as e:
        warnings.append(f"{label}: {_why(e)}")
        return None


async def fetch_eco_info_payload(server: str | None = None) -> dict[str, Any]:
    """Raises only when /info itself fails, since without it there is nothing to show."""
    warnings: list[str] = []
    info, government, status = await asyncio.gather(
        fetch_eco_info(server),
        _optional("civics", fetch_eco_government(server), warnings),
        _optional("jobs mod /api/v1/status", _fetch_status(server), warnings),
    )
    return to_payload(info, government, status, datetime.now(UTC), warnings)
