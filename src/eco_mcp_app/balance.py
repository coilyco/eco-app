"""`/preview/balance.json`: the numbers this server changed from the base game.

Two sections, numbers only, both read from generated data files that carry the eco-ops commit they
reflect: `data/balance_settings.json` (`scripts/balance_settings.py`) and
`data/balance_recipes.json` (`scripts/balance_recipes.py`). Neither depends on the running
server's export, so a stale export cannot empty the page (COI-5591, COI-6241).
"""

from __future__ import annotations

import json
from typing import Any

from .recipes import Recipe, RecipeComponent, _bundled_data_path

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


def recipes_section() -> dict[str, Any]:
    path = _bundled_data_path(_RECIPES_FILENAME)
    if path is None:
        return {"available": False, "source": None, "recipes": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"available": True, "source": data["source"], "recipes": data["recipes"]}


def balance_payload() -> dict[str, Any]:
    return {"settings": settings_section(), "recipes": recipes_section()}
