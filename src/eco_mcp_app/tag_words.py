"""A player's words to an Eco tag, and a tag priced as one answer (COI-4522).

`price_by_stage` resolved items only, so "wood log pricing" missed while the website
answered it. The rules here are the ones the site's search box used to hold
(frontend/src/lib/itemSearch.ts), moved server-side so every surface reads one answer.
docs/frontend/item-search.md.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .recipes import RecipeIndex, load_recipe_index
from .tag_prices import recipe_parts, tag_items

if TYPE_CHECKING:
    from .norms import LiveContext, Norms

# The members a tag answer lists. The broadest tags hold over a thousand items, and
# the tag page stops at the same count before "Show all" (docs/frontend/tag-prices.md).
MEMBER_CAP = 100

# Words that ask about a price rather than name a thing. Stripped from the two ends
# only, so a name that happens to hold one in the middle keeps it.
_ASKING = frozenset(
    (
        "a an the my some any of for is are does do how much what whats i should can price prices "
        "pricing priced cost costs value worth sell selling buy buying charge pay paying check "
        "suggested usual reference find lookup go goes at to"
    ).split()
)
_PUNCTUATION = re.compile(r"[?!.,\"'\u2019]")


@dataclass(frozen=True)
class Phrase:
    text: str
    # The words ended in "tag", so the player means the tag over a same-named item.
    wants_tag: bool


def strip_asking(query: str) -> Phrase:
    """The thing a question names: "how much is a birch log worth?" asks about "birch log"."""
    words = _PUNCTUATION.sub("", query).split()
    wants_tag = False
    while words:
        last = words[-1].lower()
        if last == "tag":
            wants_tag = True
        elif last not in _ASKING:
            break
        words.pop()
    while words and words[0].lower() in _ASKING:
        words.pop(0)
    return Phrase(" ".join(words), wants_tag)


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _forms(text: str) -> list[str]:
    k = _key(text)
    return [k, re.sub(r"ies$", "y", k), re.sub(r"es$", "", k), re.sub(r"s$", "", k)]


def _spaced(tag: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", tag)


@dataclass(frozen=True)
class Tag:
    tag: str
    name: str
    aliases: tuple[str, ...]
    members: dict[str, str]


def _head_aliases(name: str, members: dict[str, str]) -> tuple[str, ...]:
    """Wood's members are almost all "<kind> Log", so players call the tag "wood log".
    Derived from the members, so a mod's tag gets the same treatment."""
    counts: dict[str, int] = {}
    for label in members.values():
        head = label.split(" ")[-1]
        counts[head] = counts.get(head, 0) + 1
    head, n = max(counts.items(), key=lambda kv: kv[1])
    already = head.lower() in name.lower().split(" ")
    if len(members) > 1 and n * 2 > len(members) and not already:
        return (f"{name} {head}",)
    return ()


_catalog: tuple[RecipeIndex, list[Tag]] | None = None


def tags() -> list[Tag]:
    """Every tag whose members include an item, from the recipe graph the server serves."""
    global _catalog
    index = load_recipe_index()
    if _catalog is not None and _catalog[0] is index:
        return _catalog[1]
    parts = recipe_parts(index)
    found = []
    for tag in index.tags:
        members = tag_items(index, parts, tag)
        if members:
            name = _spaced(tag)
            found.append(Tag(tag, name, _head_aliases(name, members), members))
    _catalog = (index, found)
    return found


def find_tag(text: str) -> Tag | None:
    """The tag a phrase names, by its own name, then by a name its members give it."""
    forms = _forms(text)
    if not forms[0]:
        return None
    catalog = tags()
    # A tag's own name outranks another tag's derived alias.
    for form in forms:
        for tag in catalog:
            if _key(tag.name) == form:
                return tag
    for form in forms:
        for tag in catalog:
            if any(_key(alias) == form for alias in tag.aliases):
                return tag
    return None


def tag_answer(norms: Norms, tag: Tag, query: str | None, ctx: LiveContext) -> dict[str, Any]:
    """Every member of the tag with the price it usually sells for, cheapest first.

    A member's price is the item page's usual price (`Norms.lookup`), so the tag and
    the item cannot disagree. Members with no trades yet follow the priced ones."""
    rows: list[dict[str, Any]] = []
    for item, label in tag.members.items():
        norm = norms.lookup(item, None, None, ctx)
        rows.append(
            {
                "item": label,
                "itemId": item,
                "price": norm.get("referencePrice"),
                "n": norm.get("n", 0),
            }
        )
    rows.sort(key=lambda r: (r["price"] is None, r["price"] or 0.0, r["item"]))
    priced = [r["price"] for r in rows if r["price"] is not None]
    out: dict[str, Any] = {
        "query": query,
        "resolved": None,
        "kind": "tag",
        "tag": tag.tag,
        "tagName": tag.name,
        "currency": norms.reference_currency(ctx),
        "cycle": ctx.cycle,
        "liveStage": ctx.stage,
        "memberCount": len(rows),
        "pricedCount": len(priced),
        # Member prices carry 4 places, so a 2-place median could round past the range.
        "median": round(statistics.median(priced), 4) if priced else None,
        "range": [min(priced), max(priced)] if priced else None,
        "members": rows[:MEMBER_CAP],
    }
    if not ctx.home:
        out["note"] = "norms describe the Sirens server only"
    out["reply"] = tag_reply(out)
    return out


def tag_reply(payload: dict[str, Any]) -> str:
    """The one-line answer `{{reply}}` templates, inside the 280-character template cap."""
    name, total = payload["tagName"], payload["memberCount"]
    if payload.get("note"):
        return f"{name} tag, {total} items: {payload['note']}."
    if not payload["pricedCount"]:
        return f"{name} tag, {total} items, none with a recorded trade yet."
    low, high = payload["range"]
    head = (
        f"{name} tag, {total} items, usually {payload['median']:.2f} {payload['currency']} "
        f"(median of {payload['pricedCount']}, {low:.2f} to {high:.2f})."
    )
    top = [f"{r['item']} {r['price']:.2f}" for r in payload["members"] if r["price"] is not None]
    top = top[:3]
    while top:
        text = f"{head} Cheapest: {', '.join(top)}."
        if len(text) <= 280:
            return text
        top.pop()
    return head


def tag_markdown(payload: dict[str, Any]) -> str:
    """The readable block for a tag answer: one line per member, cheapest first."""
    head = f"**{payload['tagName']}** tag, {payload['memberCount']} items"
    if payload.get("note") or not payload["pricedCount"]:
        return str(payload["reply"])
    lines = [
        f"{head}, usual price in {payload['currency']}: median {payload['median']:.2f} of "
        f"{payload['pricedCount']} priced, range {payload['range'][0]:.2f} to "
        f"{payload['range'][1]:.2f}"
    ]
    for row in payload["members"]:
        price = "no trades yet" if row["price"] is None else f"{row['price']:.2f}"
        lines.append(f"- {row['item']}: {price}")
    if payload["memberCount"] > len(payload["members"]):
        lines.append(f"The first {len(payload['members'])} of {payload['memberCount']} are listed.")
    return "\n".join(lines)
