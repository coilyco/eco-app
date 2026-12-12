"""What one URL's link preview says: the type, the packing, and the cache.

The words come from `link_preview_pages`, which reads the same `/preview*`
payloads the page reads. docs/frontend/link-previews.md.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime

log = logging.getLogger(__name__)

# How much Discord shows of each.
TITLE_LIMIT = 256
DESCRIPTION_LIMIT = 350

FRESH_S = 120.0
STALE_S = 1800.0
MAX_ENTRIES = 512

# A scraper waits for the facts. A person's browser never shows them, so it barely waits.
BOT_BUDGET_S = 8.0
PERSON_BUDGET_S = 0.3
_BOT = re.compile(
    r"bot|facebookexternalhit|whatsapp|mastodon|cardyb|embedly|preview|crawler|spider", re.I
)

_MARKUP = re.compile(r"</?(?:color|style|icon|b|i|size|link)\b[^>]*>", re.I)


@dataclass(frozen=True)
class Preview:
    title: str
    description: str
    # The card: what it is about, the one big figure, and what that figure is.
    subject: str
    headline: str
    label: str
    rows: tuple[tuple[str, str], ...] = ()
    # The query that names this entity and fact, carried by og:url and the card URL.
    query: tuple[tuple[str, str], ...] = ()
    # When the facts were read. Left out of the digest, so a re-read is not a new card.
    read_at: str = ""

    def digest(self) -> str:
        """Changes when the picture would, so a scraper re-fetches a moved price."""
        seen = repr((self.subject, self.headline, self.label, self.rows))
        return hashlib.sha256(seen.encode()).hexdigest()[:12]


def plain(text: object) -> str:
    """Game strings without Eco's markup, on one line."""
    bare = _MARKUP.sub("", str(text or "")).replace("\u2014", "-")
    return " ".join(bare.split())


def money(value: float) -> str:
    """The page's `formatMoney`: two decimals at most, thousands separated."""
    text = f"{value:,.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def count(value: float) -> str:
    return f"{round(value):,}"


def plural(n: float, one: str, many: str | None = None) -> str:
    return f"{count(n)} {one if round(n) == 1 else many or one + 's'}"


def pack(facts: Sequence[str | None], limit: int, sep: str = " // ") -> str:
    """Whole facts in order, densest first. One that does not fit is skipped, never cut,
    except a first fact longer than the whole limit."""
    out = ""
    for fact in facts:
        if not fact:
            continue
        joined = f"{out}{sep}{fact}" if out else fact
        if len(joined) <= limit:
            out = joined
        elif not out:
            out = fact[: limit - 1].rstrip() + "…"
    return out


def budget_for(user_agent: str) -> float:
    return BOT_BUDGET_S if _BOT.search(user_agent) else PERSON_BUDGET_S


Build = Callable[[], Awaitable["Preview | None"]]


class PreviewCache:
    """Recent previews by URL. A slow or failed read serves the last one, or none,
    and the read keeps running so the next request has it."""

    def __init__(self) -> None:
        self._done: OrderedDict[str, tuple[float, Preview | None]] = OrderedDict()
        self._running: dict[str, asyncio.Task[Preview | None]] = {}

    async def get(self, key: str, build: Build, budget: float) -> Preview | None:
        held = self._done.get(key)
        age = time.monotonic() - held[0] if held else None
        if held and age is not None and age < FRESH_S:
            return held[1]
        stale = held[1] if held and age is not None and age < STALE_S else None
        task = self._running.get(key)
        if task is None or task.done() or task.get_loop() is not asyncio.get_running_loop():
            task = asyncio.create_task(self._fill(key, build))
            self._running[key] = task
        try:
            fresh = await asyncio.wait_for(asyncio.shield(task), budget)
        except TimeoutError:
            return stale
        return fresh if fresh is not None else stale

    async def _fill(self, key: str, build: Build) -> Preview | None:
        try:
            preview = await build()
        except Exception:  # a preview must never break the page it describes
            log.exception("link preview failed for %s", key)
            return None
        finally:
            self._running.pop(key, None)
        if preview is not None:
            preview = replace(preview, read_at=f"read {datetime.now(UTC):%H:%M} UTC")
        self._done[key] = (time.monotonic(), preview)
        self._done.move_to_end(key)
        while len(self._done) > MAX_ENTRIES:
            self._done.popitem(last=False)
        return preview
