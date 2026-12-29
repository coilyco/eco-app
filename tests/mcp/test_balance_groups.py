"""Greedy tag grouping of recipe diffs (COI-6370), on synthetic rows and a fixed tag table."""

from __future__ import annotations

from typing import Any

from eco_mcp_app import balance
from eco_mcp_app.balance_groups import atoms_of, group_rows


def _part(item: str, quantity: float) -> dict[str, Any]:
    return {"item": item, "displayName": item, "quantity": quantity, "isTag": False}


def _row(
    name: str, product: str, before: dict[str, float], after: dict[str, float], **extra: Any
) -> dict[str, Any]:
    def side(parts: dict[str, float], labor: float) -> dict[str, Any]:
        return {
            "ingredients": [_part(i, q) for i, q in sorted(parts.items())],
            "product": _part(product, 1.0),
            "byproducts": [],
            "laborCost": labor,
            "craftMinutes": 1.0,
            "skill": None,
        }

    labor = extra.get("labor", (100.0, 100.0))
    return {
        "recipe": name,
        "displayName": name,
        "mod": "server override",
        "baseline": "base game",
        "vanilla": side(before, labor[0]),
        "ours": side(after, labor[1]),
        "fields": [],
    }


TAGS = {
    "Tool": ["AxeItem", "HoeItem"],
    "Product": ["AxeItem", "HoeItem", "PlankItem", "BoardItem", "NailItem"],
    "Plank": ["PlankItem", "BoardItem"],
    "Metal": ["IronItem", "CopperItem"],
}


def test_the_same_change_on_two_recipes_of_one_tag_is_one_group_with_its_factor() -> None:
    rows = [
        _row("Axe", "AxeItem", {"FiberItem": 10}, {"FiberItem": 5}),
        _row("Hoe", "HoeItem", {"FiberItem": 4}, {"FiberItem": 2}),
        _row("Plank", "PlankItem", {"FiberItem": 4}, {"FiberItem": 3}),
    ]
    out = group_rows(rows, TAGS)
    (group,) = out["groups"]
    assert (group["tag"], group["recipes"]) == ("Tool", ["Axe", "Hoe"])
    assert (group["field"], group["item"], group["change"]) == (
        "ingredients",
        "FiberItem",
        {"type": "x", "value": 0.5},
    )
    # 4 to 2 and 10 to 5 are one change. The lone recipe keeps its own row.
    assert out["left"] == {"Axe": 0, "Hoe": 0, "Plank": 1}


def test_a_tie_goes_to_the_narrowest_tag_and_one_recipe_is_never_a_group() -> None:
    rows = [
        _row("Axe", "AxeItem", {"FiberItem": 2}, {"FiberItem": 1}),
        _row("Hoe", "HoeItem", {"FiberItem": 2}, {"FiberItem": 1}),
    ]
    assert group_rows(rows, TAGS)["groups"][0]["tag"] == "Tool"
    assert group_rows(rows[:1], TAGS)["groups"] == []


def test_an_item_added_groups_only_at_the_same_quantity() -> None:
    rows = [
        _row("Axe", "AxeItem", {}, {"FiberItem": 2}),
        _row("Hoe", "HoeItem", {}, {"FiberItem": 2}),
        _row("Plank", "PlankItem", {}, {"FiberItem": 2}),
        _row("Board", "BoardItem", {}, {"FiberItem": 3}),
    ]
    out = group_rows(rows, TAGS)
    (group,) = out["groups"]
    assert (group["tag"], group["recipes"]) == ("Product", ["Axe", "Hoe", "Plank"])
    assert group["change"] == {"type": "added", "value": 2}
    assert out["left"]["Board"] == 1


def test_the_same_factor_on_different_items_of_one_tag_groups_in_a_second_pass() -> None:
    rows = [
        _row("Plank", "PlankItem", {"IronItem": 4}, {"IronItem": 2}),
        _row("Board", "BoardItem", {"CopperItem": 8}, {"CopperItem": 4}),
    ]
    out = group_rows(rows, TAGS)
    (group,) = out["groups"]
    assert (group["tag"], group["itemTag"], group["item"]) == ("Plank", "Metal", "")
    assert group["change"] == {"type": "x", "value": 0.5}
    assert out["left"] == {"Plank": 0, "Board": 0}


def test_labor_groups_by_factor_and_a_different_factor_stays_apart() -> None:
    rows = [
        _row("Axe", "AxeItem", {}, {}, labor=(100.0, 150.0)),
        _row("Hoe", "HoeItem", {}, {}, labor=(40.0, 60.0)),
        _row("Plank", "PlankItem", {}, {}, labor=(10.0, 30.0)),
    ]
    (group,) = group_rows(rows, TAGS)["groups"]
    assert (group["field"], group["change"], group["recipes"]) == (
        "laborCost",
        {"type": "x", "value": 1.5},
        ["Axe", "Hoe"],
    )


def test_atoms_name_each_changed_item_and_the_product() -> None:
    row = _row("Axe", "AxeItem", {"A": 4, "B": 1}, {"A": 2, "C": 1})
    assert atoms_of(row) == {
        ("ingredients", "A", "x", 0.5),
        ("ingredients", "B", "removed", 1),
        ("ingredients", "C", "added", 1),
    }


def test_the_served_rows_carry_what_each_has_left_and_every_group_names_real_recipes() -> None:
    section = balance.recipes_section()
    names = {(r["mod"], r["recipe"]) for r in section["recipes"]}
    assert all("left" in r for r in section["recipes"])
    assert section["groups"]
    for group in section["groups"]:
        assert len(group["recipes"]) >= 2
        assert {(group["mod"], n) for n in group["recipes"]} <= names
    # No recipe is only inside a group and also listed alone with nothing left.
    grouped = {(g["mod"], n) for g in section["groups"] for n in g["recipes"]}
    assert all(r["left"] > 0 or (r["mod"], r["recipe"]) in grouped for r in section["recipes"])
