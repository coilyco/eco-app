"""Keep one closed day of `/daily` before the game server merges its detail (COI-4536).

    just daily-snapshot 1

Reads the public page data, drops player names, and writes data/daily/. Commit the file.
docs/daily.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

import httpx

from eco_mcp_app.daily import anonymized, saved_path


def refusal(day: dict[str, Any]) -> str | None:
    """Why this day must not be saved, or None. A saved file is served as the whole day."""
    if not day.get("closed"):
        return f"day {day.get('day')} is still under way"
    if day.get("source") != "live":
        return f"day {day.get('day')} is {day.get('source')}, not a full live read"
    if not day.get("trades") or day.get("crafted") is None:
        return "trades or crafting could not be read"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("day", type=int)
    parser.add_argument("--base", default="https://eco.coilyco.ai")
    args = parser.parse_args()
    reply = httpx.get(f"{args.base}/preview/daily.json", params={"day": args.day}, timeout=60)
    reply.raise_for_status()
    day = reply.json()
    if why := refusal(day):
        print(f"not saved: {why}", file=sys.stderr)
        return 1
    path = saved_path(day["cycle"], day["day"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(anonymized(day), indent=2) + "\n", encoding="utf-8")
    print(path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
