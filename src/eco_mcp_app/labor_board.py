"""`/preview/labor-board.json`: open work orders and what each town is missing (COI-5310).

Reads three routes of the jobs mod in one pass: `/api/v1/labor-board` (unfinished work orders
that still need labour), `/api/v1/towns` (founded settlements with their citizens' specialties)
and `/api/v1/skills` (every player's specialties). The first two are served by
`mods/jobs/docs/labor-board-towns.md`. A skill's `name` is its DisplayName on all three routes,
so an order's need matches a holder by string.

Each source is best effort. One that fails comes back as `available: false` with a warning, so
the page never reads a failed fetch as "no towns" or "no work".
"""

from __future__ import annotations

import hashlib
from typing import Any

import httpx
from cachetools import TTLCache

from .crafting import _normalize_admin_base, _now_iso

# The mod holds /labor-board for 30 s and asks callers to poll at 60 s or slower.
CACHE_TTL_S = 60.0
# Every citizen starts with these, so they say nothing about who can fill a gap.
UNIVERSAL_SKILLS = frozenset({"self improvement", "survivalist"})
# A town's gap lists only the holders worth a message, nearest to useful first.
HOLDERS_SHOWN = 6

_cache: TTLCache[str, dict[str, Any]] = TTLCache(maxsize=16, ttl=CACHE_TTL_S)


def _cache_key(base: str, api_key: str | None) -> str:
    return f"{base}|{hashlib.sha256((api_key or '').encode()).hexdigest()[:12]}"


def _is_universal(skill: str) -> bool:
    return skill.lower().replace(" skill", "").strip() in UNIVERSAL_SKILLS


def _levels(rows: Any) -> dict[str, int]:
    """Specialty name -> level, for the entries that name a skill and hold a level."""
    held: dict[str, int] = {}
    for row in rows or []:
        name, level = row.get("name"), row.get("level")
        if isinstance(name, str) and isinstance(level, int) and level > 0:
            held[name] = max(level, held.get(name, 0))
    return held


def _held(levels: dict[str, int]) -> list[dict[str, Any]]:
    return [{"name": s, "level": lv} for s, lv in sorted(levels.items()) if not _is_universal(s)]


def _order(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "tableId": row.get("tableId"),
        "recipe": row.get("recipe") or "",
        "table": row.get("table") or "",
        "owner": row.get("owner"),
        "laborLeft": row.get("laborLeft") or 0,
        "laborTotal": row.get("laborTotal") or 0,
        "requiredSkills": [
            {"name": s["name"], "level": s.get("level") or 0}
            for s in row.get("requiredSkills") or []
            if isinstance(s.get("name"), str)
        ],
        "location": row.get("location"),
        "nearestTown": row.get("nearestTown"),
    }


def build_payload(
    orders: list[dict[str, Any]] | None,
    towns: list[dict[str, Any]] | None,
    skills: list[dict[str, Any]] | None,
    warnings: list[str],
) -> dict[str, Any]:
    """Fold the three routes into orders, towns with their gaps, and every player's place."""
    town_rows = towns or []
    home: dict[str, str] = {}
    for town in town_rows:
        for citizen in town.get("citizens") or []:
            home.setdefault(str(citizen.get("name")), str(town.get("name")))

    # /skills is the fuller list of who holds what, and a town's own citizens fill in a player
    # it does not list.
    players: dict[str, dict[str, Any]] = {}
    for row in skills or []:
        name = row.get("player")
        if isinstance(name, str):
            players[name] = {
                "name": name,
                "active": "Active" in (row.get("roles") or []),
                "levels": _levels(row.get("specialties")),
            }
    for town in town_rows:
        for citizen in town.get("citizens") or []:
            name = str(citizen.get("name"))
            players.setdefault(
                name, {"name": name, "active": False, "levels": _levels(citizen.get("specialties"))}
            )

    known = {s for p in players.values() for s in p["levels"] if not _is_universal(s)}
    out_towns = []
    for town in town_rows:
        name = str(town.get("name"))
        members = [str(c.get("name")) for c in town.get("citizens") or []]
        held = {s for m in members for s in players.get(m, {}).get("levels", {})}
        gaps = []
        for skill in sorted(known - held):
            holders = sorted(
                (
                    {
                        "name": p["name"],
                        "level": p["levels"][skill],
                        "town": home.get(p["name"]),
                        "active": p["active"],
                    }
                    for p in players.values()
                    if skill in p["levels"] and home.get(p["name"]) != name
                ),
                key=lambda h: (h["town"] is not None, not h["active"], -h["level"], h["name"]),
            )
            gaps.append(
                {
                    "skill": skill,
                    "holders": holders[:HOLDERS_SHOWN],
                    "holderCount": len(holders),
                    "townlessCount": sum(1 for h in holders if h["town"] is None),
                }
            )
        gaps.sort(key=lambda g: (-g["townlessCount"], -g["holderCount"], g["skill"]))
        out_towns.append(
            {
                "name": name,
                "location": town.get("location"),
                "active": bool(town.get("active")),
                "citizenCount": town.get("citizenCount") or len(members),
                "citizens": [
                    {"name": m, "specialties": _held(players.get(m, {}).get("levels", {}))}
                    for m in members
                ],
                "missing": gaps,
            }
        )

    return {
        "view": "labor_board",
        "fetchedAtISO": _now_iso(),
        "warnings": warnings,
        "available": {
            "orders": orders is not None,
            "towns": towns is not None,
            "skills": skills is not None,
        },
        "orders": [_order(o) for o in orders or []],
        "towns": out_towns,
        "players": sorted(
            (
                {
                    "name": p["name"],
                    "town": home.get(p["name"]),
                    "active": p["active"],
                    "specialties": _held(p["levels"]),
                }
                for p in players.values()
            ),
            key=lambda p: p["name"].lower(),
        ),
    }


async def _get_list(
    http: httpx.AsyncClient, url: str, headers: dict[str, str], warnings: list[str]
) -> list[dict[str, Any]] | None:
    label = url.rsplit("/", 1)[-1]
    try:
        resp = await http.get(url, headers=headers)
        resp.raise_for_status()
        body = resp.json()
    except httpx.HTTPStatusError as e:
        warnings.append(f"{label}: HTTP {e.response.status_code}")
        return None
    except (httpx.HTTPError, ValueError) as e:
        warnings.append(f"{label}: {type(e).__name__}: {e}")
        return None
    if not isinstance(body, list):
        warnings.append(f"{label}: expected a list")
        return None
    return [row for row in body if isinstance(row, dict)]


async def fetch_labor_board(
    base_url: str | None = None,
    api_key: str | None = None,
    client: httpx.AsyncClient | None = None,
    cache_ttl_s: float = CACHE_TTL_S,
) -> dict[str, Any]:
    """The board and the town gaps, held for a minute so a refresh never re-walks the world."""
    base = _normalize_admin_base(base_url)
    key = _cache_key(base, api_key)
    if cache_ttl_s > 0 and (cached := _cache.get(key)) is not None:
        return cached
    headers = {"X-API-Key": api_key} if api_key else {}
    warnings: list[str] = []
    http = client or httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0))
    try:
        orders = await _get_list(http, f"{base}/api/v1/labor-board", headers, warnings)
        towns = await _get_list(http, f"{base}/api/v1/towns", headers, warnings)
        skills = await _get_list(http, f"{base}/api/v1/skills", headers, warnings)
    finally:
        if client is None:
            await http.aclose()
    payload = build_payload(orders, towns, skills, warnings)
    if cache_ttl_s > 0 and not warnings:
        _cache[key] = payload
    return payload
