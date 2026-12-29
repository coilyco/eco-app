"""The balance page's data: settings and recipes against the base game, from files (COI-5591)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from eco_mcp_app import balance
from eco_mcp_app.http_app import create_app

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import balance_recipes, balance_settings


def _cs(name: str, iron: int = 12, level: int = 1, labor: int = 250) -> str:
    """A minimal AutoGen recipe file, the shape the parser reads."""
    return f"""
    [RequiresSkill(typeof(BlacksmithSkill), {level})]
    public partial class {name}Recipe : RecipeFamily
    {{
        public {name}Recipe()
        {{
            var recipe = new Recipe();
            recipe.Init(
                name: "{name}",
                displayName: Localizer.DoStr("{name}"),
                ingredients: new List<IngredientElement>
                {{
                    new IngredientElement(typeof(IronBarItem), {iron}, typeof(BlacksmithSkill)),
                }},
                items: new List<CraftingElement>
                {{
                    new CraftingElement<PickaxeItem>(1),
                }});
            this.LaborInCalories = CreateLaborInCaloriesValue({labor}, typeof(BlacksmithSkill));
            this.CraftMinutes = CreateCraftTimeValue(
                beneficiary: typeof({name}Recipe), start: 0.5f, skillType: typeof(BlacksmithSkill));
            CraftingComponent.AddRecipe(tableType: typeof(AnvilObject), recipeFamily: this);
        }}
    }}
"""


ROOT = "mods/Mods/UserCode"


def test_a_changed_recipe_shows_both_sides_and_the_field_that_moved(tmp_path: Path) -> None:
    (row,) = balance_recipes.rows_for(
        f"{ROOT}/AutoGen/Tool/Pickaxe.override.cs",
        _cs("Pickaxe", iron=12),
        _cs("Pickaxe", iron=6),
        tmp_path,
        balance_recipes.BASE_GAME,
    )
    assert (row["mod"], row["baseline"]) == (balance.SERVER_OVERRIDE, "base game")
    assert row["fields"] == ["ingredients"]
    assert row["vanilla"]["ingredients"][0]["quantity"] == 12
    assert row["ours"]["ingredients"][0]["quantity"] == 6


def test_labor_and_skill_changes_are_named_and_an_untouched_one_is_absent(tmp_path: Path) -> None:
    rows = balance_recipes.rows_for(
        f"{ROOT}/Smithing/Pickaxe.cs",
        _cs("Pickaxe", level=3, labor=250) + _cs("Hammer"),
        _cs("Pickaxe", level=1, labor=300) + _cs("Hammer"),
        tmp_path,
        balance_recipes.AS_IMPORTED,
    )
    assert [(r["recipe"], r["mod"], r["fields"]) for r in rows] == [
        ("Pickaxe", "Smithing", ["laborCost", "skill"])
    ]


def test_a_recipe_the_baseline_lacks_is_the_mod_growing_not_a_change(tmp_path: Path) -> None:
    rows = balance_recipes.rows_for(
        f"{ROOT}/Smithing/Pickaxe.cs", _cs("Pickaxe"), _cs("Pickaxe") + _cs("Hammer"), tmp_path, "x"
    )
    assert rows == []


def test_an_override_reads_its_vanilla_twin_at_the_same_path(tmp_path: Path) -> None:
    twin = balance_recipes.vanilla_twin(f"{ROOT}/AutoGen/Block/AshlarBasalt.override.cs", tmp_path)
    assert twin == tmp_path / "Mods/__core__/AutoGen/Block/AshlarBasalt.cs"


def _commit(repo: Path, message: str, when: str) -> None:
    env = {
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
        "GIT_AUTHOR_DATE": when,
        "GIT_COMMITTER_DATE": when,
        "PATH": os.environ["PATH"],
    }
    subprocess.run(["git", "-C", str(repo), "add", "-A"], check=True, env=env)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", message], check=True, env=env)


def test_the_page_reflects_an_edited_mod_file_against_its_first_commit_and_stamps_the_commit(
    tmp_path: Path,
) -> None:
    repo = tmp_path / "ops"
    mod = repo / ROOT / "Smithing"
    mod.mkdir(parents=True)
    subprocess.run(["git", "-C", str(repo), "init", "-q", "-b", "main"], check=True)
    (mod / "Pickaxe.cs").write_text(_cs("Pickaxe", iron=12))
    (mod / "Untouched.cs").write_text(_cs("Hammer"))
    _commit(repo, "import", "2026-12-01T00:00:00Z")
    (mod / "Pickaxe.cs").write_text(_cs("Pickaxe", iron=6))
    _commit(repo, "balance", "2026-12-20T12:00:00Z")
    (tmp_path / "vanilla").mkdir()
    payload = balance_recipes.build(repo, tmp_path / "vanilla")
    (row,) = payload["recipes"]
    assert (row["recipe"], row["baseline"], row["fields"]) == (
        "Pickaxe",
        "as imported",
        ["ingredients"],
    )
    assert payload["source"]["committedAt"] == "2026-12-20T12:00:00Z"
    assert len(payload["source"]["commit"]) >= 7


def test_the_route_serves_both_sections() -> None:
    body = TestClient(create_app()).get("/preview/balance.json").json()
    assert set(body) == {"settings", "recipes"}
    assert body["settings"]["source"]["commit"]
    assert body["recipes"]["available"] is True
    assert body["recipes"]["source"]["commit"]
    assert body["recipes"]["recipes"]


def test_every_listed_recipe_differs_in_a_named_field_and_names_its_baseline() -> None:
    for row in balance.recipes_section()["recipes"]:
        assert row["fields"]
        assert row["baseline"] in {"base game", "as imported"}
        assert row["mod"]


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
