"""`/preview/balance.json`: the numbers this server changed from the base game.

Two sections, numbers only. Settings come from `data/balance_settings.json`, written by
`scripts/balance_settings.py` from the server's config repo, and carry the commit they reflect.
Recipes are compared live: the base game's own graph against the running server's modded export,
so a recipe change shows up without anyone editing a page.

A modded export that `load_recipe_index` refuses (too old, or older than the last mod change) leaves
no server graph to compare. The recipe section then says so rather than diffing the base game
against itself, which would read as "nothing changed".
"""

from __future__ import annotations

import json
from typing import Any

from .recipe_roi import UNATTRIBUTED, VANILLA, recipe_mods
from .recipes import (
    SOURCE_KIND_MODDED_EXPORT,
    Recipe,
    RecipeIndex,
    _bundled_data_path,
    load_recipe_index,
    load_vanilla_index,
)

_SETTINGS_FILENAME = "balance_settings.json"
# Autogen names a recipe `Foo`, the modded export `FooRecipe`.
_SUFFIX = "Recipe"
# What the server's own AutoGen overrides are called, since they are not a mod.
SERVER_OVERRIDE = "server override"

STALE_NOTE = (
    "The server's recipe export is out of date, so no recipe changes are shown "
    "until it is refreshed."
)


def _key(name: str) -> str:
    return name if name.endswith(_SUFFIX) else name + _SUFFIX


def _parts(items: list[Any]) -> list[dict[str, Any]]:
    return sorted(
        ({**c.to_dict(), "quantity": round(c.quantity, 4)} for c in items),
        key=lambda c: c["item"],
    )


def _side(recipe: Recipe, drop_byproducts: frozenset[str] = frozenset()) -> dict[str, Any]:
    return {
        "ingredients": _parts(recipe.ingredients),
        "product": {**recipe.product.to_dict(), "quantity": round(recipe.product.quantity, 4)},
        "byproducts": _parts([b for b in recipe.byproducts if b.item not in drop_byproducts]),
        "laborCost": round(recipe.labor_cost, 3),
        "craftMinutes": round(recipe.craft_minutes, 3),
        "skill": (
            {"name": recipe.skill_name, "level": recipe.skill_level} if recipe.skill_name else None
        ),
    }


def _plain(side: dict[str, Any]) -> tuple[Any, ...]:
    """The fields a player's craft turns on, stripped of display names."""
    skill = side["skill"]
    return (
        tuple((c["item"], c["quantity"]) for c in side["ingredients"]),
        (side["product"]["item"], side["product"]["quantity"]),
        tuple((c["item"], c["quantity"]) for c in side["byproducts"]),
        side["laborCost"],
        side["craftMinutes"],
        (skill["name"], skill["level"]) if skill else None,
    )


def _fields(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    names = ("ingredients", "product", "byproducts", "laborCost", "craftMinutes", "skill")
    return [n for n, a, b in zip(names, _plain(before), _plain(after), strict=True) if a != b]


def recipe_changes(vanilla: RecipeIndex, ours: RecipeIndex, mods: dict[str, str]) -> list[dict]:
    """Every recipe the server added or changed, with the base game's version beside it.

    The AutoGen graph lists waste byproducts (trash, scrap, tailings) that the exporter never
    writes. A byproduct item that no exported recipe carries is that gap, not a server change, so
    the vanilla side drops it.
    """
    exported = frozenset(b.item for r in ours.recipes for b in r.byproducts)
    base_items = {c.item for r in vanilla.recipes for c in r.byproducts}
    unwritten = frozenset(base_items - exported)
    base = {_key(r.name): r for r in vanilla.recipes}
    rows = []
    for recipe in ours.recipes:
        mod = mods.get(recipe.name, UNATTRIBUTED)
        row: dict[str, Any] = {
            "recipe": recipe.name,
            "displayName": recipe.display_name,
            "mod": SERVER_OVERRIDE if mod == VANILLA else mod,
            "ours": _side(recipe),
        }
        original = base.get(recipe.name)
        if original is None:
            rows.append({**row, "change": "new", "vanilla": None, "fields": []})
            continue
        before = _side(original, unwritten)
        fields = _fields(before, row["ours"])
        if fields:
            rows.append({**row, "change": "changed", "vanilla": before, "fields": fields})
    return sorted(rows, key=lambda r: (r["mod"].lower(), r["displayName"].lower()))


def settings_section() -> dict[str, Any]:
    path = _bundled_data_path(_SETTINGS_FILENAME)
    if path is None:
        return {"available": False, "source": None, "files": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"available": True, "source": data["source"], "files": data["files"]}


def recipes_section(mods_root: str | None = None) -> dict[str, Any]:
    ours = load_recipe_index()
    vanilla = load_vanilla_index()
    if ours.source_kind != SOURCE_KIND_MODDED_EXPORT or vanilla is None:
        return {"state": "stale", "note": STALE_NOTE, "exportedAtISO": None, "recipes": []}
    attribution = recipe_mods(ours, mods_root)
    return {
        "state": "current",
        "note": None,
        "exportedAtISO": ours.exported_at_iso,
        "modAttribution": attribution["available"],
        "recipes": recipe_changes(vanilla, ours, attribution["byRecipe"]),
    }


def balance_payload(mods_root: str | None = None) -> dict[str, Any]:
    return {"settings": settings_section(), "recipes": recipes_section(mods_root)}
