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
from pathlib import Path
from typing import Any

from .mods import MODS_DIR_ENV
from .norms import LiveContext, Norms
from .recipes import Recipe, RecipeComponent, RecipeIndex

BASIS = "at typical market prices (past cycles)"
VANILLA = "vanilla"
UNATTRIBUTED = "unattributed"

PriceFn = Callable[[str], float | None]

_CLASS = re.compile(r"class\s+(\w+)\s*:\s*RecipeFamily\b")
_MENTION = re.compile(r"\b(\w+Recipe)\b")
# Folders under Mods/ that are Eco itself, or the server's overrides of Eco.
_VANILLA_DIRS = frozenset({"__core__", "AutoGen"})


def reference_prices(norms: Norms | None, ctx: LiveContext) -> PriceFn:
    """A memoized item -> reference price lookup over the trade norms."""
    memo: dict[str, float | None] = {}

    def price(item: str) -> float | None:
        if item not in memo:
            ref = norms.lookup(item, None, None, ctx).get("referencePrice") if norms else None
            memo[item] = float(ref) if ref and ref > 0 else None
        return memo[item]

    return price


def _line(
    role: str, c: RecipeComponent, tags: dict[str, list[str]], price: PriceFn
) -> dict[str, Any]:
    """One priced line. A tag takes its cheapest priced member."""
    picked: str | None = c.item
    unit: float | None
    if c.is_tag:
        options = [(p, m) for m in tags.get(c.item, []) if (p := price(m)) is not None]
        unit, picked = min(options) if options else (None, None)
    else:
        unit = price(c.item)
    return {
        "role": role,
        "item": c.item,
        "displayName": c.to_dict()["displayName"],
        "isTag": c.is_tag,
        "pricedAs": picked,
        "quantity": c.quantity,
        "unitPrice": None if unit is None else round(unit, 4),
        "subtotal": None if unit is None else round(unit * c.quantity, 4),
    }


def recipe_roi(
    recipe: Recipe,
    tags: dict[str, list[str]],
    price: PriceFn,
    calorie_price: float = 0.0,
    minute_price: float = 0.0,
) -> dict[str, Any]:
    """The ROI block for one recipe."""
    lines = [
        _line("product", recipe.product, tags, price),
        *(_line("byproduct", c, tags, price) for c in recipe.byproducts),
        *(_line("ingredient", c, tags, price) for c in recipe.ingredients),
    ]
    unpriced = sorted({ln["item"] for ln in lines if ln["unitPrice"] is None})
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
        "roiPct": None,
        "netOfLabor": None,
        "verdict": "unknown",
    }
    if unpriced:
        return out
    output = sum(ln["subtotal"] for ln in lines if ln["role"] != "ingredient")
    inputs = sum(ln["subtotal"] for ln in lines if ln["role"] == "ingredient")
    net = output - inputs
    out.update(
        outputValue=round(output, 2),
        inputCost=round(inputs, 2),
        net=round(net, 2),
        roiPct=round(100 * net / inputs, 1) if inputs > 0 else None,
        verdict="positive" if net > 0 else "negative" if net < 0 else "even",
    )
    if calorie_price or minute_price:
        labor = recipe.labor_cost * calorie_price + recipe.craft_minutes * minute_price
        out["netOfLabor"] = round(net - labor, 2)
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
    calorie_price: float = 0.0,
    minute_price: float = 0.0,
) -> dict[str, Any]:
    """ROI rows for the whole graph, one product, or one recipe, with coverage."""
    mods = recipe_mods(index, mods_root)
    rows: list[dict[str, Any]] = []
    for r in index.recipes:
        row = recipe_roi(r, index.tags, price, calorie_price, minute_price)
        row["mod"] = mods["byRecipe"].get(r.name, UNATTRIBUTED)
        rows.append(row)

    coverage = {"total": len(rows), "positive": 0, "negative": 0, "even": 0, "unknown": 0}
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
                "negative": 0,
                "even": 0,
                "unknown": 0,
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
            "talents."
        ),
        "source": index.source,
        "laborPrices": {"caloriePrice": calorie_price, "minutePrice": minute_price},
        "modAttribution": {"available": mods["available"], "note": mods["note"]},
        "coverage": coverage,
        "byMod": sorted(by_mod.values(), key=lambda m: (m["mod"] != VANILLA, m["mod"].lower())),
        "recipes": rows,
    }
