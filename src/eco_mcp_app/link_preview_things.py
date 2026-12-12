"""Facts about one thing (an item, tag, recipe, species or store) for its preview.

Every number comes from the `/preview*` payload the page itself loads, and a price
is only ever said with the page's label for it ("typical past cycle", "live").
docs/frontend/link-previews.md, docs/frontend/price-norms.md.
"""

from __future__ import annotations

import asyncio
import re
import statistics
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import quote

from . import norms
from .crafting import prettify_eco_name
from .link_preview import (
    DESCRIPTION_LIMIT,
    TITLE_LIMIT,
    Preview,
    count,
    money,
    pack,
    plain,
    plural,
)

Fetch = Callable[[str], Awaitable[Any]]
Params = Mapping[str, str]

SITE_NAME = "Eco via Sirens"
# The tag page's own limits (pages/Tag.tsx).
# A tag up to TAG_ALL reads every member, as its page does. A broader one reads
# the first TAG_SHOWN, so a preview bot's 8 seconds are enough.
TAG_ALL = 60
TAG_SHOWN = 30
AT_ONCE = 4
# The item page stops trusting this cycle's sales alone below this many (COI-4517).
THIN_SALES = 5
# pages/UsesShopCheck.tsx and pages/Jobs.tsx. test_link_preview.py reads both there.
NOTABLE_PCT = 15
UNIVERSAL_SKILLS = frozenset({"self improvement", "survivalist"})


def _words(title: list[str | None], description: list[str | None], **card: Any) -> Preview:
    return Preview(
        title=pack(title, TITLE_LIMIT), description=pack(description, DESCRIPTION_LIMIT), **card
    )


def _listed(items: list[str], limit: int = 170) -> str | None:
    """As many names as fit one fact, then how many are left."""
    out: list[str] = []
    for name in items:
        if out and len(", ".join([*out, name])) > limit:
            break
        out.append(name)
    if not out:
        return None
    left = len(items) - len(out)
    return ", ".join(out) + (f" +{left} more" if left else "")


def item_page_id(item: str) -> str:
    return item[:-4] if item.endswith("Item") and len(item) > 4 else item


def spaced(ident: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", ident)


# ---------- the catalog, as lib/itemSearch.ts builds it ----------


@dataclass
class Catalog:
    names: dict[str, str]
    tags: dict[str, list[str]]
    recipes: list[dict[str, Any]]


async def catalog(fetch: Fetch) -> Catalog | None:
    graph = await fetch("/preview/recipes.json?limit=0")
    if not graph:
        return None
    names: dict[str, str] = {}
    for recipe in graph["recipes"]:
        for part in [recipe["product"], *recipe.get("byproducts", []), *recipe["ingredients"]]:
            if not part["isTag"] and not part["item"].endswith("Skill"):
                names.setdefault(part["item"], part["displayName"])
    tags: dict[str, list[str]] = {}
    for tag, ids in graph.get("tags", {}).items():
        members = [i for i in dict.fromkeys(ids) if i in names or i.endswith("Item")]
        for i in members:
            names.setdefault(i, spaced(i.removesuffix("Item")))
        if members:
            tags[tag] = sorted(members, key=lambda i: names[i].casefold())
    return Catalog(names, tags, graph["recipes"])


# ---------- prices ----------


@dataclass(frozen=True)
class Suggestion:
    ask: float
    bid: float
    sales: int


def suggest_price(trades: list[dict[str, Any]]) -> Suggestion | None:
    """The page's `suggestPrice` (lib/priceSuggestion.ts). A shared fixture holds them equal."""
    unpriced = (None, "", "Barter", "unknown")
    rows = sorted(
        (t["unitPrice"], max(1, t.get("eventCount") or 1))
        for t in trades
        if (t.get("unitPrice") or 0) > 0 and t.get("currency") not in unpriced
    )
    if not rows:
        return None
    total = sum(weight for _, weight in rows)

    def quantile(share: float) -> float:
        seen = 0
        for value, weight in rows:
            seen += weight
            if seen >= share * total:
                return float(value)
        return float(rows[-1][0])

    return Suggestion(ask=quantile(0.5), bid=quantile(0.25), sales=total)


def _norm(payload: dict[str, Any]) -> dict[str, Any]:
    """The item's norm with its payload's context folded in, as `hydrateNorms` does."""
    return {**(payload.get("normContext") or {}), **(payload.get("norm") or {})}


@dataclass(frozen=True)
class Fact:
    """One fact about one item: its title phrase, card figure, card row, and detail."""

    short: str
    headline: str
    label: str
    row: tuple[str, str]
    details: tuple[str, ...] = ()
    # Card rows under this fact's own figure, when it is the one that leads.
    under: tuple[tuple[str, str], ...] = ()


def price_fact(pivot: dict[str, Any]) -> Fact:
    """What the item page's "Suggested price" section says."""
    norm = _norm(pivot)
    suggestion = suggest_price(pivot.get("trades") or [])
    sales = suggestion.sales if suggestion else 0
    price = norm.get("referencePrice")
    if price is not None and sales < THIN_SALES:
        typical = norm.get("referenceBasis") == "typical-cycle"
        unit = "credits" if typical else (norm.get("referenceCurrency") or "credits")
        stage = f" at {norm['stage']}" if norm.get("basis") == "stage" and norm.get("stage") else ""
        kind = "typical past price" if typical else "usual price"
        details = [f"{money(norm['n'])} past sales over {count(norm.get('cycles') or 0)} cycles"]
        span = norm.get("indexRange") if typical else None
        row = (kind.capitalize(), f"{money(price)} {unit}")
        under: tuple[tuple[str, str], ...] = ()
        if span:
            low, high = money(price * span[0]), money(price * span[1])
            details.insert(0, f"past cycles ran from {low} to {high} credits")
            row = (row[0], f"{money(price)} {unit}, ran {low} to {high}")
            under = (("Range across past cycles", f"{low} to {high} credits"),)
        if suggestion:
            details.insert(
                0,
                f"this cycle so far: ask {money(suggestion.ask)}, bid {money(suggestion.bid)} "
                f"({plural(sales, 'sale')}, a guess)",
            )
        label = (
            f"typical past cycle, credits per unit{stage}"
            if typical
            else f"usual price, {unit} per unit{stage}"
        )
        short = f"{kind} {money(price)} {unit} per unit{stage}"
        return Fact(short, money(price), label, row, tuple(details), under)
    if suggestion:
        ask, bid = money(suggestion.ask), money(suggestion.bid)
        return Fact(
            f"ask {ask}, bid {bid} per unit ({plural(sales, 'sale')} this cycle)",
            ask,
            "price to ask, from this cycle's sales",
            ("Ask / bid this cycle", f"{ask} / {bid}"),
            (f"ask is the middle sale price, from {plural(sales, 'sale')} here",),
        )
    return Fact("no sale has a price yet", "?", "no sale has a price yet", ("Price", "none yet"))


def _offers(pivot: dict[str, Any], side: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    block = (pivot.get("summary") or {}).get(side) or {}
    return block, [o for o in block.get("offers") or [] if o.get("price") is not None]


def sale_fact(pivot: dict[str, Any]) -> Fact:
    block, offers = _offers(pivot, "supply")
    if not offers:
        none = "nobody is selling it right now"
        return Fact(none, "0", "on sale now", ("On sale now", "none"))
    live = bool((pivot.get("summary") or {}).get("live"))
    when = "on sale now" if live else "from past sales"
    low = min(offers, key=lambda o: o["price"])
    stock = count(block.get("totalQuantity") or 0) + ("+" if block.get("capped") else "")
    stores = plural(block.get("storeCount") or len(offers), "store")
    price, coin = money(low["price"]), plain(low.get("currency"))
    return Fact(
        f"{stock} {when} at {stores}, from {price} {coin}",
        price,
        f"cheapest {when}, {coin}",
        (when.capitalize(), f"{stock} at {stores}, from {price}"),
        (f"cheapest {when}: {price} {coin} at {plain(low.get('store'))}",),
    )


def buy_fact(pivot: dict[str, Any]) -> Fact:
    block, offers = _offers(pivot, "demand")
    if not offers:
        none = "nobody is asking to buy it right now"
        return Fact(none, "0", "wanted now", ("Wanted now", "none"))
    live = bool((pivot.get("summary") or {}).get("live"))
    when = "now" if live else "in past sales"
    best = max(offers, key=lambda o: o["price"])
    wanted = count(block.get("totalQuantity") or 0) + ("+" if block.get("capped") else "")
    buyers = plural(block.get("storeCount") or len(offers), "buyer")
    price, coin = money(best["price"]), plain(best.get("currency"))
    owner = plain(best.get("owner") or best.get("store"))
    return Fact(
        f"{wanted} wanted {when} by {buyers}, best offer {price} {coin}",
        price,
        f"best buy offer {when}, {coin}",
        (f"Wanted {when}", f"{wanted} by {buyers}, up to {price}"),
        (f"best buy offer {when}: {price} {coin} from {owner}",),
    )


def _made_from(recipe: dict[str, Any], cat: Catalog) -> str:
    parts = []
    for part in recipe["ingredients"]:
        name = spaced(part["item"]) if part["isTag"] else cat.names.get(part["item"])
        parts.append(f"{money(part['quantity'])} {name or part['displayName']}")
    station = prettify_eco_name(recipe.get("station") or "").removesuffix(" Object")
    return " + ".join(parts) + (f" at {station}" if station else " by hand")


def make_fact(makes: list[dict[str, Any]], cat: Catalog) -> Fact:
    if not makes:
        none = "no recipe makes it"
        return Fact(none, "-", none, ("Recipe", "none makes it"))
    made = _made_from(makes[0], cat)
    more = f" ({plural(len(makes), 'recipe')})" if len(makes) > 1 else ""
    return Fact(f"made from {made}{more}", made.split(" at ")[0], "made from", ("Made from", made))


def used_fact(cat: Catalog, page_id: str) -> Fact | None:
    """The page's "What it's used in": recipes taking the item, directly or through a tag."""
    ids = {f"{page_id}Item", page_id}
    holding = {tag for tag, members in cat.tags.items() if ids.intersection(members)}
    names = sorted(
        r["displayName"]
        for r in cat.recipes
        if any(p["item"] in (holding if p["isTag"] else ids) for p in r["ingredients"])
    )
    if not names:
        return None
    said = f"used in {plural(len(names), 'recipe')}"
    row = ("Used in", _listed(names, 40) or "")
    return Fact(said, count(len(names)), "recipes use it", row, (f"used in: {_listed(names)}",))


def crafted_fact(pivot: dict[str, Any]) -> Fact | None:
    total = pivot.get("craftQuantity") or 0
    if not total:
        return None
    who = [plain(c["name"]) for c in (pivot.get("summary") or {}).get("crafters", [])]
    made = f"{count(total)} made this cycle"
    by = (f"crafted by {_listed(who, 90)}",) if who else ()
    return Fact(made, count(total), "made this cycle", ("Made this cycle", count(total)), by)


def sort_makes(recipes: list[dict[str, Any]], page_id: str) -> list[dict[str, Any]]:
    return sorted(
        recipes,
        key=lambda r: (r["name"] != page_id, not r.get("isDefault"), r["displayName"].casefold()),
    )


# ---------- one thing ----------

ITEM_FACTS = ("price", "sale", "buy", "make", "used", "made")


def _spelled(known: Iterable[str], typed: str) -> str:
    """`typed` as the game spells it, in any capitals, or as typed (COI-4532)."""
    names = set(known)
    if typed in names:
        return typed
    return next((n for n in sorted(names) if n.casefold() == typed.casefold()), typed)


async def item_preview(fetch: Fetch, ident: str, show: str) -> Preview | None:
    """None for an item the site has never heard of, so no typed words reach a preview."""
    page_id = item_page_id(ident)
    cat = await catalog(fetch)
    if cat is None or not page_id:
        return None
    page_id = _spelled((item_page_id(i) for i in cat.names), page_id)
    spellings = (f"{page_id}Item", page_id)
    table = norms.load()
    known = next((i for i in spellings if i in cat.names or (table and table.key(i))), None)
    if known is None:
        return None
    index = await fetch(f"/preview/recipes.json?limit=0&product={quote(page_id)}")
    makes = sort_makes(index["recipes"], page_id) if index else []
    item = makes[0]["product"]["item"] if makes else spellings[0]
    pivot = await fetch(f"/preview/item.json?item={quote(item)}")
    if not pivot:
        return None
    name = (
        makes[0]["product"]["displayName"]
        if makes
        else cat.names.get(known) or prettify_eco_name(page_id)
    )
    facts: dict[str, Fact | None] = {
        "price": price_fact(pivot),
        "sale": sale_fact(pivot),
        "buy": buy_fact(pivot),
        "make": make_fact(makes, cat) if makes or show == "make" else None,
        "used": used_fact(cat, page_id),
        "made": crafted_fact(pivot),
    }
    aimed = show if facts.get(show) else "price"
    ordered = [facts[aimed], *(facts[k] for k in ITEM_FACTS if k != aimed)]
    told = [f for f in ordered if f is not None]
    lead = told[0]
    return _words(
        [f"{name}: {lead.short}", *(f.short for f in told[1:])],
        [d for f in told for d in f.details],
        subject=name,
        headline=lead.headline,
        label=lead.label,
        rows=(*lead.under, *(f.row for f in told[1:])),
    )


async def _pivots(fetch: Fetch, items: list[str]) -> list[dict[str, Any] | None]:
    gate = asyncio.Semaphore(AT_ONCE)

    async def one(item: str) -> dict[str, Any] | None:
        async with gate:
            return await fetch(f"/preview/item.json?item={quote(item)}")

    return list(await asyncio.gather(*(one(i) for i in items)))


async def tag_preview(fetch: Fetch, tag: str, show: str) -> Preview | None:
    cat = await catalog(fetch)
    if cat is not None:
        tag = _spelled(cat.tags, tag)
    if cat is None or tag not in cat.tags:
        return None
    members = cat.tags[tag]
    shown = members if len(members) <= TAG_ALL else members[:TAG_SHOWN]
    pivots = await _pivots(fetch, shown)
    if any(p is None for p in pivots):
        return None
    name = spaced(tag)
    typical, unit = False, "credits"
    values: list[float] = []
    comparable: list[float] = []
    per_member: list[str] = []
    rows: list[tuple[str, str]] = []
    on_sale, stock, stores = 0, 0.0, set[str]()
    held_any = False
    for item, pivot in zip(shown, pivots, strict=True):
        label = cat.names[item]
        norm = _norm(pivot or {})
        price = norm.get("referencePrice")
        if price is not None:
            values.append(price)
            typical = norm.get("referenceBasis") == "typical-cycle"
            unit = "credits" if typical else (norm.get("referenceCurrency") or "credits")
            if typical:
                comparable.append(price)
        figure = money(price) if price is not None else "no past sales"
        block, offers = _offers(pivot or {}, "supply")
        live = bool(((pivot or {}).get("summary") or {}).get("live"))
        held = ""
        if live and offers:
            on_sale += 1
            stock += block.get("totalQuantity") or 0
            stores.update(o["store"] for o in offers)
            held = (
                f"{count(block.get('totalQuantity') or 0)} in "
                f"{plural(block.get('storeCount') or len(offers), 'store')}"
            )
        per_member.append(f"{label} {figure}" + (f" ({held} now)" if held else ""))
        rows.append((label, f"{figure} // {held or 'none on sale'}"))
        held_any = held_any or bool(held)
    # The page leads with the median of the typical prices, so the link does too.
    if comparable:
        typical, unit = True, "credits"
    kind = "typical past price" if typical else "usual price"
    ran = ""
    if comparable:
        low, high = money(min(comparable)), money(max(comparable))
        spread = money(statistics.median(comparable))
        ran = "" if low == high else f", ran {low} to {high}"
        price_short = f"{kind} {spread} {unit} per unit"
        if ran:
            price_short += f" (median, {low} to {high})"
    elif values:
        low, high = money(min(values)), money(max(values))
        spread = low if low == high else f"{low} to {high}"
        price_short = f"{kind} {spread} {unit} per unit"
    else:
        spread, price_short = "?", "no past sales yet"
    sale_short = (
        f"{count(stock)} on sale now across {plural(len(stores), 'store')}"
        if on_sale
        else "none on sale right now"
    )
    basis = "typical past cycle" if typical else "usual price"
    listed = f"{len(members)} items"
    if len(members) > len(shown):
        listed = f"first {len(shown)} of {count(len(members))} items"
    aimed = "sale" if show == "sale" else "price"
    short = {"price": price_short, "sale": sale_short}
    other = "sale" if aimed == "price" else "price"
    # One fact per member, so the whole list packs as far as the space goes.
    stocked = ", with live stock" if held_any else ""
    description = f"{basis.capitalize()}, {unit} per unit{stocked}: "
    fitted = 0
    for entry in per_member:
        rest = len(per_member) - fitted - 1
        tail = f" +{rest} more" if rest else ""
        joined = description + (", " if fitted else "") + entry
        if len(joined + tail) > DESCRIPTION_LIMIT:
            break
        description, fitted = joined, fitted + 1
    if fitted < len(per_member):
        description += f" +{len(per_member) - fitted} more"
    takers = sum(1 for r in cat.recipes if any(p["item"] == tag for p in r["ingredients"]))
    takes = "recipe takes" if takers == 1 else "recipes take"
    if takers:
        description = pack([description, f"{count(takers)} {takes} any {name}"], DESCRIPTION_LIMIT)
    if not held_any:
        rows = [(label, figure.split(" // ")[0]) for label, figure in rows]
    used = f"{count(takers)} {takes} it" if takers else None
    return Preview(
        title=pack([f"{name}: {short[aimed]}", short[other], listed, used], TITLE_LIMIT),
        description=description,
        subject=f"Any {name}",
        headline=count(stock) if aimed == "sale" else spread,
        label=(
            f"{'median ' if ran else ''}{basis}, {unit} per unit{ran}"
            + ("" if held_any else ", none on sale now")
            if aimed == "price"
            else f"on sale now across {plural(len(stores), 'store')} // prices: {basis}"
            if held_any
            else f"on sale right now // prices: {basis}"
        ),
        rows=tuple(rows),
    )


async def recipe_preview(fetch: Fetch, ident: str, show: str) -> Preview | None:
    cat = await catalog(fetch)
    if cat is None:
        return None
    recipe = next((r for r in cat.recipes if r["name"] == ident), None)
    if recipe is None:
        return await item_preview(fetch, ident, show)
    made = _made_from(recipe, cat)
    item = recipe["product"]["item"]
    pivot = await fetch(f"/preview/item.json?item={quote(item)}")
    facts = [price_fact(pivot), sale_fact(pivot), buy_fact(pivot)] if pivot else []
    name = recipe["displayName"]
    skill = (recipe.get("skill") or {}).get("name")
    needs = f"needs {prettify_eco_name(skill).removesuffix(' Skill')}" if skill else None
    yields = f"makes {money(recipe['product']['quantity'])} {recipe['product']['displayName']}"
    return _words(
        [f"{name} recipe: {made}", *(f.short for f in facts)],
        [yields, needs, *(d for f in facts for d in f.details)],
        subject=f"{name} recipe",
        headline=made.split(" at ")[0],
        label="made from",
        rows=tuple(f.row for f in facts),
    )


async def species_preview(fetch: Fetch, ident: str, show: str) -> Preview | None:
    region = await fetch("/preview/get_region.json")
    listed = ((region or {}).get("speciesRisk") or {}).get("species") or []
    want = ident.casefold().removesuffix("species")
    match = next((s for s in listed if s["name"].casefold().removesuffix("species") == want), None)
    if match is None:
        return None
    profile = await fetch(f"/preview/get_species.json?name={quote(ident)}&limit=0") or {}
    name = plain(profile.get("name") or prettify_eco_name(match["name"]))
    alive = profile.get("populationLatest")
    alive = match.get("current") if alive is None else alive
    if alive is None:
        return None
    delta = profile.get("populationDelta")
    moved = f"{delta:+,.0f} this cycle" if delta is not None else "change unknown"
    state = str(match.get("state") or "").replace("_", " ")
    peak = match.get("observedPeak")
    return _words(
        [f"{name}: {count(alive)} alive now", moved, state],
        [
            match.get("reason"),
            f"peak seen this cycle {count(peak)}" if peak is not None else None,
            plain(profile.get("wikiExtract")) or None,
        ],
        subject=name,
        headline=count(alive),
        label="alive now",
        rows=(
            ("This cycle", moved),
            ("Trend", state or "unknown"),
            *((("Peak seen", count(peak)),) if peak is not None else ()),
        ),
    )


def _universal(skill: str) -> bool:
    return prettify_eco_name(skill).lower().replace(" skill", "").strip() in UNIVERSAL_SKILLS


async def store_preview(fetch: Fetch, key: str, show: str) -> Preview | None:
    """What /uses/shop-check says about one store."""
    directory, market = await asyncio.gather(
        fetch("/preview/stores.json?limit=0"), fetch("/preview/market.json")
    )
    store = next((s for s in (directory or {}).get("stores", []) if s["storeKey"] == key), None)
    if store is None or not market:
        return None
    medians: dict[str, dict[str, Any]] = {}
    for row in (market or {}).get("markets", []):
        medians.setdefault(row["item"], row)
    flagged, lines, rows = 0, [], []
    for sold in store["topItems"]:
        row = medians.get(sold["item"]) or {}
        median, average = row.get("medianPrice"), sold.get("avgUnitPrice")
        verdict = ""
        if average is not None and median:
            delta = (average - median) / median * 100
            over, under = delta > NOTABLE_PCT, delta < -NOTABLE_PCT
            flagged += over or under
            verdict = "over market" if over else "under market" if under else "at market"
        price = "no price" if average is None else money(average)
        middle = f", market middle {money(median)}" if median else ""
        lines.append(f"{sold['pretty']} {price}{middle}" + (f" ({verdict})" if verdict else ""))
        rows.append((sold["pretty"], f"{price} {verdict}".strip()))
    label, owner = plain(store["label"]), plain(store["owner"])
    items, far = plural(len(rows), "item"), f"{count(flagged)} priced far from the market"
    return _words(
        [f"{label} ({owner}): {items}, {far}", plural(store["tradeCount"], "trade") + " on record"],
        ["Average sale price this cycle: " + (_listed(lines, 280) or "nothing sold yet")],
        subject=label,
        headline=count(flagged),
        label=f"of {items} far from market // average sale price this cycle",
        rows=tuple(rows),
    )
