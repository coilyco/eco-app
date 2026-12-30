"""Every recipe's return at typical market prices, and which mod it came from (COI-4773).

ROI here is flat, one craft deep: what the outputs sell for at their reference
price, minus what the inputs cost at theirs. The recursive cost engine in
`cost.py` is not used, because it marks unrelated leaves unpriced and a single
miss nulls the whole roll-up. Any line with no reference price makes the recipe
`unknown`, and an unknown never carries a number. docs/recipe-roi.md.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

from .labor_price import calorie_price as default_calorie_price
from .labor_price import calorie_rate
from .mods import MODS_DIR_ENV
from .norms import LiveContext, Norms
from .recipes import Recipe, RecipeComponent, RecipeIndex

BASIS = "at typical market prices (past cycles)"
VANILLA = "vanilla"
UNATTRIBUTED = "unattributed"

# A reference price and the band its trades usually fall in, low to high, plus
# whether that band is the item's own trade spread ("iqr") or the thin-data
# fallback ("fallback"). A bare float from a PriceFn means the fallback band.
Quote = tuple[float, float, float, str]
PriceFn = Callable[[str], "Quote | float | None"]

# Fewer trades than this across past cycles is too thin for a spread.
THIN_N = 10
FALLBACK_BAND = 0.25

# A skill book or scroll is worth its skill unlock, not a trade price, so its recipe takes no ROI
# verdict.
_SKILL_ITEM = re.compile(r"Skill(Book|Scroll)")
# A research paper is consumed at a Research Table to make upgrade modules and skill books, so it
# rarely reaches a shelf. It stays priced (Kai, COI-4773), but its recipe takes the `research`
# verdict rather than a market one, and is labelled as such (COI-6393).
_RESEARCH_ITEM = re.compile(r"ResearchPaper")
_RESEARCH_TAG = re.compile(r"^(Basic|Advanced|Modern) Research$")
RESEARCH_NOTE = "research input: consumed for upgrade modules and skill books, rarely sold"


def skill_items(tags: dict[str, list[str]]) -> frozenset[str]:
    """Every item in a skill book or skill scroll tag ("Skill Books", "Skill Scrolls")."""
    hits = (t for t in tags if _SKILL_ITEM.search(t.replace(" ", "")))
    return frozenset(i for t in hits for i in tags[t])


def research_items(tags: dict[str, list[str]]) -> frozenset[str]:
    """Every member of a research tag ("Basic Research", "Advanced Research", "Modern Research")."""
    return frozenset(i for t, members in tags.items() if _RESEARCH_TAG.match(t) for i in members)


def is_research(recipe: Recipe, research: frozenset[str]) -> bool:
    outs = [recipe.product, *recipe.byproducts]
    return any(_RESEARCH_ITEM.search(c.item) or c.item in research for c in outs)


def is_skill_unlock(recipe: Recipe, skill: frozenset[str]) -> bool:
    outs = [recipe.product, *recipe.byproducts]
    return any(_SKILL_ITEM.search(c.item) or c.item in skill for c in outs)


_CLASS = re.compile(r"class\s+(\w+)\s*:\s*RecipeFamily\b")
_MENTION = re.compile(r"\b(\w+Recipe)\b")
# Folders under Mods/ that are Eco itself, or the server's overrides of Eco.
_VANILLA_DIRS = frozenset({"__core__", "AutoGen"})


def _fallback(price: float) -> Quote:
    return (price, price * (1 - FALLBACK_BAND), price * (1 + FALLBACK_BAND), "fallback")


def _as_quote(value: Quote | float | None) -> Quote | None:
    if value is None:
        return None
    return value if isinstance(value, tuple) else _fallback(float(value))


def trade_spread(norms: Norms, item: str) -> tuple[float, float, int] | None:
    """An item's interquartile range as fractions of its median, trade-weighted
    over past cycles in each cycle's primary currency, and the trades behind it."""
    name = norms.key(item)
    if name is None:
        return None
    lo = hi = 0.0
    n = 0
    for cycle, slot in norms.items[name]["cycles"].items():
        cur = norms.cycles.get(int(cycle), {}).get("primaryCurrency") or ""
        entry = slot["byCurrency"].get(cur)
        if not entry or not entry.get("median"):
            continue
        lo += entry["n"] * entry["p25"] / entry["median"]
        hi += entry["n"] * entry["p75"] / entry["median"]
        n += entry["n"]
    return (lo / n, hi / n, n) if n else None


def all_stages(ctx: LiveContext) -> LiveContext:
    """The live context with its stage dropped, so every norm reads the all-stages figure.

    Kai's call for the balance pass (COI-6391, 12-30): one overall average, no stage
    buckets. Player-facing price lookups keep the live stage.
    """
    return replace(ctx, stage=None)


def reference_prices(norms: Norms | None, ctx: LiveContext) -> PriceFn:
    """A memoized item -> quote lookup over the trade norms, at the all-stages figure."""
    ctx = all_stages(ctx)
    memo: dict[str, Quote | None] = {}

    def price(item: str) -> Quote | None:
        if item not in memo:
            ref = norms.lookup(item, None, None, ctx).get("referencePrice") if norms else None
            if not norms or not ref or ref <= 0:
                memo[item] = None
            else:
                spread = trade_spread(norms, item)
                if spread is None or spread[2] < THIN_N:
                    memo[item] = _fallback(float(ref))
                else:
                    memo[item] = (float(ref), ref * spread[0], ref * spread[1], "iqr")
        return memo[item]

    return price


def _line(
    role: str, c: RecipeComponent, tags: dict[str, list[str]], price: PriceFn
) -> dict[str, Any]:
    """One priced line. A tag takes its cheapest priced member."""
    picked: str | None = c.item
    quote: Quote | None
    if c.is_tag:
        members = tags.get(c.item, [])
        options = [(got, m) for m in members if (got := _as_quote(price(m))) is not None]
        quote, picked = min(options) if options else (None, None)
    else:
        quote = _as_quote(price(c.item))
    q = c.quantity
    return {
        "role": role,
        "item": c.item,
        "displayName": c.to_dict()["displayName"],
        "isTag": c.is_tag,
        "pricedAs": picked,
        "quantity": q,
        "unitPrice": None if quote is None else round(quote[0], 4),
        "subtotal": None if quote is None else round(quote[0] * q, 4),
        "low": None if quote is None else round(quote[1] * q, 4),
        "high": None if quote is None else round(quote[2] * q, 4),
        "spread": None if quote is None else quote[3],
    }


def recipe_roi(
    recipe: Recipe,
    tags: dict[str, list[str]],
    price: PriceFn,
    calorie_price: float | None = None,
    minute_price: float = 0.0,
    skill: frozenset[str] = frozenset(),
    research: frozenset[str] = frozenset(),
) -> dict[str, Any]:
    """The ROI block for one recipe.

    The range is worst case to best case: outputs at the low end of their usual
    band against inputs at the high end, and the reverse. A range that includes
    zero is neutral, so only a recipe that loses money across it is negative.
    Labor calories are a cost line at `calorie_price` (the labor_price rate when
    None), the same at both ends of the range.
    """
    per_cal = default_calorie_price() if calorie_price is None else calorie_price
    lines = [
        _line("product", recipe.product, tags, price),
        *(_line("byproduct", c, tags, price) for c in recipe.byproducts),
        *(_line("ingredient", c, tags, price) for c in recipe.ingredients),
    ]
    unpriced = sorted({ln["item"] for ln in lines if ln["unitPrice"] is None})
    calories = round(recipe.labor_cost * per_cal, 4)
    lines.append(
        {
            "role": "labor",
            "item": "Calories",
            "displayName": "Calories",
            "isTag": False,
            "pricedAs": None,
            "quantity": recipe.labor_cost,
            "unitPrice": per_cal,
            "subtotal": calories,
            "low": calories,
            "high": calories,
            "spread": "rate",
            "rateMethod": calorie_rate(calorie_price)["method"],
        }
    )
    out: dict[str, Any] = {
        "recipe": recipe.name,
        "displayName": recipe.display_name,
        "product": recipe.product.item,
        "productName": recipe.product.to_dict()["displayName"],
        "lines": lines,
        "unpriced": unpriced,
        "laborCalories": recipe.labor_cost,
        "craftMinutes": recipe.craft_minutes,
        "outputValue": None,
        "inputCost": None,
        "net": None,
        "netLow": None,
        "netHigh": None,
        "roiPct": None,
        "netOfLabor": None,
        "verdict": "unknown",
    }
    if is_skill_unlock(recipe, skill):
        out["verdict"] = "skill"
        out["note"] = "not market-priced: skill unlock"
        return out
    paper = is_research(recipe, research)
    if paper:
        out["verdict"] = "research"
        out["note"] = RESEARCH_NOTE
    if unpriced:
        return out
    outs = [ln for ln in lines if ln["role"] in ("product", "byproduct")]
    ins = [ln for ln in lines if ln["role"] in ("ingredient", "labor")]
    output = sum(ln["subtotal"] for ln in outs)
    inputs = sum(ln["subtotal"] for ln in ins)
    net = output - inputs
    low = sum(ln["low"] for ln in outs) - sum(ln["high"] for ln in ins)
    high = sum(ln["high"] for ln in outs) - sum(ln["low"] for ln in ins)
    out.update(
        outputValue=round(output, 2),
        inputCost=round(inputs, 2),
        net=round(net, 2),
        netLow=round(low, 2),
        netHigh=round(high, 2),
        roiPct=round(100 * net / inputs, 1) if inputs > 0 else None,
        verdict="research"
        if paper
        else "positive"
        if low > 0
        else "negative"
        if high < 0
        else "neutral",
    )
    if minute_price:
        out["netOfLabor"] = round(net - recipe.craft_minutes * minute_price, 2)
    return out


# ---------- mod attribution ----------

_MOD_CACHE: dict[str, dict[str, Any]] = {}


def _scan_mods(root: Path) -> tuple[dict[str, str], dict[str, str]]:
    """Recipe class -> mod from declarations, and from bare mentions as a fallback.

    A folder under `Mods/UserCode/` is one mod. `__core__` and the server's own
    `UserCode/AutoGen` overrides are vanilla.
    """
    declared: dict[str, str] = {}
    mentioned: dict[str, str] = {}
    for path in sorted(root.rglob("*.cs")):
        parts = path.relative_to(root).parts
        if len(parts) < 2:
            continue
        top = parts[1] if parts[0] == "UserCode" and len(parts) > 2 else parts[0]
        mod = VANILLA if top in _VANILLA_DIRS else top
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for name in _CLASS.findall(text):
            # A mod overriding a vanilla recipe keeps the vanilla attribution.
            if declared.get(name) != VANILLA:
                declared[name] = mod
        if mod != VANILLA:
            for name in _MENTION.findall(text):
                mentioned.setdefault(name, mod)
    return declared, mentioned


def recipe_mods(index: RecipeIndex, raw_root: str | None = None) -> dict[str, Any]:
    """Which mod each recipe comes from, read from the mounted Mods tree.

    Tag-variant recipes (Hardwood Lumber from the Lumber family) have no class
    of their own, so they take their family's mod. Without a mounted tree every
    recipe is unattributed, said once in `note`.
    """
    configured = raw_root if raw_root is not None else os.environ.get(MODS_DIR_ENV)
    if not configured or not Path(configured).is_dir():
        return {"available": False, "note": f"{MODS_DIR_ENV} is not mounted", "byRecipe": {}}
    key = f"{configured}:{index.fetched_at_iso}:{len(index.recipes)}"
    if key in _MOD_CACHE:
        return _MOD_CACHE[key]
    declared, mentioned = _scan_mods(Path(configured))
    by_recipe: dict[str, str] = {}
    by_family: dict[str, str] = {}
    for r in index.recipes:
        if r.name in declared:
            by_recipe[r.name] = declared[r.name]
            by_family.setdefault(r.family, declared[r.name])
    for r in index.recipes:
        if r.name not in by_recipe:
            by_recipe[r.name] = by_family.get(r.family) or mentioned.get(r.name) or UNATTRIBUTED
    result = {"available": True, "note": None, "byRecipe": by_recipe}
    _MOD_CACHE.clear()
    _MOD_CACHE[key] = result
    return result


# ---------- the payload ----------


def roi_payload(
    index: RecipeIndex,
    price: PriceFn,
    *,
    product: str | None = None,
    recipe: str | None = None,
    verdict: str | None = None,
    mods_root: str | None = None,
    calorie_price: float | None = None,
    minute_price: float = 0.0,
) -> dict[str, Any]:
    """ROI rows for the whole graph, one product, or one recipe, with coverage."""
    mods = recipe_mods(index, mods_root)
    skill = skill_items(index.tags)
    research = research_items(index.tags)
    rows: list[dict[str, Any]] = []
    for r in index.recipes:
        row = recipe_roi(r, index.tags, price, calorie_price, minute_price, skill, research)
        row["mod"] = mods["byRecipe"].get(r.name, UNATTRIBUTED)
        rows.append(row)

    coverage = {
        "total": len(rows),
        "positive": 0,
        "neutral": 0,
        "negative": 0,
        "unknown": 0,
        "skill": 0,
        "research": 0,
    }
    for row in rows:
        coverage[row["verdict"]] += 1
    by_mod: dict[str, dict[str, Any]] = {}
    for row in rows:
        slot = by_mod.setdefault(
            row["mod"],
            {
                "mod": row["mod"],
                "recipes": 0,
                "positive": 0,
                "neutral": 0,
                "negative": 0,
                "unknown": 0,
                "skill": 0,
                "research": 0,
                "totalLoss": 0.0,
            },
        )
        slot["recipes"] += 1
        slot[row["verdict"]] += 1
        if row["verdict"] == "negative":
            slot["totalLoss"] = round(slot["totalLoss"] + row["net"], 2)

    if product:
        want = {product, f"{product}Item"}
        rows = [r for r in rows if r["product"] in want]
    if recipe:
        rows = [r for r in rows if r["recipe"] in {recipe, f"{recipe}Recipe"}]
    if verdict:
        rows = [r for r in rows if r["verdict"] == verdict]
    if verdict == "negative":
        rows.sort(key=lambda r: r["net"])

    return {
        "view": "recipeRoi",
        "basis": BASIS,
        "caveat": (
            "Reference prices are medians of past cycles' trades, so a real shop's prices "
            "move. Quantities are the recipe's base amounts, before upgrade modules and "
            "talents. Labor calories are priced at the calorie rate below."
        ),
        "source": index.source,
        "laborPrices": {
            "caloriePrice": default_calorie_price() if calorie_price is None else calorie_price,
            "minutePrice": minute_price,
        },
        "calorieRate": calorie_rate(calorie_price),
        "modAttribution": {"available": mods["available"], "note": mods["note"]},
        "coverage": coverage,
        "byMod": sorted(by_mod.values(), key=lambda m: (m["mod"] != VANILLA, m["mod"].lower())),
        "recipes": rows,
    }
