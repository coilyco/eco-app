"""The balance page's data: settings against vanilla, recipes against the base game (COI-5591)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eco_mcp_app import balance, recipes
from eco_mcp_app.http_app import create_app
from eco_mcp_app.recipes import (
    SOURCE_KIND_AUTOGEN,
    SOURCE_KIND_MODDED_EXPORT,
    Recipe,
    RecipeComponent,
    RecipeIndex,
)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import balance_settings


def _recipe(name: str, hides: float = 8, byproduct: str | None = None, level: int = 1) -> Recipe:
    return Recipe(
        name=name,
        display_name=name.removesuffix("Recipe"),
        product=RecipeComponent("PickaxeItem", 1),
        ingredients=[RecipeComponent("LeatherHideItem", hides), RecipeComponent("IronBarItem", 12)],
        byproducts=[RecipeComponent(byproduct, 0.2)] if byproduct else [],
        skill_name="BlacksmithSkill",
        skill_level=level,
        labor_cost=250,
        craft_minutes=0.5,
    )


def _index(kind: str, *made: Recipe) -> RecipeIndex:
    return RecipeIndex(
        fetched_at_iso="2026-12-28T00:00:00Z",
        source="t",
        source_kind=kind,
        exported_at_iso="2026-12-28T09:03:23Z",
        recipes=list(made),
    )


def test_a_changed_recipe_shows_both_sides_and_the_field_that_moved() -> None:
    vanilla = _index(SOURCE_KIND_AUTOGEN, _recipe("Pickaxe", hides=8))
    ours = _index(SOURCE_KIND_MODDED_EXPORT, _recipe("PickaxeRecipe", hides=4))
    (row,) = balance.recipe_changes(vanilla, ours, {"PickaxeRecipe": "AnimalHusbandry"})
    assert row["change"] == "changed"
    assert row["mod"] == "AnimalHusbandry"
    assert row["fields"] == ["ingredients"]
    assert row["vanilla"]["ingredients"][1]["quantity"] == 8
    assert row["ours"]["ingredients"][1]["quantity"] == 4


def test_a_recipe_the_base_game_lacks_is_new_and_an_unchanged_one_is_absent() -> None:
    vanilla = _index(SOURCE_KIND_AUTOGEN, _recipe("Pickaxe"))
    ours = _index(SOURCE_KIND_MODDED_EXPORT, _recipe("PickaxeRecipe"), _recipe("RawFishRecipe"))
    (row,) = balance.recipe_changes(vanilla, ours, {})
    assert (row["recipe"], row["change"], row["vanilla"], row["mod"]) == (
        "RawFishRecipe",
        "new",
        None,
        "unattributed",
    )


def test_a_waste_byproduct_the_exporter_never_writes_is_not_a_server_change() -> None:
    vanilla = _index(SOURCE_KIND_AUTOGEN, _recipe("Pickaxe", byproduct="Trash"))
    ours = _index(SOURCE_KIND_MODDED_EXPORT, _recipe("PickaxeRecipe"))
    assert balance.recipe_changes(vanilla, ours, {}) == []


def test_a_skill_gate_change_is_listed_and_a_server_override_is_named_as_one() -> None:
    vanilla = _index(SOURCE_KIND_AUTOGEN, _recipe("Pickaxe", level=3))
    ours = _index(SOURCE_KIND_MODDED_EXPORT, _recipe("PickaxeRecipe", level=1))
    (row,) = balance.recipe_changes(vanilla, ours, {"PickaxeRecipe": "vanilla"})
    assert row["fields"] == ["skill"]
    assert row["mod"] == balance.SERVER_OVERRIDE


def test_without_a_current_export_the_section_says_so_and_lists_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(balance, "load_recipe_index", lambda: _index(SOURCE_KIND_AUTOGEN))
    section = balance.recipes_section()
    assert section["state"] == "stale"
    assert section["recipes"] == []
    assert "out of date" in section["note"]


def test_with_a_current_export_the_section_carries_its_date(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    ours = _index(SOURCE_KIND_MODDED_EXPORT, _recipe("PickaxeRecipe", hides=4))
    vanilla = _index(SOURCE_KIND_AUTOGEN, _recipe("Pickaxe"))
    monkeypatch.setattr(balance, "load_recipe_index", lambda: ours)
    monkeypatch.setattr(balance, "load_vanilla_index", lambda: vanilla)
    section = balance.recipes_section("/none")
    assert (section["state"], section["exportedAtISO"]) == ("current", "2026-12-28T09:03:23Z")
    assert [r["recipe"] for r in section["recipes"]] == ["PickaxeRecipe"]


def test_the_vanilla_graph_loads_apart_from_whatever_the_server_serves() -> None:
    index = recipes.load_vanilla_index()
    assert index is not None and index.source_kind == SOURCE_KIND_AUTOGEN


def test_the_route_serves_both_sections() -> None:
    body = TestClient(create_app()).get("/preview/balance.json").json()
    assert set(body) == {"settings", "recipes"}
    assert body["settings"]["source"]["commit"]
    assert body["recipes"]["state"] in {"current", "stale"}


def _configs(tmp_path: Path) -> Path:
    configs = tmp_path / "configs" / "Configs"
    configs.mkdir(parents=True)
    pairs = {
        "Balance": ({"Queue": 5, "Rate": 0.2}, {"Queue": 10, "Rate": 0.2}),
        "Settlements": ({"Influence": [5.0, 5.0]}, {"Influence": [5, 17.43]}),
        "Network": ({"Port": 1}, {"Port": 2}),
        "Users": ({"Name": "a"}, {"Name": "b"}),
        "Backup": ({"Daily": 3}, {"Daily": 7}),
        "Sleep": ({"Hours": 1}, {"Hours": 1}),
        "Rooms": ({"AdminToken": "", "Bonus": 1}, {"AdminToken": "abc", "Bonus": 2}),
    }
    for name, (vanilla, ours) in pairs.items():
        (configs / f"{name}.original.json").write_text(json.dumps(vanilla))
        (configs / f"{name}.eco").write_text(json.dumps(ours))
    return configs


def test_settings_list_each_changed_value_and_never_a_credential_config(tmp_path: Path) -> None:
    files = {f["file"]: f["changes"] for f in balance_settings.read_files(_configs(tmp_path))}
    assert set(files) == {"Balance", "Settlements", "Rooms"}
    assert files["Balance"] == [{"setting": "Queue", "vanilla": 5, "ours": 10}]
    assert files["Settlements"] == [{"setting": "Influence[1]", "vanilla": 5.0, "ours": 17.43}]
    assert [c["setting"] for c in files["Rooms"]] == ["Bonus"]


def test_a_key_in_only_one_file_shows_the_other_side_as_absent() -> None:
    rows = balance_settings.changes({"A": 1}, {"B": 2})
    assert rows == [
        {"setting": "A", "vanilla": 1, "ours": None},
        {"setting": "B", "vanilla": None, "ours": 2},
    ]
