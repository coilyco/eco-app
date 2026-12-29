"""Greedy tag grouping of the balance page's recipe diffs (COI-6370).

One tag-wide change, such as every Tool recipe taking 0.55 of its fiberglass, would list as a
row per recipe. This folds those into one group that expands to its recipes. It is computed from
the rows each time, never listed by hand, so a regenerated data file regroups with no step between.

A recipe's diff splits into atoms, one per ingredient or byproduct item, the product, labor, craft
time and the skill gate. Two atoms are the same change when they hit the same field and item and
carry the same relative factor (after over before, 3 decimals), so 4 to 2 and 10 to 5 are both
x0.5. An item added or removed has no factor, so it is the same only at the same quantity.

A recipe belongs to every tag its product item carries. Greedy order is most recipes first, then the
narrowest tag, then name, and a group needs two recipes. Pass 1 holds the item fixed. Pass 2 then
takes what is left: the same factor on different ingredient items that share an item tag.
"""

from __future__ import annotations

import json
from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

MIN_RECIPES = 2
_PARTS = ("ingredients", "byproducts")
# An atom: (field, item, kind, value). `kind` is x (a factor), added, removed or to.
Atom = tuple[str, str, str, Any]


def _factor(before: float, after: float) -> float:
    return round(after / before, 3)


def _scaled(field: str, item: str, before: float, after: float) -> Atom:
    if before and after:
        return (field, item, "x", _factor(before, after))
    return (field, item, "to", after)


def atoms_of(row: Mapping[str, Any]) -> set[Atom]:
    """What changed in one row, as comparable atoms."""
    before, after = row["vanilla"], row["ours"]
    found: set[Atom] = set()
    for field in _PARTS:
        was = {c["item"]: c["quantity"] for c in before[field]}
        now = {c["item"]: c["quantity"] for c in after[field]}
        for item in was.keys() | now.keys():
            if was.get(item) == now.get(item):
                continue
            if item in was and item in now:
                found.add(_scaled(field, item, was[item], now[item]))
            elif item in now:
                found.add((field, item, "added", now[item]))
            else:
                found.add((field, item, "removed", was[item]))
    was_p, now_p = before["product"], after["product"]
    if was_p["item"] == now_p["item"]:
        if was_p["quantity"] != now_p["quantity"]:
            found.add(_scaled("product", was_p["item"], was_p["quantity"], now_p["quantity"]))
    else:
        found.add(("product", was_p["item"], "removed", was_p["quantity"]))
        found.add(("product", now_p["item"], "added", now_p["quantity"]))
    for field in ("laborCost", "craftMinutes"):
        if before[field] != after[field]:
            found.add(_scaled(field, "", before[field], after[field]))
    if before["skill"] != after["skill"]:
        found.add(("skill", "", "to", json.dumps(after["skill"], sort_keys=True)))
    return found


def _name_of(rows: Sequence[Mapping[str, Any]], field: str, item: str) -> str:
    for row in rows:
        for side in ("ours", "vanilla"):
            parts = [row[side]["product"]] if field == "product" else row[side].get(field, [])
            for part in parts:
                if part["item"] == item:
                    return str(part["displayName"])
    return item


def _tags_by_item(tags: Mapping[str, Sequence[str]]) -> dict[str, set[str]]:
    by_item: dict[str, set[str]] = defaultdict(set)
    for name, members in tags.items():
        for item in members:
            by_item[item].add(name)
    return by_item


def _change(kind: str, value: Any) -> dict[str, Any]:
    return {"type": kind, "value": value}


def group_rows(
    rows: Sequence[Mapping[str, Any]],
    tags: Mapping[str, Sequence[str]],
    tag_recipes: Mapping[str, int] | None = None,
) -> dict[str, Any]:
    """Groups for one set of rows sharing a baseline, and what each row has left over.

    Returns `groups` and `left`, the count of atoms per recipe no group took. A row whose count
    is 0 is fully inside groups. `tag_recipes` is how many base-game recipes each tag has.
    """
    by_item = _tags_by_item(tags)
    size = {name: len(members) for name, members in tags.items()}
    counts = tag_recipes or {}
    todo = {r["recipe"]: atoms_of(r) for r in rows}
    product = {r["recipe"]: r["ours"]["product"]["item"] for r in rows}
    by_name = {r["recipe"]: r for r in rows}
    groups: list[dict[str, Any]] = []

    def take(
        recipe_tag: str, field: str, item: str, kind: str, value: Any, names: list[str]
    ) -> None:
        members = sorted(names, key=lambda n: by_name[n]["displayName"].lower())
        groups.append(
            {
                "tag": recipe_tag,
                "tagRecipes": counts.get(recipe_tag),
                "field": field,
                "item": item,
                "itemName": _name_of([by_name[n] for n in members], field, item) if item else "",
                "itemTag": None,
                "change": _change(kind, value),
                "recipes": members,
            }
        )

    def best_of(cover: dict[tuple[Any, ...], list[str]]) -> tuple[Any, ...] | None:
        best: tuple[tuple[int, int], tuple[Any, ...]] | None = None
        for key, names in cover.items():
            if len(names) < MIN_RECIPES:
                continue
            rank = (len(names), -size.get(key[0], 10**6))
            if best is None or rank > best[0] or (rank == best[0] and key < best[1]):
                best = (rank, key)
        return best[1] if best else None

    # Pass 1: the same atom, item and all.
    while True:
        cover: dict[tuple[Any, ...], list[str]] = defaultdict(list)
        for name, atoms in todo.items():
            for tag in by_item.get(product[name], ()):
                for atom in atoms:
                    cover[(tag, *atom)].append(name)
        key = best_of(cover)
        if key is None:
            break
        names = cover[key]
        take(key[0], key[1], key[2], key[3], key[4], names)
        for name in names:
            todo[name].discard(key[1:])

    # Pass 2: the same factor on different ingredient items that share an item tag.
    while True:
        wide: dict[tuple[Any, ...], list[tuple[str, Atom]]] = defaultdict(list)
        for name, atoms in todo.items():
            for atom in atoms:
                if atom[0] not in _PARTS or atom[2] != "x":
                    continue
                for tag in by_item.get(product[name], ()):
                    for item_tag in by_item.get(atom[1], ()):
                        wide[(tag, item_tag, atom[0], atom[3])].append((name, atom))
        best: tuple[tuple[Any, ...], tuple[Any, ...]] | None = None
        for key, hits in wide.items():
            who = {n for n, _ in hits}
            if len(who) < MIN_RECIPES or len({a[1] for _, a in hits}) < MIN_RECIPES:
                continue
            rank = (len(who), -size.get(key[0], 10**6), -size.get(key[1], 10**6))
            if best is None or rank > best[0] or (rank == best[0] and key < best[1]):
                best = (rank, key)
        if best is None:
            break
        tag, item_tag, field, factor = best[1]
        hits = wide[best[1]]
        names = sorted({n for n, _ in hits})
        take(tag, field, "", "x", factor, names)
        groups[-1]["itemTag"] = item_tag
        for name, atom in hits:
            todo[name].discard(atom)

    return {"groups": groups, "left": {name: len(atoms) for name, atoms in todo.items()}}
