"""A law's plain text by name, in any state, Removed included (COI-5150).

`get_government` shows Active laws only, so a law the server repealed a minute
ago vanishes from it. The Eco web API does not drop it: `/api/v1/laws` ignores
`byStates` and returns every law with its full `Description`, repealed ones
too (read live 2026-12-15, 11 laws, 8 of them Removed). This reads that feed
and nothing else, so it needs no game-server change and no restart.

Consumer: Sirens Echo, which attaches a repealed law's text to PreventGuard's
repeal alert. See docs/laws.md.
"""

from __future__ import annotations

from typing import Any

import httpx

from .server import _build_eco_url, _get_json, strip_law_markup

LAW_STATES: frozenset[str] = frozenset({"Active", "Removed", "Draft", "Proposed"})


def match_laws(laws: list[dict[str, Any]], name: str, state: str | None) -> list[dict[str, Any]]:
    """Laws named `name` (case-insensitive, exact) in `state`, newest id first.

    Law names are free text and the feed carries no settlement, so two
    settlements can both own a "Law". Id grows with creation, so the highest id
    is the likeliest repeal, and the caller is told how many shared the name.
    """
    wanted = name.strip().casefold()
    hits = [
        {
            "id": law.get("Id"),
            "name": law.get("Name") or "",
            "state": law.get("State"),
            "creator": law.get("Creator"),
            "text": strip_law_markup(law.get("Description")),
        }
        for law in laws
        if (law.get("Name") or "").strip().casefold() == wanted
        and (state is None or law.get("State") == state)
    ]
    hits.sort(key=lambda h: h["id"] if isinstance(h["id"], int) else -1, reverse=True)
    return hits


async def fetch_law_text(name: str, state: str | None, server: str | None = None) -> dict[str, Any]:
    """Read the laws feed once and return the matches for `name`."""
    url = _build_eco_url(server, "/api/v1/laws")
    async with httpx.AsyncClient(timeout=8.0) as client:
        raw = await _get_json(client, url)
    matches = match_laws(raw if isinstance(raw, list) else [], name, state)
    return {
        "view": "law_text",
        "name": name,
        "state": state,
        "matchCount": len(matches),
        "matches": matches,
    }
