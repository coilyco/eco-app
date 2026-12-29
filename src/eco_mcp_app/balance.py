"""`/preview/balance.json`: the numbers this server changed from the base game.

Two sections, numbers only, both read from generated data files that carry the eco-ops commit they
reflect: `data/balance_settings.json` (`scripts/balance_settings.py`) and
`data/balance_recipes.json` (`scripts/balance_recipes.py`). Neither depends on the running
server's export, so a stale export cannot empty the page (COI-5591, COI-6241).
"""

from __future__ import annotations

import json
from typing import Any

from .balance_groups import group_rows
from .recipes import Recipe, RecipeComponent, _bundled_data_path, _seed_tags, load_recipe_index

_SETTINGS_FILENAME = "balance_settings.json"
_RECIPES_FILENAME = "balance_recipes.json"
# What the server's own AutoGen overrides are called, since they are not a mod.
SERVER_OVERRIDE = "server override"
_FIELDS = ("ingredients", "product", "byproducts", "laborCost", "craftMinutes", "skill")


def _parts(items: list[RecipeComponent]) -> list[dict[str, Any]]:
    return sorted(
        ({**c.to_dict(), "quantity": round(c.quantity, 4)} for c in items),
        key=lambda c: c["item"],
    )


def recipe_side(recipe: Recipe) -> dict[str, Any]:
    """One recipe's numbers, as the page prints them."""
    return {
        "ingredients": _parts(recipe.ingredients),
        "product": {**recipe.product.to_dict(), "quantity": round(recipe.product.quantity, 4)},
        "byproducts": _parts(recipe.byproducts),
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


def changed_fields(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    return [n for n, a, b in zip(_FIELDS, _plain(before), _plain(after), strict=True) if a != b]


def settings_section() -> dict[str, Any]:
    path = _bundled_data_path(_SETTINGS_FILENAME)
    if path is None:
        return {"available": False, "source": None, "files": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"available": True, "source": data["source"], "files": data["files"]}


def _tags() -> tuple[dict[str, list[str]], dict[str, int]]:
    """Every tag with its member items, and how many recipes make a product in each."""
    index = load_recipe_index()
    tags: dict[str, set[str]] = {}
    for source in (index.tags, _seed_tags()):
        for name, members in source.items():
            tags.setdefault(name, set()).update(members)
    made = [r.product.item for r in index.recipes]
    counts = {name: sum(item in members for item in made) for name, members in tags.items()}
    return {name: sorted(members) for name, members in tags.items()}, counts


def _grouped(rows: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Rows with the atoms no group took, and the tag groups (COI-6370). Each mod groups alone."""
    tags, counts = _tags()
    groups: list[dict[str, Any]] = []
    left: dict[tuple[str, str], int] = {}
    for mod in sorted({r["mod"] for r in rows}):
        mine = [r for r in rows if r["mod"] == mod]
        found = group_rows(mine, tags, counts)
        groups += [{**g, "mod": mod, "baseline": mine[0]["baseline"]} for g in found["groups"]]
        left.update({(mod, name): n for name, n in found["left"].items()})
    return [{**r, "left": left[(r["mod"], r["recipe"])]} for r in rows], groups


def recipes_section() -> dict[str, Any]:
    path = _bundled_data_path(_RECIPES_FILENAME)
    if path is None:
        return {"available": False, "source": None, "recipes": [], "groups": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    rows, groups = _grouped(data["recipes"])
    return {"available": True, "source": data["source"], "recipes": rows, "groups": groups}


def balance_payload() -> dict[str, Any]:
    return {"settings": settings_section(), "recipes": recipes_section()}
