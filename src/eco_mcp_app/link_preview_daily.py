"""The link preview for `/daily`: one day's headline numbers (COI-4536).

The words come from `/preview/daily.json`, which is what the page reads. docs/daily.md.
"""

from __future__ import annotations

from typing import Any

from .link_preview import Preview, count, plain, plural
from .link_preview_things import SITE_NAME, Fetch, Params, _listed, _words


def _facts(day: dict[str, Any]) -> list[str | None]:
    trades = day["trades"]
    top, moves = day.get("topItems") or [], (day.get("moves") or {}).get("rows") or []
    made = (day.get("crafted") or {}).get("items") or []
    wanted = day.get("wanted") or []
    return [
        f"Most traded: {_listed([plain(r['pretty']) for r in top[:3]])}" if top else None,
        f"{plural(trades['units'], 'unit')} moved between {plural(trades['people'], 'player')}",
        f"{plain(moves[0]['pretty'])} at {moves[0]['ratio']:g}x its typical price"
        if moves
        else None,
        f"Most made: {_listed([plain(r['pretty']) for r in made[:3]])}" if made else None,
        f"Wanted, none for sale: {_listed([plain(r['pretty']) for r in wanted[:3]])}"
        if wanted
        else None,
    ]


async def daily_preview(fetch: Fetch, params: Params) -> Preview | None:
    asked = params.get("day", "").strip()
    if asked and not (asked.isascii() and asked.isdigit() and len(asked) < 5):
        return None
    day = await fetch(f"/preview/daily.json?day={asked}" if asked else "/preview/daily.json")
    if not day or not day.get("trades"):
        return None
    trades, number = day["trades"], day["day"]
    so_far = "" if day["closed"] else " so far"
    headline = f"Day {number} on {SITE_NAME}{so_far}: {plural(trades['count'], 'trade')}"
    if trades["items"]:
        headline += f" in {plural(trades['items'], 'item')}"
    return _words(
        [headline],
        _facts(day),
        subject=f"Day {number} trade and craft",
        headline=count(trades["count"]),
        label=f"trades{so_far} // below: most traded",
        rows=tuple(
            (plain(r["pretty"]), plural(r["trades"], "trade")) for r in day.get("topItems", [])[:5]
        ),
        # The day is always in the address, so a link posted today keeps its day.
        query=(("day", str(number)),),
    )
