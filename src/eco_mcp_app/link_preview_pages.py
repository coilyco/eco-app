"""Which facts each route's link preview says: the overview pages, and the router.

One thing's facts are in link_preview_things.py. docs/frontend/link-previews.md.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import replace
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .crafting import prettify_eco_name
from .link_preview import Preview, count, money, plain, plural
from .link_preview_daily import daily_preview
from .link_preview_things import (
    ITEM_FACTS,
    SITE_NAME,
    Fetch,
    Params,
    _listed,
    _universal,
    _words,
    catalog,
    item_page_id,
    item_preview,
    recipe_preview,
    species_preview,
    store_preview,
    tag_preview,
)

_BRIEF = Path("data/server_brief.json")
# A read the server could not make: "CurrencyTrade: ConnectError: ...". The payload
# still answers 200 with empty lists, which a preview would turn into "none".
_UNREAD = re.compile(r"\b\w*(?:Error|Timeout|Exception)\b")


def _whole(fetch: Fetch) -> Fetch:
    """`fetch`, answering None for a payload that says part of it went unread."""

    async def read(url: str) -> Any:
        payload = await fetch(url)
        warnings = payload.get("warnings") if isinstance(payload, dict) else None
        return None if any(_UNREAD.search(str(w)) for w in warnings or []) else payload

    return read


# ---------- overviews ----------


def _cycle_name(status: dict[str, Any]) -> str:
    found = re.search(r"\bcycle\s+(\d+)\b", str(status["server"].get("description")), re.I)
    return f"cycle {found[1]}" if found else "this cycle"


async def home_preview(fetch: Fetch) -> Preview | None:
    status, ledger, atlas, climate = await asyncio.gather(
        fetch("/preview.json"),
        fetch("/preview/get_trades.json?limit=0"),
        fetch("/preview/get_crafting_atlas.json?limit=0"),
        fetch("/preview/get_climate.json"),
    )
    if not status or "players" not in status:
        return None
    players, cycle = status["players"], status.get("cycle") or {}
    online = f"{count(players.get('online') or 0)} online now"
    meteor = cycle.get("meteor") or {}
    days = cycle.get("daysUntilMeteor")
    if meteor.get("state") == "destroyed":
        strike = "meteor destroyed"
    elif days is not None:
        strike = f"meteor in {plural(days, 'day')}"
    else:
        strike = None
    day = cycle.get("daysRunning")
    age = f"day {day}" if day is not None else None
    names = [plain(n) for n in players.get("onlineNames") or []]
    spent = None
    if ledger and ledger.get("totalTrades"):
        spent = (
            f"{plural(ledger['totalTrades'], 'trade')}, "
            f"{money(ledger.get('totalCurrencyVolume') or 0)} spent"
        )
    crafts = None
    if atlas and atlas.get("totalEvents"):
        top = atlas.get("byCrafted") or []
        crafts = f"{count(atlas['totalEvents'])} crafts" + (
            f", most made {prettify_eco_name(top[0][0])}" if top else ""
        )
    co2 = ((climate or {}).get("co2") or {}).get("current")
    air = f"CO2 {count(co2)} ppm, climate {climate['status']}" if co2 is not None else None
    title = f"{SITE_NAME}, {_cycle_name(status)}: {online}"
    return _words(
        [title, strike, age, spent],
        [f"Online: {_listed(names)}" if names else None, crafts, air, "Join in the Discord"],
        subject=f"{SITE_NAME}, {_cycle_name(status)}",
        headline=count(players.get("online") or 0),
        label="players online now",
        rows=tuple(
            (k, v)
            for k, v in (
                ("Meteor", ", ".join(x for x in (strike, age) if x)),
                ("Trades", spent),
                ("Crafts", crafts),
                ("Air", air),
                ("Online", _listed(names, 55)),
            )
            if v
        ),
    )


async def mods_preview(fetch: Fetch) -> Preview | None:
    brief = json.loads(_BRIEF.read_text(encoding="utf-8"))
    groups = [(g["group"], [m["name"] for m in g["items"]]) for g in brief["mods"]]
    names = [n for _, members in groups for n in members]
    benched = [m["name"] for m in brief.get("benched") or []]
    total = f"{plural(len(names), 'mod')} on the server"
    return _words(
        [f"{SITE_NAME}: {total}", f"{len(benched)} benched" if benched else None],
        [_listed(names, 260), f"Sitting out: {_listed(benched, 80)}" if benched else None],
        subject="Mods on the server",
        headline=count(len(names)),
        label="mods running",
        rows=tuple((group, _listed(members, 50) or "") for group, members in groups),
    )


async def jobs_preview(fetch: Fetch) -> Preview | None:
    meta, specialties, board = await asyncio.gather(
        fetch("/jobs/api/v1/meta"),
        fetch("/jobs/api/v1/specialties"),
        fetch("/preview/logistics.json"),
    )
    # Made-up rows stay off a preview, which carries no "FAKE DATA" banner.
    if not specialties or (meta or {}).get("mockData"):
        return None
    rows = [s for s in specialties if not _universal(s["specialty"])]
    held = [s for s in rows if s["covered"]]
    holders = [
        f"{s['specialty']}: {', '.join(plain(h['player']) for h in s['holders'])}" for s in held
    ]
    one_deep = sum(1 for s in rows if s["total"] and s["covered"] <= 1)
    wanted = _gaps(board)[:3]
    return _words(
        [
            f"{SITE_NAME} jobs, live: {len(held)} of {len(rows)} specialties covered",
            f"{one_deep} held by one player or nobody active" if one_deep else None,
        ],
        [*holders, f"Wanted, not for sale: {_listed([w[0] for w in wanted])}" if wanted else None],
        subject="Jobs",
        headline=f"{len(held)} / {len(rows)}",
        label="specialties with an active player",
        rows=tuple(
            (s["specialty"], _listed([plain(h["player"]) for h in s["holders"]], 40) or "")
            for s in held
        ),
    )


def _gaps(board: dict[str, Any] | None) -> list[tuple[str, str]]:
    """Wanted but not for sale, most wanted first, as (item, what buyers pay)."""
    gaps = sorted((board or {}).get("supplyGaps", []), key=lambda g: -g["demandQty"])
    out = []
    for gap in gaps:
        pays = gap.get("buyPrice")
        offer = f", buyers pay {money(pays)} {plain(gap['currency'])}" if pays is not None else ""
        out.append((gap["itemPretty"], f"{count(gap['demandQty'])} wanted{offer}"))
    return out


def _movers(market: dict[str, Any] | None) -> list[str]:
    out = []
    for trend, word in (("rising", "up"), ("falling", "down")):
        rows = [m for m in (market or {}).get("markets", []) if m.get("trend") == trend]
        rows.sort(key=lambda m: -abs(m.get("trendDeltaPct") or 0))
        out += [
            f"{m['itemPretty']} {word} {abs(m.get('trendDeltaPct') or 0):.0f}%" for m in rows[:2]
        ]
    return out


def _medians(market: dict[str, Any] | None) -> list[tuple[str, str]]:
    return [
        (m["itemPretty"], f"{money(m['medianPrice'])} {plain(m['currency'])}")
        for m in (market or {}).get("markets", [])
        if m.get("medianPrice") is not None
    ]


async def trade_preview(fetch: Fetch) -> Preview | None:
    market, board, ledger = await asyncio.gather(
        fetch("/preview/market.json"),
        fetch("/preview/logistics.json"),
        fetch("/preview/get_trades.json?limit=0"),
    )
    if not (market and board and ledger):
        return None
    trades = ledger.get("totalTrades") or 0
    spent = money(ledger.get("totalCurrencyVolume") or 0)
    stores = board["totalStores"]
    offers = board["totalOffers"]
    movers, medians, wanted = _movers(market), _medians(market), _gaps(board)
    traded = [f"{name} {price}" for name, price in medians[:6]]
    return _words(
        [
            f"{SITE_NAME} market, live: {plural(trades, 'trade')}",
            f"{spent} spent",
            f"{plural(offers, 'offer')} in {plural(stores, 'store')}",
            _listed(movers, 80),
        ],
        [
            f"Middle price this cycle: {_listed(traded)}" if traded else None,
            f"Wanted: {_listed([f'{n} ({w})' for n, w in wanted[:3]])}" if wanted else None,
        ],
        subject="What to buy, sell, and ship",
        headline=count(trades),
        label="trades this cycle // below: middle price this cycle",
        rows=tuple(medians[:8]) or tuple(wanted[:8]),
    )


async def crafting_preview(fetch: Fetch) -> Preview | None:
    atlas = await fetch("/preview/get_crafting_atlas.json?limit=0")
    if not atlas or not atlas.get("totalEvents"):
        return None

    def top(key: str) -> list[tuple[str, str]]:
        return [
            (prettify_eco_name(i).removesuffix(" Object"), count(n))
            for i, n in atlas.get(key, [])[:5]
        ]

    made, gathered, stations = top("byCrafted"), top("byGathered"), top("byStation")

    def said(label: str, rows: list[tuple[str, str]]) -> str | None:
        return f"{label}: {_listed([f'{n} {c}' for n, c in rows])}" if rows else None

    total = count(atlas["totalEvents"])
    return _words(
        [
            f"{SITE_NAME} crafting, live: {total} crafts and gathers",
            said("most made", made[:2]),
            said("most gathered", gathered[:2]),
        ],
        [said("Made", made), said("Gathered", gathered), said("Busiest stations", stations[:3])],
        subject="Crafting atlas",
        headline=total,
        label="crafts and gathers this cycle",
        rows=tuple(made[:4] + gathered[:4]),
    )


async def items_preview(fetch: Fetch) -> Preview | None:
    index = await fetch("/preview/items.json")
    if not index or not index.get("items"):
        return None
    things = [r for r in index["items"] if not r["item"].endswith("Species")]
    traded = [r for r in things if r["tradeCount"] > 0]
    rows = []
    for row in (traded or things)[:8]:
        said = [plural(row["tradeCount"], "sale")] if row["tradeCount"] else []
        said += [f"{count(row['craftCount'])} made"] if row["craftCount"] else []
        rows.append((prettify_eco_name(row["item"]), ", ".join(said)))
    total = f"{plural(len(things), 'item')} this cycle"
    return _words(
        [f"{SITE_NAME} items, live: {total}", f"{len(traded)} sold so far"],
        ["Busiest: " + (_listed([f"{n} ({s})" for n, s in rows], 300) or "none yet")],
        subject="Every item the world has touched",
        headline=count(len(things)),
        label="items traded or made this cycle",
        rows=tuple(rows),
    )


async def recipes_preview(fetch: Fetch, params: Params) -> Preview | None:
    graph = await fetch("/preview/recipes.json?limit=0")
    if not graph:
        return None
    rows = graph["recipes"]
    skill, station, ingredient = (params.get(k, "") for k in ("skill", "station", "ingredient"))
    filtered, query, what = rows, [], ""
    if skill and skill in graph["bySkill"]:
        filtered = [r for r in filtered if (r.get("skill") or {}).get("name") == skill]
        query.append(("skill", skill))
        what += f" for {prettify_eco_name(skill).removesuffix(' Skill')}"
    if station and station in graph["byStation"]:
        filtered = [r for r in filtered if r.get("station") == station]
        query.append(("station", station))
        what += f" at {prettify_eco_name(station).removesuffix(' Object')}"
    takes = {p["item"] for r in rows for p in r["ingredients"]}
    if ingredient and ingredient in takes:
        filtered = [r for r in filtered if any(p["item"] == ingredient for p in r["ingredients"])]
        query.append(("ingredient", ingredient))
        what += f" using {prettify_eco_name(ingredient)}"
    names = sorted(r["displayName"] for r in filtered)
    total = plural(len(filtered), "recipe") + what
    counts = graph["counts"]
    whole = f"{counts['skills']} skills, {counts['stations']} stations, {counts['tags']} tags"

    def biggest(key: str) -> list[tuple[str, str]]:
        ranked = sorted(graph[key].items(), key=lambda kv: -len(kv[1]))[:5]
        return [
            (prettify_eco_name(i).removesuffix(" Skill").removesuffix(" Object"), count(len(r)))
            for i, r in ranked
        ]

    skills, stations = biggest("bySkill"), biggest("byStation")
    lists: list[str | None] = [
        f"{label}: {_listed([f'{n} {c}' for n, c in ranked], 150)}"
        for label, ranked in (("Most recipes by skill", skills), ("By station", stations))
    ]
    return _words(
        [f"{SITE_NAME}: {total}", None if what else whole],
        [_listed(names, 320)] if what else lists,
        subject=f"Eco recipes{what}",
        headline=count(len(filtered)),
        label="ways to craft",
        rows=tuple((n, "") for n in names[:8]) if what else tuple(skills),
        query=tuple(query),
    )


async def civics_preview(fetch: Fetch) -> Preview | None:
    report = await fetch("/preview/civics.json?limit=0")
    if not report or report.get("totalEvents") is None:
        return None
    turnout = report.get("turnoutRate")
    rows = [
        ("Homesteads started", report.get("homesteadsStarted")),
        ("Settlements founded", report.get("settlementsFounded")),
        ("Elections started", report.get("electionsStarted")),
        ("Votes cast", report.get("votesCast")),
        ("Citizens gained", report.get("citizensGained")),
        ("Citizens lost", report.get("citizensLost")),
        ("Residency moves", report.get("residencyMoves")),
    ]
    rows = sorted(((k, v) for k, v in rows if v is not None), key=lambda r: -r[1])
    said = [f"{label.lower()} {count(value)}" for label, value in rows]
    total = f"{plural(report['totalEvents'], 'civic event')} this cycle"
    voted = f"{round(turnout * 100)}% voted" if turnout is not None else None
    return _words(
        [f"{SITE_NAME} civics, live: {total}", voted, *said[:3]],
        [_listed(said, 320)],
        subject="Civics and governance",
        headline=count(report["totalEvents"]),
        label="civic events this cycle",
        rows=tuple((label, count(value)) for label, value in rows),
    )


async def uses_preview(fetch: Fetch) -> Preview | None:
    board, food = await asyncio.gather(
        fetch("/preview/logistics.json"), fetch("/preview/food.json")
    )
    if not (board and food):
        return None
    restock = sum(1 for f in food.get("signals", []) if f.get("signal") == "restock")
    rows = [
        ("Wanted, not for sale", plural(len(board["supplyGaps"]), "item")),
        ("Buy low, sell high", plural(len(board["arbitrage"]), "item")),
        ("Food to restock", plural(restock, "food")),
        ("Stores trading", count(board["totalStores"])),
        ("Offers on shelves", count(board["totalOffers"])),
    ]
    said = [f"{label.lower()}: {value}" for label, value in rows]
    wanted = [f"{n}: {w}" for n, w in _gaps(board)[:3]]
    return _words(
        [f"{SITE_NAME} economy, live", *said],
        [
            f"Live buy offers: {_listed(wanted, 240)}" if wanted else None,
            "Where to buy and sell, how to price, what to make",
        ],
        subject="What the economy needs",
        headline=count(len(board["supplyGaps"])),
        label="items wanted but not for sale, live",
        rows=tuple(rows[1:]),
    )


async def demand_preview(fetch: Fetch) -> Preview | None:
    board = await fetch("/preview/logistics.json")
    if not board:
        return None
    wanted = _gaps(board)
    total = f"{plural(len(wanted), 'item')} wanted but not for sale"
    top = [f"{n}: {w}" for n, w in wanted]
    return _words(
        [f"In demand, live: {total}", *top[:3]],
        [f"Live buy offers: {_listed(top, 310)}" if top else None],
        subject="What's in demand right now",
        headline=count(len(wanted)),
        label="items wanted but not for sale, live",
        rows=tuple(wanted[:8]),
    )


def _named(rows: list[dict[str, Any]], said: list[str]) -> tuple[tuple[str, str], ...]:
    """Card rows from facts already written as "Name: figures"."""
    pairs = zip(rows[:8], said[:8], strict=True)
    return tuple((row["itemPretty"], line.split(": ", 1)[1]) for row, line in pairs)


async def arbitrage_preview(fetch: Fetch) -> Preview | None:
    board = await fetch("/preview/logistics.json")
    if not board:
        return None
    spreads = sorted(board["arbitrage"], key=lambda a: -a["opportunity"])
    said = [
        f"{a['itemPretty']}: buy {money(a['buyFrom']['price'])}, "
        f"sell {money(a['sellTo']['price'])} {plain(a['currency'])}"
        for a in spreads
    ]
    stores = plural(board["totalStores"], "store")
    total = f"{plural(len(spreads), 'item')} to buy low and sell high"
    none = f"No spread between {stores} right now" if not spreads else None
    return _words(
        [f"Arbitrage, live: {total}", *said[:3]],
        [
            f"Live prices: {_listed(said, 300)}" if said else None,
            none,
            plural(board["totalOffers"], "offer") + " on shelves",
        ],
        subject="Buy low here, sell high there",
        headline=count(len(spreads)),
        label=f"spreads across {stores}, live",
        rows=_named(spreads, said),
    )


async def food_preview(fetch: Fetch) -> Preview | None:
    report = await fetch("/preview/food.json")
    if not report:
        return None
    signals = report.get("signals") or []
    restock = [f for f in signals if f["signal"] == "restock"]
    over = [f for f in signals if f["signal"] == "potential_overstock"]
    said = [
        f"{f['itemPretty']}: {count(f['demandQty'])} wanted, {count(f['supplyQty'])} for sale"
        for f in restock
    ]
    return _words(
        [
            f"Food, live: {plural(len(restock), 'food')} to restock",
            f"{len(over)} maybe overstocked",
            *said[:2],
        ],
        [_listed(said, 340)],
        subject="Food to restock or watch",
        headline=count(len(restock)),
        label="foods to restock, live",
        rows=_named(restock, said),
    )


async def _shelves(fetch: Fetch, subject: str, lead: str) -> Preview | None:
    """/uses/buy-sell with no item picked: the busiest shelves."""
    board = await fetch("/preview/logistics.json")
    if not board:
        return None
    best: dict[str, list[str]] = {}
    for side, word, key in (("cheapest", "buy from", "cheapest"), ("resale", "sell at", "best")):
        for row in board[side]:
            if row.get(key) is None:
                continue
            price = f"{word} {money(row[key])} {plain(row['currency'])}"
            best.setdefault(row["itemPretty"], []).append(price)
    ranked = sorted(best.items(), key=lambda kv: -len(kv[1]))
    said = [f"{name}: {', '.join(prices[:2])}" for name, prices in ranked]
    total = f"{plural(board['totalOffers'], 'offer')} in {plural(board['totalStores'], 'store')}"
    return _words(
        [f"{lead}, live: {total}", *said[:2]],
        [f"Live shelf prices: {_listed(said, 310)}" if said else None],
        subject=subject,
        headline=count(len(best)),
        label="items with a live shelf price",
        rows=tuple((name, ", ".join(prices[:2])) for name, prices in ranked[:8]),
    )


async def price_guide_preview(fetch: Fetch) -> Preview | None:
    market = await fetch("/preview/market.json")
    medians = _medians(market)
    if not medians:
        return await _shelves(fetch, "How should I price this?", "Pricing")
    said = [f"{n} {p}" for n, p in medians]
    return _words(
        [f"How to price it: middle price this cycle for {plural(len(medians), 'item')}", *said[:3]],
        [f"Middle price this cycle: {_listed(said, 310)}"],
        subject="How should I price this?",
        headline=count(len(medians)),
        label="items with a middle price this cycle",
        rows=tuple(medians[:8]),
    )


async def resolve_preview(fetch: Fetch) -> Preview | None:
    graph, specialties, meta, board = await asyncio.gather(
        fetch("/preview/recipes.json?limit=0"),
        fetch("/jobs/api/v1/specialties"),
        fetch("/jobs/api/v1/meta"),
        fetch("/preview/logistics.json"),
    )
    if not (graph and board and specialties):
        return None
    crafters = [] if (meta or {}).get("mockData") else specialties
    covered = sum(1 for s in crafters if s["covered"] and not _universal(s["specialty"]))
    rows = [
        ("Recipes", count(graph["counts"]["recipes"])),
        ("Specialties covered", count(covered)),
        ("Stores trading", count(board["totalStores"])),
        ("Offers on shelves", count(board["totalOffers"])),
    ]
    said = [f"{label.lower()}: {value}" for label, value in rows]
    return _words(
        [f"Make it, buy it, or find a crafter on {SITE_NAME}", *said],
        ["Pick an item for its recipe, what shops charge now, and who can craft it"],
        subject="Make it, buy it, or find a crafter",
        headline=count(graph["counts"]["recipes"]),
        label="recipes to check",
        rows=tuple(rows[1:]),
    )


async def stores_preview(fetch: Fetch) -> Preview | None:
    directory = await fetch("/preview/stores.json?limit=0")
    if not directory:
        return None
    stores = sorted(directory.get("stores", []), key=lambda s: -s["totalVolume"])
    said = [f"{plain(s['label'])} ({plural(s['tradeCount'], 'trade')})" for s in stores]
    total = f"{plural(len(stores), 'store')} to check against the market"
    return _words(
        [f"Is my shop priced right? {total}, live", *said[:3]],
        [_listed(said, 340)],
        subject="Is my shop priced right?",
        headline=count(len(stores)),
        label="stores on record this cycle",
        rows=tuple((plain(s["label"]), plain(s["owner"])) for s in stores[:8]),
    )


async def map_preview(fetch: Fetch) -> Preview | None:
    climate, region = await asyncio.gather(
        fetch("/preview/get_climate.json"), fetch("/preview/get_region.json")
    )
    if not climate and not region:
        return None
    climate, region = climate or {}, region or {}
    rows: list[tuple[str, str]] = []
    for label, key, unit in (
        ("CO2", "co2", " ppm"),
        ("Temperature", "temperature", " C"),
        ("Sea level", "sea_level", " m"),
    ):
        now = (climate.get(key) or {}).get("current")
        if now is not None:
            rows.append((label, f"{money(now)}{unit}"))
    biomes = sorted(region.get("biomes", []), key=lambda b: -(b.get("sharePercent") or 0))
    top = [f"{b['display']} {b['sharePercent']:.0f}%" for b in biomes[:4] if b.get("sharePercent")]
    risk = (region.get("speciesRisk") or {}).get("counts") or {}
    at_risk = (region.get("speciesRisk") or {}).get("atRiskCount")
    species = plural(sum(risk.values()), "species", "species") if risk else None
    status = f"climate {climate['status']}" if climate.get("status") else None
    said = [f"{label} {value}" for label, value in rows]
    return _words(
        [
            f"{SITE_NAME} world, live: {status or 'the map'}",
            *said,
            f"{at_risk} species at risk" if at_risk is not None else None,
        ],
        [f"Biomes: {_listed(top)}" if top else None, species, plain(climate.get("narrative"))],
        subject="World map, biomes, and climate",
        headline=rows[0][1] if rows else "-",
        label=f"{rows[0][0]} now" if rows else "live world",
        rows=(*rows[1:], *((("Biomes", _listed(top[:2]) or ""),) if top else ())),
    )


async def species_index_preview(fetch: Fetch) -> Preview | None:
    region = await fetch("/preview/get_region.json")
    listed = ((region or {}).get("speciesRisk") or {}).get("species") or []
    if not listed:
        return None
    ranked = sorted(listed, key=lambda s: -(s.get("current") or 0))
    said = [
        f"{prettify_eco_name(s['name'])} {count(s['current'])}" for s in ranked if s.get("current")
    ]
    risk = region["speciesRisk"].get("atRiskCount") or 0
    total = f"{len(listed)} species tracked, {risk} at risk"
    return _words(
        [f"{SITE_NAME} species, live: {total}", *said[:3]],
        [_listed(said, 340)],
        subject="Species populations",
        headline=count(len(listed)),
        label="species tracked this cycle",
        rows=tuple(tuple(s.rsplit(" ", 1)) for s in said[:8]),  # type: ignore[misc]
    )


# ---------- routing ----------

Overview = Callable[[Fetch], Awaitable["Preview | None"]]
Entity = Callable[[Fetch, str, str], Awaitable["Preview | None"]]

# Route path -> the query param naming its one thing, and that thing's builder.
ENTITIES: dict[str, tuple[str, Entity]] = {
    "/item": ("id", item_preview),
    "/tag": ("id", tag_preview),
    "/recipe": ("id", recipe_preview),
    "/species": ("name", species_preview),
    "/uses/buy-sell": ("item", lambda f, i, s: item_preview(f, i, s or "sale")),
    "/uses/price": ("item", item_preview),
    "/uses/resolve": ("item", lambda f, i, s: item_preview(f, i, s or "make")),
    "/uses/shop-check": ("store", store_preview),
}


async def _find(fetch: Fetch, params: Params) -> Preview | None:
    """/find?q= lands where the page's search would, for a tag or an item it names exactly."""
    words = params.get("q", "").strip()
    cat = await catalog(fetch)
    if not words or cat is None:
        return None
    key = re.sub(r"[^a-z0-9]", "", words.lower())
    for tag in cat.tags:
        if tag.lower() == key:
            return await tag_preview(fetch, tag, params.get("show", ""))
    answer = await fetch(f"/preview/price_by_stage.json?item={quote(words)}")
    if answer and answer.get("resolved"):
        item = answer.get("itemId") or re.sub(r"[^A-Za-z0-9]", "", answer["resolved"])
        return await item_preview(fetch, item, params.get("show", ""))
    return None


OVERVIEWS: dict[str, Overview] = {
    "/": home_preview,
    "/mods": mods_preview,
    "/daily": lambda f: daily_preview(f, {}),
    "/jobs": jobs_preview,
    "/trade": trade_preview,
    "/crafting": crafting_preview,
    "/items": items_preview,
    "/civics": civics_preview,
    "/uses": uses_preview,
    "/uses/demand": demand_preview,
    "/uses/food": food_preview,
    "/uses/buy-sell": lambda f: _shelves(f, "Where to buy and sell", "Buy and sell"),
    "/uses/arbitrage": arbitrage_preview,
    "/uses/price": price_guide_preview,
    "/uses/resolve": resolve_preview,
    "/uses/shop-check": stores_preview,
    "/map": map_preview,
    "/species": species_index_preview,
}

# Routes whose words stay the manifest's: nothing live to say, or a gated page
# whose facts must never reach a preview.
STATIC = frozenset(
    {
        "/wiki",
        "/cycle-14",
        "/cycle-14/castle",
        "/cycle-14/biodrive",
        "/cycle-14/terrace-farms",
        "/build-for-splats",
        "/replay",
    }
)


def subject_of(path: str, params: Params) -> tuple[str, str] | None:
    """The (entity value, show) a URL names, or None when it names no one thing."""
    entity = ENTITIES.get(path)
    if entity is None:
        return None
    value = params.get(entity[0], "")
    if not value and path == "/item":
        value = params.get("item", "")
    return (value, params.get("show", "")) if value else None


def _shows(path: str) -> tuple[str, ...]:
    """The `show=` values a route answers to."""
    if path == "/tag":
        return ("price", "sale")
    return ITEM_FACTS if path in ("/item", "/uses/buy-sell", "/uses/price", "/uses/resolve") else ()


async def build(fetch: Fetch, path: str, params: Params) -> Preview | None:
    """The preview for a normalized route path, or None to keep the manifest's words.

    Its `query` holds only what a builder recognized, so a link's other words
    reach neither `og:url` nor the card's address.
    """
    fetch = _whole(fetch)
    named = subject_of(path, params)
    show = params.get("show", "")
    aim = (("show", show),) if show in _shows(path) else ()
    if named is not None:
        param, builder = ENTITIES[path]
        preview = await builder(fetch, *named)
        value = item_page_id(named[0]) if path == "/item" else named[0]
        return preview and replace(preview, query=((param, value), *aim))
    if path == "/find":
        preview = await _find(fetch, params)
        return preview and replace(preview, query=(("q", params.get("q", "").strip()),))
    if path == "/daily":
        return await daily_preview(fetch, params)
    if path == "/recipes":
        return await recipes_preview(fetch, params)
    overview = OVERVIEWS.get(path)
    return await overview(fetch) if overview else None
