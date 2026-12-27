"""`get_replay`: an authenticated, summarised query over the replay mod's events (COI-2828).

The rows come from `eco_replay.main.fetch_events`, the same client behind `/replay/api`, so
the mod endpoint, the JSONL file and the mock set all answer here. The upstream is the Eco
web server's admin surface, which the MCP tools reach with the admin key, so the caller
passes none. Rows carry no `body`: a body can hold a chat line, and the position is what
answers "where did this happen".
"""

from __future__ import annotations

import asyncio
import json
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from .dual_routes import DualRouteRegistry, DualRouteResult
from .public_routes import (
    LIMIT_DESCRIPTION,
    READ_ONLY_ANNOTATIONS,
    JsonObjectOutput,
)

# The most the mod returns in one call, and how many rows the summaries are drawn from.
SCAN_ROWS = 1000
SUMMARY_ROWS = 15
_POSITION_KEYS = ("position", "Position", "location", "Location", "actionLocation")
_POSITION = re.compile(r"-?\d+(?:\.\d+)?")


class ReplayInput(BaseModel):
    """Filters for the newest matching events, paged back with `beforeId`."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    citizen: str | None = Field(
        default=None, description="Only this citizen's events, spelled as the game does."
    )
    type: str | None = Field(
        default=None,
        description="Only this action type, as the game names it (for example PlaceBlock).",
    )
    since: int | None = Field(
        default=None,
        ge=0,
        description="Only events at or after this Unix time, in seconds.",
    )
    before_id: int | None = Field(
        default=None,
        ge=1,
        alias="beforeId",
        description=(
            "Only events with a smaller id. Pass the last call's `nextBeforeId` to read "
            "the next older page."
        ),
    )
    limit: int = Field(default=50, ge=0, description=LIMIT_DESCRIPTION)


def parse_position(value: Any) -> list[int] | None:
    """`"(120, 64, -85)"` as `[120, 64, -85]`. None for anything that is not three numbers."""
    if isinstance(value, dict):
        value = [value.get(axis) for axis in ("x", "y", "z")]
    if isinstance(value, list | tuple):
        numbers = value
    elif isinstance(value, str):
        numbers = _POSITION.findall(value)
    else:
        return None
    if len(numbers) != 3:
        return None
    try:
        return [round(float(n)) for n in numbers]
    except (TypeError, ValueError):
        return None


def row_position(row: dict[str, Any]) -> list[int] | None:
    """The position a row's `body` records, under whichever key the action used."""
    body = row.get("body")
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            return None
    if not isinstance(body, dict):
        return None
    for key in _POSITION_KEYS:
        if key in body:
            return parse_position(body[key])
    return None


def summarise(
    rows: list[dict[str, Any]], *, total: int | None, mock: bool, filters: dict[str, Any]
) -> dict[str, Any]:
    """Counts over every scanned row, then all of them as `events` for the caller to bound."""
    positions = [row_position(r) for r in rows]
    by_citizen = Counter(str(r.get("citizen") or "?") for r in rows)
    by_type = Counter(str(r.get("type") or "?") for r in rows)
    by_position = Counter(tuple(p) for p in positions if p is not None)
    ids = [r["id"] for r in rows if isinstance(r.get("id"), int)]
    times = [r["unixTime"] for r in rows if isinstance(r.get("unixTime"), int)]

    def top(counter: Counter[Any], key: str) -> list[dict[str, Any]]:
        return [{key: name, "count": n} for name, n in counter.most_common(SUMMARY_ROWS)]

    payload: dict[str, Any] = {
        "view": "replay",
        "mockData": mock,
        "filters": filters,
        "recordedTotal": total,
        "scanned": len(rows),
        "oldestUnixTime": min(times) if times else None,
        "newestUnixTime": max(times) if times else None,
        "byCitizen": top(by_citizen, "citizen"),
        "byType": top(by_type, "type"),
        "byPosition": [
            {"position": list(p), "count": n} for p, n in by_position.most_common(SUMMARY_ROWS)
        ],
        "events": [
            {
                "id": r.get("id"),
                "unixTime": r.get("unixTime"),
                "type": r.get("type"),
                "citizen": r.get("citizen"),
                "position": row_position(r),
            }
            for r in rows
        ],
        # A full scan means older rows may match, so hand back the cursor to read them.
        "nextBeforeId": min(ids) if ids and len(rows) >= SCAN_ROWS else None,
        "warnings": [],
    }
    if len(by_citizen) > SUMMARY_ROWS or len(by_type) > SUMMARY_ROWS:
        payload["warnings"].append(
            f"byCitizen and byType list the top {SUMMARY_ROWS} of {len(by_citizen):,} citizens "
            f"and {len(by_type):,} types; narrow with citizen or type for the rest"
        )
    if payload["nextBeforeId"] is not None:
        payload["warnings"].append(
            f"scanned the newest {SCAN_ROWS:,} matching events and older ones exist; "
            "pass nextBeforeId as beforeId to read them"
        )
    return payload


def replay_markdown(payload: dict[str, Any]) -> str:
    """The readable block that precedes the JSON block."""
    if payload["scanned"] == 0:
        return "## Replay\n\nNo recorded events match."
    head = f"## Replay ({payload['scanned']:,} events scanned"
    if payload.get("recordedTotal") is not None:
        head += f" of {payload['recordedTotal']:,} recorded"
    lines = [head + ")", ""]
    if payload["mockData"]:
        lines += ["- Mock data: no replay source is configured, so these are canned rows.", ""]
    citizens = ", ".join(f"{r['citizen']} {r['count']}" for r in payload["byCitizen"])
    types = ", ".join(f"{r['type']} {r['count']}" for r in payload["byType"])
    lines += [f"- By citizen: {citizens}", f"- By type: {types}"]
    return "\n".join(lines)


def register_replay_route(
    registry: DualRouteRegistry,
    *,
    resolve_key: Callable[[], str | None],
    bound_rows: Callable[..., None],
) -> None:
    """Register `get_replay` as an MCP-only tool (no dedicated REST route)."""
    if registry.has_tool("get_replay"):
        return

    @registry.register(
        name="get_replay",
        title="Eco - recorded player actions",
        description=(
            "Query the replay recorder's log of what citizens did: each action's id, time, "
            "type, citizen and world position. Answers 'who did X, where, and when', such as "
            "who harvested a plot that another player has claimed, by filtering on citizen, "
            "type and since (Unix seconds) and comparing positions with the claim. The reply "
            "is a summary first: counts by citizen, type and position over up to 1,000 of the "
            "newest matching events, then the newest `limit` rows without their bodies. "
            "Older events are read by passing `nextBeforeId` back as beforeId. Needs the "
            "server's admin access, which this app holds, so the caller passes no key. "
            "A `mockData` of true means no replay source is configured."
        ),
        rest_path=None,
        rest_method="GET",
        input_model=ReplayInput,
        output_model=JsonObjectOutput,
        annotations=READ_ONLY_ANNOTATIONS,
    )
    async def handler(request: BaseModel) -> DualRouteResult[JsonObjectOutput]:
        # Imported here: eco_replay pulls in this package's telemetry at import time.
        from eco_replay import main as replay

        args = ReplayInput.model_validate(request.model_dump(by_alias=True))
        key = await asyncio.to_thread(resolve_key)
        try:
            rows = await replay.fetch_events(
                citizen=args.citizen,
                type_=args.type,
                limit=SCAN_ROWS,
                since=args.since,
                before_id=args.before_id,
                api_key=key,
            )
            total = (await replay.fetch_stats(api_key=key))["total"]
        except replay.ReplayUpstreamUnavailableError:
            message = "The replay chronicle is temporarily unavailable."
            return DualRouteResult(
                text=f"**Replay unavailable:** {message}",
                payload=JsonObjectOutput({"view": "error", "message": message}),
                is_error=True,
                rest_status=502,
            )
        filters = {
            "citizen": args.citizen,
            "type": args.type,
            "since": args.since,
            "beforeId": args.before_id,
        }
        payload = summarise(
            rows,
            total=total,
            mock=replay.using_mock(),
            filters={k: v for k, v in filters.items() if v is not None},
        )
        bound_rows(payload, args.limit, "events")
        return DualRouteResult(text=replay_markdown(payload), payload=JsonObjectOutput(payload))
