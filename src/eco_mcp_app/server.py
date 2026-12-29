"""MCP server for public Eco game servers."""

from __future__ import annotations

import asyncio
import base64
import json
import os
import re
from datetime import UTC, datetime
from importlib.resources import files
from typing import Any
from urllib.parse import quote, urlparse, urlunparse

import httpx
from cachetools import TTLCache
from mcp.server.lowlevel import NotificationOptions, Server
from mcp.server.lowlevel.helper_types import ReadResourceContents
from mcp.server.models import InitializationOptions
from mcp.server.stdio import stdio_server
from mcp.types import (
    CallToolResult,
    Icon,
    Resource,
    TextContent,
    Tool,
)
from pydantic import AnyUrl

from . import climate as climate_mod
from . import commodity_benchmark as benchmark_mod
from . import currency as currency_mod
from . import ecoregion as ecoregion_mod
from . import market as market_mod
from . import norms as norms_mod
from . import species as species_mod
from . import vocab as vocab_mod
from . import wave1_routes, wave2_routes, wave3_routes, wave4_routes
from .caveats import reorder_result
from .civics import civics_markdown, fetch_civics
from .crafting import CraftingAtlas, atlas_markdown, fetch_atlas
from .dual_routes import DualRouteRegistry
from .ledger_freshness import WorldClock, apply_freshness, read_world_clock
from .ledger_window import parse_window
from .logistics import fetch_logistics, fetch_store_names, logistics_markdown, resolved_item_id
from .mods import read_mods
from .progression import fetch_history, history_markdown
from .public_routes import STORES_MAX_JSON_BYTES, STORES_NESTED_LIMIT, STORES_ROW_LIMIT
from .reply_templates import with_reply_templates
from .store_match import missing_reply, norm_store, strip_rich_text
from .store_owner import live_roster, narrow_to_roster, owner_reply
from .stores import directory_markdown, fetch_directory
from .tech_progression import build_tech_progression, tech_progression_markdown
from .telemetry import instrument_mcp_server
from .trade_history import fetch_trade_history
from .trades import fetch_ledger, ledger_markdown
from .transport import MODEL_CALL
from .world import fetch_world, world_markdown
from .worldgen import read_world_generator

DEFAULT_ECO_INFO_URL = os.environ.get("ECO_INFO_URL", "http://eco.coilysiren.me:3001/info")
DEFAULT_ECO_PORT = int(os.environ.get("ECO_INFO_PORT", "3001"))
# Derived from DEFAULT_ECO_INFO_URL so overriding ECO_INFO_URL redirects every endpoint.
DEFAULT_ECO_BASE_URL = DEFAULT_ECO_INFO_URL.rsplit("/info", 1)[0]

# Admin endpoints (exporter/*) need an API key. None: tools still run but get 401s,
# surfaced as per-action warnings on the card.
ADMIN_API_KEY_ENV = "ECO_ADMIN_API_KEY"


def normalize_server_url(server: str | None) -> str:
    """Turn a user-supplied server string into a full /info URL.

    Accepts any of: a full URL (`http://host:3001/info`), host-only
    (`eco.example.com`, `192.168.1.5`), or host:port (`10.0.0.5:4001`).
    Most public Eco servers advertise as bare IPs, so we don't require a
    scheme — we assume http and the default Eco port when missing.
    """
    if not server:
        return DEFAULT_ECO_INFO_URL
    s = server.strip()
    if not s:
        return DEFAULT_ECO_INFO_URL
    if "://" not in s:
        s = f"http://{s}"
    parsed = urlparse(s)
    host = parsed.hostname or ""
    port = parsed.port or DEFAULT_ECO_PORT
    path = parsed.path if parsed.path and parsed.path != "/" else "/info"
    return urlunparse((parsed.scheme or "http", f"{host}:{port}", path, "", "", ""))


# 30s cache: each miss fans out to a third-party Eco server, so a reloading tab could DoS a small
# one. Key is the normalized URL, so `host` and `host:3001/info` share an entry.
_INFO_CACHE_TTL_S = float(os.environ.get("ECO_INFO_CACHE_TTL", "30"))
_info_cache: TTLCache[str, dict[str, Any]] = TTLCache(maxsize=128, ttl=_INFO_CACHE_TTL_S)


async def fetch_eco_info(server: str | None = None) -> dict[str, Any]:
    """Hit the Eco server /info endpoint. Raises on non-200. 30s memoized."""
    url = normalize_server_url(server)
    cached = _info_cache.get(url)
    if cached is not None:
        return dict(cached)
    async with httpx.AsyncClient(timeout=5.0) as client:
        r = await client.get(url)
        r.raise_for_status()
        data: dict[str, Any] = r.json()
        data["_sourceUrl"] = url
        _info_cache[url] = dict(data)
        return data


# ---------------------------------------------------------------------------
# Government org-chart tool
# ---------------------------------------------------------------------------
#
# Eco law descriptions carry TextMeshPro markup. Strip the tag families seen on the live server and
# keep the text. The post-name class is `[\s=]` because Eco emits `<style="Header">` /
# `<color=#FFF>` with no whitespace.
_LAW_MARKUP = re.compile(
    r"</?(?:link|icon|color|style|b|i|u|s|size|sprite|mark|lowercase|uppercase"
    r"|smallcaps|linktext|foldout|title)(?:[\s=][^>]*)?/?>",
    re.IGNORECASE,
)


def strip_law_markup(s: str | None) -> str:
    """Remove Eco rich-text tags from a law description."""
    if not s:
        return ""
    return _LAW_MARKUP.sub("", s).strip()


# Keys are our attribute names, values the exact `Property` labels /api/v1/elections/titles emits.
# A relabel upstream renders None and the layout still holds.
_TITLE_ROW_KEYS = {
    "election_process": "Election Process",
    "eligible_candidates": "Eligible Candidates",
    "successor": "Successor",
    "who_can_remove": "Who Can Remove From Office",
    "term_days": "Term Limit Days",
}


def _build_eco_url(base: str | None, path: str) -> str:
    """Compose an endpoint URL from a user-supplied server (or the default)."""
    if not base:
        return f"{DEFAULT_ECO_BASE_URL}{path}"
    normalized = normalize_server_url(base)
    parsed = urlparse(normalized)
    return urlunparse((parsed.scheme, parsed.netloc, path, "", "", ""))


async def _get_json(client: httpx.AsyncClient, url: str) -> Any:
    r = await client.get(url)
    r.raise_for_status()
    return r.json()


async def fetch_eco_government(server: str | None = None) -> dict[str, Any]:
    """Hit the three civic endpoints in parallel and return raw JSON.

    Returns a dict with keys `titles`, `elections`, `laws`, each the parsed
    JSON body. `elections` may be `[]` (verified empty on Day 3 of the
    current cycle) and callers must handle that. Raises on the first
    non-200 / connect error encountered.
    """
    titles_url = _build_eco_url(server, "/api/v1/elections/titles")
    elections_url = _build_eco_url(server, "/api/v1/elections")
    laws_url = _build_eco_url(server, "/api/v1/laws?byStates=Active")
    async with httpx.AsyncClient(timeout=8.0) as client:
        titles = await _get_json(client, titles_url)
        elections = await _get_json(client, elections_url)
        laws = await _get_json(client, laws_url)
    return {
        "titles": titles,
        "elections": elections,
        "laws": laws,
        "_sourceUrl": titles_url,
    }


def _row_value(table: list[list[str]], label: str) -> str | None:
    """Pull the value cell from a `[property, description, value]` row."""
    for row in table:
        if row and len(row) >= 3 and row[0] == label:
            return row[2]
    return None


def _extract_settlements(titles: list[dict[str, Any]]) -> list[str]:
    """List the distinct settlement/federation names the titles cover.

    Title names are shaped like `"<Scope> Mayor"` / `"<Scope> Governor"` /
    `"<Scope> Sheriff"`, so the scope is the name minus its trailing role
    word. Players name their own titles, so the last token is stripped
    unconditionally rather than matched against a role allowlist.

    Order follows first appearance in the payload, which keeps the caption
    stable across calls.
    """
    names: list[str] = []
    for title in titles:
        raw = title.get("Name", "") or ""
        parts = raw.rsplit(" ", 1)
        scope = parts[0] if len(parts) == 2 and parts[1] else raw
        if scope and scope not in names:
            names.append(scope)
    return names


def _government_scope(settlements: list[str]) -> str:
    """Name what the payload actually covers (#238).

    This used to read the first title's settlement, so a server-wide answer
    covering five settlements was captioned as one of them — a consumer would
    reasonably filter or headline the whole government as Costa Del Sol's.
    A multi-settlement payload is server-scoped; `settlements` carries the
    detail.
    """
    if not settlements:
        return "Unknown settlement"
    if len(settlements) == 1:
        return settlements[0]
    return "server"


def to_government_payload(
    data: dict[str, Any],
    *,
    fetched_at_iso: str | None = None,
) -> dict[str, Any]:
    """Shape the raw endpoint blob into the view dict the template consumes."""
    titles_raw: list[dict[str, Any]] = data.get("titles") or []
    elections_raw: list[dict[str, Any]] = data.get("elections") or []
    laws_raw: list[dict[str, Any]] = data.get("laws") or []

    titles: list[dict[str, Any]] = []
    for t in titles_raw:
        table = t.get("Table") or []
        titles.append(
            {
                "id": t.get("Id"),
                "name": t.get("Name") or "?",
                "state": t.get("State"),
                "occupants": list(t.get("OccupantNames") or []),
                "successor": _row_value(table, _TITLE_ROW_KEYS["successor"]),
                "who_can_remove": _row_value(table, _TITLE_ROW_KEYS["who_can_remove"]),
                "term_days": _row_value(table, _TITLE_ROW_KEYS["term_days"]),
                "eligible_candidates": _row_value(table, _TITLE_ROW_KEYS["eligible_candidates"]),
            }
        )

    # Elections — the endpoint accepts no arguments, so whatever it returns is
    # what is open; an empty list means the server reported no open elections,
    # not that the query was skipped. `EndTime` / `TimeLeft` field naming
    # drifts across Eco versions, so we check a few likely shapes.
    elections: list[dict[str, Any]] = []
    for e in elections_raw:
        ends_in_hours: float | None = None
        if isinstance(e.get("TimeLeft"), int | float):
            ends_in_hours = float(e["TimeLeft"]) / 3600.0
        elif isinstance(e.get("HoursLeft"), int | float):
            ends_in_hours = float(e["HoursLeft"])
        elections.append(
            {
                "id": e.get("Id"),
                "name": e.get("Name") or e.get("TitleName") or "Election",
                "ends_in_hours": ends_in_hours,
                "state": e.get("State"),
            }
        )

    # Client-side filter: the `byStates=Active` query param is advisory —
    # verified upstream returns mixed states anyway.
    active_laws = [law for law in laws_raw if (law.get("State") or "") == "Active"]
    active_laws_count = len(active_laws)

    cleaned_laws = [
        {
            "name": law.get("Name") or "?",
            "clean": strip_law_markup(law.get("Description") or ""),
        }
        for law in active_laws
    ]
    cleaned_laws = [law for law in cleaned_laws if law["clean"]]

    shortest_law: dict[str, Any] | None = None
    longest_law: dict[str, Any] | None = None
    if cleaned_laws:
        shortest = min(cleaned_laws, key=lambda law: len(law["clean"]))
        longest = max(cleaned_laws, key=lambda law: len(law["clean"]))
        shortest_preview = _law_preview(shortest["clean"])
        longest_preview = _law_preview(longest["clean"])
        shortest_law = {
            "name": shortest["name"],
            "preview": shortest_preview,
            "preview_lines": _law_preview_lines(shortest_preview),
        }
        longest_law = {
            "name": longest["name"],
            "preview": longest_preview,
            "preview_lines": _law_preview_lines(longest_preview),
        }

    settlements = _extract_settlements(titles_raw)
    return {
        "view": "eco_government",
        "fetchedAtISO": fetched_at_iso,
        "sourceUrl": data.get("_sourceUrl"),
        "scope": _government_scope(settlements),
        "settlements": settlements,
        "titles": titles,
        "elections": elections,
        "active_laws_count": active_laws_count,
        "active_laws": [{"name": law.get("Name") or "?"} for law in active_laws],
        "shortest_law": shortest_law,
        "longest_law": longest_law,
    }


def _law_preview(text: str, max_chars: int = 600) -> str:
    """Trim a sanitized law body to a reasonable preview length."""
    text = text.strip()
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rstrip() + "…"


def _law_preview_lines(text: str) -> list[str]:
    """Split a law preview into logical entries for bulleted rendering.

    Eco law descriptions emit one clause per newline, but the clause often
    wraps onto continuation lines that start with whitespace (e.g. the
    `then Prevent (...)` tail of an `On event ...` rule). We fold those
    continuations into the preceding entry so each returned string is a
    single reader-facing bullet.
    """
    entries: list[str] = []
    for raw_line in text.splitlines():
        if not raw_line.strip():
            continue
        if raw_line[:1].isspace() and entries:
            entries[-1] = f"{entries[-1]} {raw_line.strip()}"
        else:
            entries.append(raw_line.strip())
    return entries


def _format_government_markdown(
    payload: dict[str, Any], settlements_total: int | None = None
) -> str:
    # Say what the payload covers: captioning a multi-settlement answer with one settlement's name
    # reads as that settlement's government.
    settlements = payload.get("settlements") or []
    total = settlements_total if settlements_total is not None else len(settlements)
    if total > 1:
        shown = f", first {len(settlements)} shown" if total > len(settlements) else ""
        header = f"**Server government** — {total} settlements{shown}: {', '.join(settlements)}"
    else:
        header = f"**{payload['scope']} — Government**"
    lines = [header, ""]
    if payload["titles"]:
        for t in payload["titles"]:
            occs = ", ".join(t["occupants"]) if t["occupants"] else "_vacant_"
            lines.append(f"- **{t['name']}** — {occs}")
    else:
        lines.append("- No civic titles configured")
    lines.append("")
    if payload["elections"]:
        lines.append("**Active elections:**")
        for e in payload["elections"]:
            if e["ends_in_hours"] is not None:
                lines.append(f"- {e['name']} — ends in {round(e['ends_in_hours'])}h")
            else:
                lines.append(f"- {e['name']}")
    else:
        lines.append("_No active elections._")
    lines.append("")
    lines.append(f"Active laws: **{payload['active_laws_count']}**")
    for law in payload.get("active_laws") or []:
        lines.append(f"- {law['name']}")
    if payload.get("shortest_law"):
        lines.append(f"- shortest: {payload['shortest_law']['name']}")
    if payload.get("longest_law"):
        lines.append(f"- longest: {payload['longest_law']['name']}")
    return "\n".join(lines)


def _opt_int(info: dict[str, Any], key: str) -> int | None:
    """Return ``info[key]`` as an int, or ``None`` when upstream did not send it.

    Absent and zero are different states (#214). Defaulting a missing field to
    ``0`` publishes a confident measurement for something the server never
    reported — `timeSinceStartS: 0` reads as "the server just restarted", which
    cost real triage time. Callers render ``None`` as unknown.
    """
    raw = info.get(key)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _opt_float(info: dict[str, Any], key: str) -> float | None:
    """Float counterpart to :func:`_opt_int`. See #214."""
    raw = info.get(key)
    if raw is None or raw == "":
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


# Once the meteor is destroyed /info keeps HasMeteor true but stops sending a
# countdown, so the only record of it is the world achievement line
# "Destroyed the meteor on Day 57, 23:13" (COI-2044). The SPA parses the same
# text in frontend/src/lib/serverBrief.ts, keep the two patterns in step.
_METEOR_DESTROYED = re.compile(
    r"destroyed the meteor on day\s+(\d+)(?:,\s*(\d{1,2}:\d{2}))?", re.IGNORECASE
)


def _meteor_state(
    info: dict[str, Any], has_meteor: bool, days_until_meteor: int | None
) -> dict[str, Any]:
    """Name the meteor's state in words, so a null countdown never has to be read.

    ``state`` is ``destroyed`` (achievement text wins over any countdown),
    ``pending`` (a countdown is reported), ``none`` (the world has no meteor), or
    ``unreported`` (a meteor is flagged but upstream sent neither a countdown nor
    a destruction record).
    """
    for text in (info.get("ServerAchievementsDict") or {}).values():
        match = _METEOR_DESTROYED.search(_ACHIEVEMENT_MARKUP.sub("", str(text)))
        if match:
            day, time = int(match.group(1)), match.group(2)
            when = f"day {day}" + (f" at {time}" if time else "")
            return {
                "state": "destroyed",
                "destroyedOnDay": day,
                "destroyedAtTime": time,
                "summary": f"The meteor was destroyed on {when}. There is no countdown.",
            }
    if days_until_meteor is not None:
        unit = "day" if days_until_meteor == 1 else "days"
        return {
            "state": "pending",
            "destroyedOnDay": None,
            "destroyedAtTime": None,
            "summary": f"The meteor is still coming, {days_until_meteor} {unit} away.",
        }
    if not has_meteor:
        return {
            "state": "none",
            "destroyedOnDay": None,
            "destroyedAtTime": None,
            "summary": "This world has no meteor.",
        }
    return {
        "state": "unreported",
        "destroyedOnDay": None,
        "destroyedAtTime": None,
        "summary": "A meteor is flagged but the server did not report a countdown.",
    }


def to_payload(info: dict[str, Any]) -> dict[str, Any]:
    """Shape the public status payload from a bounded subset of ``/info``.

    Every numeric field is optional: `/info` varies by server version and by
    mod set, and a field it omits comes back as ``None`` rather than ``0``
    (#214).
    """
    per_day = info.get("ExhaustionHoursGainPerWeekday") or {}
    total_culture, culture_source = resolve_total_culture(info)
    # A countdown to a meteor that is not coming, or has already passed, is not a
    # measurement: GreenLeaf reports -17 with no meteor (#237), Sirens -22 with one.
    has_meteor = bool(info.get("HasMeteor"))
    days_until_meteor = _opt_int(info, "DaysUntilMeteor") if has_meteor else None
    if days_until_meteor is not None and days_until_meteor < 0:
        days_until_meteor = None
    meteor = _meteor_state(info, has_meteor, days_until_meteor)
    animals = _opt_int(info, "Animals")
    return {
        "view": "eco_status",
        "fetchedAtISO": info.get("_fetchedAtISO"),
        "sourceUrl": info.get("_sourceUrl"),
        "server": {
            "description": info.get("Description", ""),
            "detailedDescription": info.get("DetailedDescription", ""),
            "category": info.get("Category"),
            "discord": info.get("DiscordAddress"),
            "version": info.get("Version"),
            "language": info.get("Language"),
            "paused": bool(info.get("IsPaused")),
            "hasPassword": bool(info.get("HasPassword")),
            "adminOnline": bool(info.get("AdminOnline")),
        },
        "players": {
            "online": _opt_int(info, "OnlinePlayers"),
            "onlineNames": [
                str(name) for name in (info.get("OnlinePlayersNames") or []) if str(name).strip()
            ],
            "total": _opt_int(info, "TotalPlayers"),
            "activeAndOnline": _opt_int(info, "ActiveAndOnlinePlayers"),
            "peakActive": _opt_int(info, "PeakActivePlayers"),
        },
        "world": {
            "size": info.get("WorldSize"),
            "plants": _opt_int(info, "Plants"),
            "animals": animals,
            # /info.Animals reads 0 on every server tested while get_region tracks live populations,
            # so a zero here is not evidence there are no animals and must not pass as a count.
            "animalsNote": (
                "Upstream /info reports 0 animals on every server observed, including ones "
                "with live fauna, so this field looks unpopulated rather than accurate. "
                "Use get_region for tracked animal populations."
                if animals == 0
                else None
            ),
            "laws": _opt_int(info, "Laws"),
            "totalCulture": total_culture,
            "totalCultureSource": culture_source,
        },
        "cycle": {
            "daysRunning": _opt_int(info, "DaysRunning"),
            "daysUntilMeteor": days_until_meteor,
            "meteor": meteor,
            # Raw world clock in seconds since cycle start (1 in-game day = 3600s). Eco 0.13's /info
            # does not send TimeSinceStart at all, so this is routinely null.
            "timeSinceStartS": _opt_float(info, "TimeSinceStart"),
            "hasMeteor": has_meteor,
            "collaboration": info.get("CollaborationLevel"),
            "gameSpeed": info.get("GameSpeed"),
            "simulationLevel": info.get("SimulationLevel"),
        },
        "economy": {
            "description": info.get("EconomyDesc", ""),
        },
        "exhaustion": {
            "active": bool(info.get("ExhaustionActive")),
            "afterHours": _opt_float(info, "ExhaustionAfterHours"),
            "hoursPerWeekday": {str(k): _opt_float(per_day, str(k)) for k in per_day},
        },
        "playtimesPattern": info.get("Playtimes", ""),
        "achievements": [
            {"name": k, "text": v} for k, v in (info.get("ServerAchievementsDict") or {}).items()
        ],
    }


# Narrower than _TMP_OTHER_TAG on purpose: only the three tag families in ServerAchievementsDict
# values. The payload ships `<style="Culture">` (no whitespace after the name), so the separator is
# `=` or whitespace.
_ACHIEVEMENT_MARKUP = re.compile(r"</?(style|icon|color)(?:[\s=][^>]*)?>", re.IGNORECASE)
_FIRST_INT = re.compile(r"\d+")
_FIRST_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def parse_achievement(name: str, raw: str) -> dict[str, Any]:
    """Parse a single ServerAchievementsDict entry into a progress row.

    Returns a dict with `name`, `current`, `target`, `pct`, and `stripped`
    (the human-readable text with Eco's inline markup removed). Resilient to
    missing values — if either number is absent we return ``None`` for it and
    a ``pct`` of 0.0 so the caller can still render an empty-ish bar.
    """
    stripped = _ACHIEVEMENT_MARKUP.sub("", raw or "").strip()
    lines = stripped.splitlines()
    first_line = lines[0] if lines else stripped
    target_match = _FIRST_INT.search(first_line)
    target = int(target_match.group()) if target_match else None
    rest = "\n".join(lines[1:]) if len(lines) > 1 else ""
    current_match = _FIRST_NUMBER.search(rest) or (
        _FIRST_NUMBER.search(stripped[target_match.end() :]) if target_match else None
    )
    current: float | None
    if current_match:
        try:
            current = float(current_match.group())
        except ValueError:
            current = None
    else:
        current = None
    if target and current is not None:
        pct = max(0.0, min(100.0, current / target * 100.0))
    else:
        pct = 0.0
    return {
        "name": name.strip(),
        "current": current,
        "target": target,
        "pct": pct,
        "stripped": stripped,
    }


def _culture_floor_from_milestones(info: dict[str, Any]) -> float | None:
    """Largest culture figure visible in ``ServerAchievementsDict``, if any.

    Every milestone row is culture-denominated progress, so the largest
    ``current`` is a floor on the server's real total culture.
    """
    raw = info.get("ServerAchievementsDict") or {}
    values = [
        row["current"]
        for row in (parse_achievement(name, value) for name, value in raw.items())
        if row["current"] is not None and row["current"] > 0
    ]
    return max(values, default=None)


def resolve_total_culture(info: dict[str, Any]) -> tuple[float | None, str]:
    """Reconcile ``/info``'s TotalCulture against visible milestone progress.

    Sirens reports ``TotalCulture: 0`` while its own milestone list shows 910
    culture from 26 works by 18 artists; GreenLeaf Prime returns a real number
    through the same code path, so the field is unreliable per server rather
    than always broken (#237). Publishing the zero as an economic KPI told a
    reader the server had no cultural output at all, with no way to know the
    field was untrustworthy.

    Returns ``(value, source)`` where source is ``"info"`` or ``"milestones"``.
    """
    reported = _opt_float(info, "TotalCulture")
    if reported is not None and reported > 0:
        return reported, "info"
    floor = _culture_floor_from_milestones(info)
    if floor is not None:
        return floor, "milestones"
    return reported, "info"


def _resolve_species_id(name: str) -> str:
    """Turn user input into a CamelCase species id.

    Accepts `WheatSpecies` (pass-through), `Wheat` (add suffix), or
    `Snapping Turtle` (CamelCase-join + suffix). The exporter endpoint only
    speaks the raw CamelCase form.
    """
    s = (name or "").strip()
    if not s:
        return ""
    if " " not in s and s.endswith("Species"):
        return s
    if " " not in s and s[:1].isupper() and not s.isupper():
        return f"{s}Species"
    parts = [p for p in re.split(r"\s+", s) if p]
    joined = "".join(p[:1].upper() + p[1:].lower() for p in parts)
    if not joined.endswith("Species"):
        joined += "Species"
    return joined


def _format_species_markdown(payload: dict[str, Any]) -> str:
    lines = [f"**{payload.get('name', 'Species')}** — `{payload.get('speciesId', '?')}`"]
    source = payload.get("source") or "none"
    if source == "inat":
        lines.append("- Source: iNaturalist")
    elif source == "wikipedia":
        lines.append("- Source: Wikipedia (no iNat match)")
    else:
        lines.append("- Source: none (modded or fictional species)")
    taxonomy = payload.get("taxonomy") or []
    if taxonomy:
        lines.append("- Taxonomy: " + " > ".join(t["name"] for t in taxonomy))
    if payload.get("conservationStatus"):
        lines.append(f"- Conservation: {payload['conservationStatus']}")
    if payload.get("wikiExtract"):
        lines.append("")
        lines.append(payload["wikiExtract"])
        lines.append("")
    population = payload.get("population") or []
    if population:
        first = payload.get("populationFirst")
        latest = payload.get("populationLatest")
        delta = payload.get("populationDelta")
        lines.append(
            f"- Population: {first} → {latest}"
            f" (Δ {'+' if (delta or 0) > 0 else ''}{delta})"
            f" across {len(population)} samples"
        )
    elif payload.get("error"):
        lines.append(f"- Population: _{payload['error']}_")
    else:
        lines.append("- Population: no samples yet")
    if payload.get("wikiUrl"):
        lines.append(f"- [Wikipedia]({payload['wikiUrl']})")
    return "\n".join(lines)


def _format_ecoregion_markdown(payload: dict[str, Any]) -> str:
    """Summarize an ecoregion payload for an MCP text result."""
    lines = ["**Biome composition**"]
    for b in payload.get("biomes") or []:
        pct = float(b.get("percent") or 0.0)
        if pct > 0:
            lines.append(f"- {b['display']}: {pct:.0f}%")
    unc = float(payload.get("unclassifiedPercent") or 0.0)
    if unc > 0:
        lines.append(f"- _Unclassified / mixed terrain: {unc:.0f}%_")
    lines += ["", "**Closest real-world ecoregions**"]
    for m in payload.get("ecoregionMatches") or []:
        lines.append(f"- {m['name']} (sim {m['similarity']:.2f}) — {m['description']}")
    drift = payload.get("drift") or {}
    lines += ["", "**Biodiversity drift**"]
    if not payload.get("adminAvailable"):
        lines.append("- Admin endpoints unavailable; configure the API key.")
    elif (drift.get("speciesWithDrift") or 0) == 0:
        lines.append(f"- Drift minimal so far across {drift.get('speciesSeen') or 0} species.")
    else:

        def _delta(d: dict[str, Any]) -> str:
            # A from-zero grower has deltaRel=None (see ecoregion._drift_entry).
            if d.get("fromZero") or d.get("deltaRel") is None:
                return "new"
            return f"{d['deltaRel'] * 100:+.0f}%"

        if drift.get("boom"):
            lines.append("- Boom: " + ", ".join(f"{d['name']} {_delta(d)}" for d in drift["boom"]))
        if drift.get("bust"):
            lines.append("- Bust: " + ", ".join(f"{d['name']} {_delta(d)}" for d in drift["bust"]))
    return "\n".join(lines)


# SSM fetch is lazy and best-effort: without boto3 or the param, render without the drift section.
# The param lives in us-east-1 but the AWS CLI default is us-west-2, so pin the region.
_ECO_ADMIN_TOKEN_PARAM = "/eco-mcp-app/api-admin-token"
_ECO_ADMIN_TOKEN: str | None = None
_ECO_ADMIN_TOKEN_LOADED = False


def _get_admin_token() -> str | None:
    """Fetch + memoize the Eco admin API key.

    Order of precedence:
    1. ``ECO_ADMIN_TOKEN`` env var — wins for local dev + tests.
    2. SSM ``/eco-mcp-app/api-admin-token`` in us-east-1 (per CLAUDE.md).

    On any failure returns None and the drift strip renders its empty state.
    """
    global _ECO_ADMIN_TOKEN, _ECO_ADMIN_TOKEN_LOADED
    if _ECO_ADMIN_TOKEN_LOADED:
        return _ECO_ADMIN_TOKEN
    _ECO_ADMIN_TOKEN_LOADED = True
    env = os.environ.get("ECO_ADMIN_TOKEN")
    if env:
        _ECO_ADMIN_TOKEN = env
        return env
    try:
        import boto3  # type: ignore[import-not-found]
    except ImportError:
        return None
    try:
        client = boto3.client("ssm", region_name="us-east-1")
        resp = client.get_parameter(Name=_ECO_ADMIN_TOKEN_PARAM, WithDecryption=True)
        _ECO_ADMIN_TOKEN = resp["Parameter"]["Value"]
    except Exception:
        _ECO_ADMIN_TOKEN = None
    return _ECO_ADMIN_TOKEN


def _fetch_failure(exc: Exception) -> str:
    """Describe a failed upstream fetch: what went wrong, and against what URL.

    httpx's connect-side errors routinely carry an empty ``str()``, so
    interpolating the exception alone produced "Could not reach Eco server: "
    with nothing after the colon (#228). That leaves an operator unable to
    tell a dead host from a wrong port, a block, or a timeout. The exception
    type is always present, so lead with it, add the detail when there is one,
    and name the URL httpx actually attempted.
    """
    kind = type(exc).__name__
    detail = str(exc).strip()
    cause = f"{kind}: {detail}" if detail else kind

    status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        cause = f"{cause} (HTTP {status})"

    try:
        url = str(exc.request.url)  # type: ignore[attr-defined]
    except (AttributeError, RuntimeError):
        url = ""
    return f"{cause} while requesting {url}" if url else cause


# Where the same answer lives in full, per tool. MCP responses are capped, so each tool points at
# the page carrying the whole thing. Tools with no page of their own are absent.
PUBLIC_SITE_URL = os.environ.get("ECO_PUBLIC_SITE_URL", "https://eco.coilyco.ai").rstrip("/")

TOOL_SITE_PATHS: dict[str, str] = {
    "get_server_status": "/info",
    "get_currency": "/trade",
    "get_market": "/trade",
    "get_stores": "/trade",
    "get_trades": "/trade",
    "find_trade": "/uses/arbitrage",
    "get_crafting_atlas": "/crafting",
    "get_progression": "/jobs",
    "get_civics": "/civics",
    "get_government": "/civics",
    "get_world": "/map",
    "get_region": "/map",
    "get_climate": "/map",
    "get_species": "/species",
    "explain_item": "/items",
}


def site_url_for(tool: str) -> str | None:
    """The live page carrying this tool's answer in full, if there is one."""
    path = TOOL_SITE_PATHS.get(tool)
    return f"{PUBLIC_SITE_URL}{path}" if path else None


def _item_site_url(
    tool: str, arguments: dict[str, Any] | None, result: CallToolResult
) -> str | None:
    """The item's own page when `find_trade` was asked about one item (COI-759).

    The id comes from the offers the call matched, not from the raw user string
    (`charred sausage` is not an id). None sends the caller to the tool's
    general page: no item asked, no match, or a filter spanning several items.
    """
    query = (arguments or {}).get("item")
    if tool != "find_trade" or not isinstance(query, str) or not query.strip():
        return None
    payload = result.structuredContent
    if not isinstance(payload, dict):
        for block in result.content[1:]:
            try:
                parsed = json.loads(block.text) if isinstance(block, TextContent) else None
            except ValueError:
                continue
            if isinstance(parsed, dict):
                payload = parsed
                break
    if not isinstance(payload, dict):
        return None
    item_id = resolved_item_id(payload, query)
    return f"{PUBLIC_SITE_URL}/item?item={quote(item_id, safe='')}" if item_id else None


def _append_site_link(
    tool: str, result: CallToolResult, arguments: dict[str, Any] | None = None
) -> CallToolResult:
    """Add a "see the full version here" line to a tool's markdown block.

    Only the human-readable block is touched. The JSON block is a typed
    contract — several tools validate it against a pydantic output model — so
    a link is not smuggled into it.
    """
    url = _item_site_url(tool, arguments, result) or site_url_for(tool)
    if url is None or not result.content:
        return result
    first = result.content[0]
    if not isinstance(first, TextContent) or url in first.text:
        return result
    first.text = f"{first.text}\n\nFull detail: {url}"
    return result


async def _store_vocabulary_entries() -> list[dict[str, Any]]:
    """The default server's store names, empty rather than failing when it is out of reach."""
    try:
        api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
        pairs = await fetch_store_names(None, api_key)
    except Exception:  # a vocabulary degrades to empty, never an error
        return []
    return vocab_mod.store_vocabulary(pairs)


async def _currency_vocabulary_entries() -> list[dict[str, Any]]:
    """The default server's named currencies, empty rather than failing when the
    server or its admin data is out of reach."""
    try:
        info = await fetch_eco_info(None)
        snapshot = await currency_mod.fetch_currency(
            None,
            info=info,
            days_elapsed=int(info.get("DaysRunning") or 1),
            admin_token=os.environ.get("ECO_ADMIN_TOKEN") or _get_admin_token(),
            default_admin_base=DEFAULT_ECO_INFO_URL.rsplit("/info", 1)[0],
        )
    except Exception:  # a vocabulary degrades to empty, never an error
        return []
    return vocab_mod.currency_vocabulary(snapshot.currencies.values())


def _unreachable_result(subject: str, exc: Exception) -> CallToolResult:
    """The one shape every "could not reach <subject>" tool error takes.

    Sixteen call sites hand-rolled this block, which is how the bare-exception
    interpolation in #228 spread across all of them. Routing them through
    :func:`_fetch_failure` keeps the cause and the attempted URL on every
    upstream failure.
    """
    failure = _fetch_failure(exc)
    payload = {"view": "error", "message": f"Could not reach {subject}: {failure}"}
    return CallToolResult(
        content=[
            TextContent(type="text", text=f"**{subject} unreachable:** {failure}"),
            TextContent(type="text", text=json.dumps(payload)),
        ],
        isError=True,
    )


async def _world_clock(server_arg: str | None) -> WorldClock:
    """The cycle clock for the ledger freshness check, or why there is none.

    Never raises: the ledger reads from the exporter, not `/info`, so an `/info` outage
    must leave the ledger answering and only the lag comparison unknown (COI-2067).
    """
    try:
        return read_world_clock(await fetch_eco_info(server_arg))
    except Exception as e:  # any failure leaves the clock unknown, never zero
        return WorldClock(days_running=None, trades_total=None, error=_fetch_failure(e))


def _is_truthy_arg(value: Any) -> bool:
    """Query-param truthiness, matching the SPA's `?cost=1` convention."""
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _recipe_warn(payload: dict[str, Any], message: str) -> None:
    """Append a warning to a recipe payload, creating the list if absent."""
    warnings: list[str] = list(payload.get("warnings") or [])
    warnings.append(message)
    payload["warnings"] = warnings


def _resolve_recipe_admin_key() -> str | None:
    """Admin key for the recipe cost engine's market read."""
    return os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()


def _format_recipes_markdown(payload: dict[str, Any], tool: str) -> str:
    """Compact markdown for the recipe / cost tools."""
    recipes = payload.get("recipes") or []
    source = payload.get("source") or "unknown source"
    server_specific = payload.get("serverSpecific")
    provenance = "server-specific" if server_specific else "vanilla fallback"
    matched = payload.get("recipesMatched", len(recipes))
    lines = [
        f"**Eco recipes** — {len(recipes)} of {matched:,} shown ({provenance}: {source})",
        "",
    ]
    # Ahead of the recipes because a caller bounds this result from the tail, and the
    # profession a skill sits under was cut with the JSON that carried it (COI-5347).
    for skill_def in (payload.get("skills") or [])[:10]:
        profession = skill_def.get("profession")
        if skill_def.get("name") and profession:
            lines.append(
                f"- Skill **{skill_def.get('displayName') or skill_def['name']}** "
                f"({skill_def['name']}): profession {profession}, "
                f"max level {skill_def.get('maxLevel', 0)}"
            )
    if not recipes:
        lines.append("_No recipe matched that filter._")
    for recipe in recipes[:10]:
        product = (recipe.get("product") or {}).get("displayName") or recipe.get("name", "?")
        skill_ref = recipe.get("skill") or {}
        skill = skill_ref.get("name") or "no skill"
        if skill_ref.get("name") and skill_ref.get("level"):
            skill = f"{skill} {skill_ref['level']}"
        station = recipe.get("craftStation") or recipe.get("station") or "no station"
        line = f"- **{product}** — {skill} at {station}"
        cost = recipe.get("cost") or {}
        if tool == "price_recipe" and cost:
            per_unit = cost.get("perUnit")
            if per_unit is not None:
                line += f" · ~{per_unit:,.2f}/unit"
            margin = cost.get("marginPct")
            if margin is not None:
                line += f" · margin {margin:+.0f}%"
        lines.append(line)
    shown = recipes[:10]
    for product in dict.fromkeys(
        (r.get("product") or {}).get("displayName") for r in shown if r.get("product")
    ):
        rivals = [r for r in shown if (r.get("product") or {}).get("displayName") == product]
        if product and len(rivals) > 1:
            lines.append(
                f"- **{product}** has {len(rivals)} recipes above. Each one makes it on its own, "
                "so their skill requirements are alternatives, not a combined requirement."
            )
    for warning in payload.get("warnings") or []:
        lines.append(f"- ⚠ {warning}")
    return "\n".join(lines)


_UNREPORTED = "not reported"


def _fmt_num(value: float | int | None, spec: str = ",") -> str:
    """Render an optional `/info` number, naming the absent case (#214).

    A missing upstream field reads as "not reported" rather than borrowing a
    zero that a reader would take for a measurement.
    """
    if value is None:
        return _UNREPORTED
    return format(value, spec)


def _meteor_line(cycle: dict[str, Any]) -> str:
    """One markdown phrase for the meteor, naming a destroyed or absent one."""
    meteor = cycle["meteor"]
    if meteor["state"] == "pending":
        return f"{_fmt_num(cycle['daysUntilMeteor'])} days away"
    if meteor["state"] == "destroyed":
        at = f" at {meteor['destroyedAtTime']}" if meteor["destroyedAtTime"] else ""
        return f"destroyed on day {meteor['destroyedOnDay']}{at}, no countdown"
    if meteor["state"] == "none":
        return "none in this world"
    return _UNREPORTED


def _format_markdown(payload: dict[str, Any]) -> str:
    p = payload["players"]
    w = payload["world"]
    c = payload["cycle"]
    s = payload["server"]
    title = s.get("description") or s.get("category") or "Eco server"
    laws = w["laws"]
    lines = [
        f"**{title}** — {s.get('category', 'Server')} · cycle day {_fmt_num(c['daysRunning'])}",
        "",
        f"- Online: **{_fmt_num(p['online'])} / {_fmt_num(p['total'])}** players"
        f" (peak {_fmt_num(p['peakActive'])}, active {_fmt_num(p['activeAndOnline'])})",
        f"- Meteor: **{_meteor_line(c)}**" + (" ☄" if c["hasMeteor"] else ""),
        f"- World: {w['size']} · {_fmt_num(w['plants'])} plants"
        f" · {_fmt_num(w['animals'])} animals"
        f" · {_fmt_num(laws)} law{'' if laws == 1 else 's'}"
        f" · culture {_fmt_num(w['totalCulture'], '.1f')}",
        f"- Version: `{s.get('version', '?')}` · {c['collaboration']}"
        f" · game speed: {c['gameSpeed']}",
    ]
    if s.get("discord"):
        lines.append(f"- [Join Discord]({s['discord']})")
    if payload.get("sourceUrl"):
        lines.append(f"- Source: `{payload['sourceUrl']}`")
    return "\n".join(lines)


# Detail rows a tool ships before it needs asking, sized so a no-argument call stays inside a
# client's response cap (unbounded arrays hit 60-220 KB and were truncated).
MCP_ROW_LIMIT = 50

# A find_trade with no store, or a broad item filter, is as large as the overview, so rows and the
# offers inside them are cut to a few with the count of the rest. A store query keeps MCP_ROW_LIMIT:
# its shelf is the answer.
OVERVIEW_ROWS = 5
OVERVIEW_MAX_ROWS = 5
OVERVIEW_OFFERS = 3
_OVERVIEW_NESTED = {"cheapest": "offers", "resale": "offers", "supplyGaps": "buyers"}

MCP_POPULATION_SAMPLES = 120


def _resolve_limit(args: dict[str, Any], default: int = MCP_ROW_LIMIT) -> int:
    """Read the caller's `limit`. 0 means no limit — the SPA uses that."""
    raw = args.get("limit")
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return default
    return max(value, 0)


# Truncation hints never point a model caller at limit=0: a whole-population
# response overruns client caps and arrives cut mid-JSON (COI-6074). The SPA
# still passes limit=0 on its own.
_MORE_ROWS_HINT = "a larger limit shows more rows"
_MORE_SAMPLES_HINT = "a larger limit keeps more samples"


_DIRECTORY_NESTED = {
    "stores": ("topItems", "topCounterparties"),
    "traders": ("topSells", "topBuys"),
}


def _shorten_directory_lists(payload: dict[str, Any], keep: int) -> None:
    """Cut each row's nested lists to `keep` entries, and say so."""
    shortened = False
    for key, fields in _DIRECTORY_NESTED.items():
        for row in payload.get(key) or []:
            for name in fields:
                entries = row.get(name)
                if isinstance(entries, list) and len(entries) > keep:
                    row[name] = entries[:keep]
                    shortened = True
    if shortened:
        payload.setdefault("warnings", []).append(
            f"each row's {', '.join(f for fs in _DIRECTORY_NESTED.values() for f in fs)} "
            f"is cut to its top {keep}; pass store or item for whole matching rows"
        )


def _filter_directory(payload: dict[str, Any], store: str | None, item: str | None) -> None:
    """Keep only rows matching the store/trader name and the traded item, whole."""
    store_q = (store or "").strip().lower()
    item_q = (item or "").strip().lower()

    def names(row: dict[str, Any], *keys: str) -> str:
        return " ".join(str(row.get(k) or "") for k in keys).lower()

    def trades(row: dict[str, Any], key: str) -> bool:
        return any(
            item_q in f"{e.get('item') or ''} {e.get('pretty') or ''}".lower()
            for e in row.get(key) or []
            if isinstance(e, dict)
        )

    stores = [
        row
        for row in payload.get("stores") or []
        if store_q in names(row, "label", "owner", "storeKey")
        and (not item_q or trades(row, "topItems"))
    ]
    traders = [
        row
        for row in payload.get("traders") or []
        if store_q in names(row, "name")
        and (not item_q or trades(row, "topSells") or trades(row, "topBuys"))
    ]
    payload["stores"], payload["traders"] = stores, traders
    payload.setdefault("warnings", []).append(
        f"filtered to {len(stores)} store(s) and {len(traders)} trader(s) matching "
        f"store={store!r} item={item!r}; an item match reads each row's top items only"
    )


def _fit_directory(payload: dict[str, Any], max_bytes: int) -> None:
    """Drop whole rows from the end of the longer list until the JSON fits."""
    dropped = 0
    while len(json.dumps(payload)) > max_bytes:
        stores, traders = payload.get("stores") or [], payload.get("traders") or []
        longer = "stores" if len(stores) >= len(traders) else "traders"
        if not payload.get(longer):
            break
        payload[longer] = payload[longer][:-1]
        dropped += 1
    if dropped:
        payload.setdefault("warnings", []).append(
            f"dropped {dropped} more row(s) to fit the response under {max_bytes:,} bytes; "
            "pass store or item to read the rows that matter"
        )


def _filter_trades_by_item(
    payload: dict[str, Any],
    trade_norms: norms_mod.Norms,
    word: str,
    *,
    narrowed_of: int | None = None,
) -> dict[str, Any]:
    """Keep only the ledger rows for the item `word` names, resolved as `price_by_stage` does.

    A stage qualifier ("iron at au3") is read and dropped, since a trade row carries no
    upgrade stage. An unresolved word empties `trades` and says why, never dumps the
    ledger. The summary arrays still describe every item, and the warning says so."""
    name, miss, qualifier = trade_norms.find_qualified(word, _recipe_items())
    rows = payload.get("trades") or []
    info: dict[str, Any] = {"query": word, "resolved": name, "of": len(rows)}
    if qualifier is not None:
        info["stageIgnored"] = qualifier
    if name is None:
        info["candidates"] = miss.get("candidates") or trade_norms.candidates(word, _recipe_items())
        if "note" in miss:
            info["note"] = miss["note"]
        payload["trades"] = []
        info["matched"] = 0
    else:
        payload["trades"] = [r for r in rows if trade_norms.is_item(name, r.get("item") or "")]
        info["matched"] = len(payload["trades"])
    if narrowed_of is not None and name is not None:
        info["of"] = narrowed_of
        warning = (
            f"item filter: trades, byItem, byItemUnits, topBuyers, topSellers and the totals "
            f"describe {name} only, over the window stated in `window`"
        )
    else:
        warning = (
            "item filter: trades holds the matching rows only. byItem, byCurrency, topBuyers, "
            "topSellers and the totals still describe every item"
        )
    payload["itemFilter"] = info
    payload.setdefault("warnings", []).append(warning)
    return info


def _trade_item_filter(word: str | None) -> dict[str, Any] | None:
    """How find_trade reads `item` (COI-6095). An exact item name is unchanged. A word naming
    an Eco tag ("food") becomes that tag's member items, so it means what the game calls
    food rather than every item whose name contains the word. Anything else still matches
    by name, and says so. None when there is no item filter or it names one item."""
    from .logistics import _norm_item
    from .recipes import EDIBLE_TAG, edible_members, resolve_tag

    if not word or not word.strip():
        return None
    query = word.strip()
    key = _norm_item(query)
    for entry in _recipe_items():
        if key in {_norm_item(entry["name"]), *(_norm_item(a) for a in entry["aliases"])}:
            return None
    if tag := resolve_tag(query):
        name, members = tag
        info: dict[str, Any] = {
            "query": query,
            "matchedBy": "tag",
            "tag": name,
            "tagMembers": len(members),
            "_ids": members,
        }
        if name == EDIBLE_TAG:
            edible = edible_members(members)
            info["_ids"] = edible.pop("members")
            info["edible"] = {"items": len(info["_ids"]), **edible}
        return info
    return {
        "query": query,
        "matchedBy": "name",
        "note": f"no Eco tag is named {query!r}, so the filter matched item names containing it",
    }


# A tag result is a count and a short list, never every board: item=food came back at
# 20 KB and a caller cut it mid-JSON (COI-6095). Exact item names keep full rows.
TAG_VIEW_FOR_SALE_ROWS = 15
TAG_VIEW_WANTED_ROWS = 8
TAG_VIEW_BUDGET_BYTES = 12_000
# Kinds a tag's members are counted under, first match wins. Tags that most items carry
# (Product, Ingredient) say nothing about what the item is, so they are not kinds.
_TAG_VIEW_KINDS = (
    ("seeds", {"Seeds", "Crop Seed"}),
    ("raw crops and foraged food", {"Raw Food", "Crop", "Harvestable", "Vegetable", "Fruit"}),
)
_TAG_VIEW_OTHER_KIND = "prepared and other"


def _tag_kind(item_id: str) -> str:
    from .recipes import item_tags

    tags = item_tags(item_id)
    return next((kind for kind, names in _TAG_VIEW_KINDS if tags & names), _TAG_VIEW_OTHER_KIND)


def _tag_trade_view(report: Any, item_filter: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """find_trade's answer for an item word that named an Eco tag (COI-6095).

    For sale and wanted are counted and listed apart, so a store's buy price never reads as
    something on sale. For sale is a sell line with stock above 0, wanted a buy line with a
    quantity above 0.
    """
    sell: dict[str, dict[str, Any]] = {}
    want: dict[str, dict[str, Any]] = {}
    for o in report.kept_offers:
        if o.quantity <= 0:
            continue
        rows = sell if o.side == "sell" else want
        row = rows.setdefault(
            o.item,
            {"item": o.item_display or o.item, "_stores": {}, "qty": 0.0, "_best": None},
        )
        row["_stores"][o.store_key] = row["_stores"].get(o.store_key, 0.0) + o.quantity
        row["qty"] += o.quantity
        best = row["_best"]
        cheaper = best is not None and o.price < best.price
        better = best is None or (cheaper if o.side == "sell" else o.price > best.price)
        if better:
            row["_best"] = o

    def _rows(rows: dict[str, dict[str, Any]], side: str, n: int) -> list[dict[str, Any]]:
        ordered = sorted(rows.values(), key=lambda r: (-r["qty"], r["item"]))[:n]
        out = []
        for r in ordered:
            best = r["_best"]
            out.append(
                {
                    "item": r["item"],
                    "side": side,
                    "price": round(best.price, 4),
                    "currency": best.currency,
                    "atStore": strip_rich_text(best.store_label),
                    # That store's own quantity. A total across stores beside one store's name
                    # was repeated as that store's stock (COI-6095).
                    "atStoreQuantity": round(r["_stores"][best.store_key], 2),
                    "totalQuantity": round(r["qty"], 2),
                    "stores": len(r["_stores"]),
                }
            )
        return out

    sell_stores = {k for r in sell.values() for k in r["_stores"]}
    want_stores = {k for r in want.values() for k in r["_stores"]}
    # Every store's own count of distinct items, so "the most items" cites a number rather
    # than reading it off the top rows, which are ranked by quantity (COI-6095).
    labels = {o.store_key: strip_rich_text(o.store_label) for o in report.kept_offers}
    by_store: list[dict[str, Any]] = sorted(
        (
            {
                "store": labels[k],
                "forSaleItems": sum(1 for r in sell.values() if k in r["_stores"]),
                "wantedItems": sum(1 for r in want.values() if k in r["_stores"]),
            }
            for k in sell_stores | want_stores
        ),
        key=lambda r: (-int(r["forSaleItems"]), -int(r["wantedItems"]), str(r["store"])),
    )
    kinds: dict[str, int] = {}
    for item_id in sell:
        kind = _tag_kind(item_id)
        kinds[kind] = kinds.get(kind, 0) + 1
    tag, query, edible = item_filter["tag"], item_filter["query"], item_filter.get("edible")
    item_filter = {
        "query": query,
        "matchedBy": "tag",
        "tag": tag,
        "tagMembers": item_filter["tagMembers"],
        **({"edible": edible} if edible else {}),
        "forSale": {"items": len(sell), "stores": len(sell_stores)},
        "wanted": {"items": len(want), "stores": len(want_stores)},
        "forSaleByKind": dict(sorted(kinds.items(), key=lambda kv: -kv[1])),
    }
    for_sale = _rows(sell, "for sale", TAG_VIEW_FOR_SALE_ROWS)
    wanted = _rows(want, "store buying", TAG_VIEW_WANTED_ROWS)
    read_as = f"the Eco tag {tag} ({item_filter['tagMembers']:,} items)"
    if edible:
        read_as = (
            f"edible items, {edible['items']:,}: the Eco tag {tag} ({edible['tagMembers']:,}) "
            f"less {edible['droppedZeroCalories'] + edible['droppedNegativeCalories']:,} with no "
            f"or negative calories (seeds, spores, Amanita), plus {edible['addedUntagged']:,} "
            "untagged items with calories"
        )
    top = by_store[0] if by_store else None
    most = (
        f" Most items for sale: {top['store']}, {top['forSaleItems']:,} items "
        "(byStore has every store's count)."
        if top and top["forSaleItems"]
        else ""
    )
    line = (
        f"item={query!r} read as {read_as}. "
        f"For sale now: {len(sell):,} items at {len(sell_stores):,} stores. "
        f"Wanted (stores buying, not selling): {len(want):,} items at {len(want_stores):,} stores."
        f"{most}"
    )
    narrower = (
        f"These lists are the {TAG_VIEW_FOR_SALE_ROWS} for-sale and {TAG_VIEW_WANTED_ROWS} wanted "
        "items with the most quantity. Ask find_trade item=<one item name> for every store and "
        "price of that item, or store=<store> for one shelf."
    )
    payload: dict[str, Any] = {
        "view": "logistics",
        "fetchedAtISO": report.fetched_at_iso,
        "sourceBaseUrl": report.source_base_url,
        "live": report.live,
        "itemFilter": item_filter,
        # Ahead of the rows, so a reader that cuts the tail still has every store's count.
        "byStore": by_store,
        "forSale": for_sale,
        "wanted": wanted,
        "next": narrower,
        "warnings": [f"item filter: {line}", *report.warnings],
    }
    md = [f"**Item filter.** {line}", ""]
    if kinds:
        by_kind = ", ".join(f"{k} {v}" for k, v in item_filter["forSaleByKind"].items())
        md.append(f"For sale by kind: {by_kind}.")
        md.append("")
    md.append("**Distinct items per store** (for sale, wanted):")
    md += [f"- {r['store']}: {r['forSaleItems']}, {r['wantedItems']}" for r in by_store] or [
        "- no store"
    ]
    md.append("")
    md.append("**For sale now** (price is the cheapest asking price):")
    md += [
        f"- {r['item']}: cheapest {r['price']:g} {r['currency']} at {r['atStore']}, which has "
        f"{r['atStoreQuantity']:,g}. {r['totalQuantity']:,g} in stock across {r['stores']} store(s)"
        for r in for_sale
    ] or ["- nothing with stock on a shelf"]
    md += ["", "**Wanted, stores buying** (price is what the store pays, not a sale price):"]
    md += [
        f"- {r['item']}: best pay {r['price']:g} {r['currency']} at {r['atStore']}, which wants "
        f"{r['atStoreQuantity']:,g}. {r['stores']} store(s) want {r['totalQuantity']:,g} in all"
        for r in wanted
    ] or ["- no store is buying"]
    md += ["", narrower]
    return payload, "\n".join(md)


# A store shelf for a model is a summary and the largest lines, never every board: a
# 142-line shelf came back at 75 KB and Echo's harness cut it at 16 KB (COI-6095).
STORE_VIEW_FOR_SALE_ROWS = 25
STORE_VIEW_WANTED_ROWS = 15


def _narrow_to_named_store(offers: list[Any], query: str | None) -> tuple[list[Any], str | None]:
    """Keep one store's lines when the query is exactly its name and others merely contain it.

    "thejaxx's Store" is part of "thejaxx's Store Annex" too, but it names only the first.
    Several stores whose names are equal, or a query that is nobody's whole name (an owner
    handle), narrow nothing."""
    want = norm_store(query or "")
    if not want:
        return offers, None
    named: dict[str, str] = {}
    for o in offers:
        for label in (o.store_label, o.store_name):
            if label and norm_store(strip_rich_text(label)) == want:
                named[o.store_key] = strip_rich_text(o.store_label)
    if len(named) != 1 or len({o.store_key for o in offers}) == 1:
        return offers, None
    key, label = next(iter(named.items()))
    return (
        [o for o in offers if o.store_key == key],
        f"store={query!r} is also part of other store names. This is only {label}, "
        "the one named exactly.",
    )


def _store_trade_view(
    report: Any, item_filter: dict[str, Any] | None
) -> tuple[dict[str, Any], str]:
    """find_trade's answer to a model for a store that matched: per-store totals first, then
    the largest in-stock and wanted lines. Sold-out lines are counted, not listed."""
    stores: dict[str, dict[str, Any]] = {}
    sell: list[Any] = []
    want: list[Any] = []
    kept_offers, narrowed_to = _narrow_to_named_store(report.kept_offers, report.store_query)
    for o in kept_offers:
        acc = stores.setdefault(
            o.store_key,
            {
                "store": strip_rich_text(o.store_label),
                "listings": 0,
                "inStock": 0,
                "soldOut": 0,
                "wanted": 0,
                "currencies": set(),
            },
        )
        acc["listings"] += 1
        acc["currencies"].add(o.currency)
        if o.side == "sell":
            if o.quantity > 0:
                acc["inStock"] += 1
                sell.append(o)
            else:
                acc["soldOut"] += 1
        elif o.quantity > 0:
            acc["wanted"] += 1
            want.append(o)
    summary = [
        {**acc, "currencies": sorted(acc["currencies"])}
        for acc in sorted(stores.values(), key=lambda a: (-a["listings"], a["store"]))
    ]
    many = len(stores) > 1

    def _rows(lines: list[Any], n: int) -> list[dict[str, Any]]:
        top = sorted(lines, key=lambda o: (-o.quantity, o.item_display or o.item))[:n]
        return [
            {
                "item": o.item_display or o.item,
                "price": round(o.price, 4),
                "currency": o.currency,
                "quantity": round(o.quantity, 2),
                **({"store": strip_rich_text(o.store_label)} if many else {}),
            }
            for o in top
        ]

    for_sale = _rows(sell, STORE_VIEW_FOR_SALE_ROWS)
    wanted = _rows(want, STORE_VIEW_WANTED_ROWS)
    lead = "; ".join(
        f"{a['store']}: {a['listings']:,} listings, {a['inStock']:,} in stock, "
        f"{a['soldOut']:,} sold out, {a['wanted']:,} wanted"
        for a in summary
    )
    narrower = (
        f"Lists are the {STORE_VIEW_FOR_SALE_ROWS} in-stock and {STORE_VIEW_WANTED_ROWS} wanted "
        "lines with the most quantity. Ask find_trade store=<store> item=<item> for one line."
    )
    choices = [a["store"] for a in summary]
    warnings = [f"store shelf: {lead}.", *report.warnings]
    if many:
        # A model read "top 25 across all stores" as one store's whole shelf and said only 2
        # of 25 lines were there (COI-6354). Say the result is several stores and name each.
        ambiguity = (
            f"store={report.store_query!r} matched {len(choices):,} stores: "
            + "; ".join(f"{a['store']} ({a['inStock']:,} in stock)" for a in summary)
            + f". The lists hold the largest lines across all {len(choices):,}, so they are "
            "not any one store's shelf. Exact store names: "
            + "; ".join(repr(c) for c in choices)
            + "."
        )
        warnings.insert(0, ambiguity)
        narrower = (
            f"{len(choices):,} stores matched. The lists are the {STORE_VIEW_FOR_SALE_ROWS} "
            f"in-stock and {STORE_VIEW_WANTED_ROWS} wanted lines with the most quantity across "
            "all of them. Each store's exact name is in storeChoices."
        )
    elif narrowed_to:
        warnings.append(narrowed_to)
    payload: dict[str, Any] = {
        "view": "logistics",
        "fetchedAtISO": report.fetched_at_iso,
        "sourceBaseUrl": report.source_base_url,
        "live": report.live,
        "storeQuery": report.store_query,
        "storesMatched": len(stores),
        "storeResolvedFrom": report.store_resolved_from,
        **({"storeChoices": choices} if many else {}),
        "byStore": summary,
        "forSale": for_sale,
        "forSaleShown": f"{len(for_sale)} of {len(sell)}",
        "wanted": wanted,
        "wantedShown": f"{len(wanted)} of {len(want)}",
        "next": narrower,
        "warnings": warnings,
    }
    if item_filter:
        payload["itemFilter"] = item_filter
    md = [f"**Store shelf.** {lead}.", ""]
    if many:
        md += [f"**{len(choices):,} stores matched.** {warnings[0]}", ""]
    md.append(f"**In stock** ({len(for_sale)} of {len(sell)}, most quantity first):")
    md += [
        f"- {r['item']}: {r['quantity']:,g} at {r['price']:g} {r['currency']}"
        + (f" ({r['store']})" if many else "")
        for r in for_sale
    ] or ["- nothing in stock"]
    md += ["", f"**Wanted, store buying** ({len(wanted)} of {len(want)}):"]
    md += [
        f"- {r['item']}: wants {r['quantity']:,g}, pays {r['price']:g} {r['currency']}"
        + (f" ({r['store']})" if many else "")
        for r in wanted
    ] or ["- not buying anything"]
    md += ["", narrower]
    return payload, "\n".join(md)


def _apply_trade_item_filter(
    payload: dict[str, Any], item_filter: dict[str, Any], markdown: str
) -> str:
    """Put a name-match filter's note on the payload and atop the markdown."""
    line = item_filter["note"]
    payload["itemFilter"] = item_filter
    payload.setdefault("warnings", []).insert(0, f"item filter: {line}")
    return f"**Item filter.** {line}\n\n{markdown}"


def _item_filter_line(info: dict[str, Any]) -> str:
    if info["resolved"] is None:
        return f"- Item filter: `{info['query']}` could not be matched to one Eco item."
    return f"- Item filter: {info['resolved']}, {info['matched']:,} of {info['of']:,} ledger rows."


def _bound_rows(payload: dict[str, Any], limit: int, *keys: str) -> None:
    """Truncate unbounded detail arrays, and say what was dropped.

    Follows the `get_progression` pattern the rest of the surface already
    uses: a rich summary always survives, the detail rows are bounded, and the
    truncation announces itself rather than looking like the whole population.
    Silent truncation reads as "covered everything" when it did not.
    """
    if limit <= 0:
        return
    for key in keys:
        parent, leaf = _nested(payload, key)
        rows = parent.get(leaf) if parent is not None else None
        if parent is None or not isinstance(rows, list) or len(rows) <= limit:
            continue
        total = len(rows)
        parent[leaf] = rows[:limit]
        payload.setdefault("warnings", []).append(
            f"{key}: showing {limit:,} of {total:,} rows; the summary fields above "
            f"already cover every row, and {_MORE_ROWS_HINT}"
        )


def _partial_view_note(before: dict[str, int], shown: int) -> str | None:
    """Say what a trimmed model view is, or None when no board was cut.

    The boards run cheapest first, so a model that read five rows as the whole server
    reported that no edible food was for sale, the five cheapest being waste (COI-3440).
    """
    biggest = max(before.values(), default=0)
    if biggest <= shown:
        return None
    return (
        f"Each board shows only its {shown} cheapest rows, cheapest first, of up to {biggest}. "
        "This is not the list of what is for sale: an item missing from it may still be for "
        "sale, and cheap waste items lead the boards. Ask about one item by name, or one store, "
        "to see its offers."
    )


def _bound_overview_nested(payload: dict[str, Any], offers: int) -> None:
    """Cut the offers and buyers inside each kept overview row, with one warning each."""
    if offers <= 0:
        return
    for board, inner in _OVERVIEW_NESTED.items():
        cut = 0
        for row in payload.get(board) or []:
            lines = row.get(inner) if isinstance(row, dict) else None
            if isinstance(lines, list) and len(lines) > offers:
                cut += len(lines) - offers
                row[inner] = lines[:offers]
        if cut:
            payload.setdefault("warnings", []).append(
                f"{board}.{inner}: showing {offers:,} per row, {cut:,} more left out; "
                "ask about one item, store or currency for the rest"
            )


def _bound_nested_rows(payload: dict[str, Any], limit: int, key: str, inner: str) -> None:
    """Bound the ``inner`` list of every entry in ``payload[key]``, and say so.

    `_bound_rows` only sees top-level lists, so a list of groups each carrying
    its own growing list would slip past it. Each inner list gets the same
    `limit` and its own warning, so no group's truncation is silent (COI-2048).
    """
    if limit <= 0:
        return
    for group in payload.get(key) or []:
        rows = group.get(inner) if isinstance(group, dict) else None
        if not isinstance(rows, list) or len(rows) <= limit:
            continue
        total = len(rows)
        group[inner] = rows[:limit]
        payload.setdefault("warnings", []).append(
            f"{key}.{group.get('key')}.{inner}: showing {limit:,} of {total:,} rows; "
            f"{_MORE_ROWS_HINT}"
        )


def _bound_section_rows(payload: dict[str, Any], limit: int, section: str, key: str) -> None:
    """Bound ``payload[section][key]`` and warn at the top level, where callers look first.

    `_bound_rows` only sees top-level lists and would file its warning inside the
    section, below the caveats-first line (COI-757). The ``section.key:`` prefix
    names which list was cut (COI-1649).
    """
    if limit <= 0:
        return
    inner = payload.get(section)
    if not isinstance(inner, dict):
        return
    rows = inner.get(key)
    if not isinstance(rows, list) or len(rows) <= limit:
        return
    total = len(rows)
    inner[key] = rows[:limit]
    payload.setdefault("warnings", []).append(
        f"{section}.{key}: showing {limit:,} of {total:,} rows; the counts beside it "
        f"already cover every row, and {_MORE_ROWS_HINT}"
    )


# Paths in `compute_climate_payload`'s output. They once named `ClimateSnapshot.to_dict()`'s
# camelCase keys, which that payload lacks, so nothing was cut (COI-3153).
CLIMATE_SERIES = ("co2.series", "sea_level.series", "pollution.series", "temperature.series")
CLIMATE_ROWS = ("attribution.top_citizens", "attribution.top_stations")


def _nested(payload: dict[str, Any], path: str) -> tuple[dict[str, Any] | None, str]:
    """The dict holding a dotted path's last key, and that key. None when a step is missing."""
    *steps, leaf = path.split(".")
    node: Any = payload
    for step in steps:
        node = node.get(step) if isinstance(node, dict) else None
    return (node if isinstance(node, dict) else None), leaf


def _thin_series(payload: dict[str, Any], limit: int, *keys: str) -> None:
    """Thin time series in place, and say what was thinned.

    The curve-shaped sibling of `_bound_rows`. A head slice of a series reports
    the shape of day one and calls it the trend, so these get even spacing with
    the endpoints preserved. See eco-app#6076.
    """
    if limit <= 0:
        return
    for key in keys:
        parent, leaf = _nested(payload, key)
        points = parent.get(leaf) if parent is not None else None
        if parent is None or not isinstance(points, list):
            continue
        thinned, was_thinned = _downsample(points, limit)
        if not was_thinned:
            continue
        parent[leaf] = thinned
        payload.setdefault("warnings", []).append(
            f"{key}: thinned to {len(thinned):,} evenly-spaced samples of "
            f"{len(points):,} (endpoints preserved); {_MORE_SAMPLES_HINT}"
        )


def _downsample(points: list[Any], limit: int) -> tuple[list[Any], bool]:
    """Thin a time series to at most `limit` evenly-spaced samples.

    A curve is better served by even spacing than by a head slice: taking the
    first N samples of a 2,000-point population series would report the shape
    of day one and call it the trend.
    """
    if limit <= 0 or len(points) <= limit:
        return points, False
    if limit == 1:
        return [points[-1]], True
    step = (len(points) - 1) / (limit - 1)
    thinned = [points[round(i * step)] for i in range(limit)]
    thinned[0], thinned[-1] = points[0], points[-1]
    return thinned, True


def _format_climate_markdown(payload: dict[str, Any]) -> str:
    """Summarize a climate payload for an MCP text result."""
    server = payload["server"].get("description") or payload["server"].get("category") or "Eco"
    co2 = payload["co2"]
    sea = payload["sea_level"]
    poll = payload["pollution"]
    lines = [f"**{server} — climate: {payload['status']}**", "", payload["narrative"], ""]
    if co2.get("current") is not None:
        delta = (
            f" ({co2['change_pct']:+.2f}% since cycle start)"
            if co2.get("change_pct") is not None
            else ""
        )
        lines.append(f"- CO2: **{co2['current']:.1f} ppm**{delta}")
    if sea.get("current") is not None:
        rate = sea.get("rate_per_day")
        rate_str = f", {rate:+.4f}/day" if rate else ""
        lines.append(f"- Sea level: **{sea['current']:.3f}**{rate_str}")
    if poll.get("current") is not None:
        unit = poll.get("unit") or ""
        unit_suffix = unit if unit == "%" else f" {unit}" if unit else ""
        lines.append(
            f"- Ground pollution: **{poll['current']:.1f}{unit_suffix}** ({poll['source']})"
        )
        observation = poll.get("observation") or {}
        freshness = observation.get("freshness_state")
        latest_day = observation.get("latest_game_day")
        current_day = observation.get("current_game_day")
        if freshness == "stale":
            lines.append(
                "- Pollution source: **stale**. "
                f"Latest sample game day {latest_day:g}, current game day {current_day}."
            )
        elif freshness == "current":
            lines.append(
                f"- Pollution source: current at game day {latest_day:g} "
                f"for current game day {current_day}."
            )
        elif latest_day is not None:
            lines.append(
                f"- Pollution source: sample game day {latest_day:g}, freshness unknown because "
                "the source cadence is unavailable."
            )
    temp = payload.get("temperature") or {}
    if temp.get("current") is not None:
        risen = temp.get("risen")
        risen_str = f" (+{risen:.2f} since cycle start)" if risen else ""
        lines.append(f"- Avg temperature: **{temp['current']:.2f} °C**{risen_str}")
    earth = payload.get("earth_match")
    if earth:
        lines.append(f"- Real-world anchor: {earth['note']} ({earth['ppm']:.0f} ppm).")

    breakdown = payload.get("breakdown") or {}
    if breakdown.get("has_data"):
        lines.append("")
        lines.append("**CO2 sources & sinks (lifetime / per day):**")
        for label, key in (
            ("From pollution", "pollution"),
            ("From animals", "animals"),
            ("From plants", "plants"),
        ):
            b = breakdown[key]
            lines.append(f"- {label}: {b['lifetime']:+,.0f} ppm ({b['per_day']:+,.2f}/day)")
        lines.append(f"- Net: {breakdown['net_per_day']:+,.2f} ppm/day")

    explainer = payload.get("explainer") or []
    if explainer:
        lines.append("")
        lines.append("**What this means:**")
        lines.extend(f"- {sentence}" for sentence in explainer)
    attrib = payload["attribution"]
    if attrib.get("has_data"):
        lines.append("")
        lines.append("**Top polluting citizens:**")
        for entry in attrib.get("top_citizens") or []:
            lines.append(f"- {entry['name']}: {entry['count']:.0f}")
        if attrib.get("top_stations"):
            lines.append("")
            lines.append("**Top polluting stations:**")
            for entry in attrib.get("top_stations") or []:
                lines.append(f"- {entry['name']}: {entry['count']:.0f}")
    if not payload["admin_ok"]:
        lines.extend(["", "_Admin token unavailable — series + attribution data are empty._"])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Currency & money-supply card (meets DiscordLink Currency / Currencies)
# ---------------------------------------------------------------------------


def _format_currency_markdown(payload: dict[str, Any]) -> str:
    """Summarize a currency payload for an MCP text result."""
    server = payload["server"].get("description") or payload["server"].get("category") or "Eco"
    money = payload["money"]
    if payload["mode"] == "report":
        selected = payload.get("selected")
        if not selected:
            lines = [f"**{server} — currency `{payload.get('query')}`**", ""]
            lines.append("No currency by that name was found in the roster.")
            if payload["currencies"]:
                known = ", ".join(c["name"] for c in payload["currencies"][:12])
                lines.append(f"Known currencies: {known}.")
            return "\n".join(lines)
        kind = "minted / backed" if selected["isMinted"] else "personal / credit"
        lines = [
            f"**{selected['name']}** — {kind} currency ({server})",
            "",
            f"- Trades: **{selected['tradeCount']}**"
            + (f" · volume {selected['tradeVolume']:,.0f}" if selected["tradeVolume"] else ""),
        ]
        if selected["mintEvents"]:
            lines.append(
                f"- Minted issuance: **{selected['mintedAmount']:,.0f}**"
                f" across {selected['mintEvents']} mint event"
                f"{'' if selected['mintEvents'] == 1 else 's'}"
            )
        if selected.get("createdBy"):
            lines.append(f"- Created by: {selected['createdBy']}")
        holders = selected["holders"]
        if holders["reachable"] and holders["list"]:
            lines.append(
                f"- Top holders ({holders['accountsCounted']} accounts,"
                f" total {holders['totalHoldings']:,.0f}):"
            )
            for h in holders["list"]:
                who = f" ({h['holder']})" if h.get("holder") else ""
                lines.append(f"  - {h['account']}{who} — {h['balance']:,.0f}")
        elif holders["reachable"]:
            lines.append("- Top holders: _no accounts hold this currency yet_")
        else:
            lines.append(f"- Top holders: _{holders['note']}_")
        return "\n".join(lines)

    lines = [f"**{server} — currency market**", "", payload["narrative"], ""]
    # Name which measurement this is: the two counts disagreed by an order of magnitude on the live
    # server.
    if money.get("activeCurrenciesReported"):
        lines.append(
            f"- Active currencies: **{money['activeCurrenciesReported']}** "
            f"(server count) · {money['currencyIdsSeenInLedger']} seen in the trade ledger"
        )
    else:
        lines.append(
            f"- Currencies seen in the trade ledger: **{money['currencyIdsSeenInLedger']}**"
        )
    if money["hasSupplyData"]:
        lines.append(
            f"- Money supply: **{money['totalSupply']:,.0f}**"
            f" (players {money['personalWealth']:,.0f} · gov {money['governmentHoldings']:,.0f})"
        )
    if money["tradeValue7d"]:
        lines.append(f"- Trade value (7d): **{money['tradeValue7d']:,.0f}**")
    if payload["minted"]:
        lines.append("")
        lines.append("**Minted / backed:**")
        for c in payload["minted"][:10]:
            vol = f" · vol {c['tradeVolume']:,.0f}" if c["tradeVolume"] else ""
            mint = f"minted {c['mintedAmount']:,.0f} · " if c["mintedAmount"] else ""
            lines.append(f"- {c['name']} — {mint}{c['tradeCount']} trades{vol}")
    if payload["personal"]:
        lines.append("")
        lines.append("**Personal / credit:**")
        for c in payload["personal"][:10]:
            vol = f" · vol {c['tradeVolume']:,.0f}" if c["tradeVolume"] else ""
            lines.append(f"- {c['name']} — {c['tradeCount']} trades{vol}")
    if not payload["currencies"]:
        lines.append("_No currencies created or traded yet._")
    lines.append("")
    if payload.get("holders_reachable"):
        lines.append("_Open a currency's report for its live top-holder balances._")
    elif payload["currencies"]:
        lines.append(f"_Top holders: {payload['holders_unavailable_note']}_")
    if not payload["admin_ok"]:
        lines.append("")
        lines.append("_Admin token unavailable — roster + money-supply series are empty._")
    return "\n".join(lines)


def _eco_icon() -> Icon:
    """The Eco planet mark, embedded as a self-contained data-URI icon.

    Wired into the server's `initialize` response (`serverInfo.icons`) so clients
    that render server icons - the claude.ai / ChatGPT connector tile - show the
    Eco globe instead of a generic placeholder. Same shape as steam-ops'
    `_steam_icon`: the asset is committed at `assets/eco-icon.png` (the planet
    glyph from the official ECO wordmark, palette-compressed under 10KB for the
    ChatGPT icon cap) and read at import time, base64'd into a `data:` URI rather
    than served over HTTP so the icon rides inside the initialize payload itself.
    """
    png = files("eco_mcp_app.assets").joinpath("eco-icon.png").read_bytes()
    encoded = base64.b64encode(png).decode("ascii")
    return Icon.model_validate(
        {
            "src": f"data:image/png;base64,{encoded}",
            "mimeType": "image/png",
            "sizes": ["192x192"],
        }
    )


# What this server is for, sent on the MCP handshake so a client can tell which
# surface answers a question. Kept to what distinguishes this server from the
# others on a roster, since it is carried in the prompt on every turn.
def _recipe_items() -> list[dict[str, Any]]:
    """The recipe graph's items, so price_by_stage knows an item that never traded."""
    from .recipes import load_recipe_index

    return vocab_mod.item_vocabulary(load_recipe_index())


SERVER_INSTRUCTIONS = (
    "Live and historical data for the Sirens Eco game server, and reference "
    "data for Eco itself. Reach for this to answer what is happening in the "
    "world right now or what something costs: players and activity, stores "
    "and market prices, trades, crafting recipes and their inputs, skills and "
    "specialties, laws and elections, climate and pollution, species and "
    "ecoregions. It reads the game; it never changes it. Prices and stock "
    "move, so prefer a fresh call over an earlier answer in the same "
    "conversation. For what to sell or buy an item for, answer from "
    "price_by_stage alone. When it resolves no item or tag, say the word could not be "
    "matched to one Eco item and stop, with no guess, other game, or other price."
)


# Tools that never served their purpose, hidden from tools/list and refused by name until fixed.
# Delete a name to re-enable it.
DISABLED_TOOLS: frozenset[str] = frozenset()


def build_server(
    route_registry: DualRouteRegistry | None = None,
    disabled_tools: frozenset[str] = DISABLED_TOOLS,
) -> Server:
    """Construct the MCP Server with all handlers registered.

    Separated from `serve()` so it can be mounted in both the stdio transport
    (Claude Desktop) and the Streamable-HTTP transport (homelab FastAPI deploy).
    The icon + website ride on the Server object because the Streamable-HTTP
    path (StreamableHTTPSessionManager) derives its initialization options from
    the Server itself, not from build_initialization_options below.
    """
    dual_routes = route_registry if route_registry is not None else DualRouteRegistry()
    server: Server = Server(
        "eco-mcp-app",
        instructions=SERVER_INSTRUCTIONS,
        website_url=PUBLIC_SITE_URL,
        icons=[_eco_icon()],
    )

    @server.list_tools()
    async def list_tools() -> list[Tool]:
        listed = [tool for tool in dual_routes.mcp_tools() if tool.name not in disabled_tools]
        return with_reply_templates(listed)

    # Argument vocabularies for model-free callers (sirens-echo#8249). No
    # annotations, so no client pulls them into a prompt as grounding.
    @server.list_resources()
    async def list_resources() -> list[Resource]:
        return [
            Resource(
                uri=AnyUrl(vocab_mod.ITEMS_URI),
                name="eco-item-vocabulary",
                description="Every Eco item name, for matching a player's words to an item.",
                mimeType="application/json",
            ),
            Resource(
                uri=AnyUrl(vocab_mod.CURRENCIES_URI),
                name="eco-currency-vocabulary",
                description="Every named currency on the server, for a currency argument.",
                mimeType="application/json",
            ),
            Resource(
                uri=AnyUrl(vocab_mod.STORES_URI),
                name="eco-store-vocabulary",
                description="Every store name on the server, for find_trade's store argument.",
                mimeType="application/json",
            ),
            Resource(
                uri=AnyUrl(vocab_mod.PRICED_ITEMS_URI),
                name="eco-priced-item-vocabulary",
                description="Every item price_by_stage resolves, shorthand included.",
                mimeType="application/json",
            ),
            Resource(
                uri=AnyUrl(vocab_mod.WINDOWS_URI),
                name="eco-window-vocabulary",
                description="Phrases for a stretch of days, for get_trades's days.",
                mimeType="application/json",
            ),
            Resource(
                uri=AnyUrl(vocab_mod.STAGES_URI),
                name="eco-stage-vocabulary",
                description="Every upgrade stage with its shorthand, for price_by_stage's stage.",
                mimeType="application/json",
            ),
        ]

    @server.read_resource()
    async def read_resource(uri: AnyUrl) -> list[ReadResourceContents]:
        key = str(uri)
        if key == vocab_mod.ITEMS_URI:
            from .recipes import load_recipe_index

            entries = vocab_mod.item_vocabulary(load_recipe_index())
        elif key == vocab_mod.CURRENCIES_URI:
            entries = await _currency_vocabulary_entries()
        elif key == vocab_mod.STORES_URI:
            entries = await _store_vocabulary_entries()
        elif key == vocab_mod.PRICED_ITEMS_URI:
            price_norms = norms_mod.load()
            entries = price_norms.vocabulary(_recipe_items()) if price_norms else []
        elif key == vocab_mod.WINDOWS_URI:
            entries = vocab_mod.window_vocabulary()
        elif key == vocab_mod.STAGES_URI:
            from .upgrade_words import stage_vocabulary

            entries = stage_vocabulary()
        else:
            raise ValueError(f"unknown resource {key}")
        body = json.dumps({"entries": entries})
        return [ReadResourceContents(content=body, mime_type="application/json")]

    async def _dispatch_call_tool_raw(name: str, arguments: dict[str, Any]) -> CallToolResult:
        if name == "price_by_stage":
            args = arguments or {}
            price_norms = norms_mod.load()
            if price_norms is None:
                return CallToolResult(
                    content=[TextContent(type="text", text="the trade norms file is not bundled")],
                    isError=True,
                )
            ctx = await norms_mod.live_context(args.get("server"))
            stage_payload = price_norms.price_by_stage(
                args.get("item"), ctx, stage=args.get("stage"), catalog=_recipe_items()
            )
            return CallToolResult(
                content=[
                    TextContent(type="text", text=norms_mod.price_by_stage_markdown(stage_payload)),
                    TextContent(type="text", text=json.dumps(stage_payload)),
                ],
            )
        if name == "explain_item":
            from .wikidata import build_ecopedia_card

            item_name = (arguments or {}).get("name", "").strip() if arguments else ""
            category = (arguments or {}).get("category") if arguments else None
            if not item_name:
                err = "`name` is required (e.g. 'Iron', 'Oak', 'Bison')."
                return CallToolResult(
                    content=[TextContent(type="text", text=err)],
                    isError=True,
                )
            card = await build_ecopedia_card(
                item_name,
                category,
                include_image=bool((arguments or {}).get("include_image", False)),
            )
            card_dict = card.to_dict()
            md_lines = [f"**{card.title or card.name}**"]
            if card.category:
                md_lines[0] += f" — _{card.category}_"
            if card.description:
                md_lines.append("")
                md_lines.append(card.description)
            if card.facts:
                md_lines.append("")
                for label, value in card.facts:
                    md_lines.append(f"- **{label}**: {value}")
            if card.source_url:
                md_lines.append("")
                md_lines.append(f"Source: {card.source_url}")
            if card.not_found and not card.description:
                md_lines = [f"No Wikipedia / Wikidata entry found for '{card.name}'."]
            return CallToolResult(
                content=[
                    TextContent(type="text", text="\n".join(md_lines)),
                    TextContent(type="text", text=json.dumps(card_dict)),
                ],
            )

        if name == "get_crafting_atlas":
            server_arg = arguments.get("server") if arguments else None
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                atlas = await fetch_atlas(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            atlas_payload = atlas.to_dict()
            # Every array here grows with world size, and bounding one of six
            # left ~45 KB at limit=1. The summaries above are computed from the
            # full population, so they still describe every row. See #267.
            _bound_rows(
                atlas_payload,
                _resolve_limit(arguments or {}),
                "byCrafted",
                "byGathered",
                "byStation",
                "byCitizen",
                "byCitizenIterations",
                "byMiner",
                "flows",
            )
            return CallToolResult(
                content=[
                    TextContent(type="text", text=atlas_markdown(atlas)),
                    TextContent(type="text", text=json.dumps(atlas_payload)),
                ],
            )

        if name == "get_mods":
            mods_payload = await asyncio.to_thread(read_mods)
            _bound_rows(mods_payload, _resolve_limit(arguments or {}), "mods")
            return CallToolResult(
                content=[
                    TextContent(type="text", text=wave4_routes.mods_markdown(mods_payload)),
                    TextContent(type="text", text=json.dumps(mods_payload)),
                ],
            )

        if name == "get_world":
            server_arg = arguments.get("server") if arguments else None
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                activity = await fetch_world(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            world_text = world_markdown(activity)
            world_payload = activity.to_dict()
            # Seed, size and cluster centers live in one host file, not behind
            # any HTTP route. Null plus a warning when it is not mounted (COI-763).
            generator, generator_warning = await asyncio.to_thread(read_world_generator)
            world_payload["worldGenerator"] = generator
            if generator_warning:
                world_payload.setdefault("warnings", []).append(generator_warning)
            world_limit = _resolve_limit(arguments or {})
            # timeline is a day series, so it thins rather than truncating: a
            # head slice would report the first days and call it the history.
            _thin_series(world_payload, world_limit, "timeline")
            _bound_rows(
                world_payload,
                world_limit,
                "byCitizen",
                "byPolluter",
                "byObject",
                "hotspots",
            )
            _bound_nested_rows(world_payload, world_limit, "byCitizenByCategory", "players")
            return CallToolResult(
                content=[
                    TextContent(type="text", text=world_text),
                    TextContent(type="text", text=json.dumps(world_payload)),
                ],
            )

        if name == "get_trades":
            args = arguments or {}
            server_arg = args.get("server")
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                window = parse_window(args)
            except ValueError as e:
                # A JSON block too, or the dual-route layer swaps the text for a generic one.
                body = {"view": "error", "error": str(e), "message": str(e)}
                return CallToolResult(
                    content=[
                        TextContent(type="text", text=str(e)),
                        TextContent(type="text", text=json.dumps(body)),
                    ],
                    isError=True,
                )
            store_arg = (args.get("store") or "").strip()
            item_arg = (args.get("item") or "").strip()
            trade_norms = None
            resolved_item: str | None = None
            if item_arg:
                trade_norms = norms_mod.load()
                if trade_norms is None:
                    return CallToolResult(
                        content=[
                            TextContent(type="text", text="the trade norms file is not bundled")
                        ],
                        isError=True,
                    )
                resolved_item, _miss, _qualifier = trade_norms.find_qualified(
                    item_arg, _recipe_items()
                )
            norms_for_item = trade_norms
            item_ok = (
                (lambda row_item: norms_for_item.is_item(resolved_item, row_item))
                if norms_for_item is not None and resolved_item is not None
                else None
            )
            try:
                if store_arg or window.asked or item_ok is not None:
                    ledger = await fetch_trade_history(
                        base_url=server_arg,
                        api_key=api_key,
                        store=store_arg or None,
                        window=window,
                        item_ok=item_ok,
                        item_label=resolved_item,
                    )
                else:
                    ledger = await fetch_ledger(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            ledger_payload = ledger.to_dict()
            stale_warning = apply_freshness(ledger_payload, await _world_clock(server_arg))
            item_filter: dict[str, Any] | None = None
            if item_arg and trade_norms is not None:
                # Whole ledger first, so `limit` bounds the matches and not the newest rows.
                item_filter = _filter_trades_by_item(
                    ledger_payload,
                    trade_norms,
                    item_arg,
                    narrowed_of=ledger.scoped_before_item if item_ok is not None else None,
                )
            # Every one of these grows with the world: byItem with the item
            # catalogue, byCurrency with the currency roster, and topBuyers /
            # topSellers hold one row per trading citizen despite the name.
            # counts and totalCurrencyVolume stay whole. See #267.
            _bound_rows(
                ledger_payload,
                _resolve_limit(arguments or {}),
                "trades",
                "byItem",
                "byItemUnits",
                "byCurrency",
                "topBuyers",
                "topSellers",
                "topBuyersByUnits",
                "topSellersByUnits",
            )
            ledger_text = ledger_markdown(ledger)
            if stale_warning:
                ledger_text += f"\n- ⚠ {stale_warning}"
            if store_arg:
                unsure = stale_warning or (item_arg and resolved_item is None)
                ledger_payload["reply"] = None if unsure else ledger.reply
                # A miss is the whole answer, not an empty ledger to look past.
                if ledger_payload["reply"] and not (ledger.store_filter or {}).get("matched"):
                    ledger_text = ledger_payload["reply"]
            if item_filter is not None:
                ledger_text += "\n" + _item_filter_line(item_filter)
            return CallToolResult(
                content=[
                    TextContent(type="text", text=ledger_text),
                    TextContent(type="text", text=json.dumps(ledger_payload)),
                ],
            )

        if name == "get_civics":
            server_arg = arguments.get("server") if arguments else None
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                civics_report = await fetch_civics(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            civics_payload = civics_report.to_dict()
            _bound_rows(
                civics_payload,
                _resolve_limit(arguments or {}),
                "recentDemographics",
                "recentSettlements",
                "recentElections",
                "recentOutcomes",
                "topVoters",
            )
            return CallToolResult(
                content=[
                    TextContent(type="text", text=civics_markdown(civics_report)),
                    TextContent(type="text", text=json.dumps(civics_payload)),
                ],
            )

        if name == "get_progression":
            server_arg = arguments.get("server") if arguments else None
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                history = await fetch_history(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            progression_args = arguments or {}
            progression_payload = history.to_dict(
                include_citizens=bool(progression_args.get("include_timelines", False)),
                citizen=progression_args.get("citizen") or None,
            )
            # The crafted-upgrade half comes from the crafting atlas, so an unreachable exporter
            # leaves it null with a warning and never fails the history.
            craft_atlas: CraftingAtlas | None = None
            atlas_error: str | None = None
            try:
                craft_atlas = await fetch_atlas(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                atlas_error = f"{type(e).__name__}: {e}"
            tech, tech_warnings = build_tech_progression(history, craft_atlas, atlas_error)
            progression_payload["techProgression"] = tech
            progression_payload["warnings"].extend(tech_warnings)
            return CallToolResult(
                content=[
                    TextContent(
                        type="text",
                        text=history_markdown(history) + "\n" + tech_progression_markdown(tech),
                    ),
                    TextContent(type="text", text=json.dumps(progression_payload)),
                ],
            )

        if name == "get_stores":
            server_arg = arguments.get("server") if arguments else None
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                directory = await fetch_directory(base_url=server_arg, api_key=api_key)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            directory_payload = directory.to_dict()
            args = arguments or {}
            limit = _resolve_limit(args, default=STORES_ROW_LIMIT)
            roster_match = None
            if args.get("store"):
                roster = await live_roster(server_arg, api_key)
                if roster is not None:
                    roster_match = narrow_to_roster(directory_payload, args["store"], roster)
            if args.get("store") or args.get("item"):
                if roster_match is not None and roster_match.matched:
                    store_q = None
                else:
                    store_q = args.get("store")
                if store_q or args.get("item"):
                    _filter_directory(directory_payload, store_q, args.get("item"))
            elif limit > 0:
                _shorten_directory_lists(directory_payload, STORES_NESTED_LIMIT)
            _bound_rows(directory_payload, limit, "stores", "traders")
            if limit > 0:
                _fit_directory(directory_payload, STORES_MAX_JSON_BYTES)
            missing = None
            if args.get("store") and not args.get("item"):
                reply = None
                if roster_match is not None:
                    if not (directory_payload["stores"] or directory_payload["traders"]):
                        missing = missing_reply(args["store"], roster_match, roster)
                    reply = missing or owner_reply(roster_match, directory_payload)
                directory_payload["reply"] = reply
            return CallToolResult(
                content=[
                    TextContent(type="text", text=missing or directory_markdown(directory)),
                    TextContent(type="text", text=json.dumps(directory_payload)),
                ],
            )

        if name in ("get_recipes", "price_recipe"):
            from .cost import CostParams, annotate_payload
            from .labor_price import calorie_price
            from .recipes import filter_index, load_recipe_index, narrow_index_maps

            args = arguments or {}
            index = load_recipe_index()

            product = args.get("product")
            recipe_payload: dict[str, Any] = filter_index(
                index,
                product=product,
                skill=args.get("skill"),
                station=args.get("station"),
                ingredient=args.get("ingredient"),
            )

            wants_cost = name == "price_recipe" or _is_truthy_arg(args.get("cost"))
            if wants_cost:
                try:
                    prices = await market_mod.fetch_price_map(
                        base_url=args.get("server"), api_key=_resolve_recipe_admin_key()
                    )
                except (httpx.HTTPError, OSError):
                    prices = {}
                    _recipe_warn(
                        recipe_payload,
                        "cost: market unreachable, ingredient prices unavailable",
                    )
                annotate_payload(
                    recipe_payload,
                    index,
                    prices,
                    CostParams(
                        calorie_cost=float(
                            next(
                                (
                                    args[k]
                                    for k in ("calorie_price", "caloriePrice")
                                    if args.get(k) is not None
                                ),
                                calorie_price(),
                            )
                        ),
                        minute_cost=float(
                            args.get("minute_price") or args.get("minutePrice") or 0.0
                        ),
                    ),
                )
            if name == "price_recipe":
                for graph_key in ("byProduct", "bySkill", "byStation", "tags", "skills"):
                    recipe_payload.pop(graph_key, None)
                recipe_payload["indexScope"] = "omitted"
                recipe_payload["indexScopeNote"] = (
                    "price_recipe returns costed recipes only. Call get_recipes for "
                    "the byProduct / bySkill / byStation / tags graph index."
                )
            else:
                # Summary-first: the full graph is ~1,450 recipes and blows the response cap, so
                # bound it unless the caller opts out.
                limit = int(args.get("limit", 25) or 0)
                matched: list[Any] = list(recipe_payload.get("recipes") or [])
                total = len(matched)
                if limit and total > limit:
                    recipe_payload["recipes"] = matched[:limit]
                    _recipe_warn(
                        recipe_payload,
                        f"showing {limit} of {total:,} matching recipes; filter by product, "
                        "skill, station or ingredient, or raise `limit`",
                    )
                    # The maps have to follow the truncation, or a 25-recipe
                    # answer still carries the whole 1,450-recipe index.
                    narrow_index_maps(recipe_payload)
                recipe_payload["recipesMatched"] = total
                recipe_payload["recipesReturned"] = len(list(recipe_payload.get("recipes") or []))

            return CallToolResult(
                content=[
                    TextContent(type="text", text=_format_recipes_markdown(recipe_payload, name)),
                    TextContent(type="text", text=json.dumps(recipe_payload, default=str)),
                ],
            )

        if name == "get_region":
            server_arg = arguments.get("server") if arguments else None
            info_url = normalize_server_url(server_arg)
            try:
                payload = await ecoregion_mod.gather_ecoregion_payload(
                    info_url, api_key=_get_admin_token()
                )
            except httpx.HTTPError as e:
                return _unreachable_result("Eco worldlayers endpoint", e)
            return CallToolResult(
                content=[
                    TextContent(type="text", text=_format_ecoregion_markdown(payload)),
                    TextContent(type="text", text=json.dumps(payload)),
                ],
            )

        if name == "get_species":
            species_arg = (arguments or {}).get("name") or ""
            species_id = _resolve_species_id(species_arg)
            include_image = bool((arguments or {}).get("include_image", False))
            try:
                species_payload_obj = await species_mod.build_species_payload(
                    species_id, include_image=include_image
                )
            except httpx.HTTPError as e:
                failure = _fetch_failure(e)
                err_payload = {
                    "view": "error",
                    "message": f"Could not fetch species: {failure}",
                }
                return CallToolResult(
                    content=[
                        TextContent(type="text", text=f"**Species fetch failed:** {failure}"),
                        TextContent(type="text", text=json.dumps(err_payload)),
                    ],
                    isError=True,
                )
            species_payload = species_payload_obj.to_dict()
            # The image was never the problem: `population` alone is 219 KB. Thin the curve rather
            # than truncating it, since a head slice would report day one as the trend
            # (populationFirst / Latest / Delta already summarise).
            population_limit = _resolve_limit(arguments or {}, default=MCP_POPULATION_SAMPLES)
            samples = species_payload.get("population") or []
            thinned, was_thinned = _downsample(samples, population_limit)
            if was_thinned:
                species_payload["population"] = thinned
                species_payload["populationSampled"] = True
                species_payload["populationTotalSamples"] = len(samples)
                species_payload.setdefault("warnings", []).append(
                    f"population: thinned to {len(thinned):,} evenly-spaced samples of "
                    f"{len(samples):,} (endpoints preserved); {_MORE_SAMPLES_HINT}"
                )
            return CallToolResult(
                content=[
                    TextContent(type="text", text=_format_species_markdown(species_payload)),
                    TextContent(type="text", text=json.dumps(species_payload)),
                ],
            )

        if name == "get_government":
            server_arg = arguments.get("server") if arguments else None
            try:
                raw_gov = await fetch_eco_government(server_arg)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco server", e)
            gov_payload = to_government_payload(
                raw_gov, fetched_at_iso=datetime.now(UTC).isoformat()
            )
            # settlements and titles grow with the world and with government.
            # `scope` and `active_laws_count` above were computed from every row.
            settlements_total = len(gov_payload["settlements"])
            _bound_rows(
                gov_payload, _resolve_limit(arguments or {}), "settlements", "titles", "active_laws"
            )
            return CallToolResult(
                content=[
                    TextContent(
                        type="text",
                        text=_format_government_markdown(
                            gov_payload, settlements_total=settlements_total
                        ),
                    ),
                    TextContent(type="text", text=json.dumps(gov_payload)),
                ],
            )

        if name == "get_climate":
            server_arg = arguments.get("server") if arguments else None
            try:
                info = await fetch_eco_info(server_arg)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco server", e)
            # /info already gives DaysRunning; fall back to TimeSinceStart for
            # bootstrap servers that haven't ticked the daily counter yet.
            days_elapsed = int(info.get("DaysRunning") or 0)
            if days_elapsed <= 0:
                tss = info.get("TimeSinceStart")
                try:
                    days_elapsed = max(1, int(float(tss) / 3600.0))
                except (TypeError, ValueError):
                    days_elapsed = 1
            admin_token = os.environ.get("ECO_ADMIN_TOKEN") or _get_admin_token()
            default_admin_base = DEFAULT_ECO_INFO_URL.rsplit("/info", 1)[0]
            snapshot = await climate_mod.fetch_climate(
                server_arg,
                info=info,
                days_elapsed=days_elapsed,
                admin_token=admin_token,
                default_admin_base=default_admin_base,
            )
            payload = climate_mod.compute_climate_payload(snapshot)
            climate_markdown = _format_climate_markdown(payload)
            climate_limit = _resolve_limit(arguments or {})
            _thin_series(payload, climate_limit, *CLIMATE_SERIES)
            _bound_rows(payload, climate_limit, *CLIMATE_ROWS)
            _bound_rows(payload["polluters"], climate_limit, "devices")
            return CallToolResult(
                content=[
                    TextContent(type="text", text=climate_markdown),
                    TextContent(type="text", text=json.dumps(payload, default=str)),
                ],
            )

        if name == "get_currency":
            server_arg = arguments.get("server") if arguments else None
            currency_arg = (arguments.get("currency") if arguments else None) or None
            try:
                info = await fetch_eco_info(server_arg)
            except httpx.HTTPError as e:
                return _unreachable_result("Eco server", e)
            days_elapsed = int(info.get("DaysRunning") or 0)
            if days_elapsed <= 0:
                tss = info.get("TimeSinceStart")
                try:
                    days_elapsed = max(1, int(float(tss) / 3600.0))
                except (TypeError, ValueError):
                    days_elapsed = 1
            admin_token = os.environ.get("ECO_ADMIN_TOKEN") or _get_admin_token()
            default_admin_base = DEFAULT_ECO_INFO_URL.rsplit("/info", 1)[0]
            currency_snapshot = await currency_mod.fetch_currency(
                server_arg,
                info=info,
                days_elapsed=days_elapsed,
                admin_token=admin_token,
                default_admin_base=default_admin_base,
            )
            payload = currency_mod.compute_currency_payload(
                currency_snapshot, currency=currency_arg
            )
            # `currencies` + `personal` were 97% of the response and the only filter path led to
            # notFound, so a bounded roster is the workaround that works. Markdown first, off the
            # full roster.
            markdown = _format_currency_markdown(payload)
            # `minted` and `personal` partition the records `currencies` carries, so shipping them
            # as views sent every record twice.
            for key in ("minted", "personal"):
                rows = payload[key]
                if isinstance(rows, list):
                    payload[key] = [row["name"] for row in rows]
            _bound_rows(payload, _resolve_limit(arguments or {}), "currencies")
            return CallToolResult(
                content=[
                    TextContent(type="text", text=markdown),
                    TextContent(type="text", text=json.dumps(payload, default=str)),
                ],
            )

        if name == "get_market":
            server_arg = arguments.get("server") if arguments else None
            item_arg = (arguments.get("item") if arguments else None) or None
            currency_arg = (arguments.get("currency") if arguments else None) or None
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                intel = await market_mod.fetch_market(
                    base_url=server_arg,
                    api_key=api_key,
                    item=item_arg,
                    currency=currency_arg,
                )
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            market_payload = intel.to_dict()
            stale_warning = apply_freshness(market_payload, await _world_clock(server_arg))
            market_markdown = market_mod.market_markdown(intel)
            if stale_warning:
                market_markdown += f"\n- ⚠ {stale_warning}"
            # One optional field, present only when an item filter was passed. Null
            # with no warning when the item has no FRED mapping (the common case),
            # null with one when the lookup itself failed.
            if item_arg:
                benchmark, benchmark_warning = await benchmark_mod.fetch_benchmark(item_arg)
                market_payload["commodityBenchmark"] = benchmark
                if benchmark:
                    market_markdown += "\n" + benchmark_mod.benchmark_markdown(benchmark)
                if benchmark_warning:
                    market_payload["warnings"].append(benchmark_warning)
                    market_markdown += f"\n- ⚠ {benchmark_warning}"
            _bound_rows(market_payload, _resolve_limit(arguments or {}), "markets")
            return CallToolResult(
                content=[
                    TextContent(type="text", text=market_markdown),
                    TextContent(type="text", text=json.dumps(market_payload, default=str)),
                ],
            )

        if name == "find_trade":
            server_arg = arguments.get("server") if arguments else None
            item_arg = (arguments.get("item") if arguments else None) or None
            currency_arg = (arguments.get("currency") if arguments else None) or None
            store_arg = (arguments.get("store") if arguments else None) or None
            item_filter = _trade_item_filter(item_arg)
            api_key = os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()
            try:
                report = await fetch_logistics(
                    base_url=server_arg,
                    api_key=api_key,
                    item=item_arg,
                    item_ids=item_filter.pop("_ids", None) if item_filter else None,
                    currency=currency_arg,
                    store=store_arg,
                    # A model asking what is for sale gets shelves, not past trade prices.
                    live_only=MODEL_CALL.get() and not store_arg,
                )
            except httpx.HTTPError as e:
                return _unreachable_result("Eco exporter", e)
            if item_filter and item_filter["matchedBy"] == "tag" and not store_arg:
                tag_payload, tag_md = _tag_trade_view(report, item_filter)
                return CallToolResult(
                    content=[
                        TextContent(type="text", text=tag_md),
                        TextContent(type="text", text=json.dumps(tag_payload, default=str)),
                    ],
                )
            if store_arg and report.stores_matched and MODEL_CALL.get():
                if item_filter and item_filter["matchedBy"] == "tag":
                    item_filter["note"] = (
                        f"item={item_filter['query']!r} read as the Eco tag {item_filter['tag']} "
                        f"({item_filter['tagMembers']:,} items)"
                    )
                store_payload, store_md = _store_trade_view(report, item_filter)
                return CallToolResult(
                    content=[
                        TextContent(type="text", text=store_md),
                        TextContent(type="text", text=json.dumps(store_payload, default=str)),
                    ],
                )
            logistics_payload = report.to_dict()
            logistics_md = logistics_markdown(report)
            if item_filter and item_filter["matchedBy"] == "tag":
                # One store's shelf, narrowed to a tag, keeps its full rows.
                item_filter["note"] = (
                    f"item={item_filter['query']!r} read as the Eco tag {item_filter['tag']} "
                    f"({item_filter['tagMembers']:,} items)"
                )
            if item_filter:
                logistics_md = _apply_trade_item_filter(
                    logistics_payload, item_filter, logistics_md
                )
            overview = not store_arg and MODEL_CALL.get()
            limit = _resolve_limit(arguments or {}, OVERVIEW_ROWS if overview else MCP_ROW_LIMIT)
            if overview:
                # A model asks for limit=100, or 0, on its own (96 KB live). Every such limit is cut
                # to OVERVIEW_MAX_ROWS. The SPA reads this route over REST and keeps its 50 rows, or
                # all of them at limit=0.
                limit = min(limit or OVERVIEW_MAX_ROWS, OVERVIEW_MAX_ROWS)
                _bound_overview_nested(logistics_payload, OVERVIEW_OFFERS)
            boards = ("cheapest", "resale", "arbitrage", "supplyGaps", "marketSummaries")
            before = {key: len(logistics_payload.get(key) or []) for key in boards}
            _bound_rows(logistics_payload, limit, *boards, "stores")
            if overview:
                note = _partial_view_note(before, limit)
                if note:
                    logistics_payload["warnings"] = [
                        w
                        for w in logistics_payload.get("warnings", [])
                        if not any(w.startswith(f"{key}:") for key in boards)
                    ]
                    logistics_payload["coverageNote"] = note
                    logistics_md = f"**Partial view.** {note}\n\n{logistics_md}"
            return CallToolResult(
                content=[
                    TextContent(type="text", text=logistics_md),
                    TextContent(type="text", text=json.dumps(logistics_payload, default=str)),
                ],
            )

        if name != "get_server_status":
            raise ValueError(f"Unknown tool: {name}")

        server_arg = arguments.get("server") if arguments else None
        try:
            raw = await fetch_eco_info(server_arg)
        except httpx.HTTPError as e:
            return _unreachable_result("Eco server", e)

        raw["_fetchedAtISO"] = datetime.now(UTC).isoformat()

        payload = to_payload(raw)
        _bound_section_rows(payload, _resolve_limit(arguments or {}), "players", "onlineNames")
        return CallToolResult(
            content=[
                TextContent(type="text", text=_format_markdown(payload)),
                TextContent(type="text", text=json.dumps(payload)),
            ],
        )

    async def _dispatch_call_tool(name: str, arguments: dict[str, Any]) -> CallToolResult:
        result = await _dispatch_call_tool_raw(name, arguments)
        if name not in norms_mod.PRICE_FIELDS or result.isError:
            return reorder_result(result)
        ctx = await norms_mod.live_context((arguments or {}).get("server"))
        for index, block in enumerate(result.content):
            if not isinstance(block, TextContent):
                continue
            try:
                payload = json.loads(block.text)
            except (TypeError, ValueError):
                continue
            if not norms_mod.annotate(name, payload, ctx):
                break
            if name == "get_stores" and _resolve_limit(arguments or {}, STORES_ROW_LIMIT) > 0:
                _fit_directory(payload, STORES_MAX_JSON_BYTES)
            result.content[index] = TextContent(type="text", text=json.dumps(payload, default=str))
            if isinstance(result.structuredContent, dict):
                result.structuredContent = payload
            break
        return reorder_result(result)

    wave1_routes.register_wave1_routes(dual_routes, _dispatch_call_tool)
    wave2_routes.register_wave2_routes(dual_routes, _dispatch_call_tool)
    wave3_routes.register_wave3_routes(dual_routes, _dispatch_call_tool)
    wave4_routes.register_wave4_routes(dual_routes, _dispatch_call_tool)

    @server.call_tool()
    async def call_tool(name: str, arguments: dict[str, Any]) -> CallToolResult:
        if name in disabled_tools:
            return CallToolResult(
                content=[TextContent(type="text", text=f"{name} is disabled until it is fixed.")],
                isError=True,
            )
        if dual_routes.has_tool(name):
            result = await dual_routes.call_mcp(name, arguments)
        else:
            result = await _dispatch_call_tool(name, arguments)
        return _append_site_link(name, result, arguments)

    return instrument_mcp_server(server)


def build_initialization_options(server: Server) -> InitializationOptions:
    return InitializationOptions(
        server_name="eco-mcp-app",
        server_version="0.1.0",
        capabilities=server.get_capabilities(
            notification_options=NotificationOptions(),
            experimental_capabilities={},
        ),
        instructions=SERVER_INSTRUCTIONS,
        website_url=PUBLIC_SITE_URL,
        icons=[_eco_icon()],
    )


async def serve() -> None:
    """Stdio transport — the Claude Desktop entry point used by __main__.main()."""
    server = build_server()
    options = build_initialization_options(server)
    async with stdio_server() as (read, write):
        await server.run(read, write, options)
