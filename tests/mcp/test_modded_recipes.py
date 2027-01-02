"""Modded recipe exports, and never passing vanilla off as server-specific.

eco-app#179: pricing evidence built from a vanilla seed is misleading on a
modded server, whose recipe graph, output quantities and upgrades differ. The
app can read a DataExporter-shaped export instead — but the part that matters
is the failure mode. Every refusal falls back to the vanilla seed *and says so*,
because a pricing surface quietly showing vanilla numbers while a modded server
runs is worse than one that admits it does not know.

Production activation waits on eco-ops#71 supplying a verified export. These
tests use fixtures, which is what the issue scopes the app half to.
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from eco_mcp_app import recipes as recipes_mod
from eco_mcp_app.recipes import (
    MODDED_EXPORT_ENV,
    MODS_DIR_ENV,
    SERVER_START_STAMP,
    SOURCE_KIND_MODDED_EXPORT,
    VANILLA_FALLBACK_NOTE,
    load_recipe_index,
)


@pytest.fixture(autouse=True)
def _clean(monkeypatch: pytest.MonkeyPatch) -> None:
    recipes_mod._clear_cache()
    monkeypatch.delenv(MODDED_EXPORT_ENV, raising=False)
    monkeypatch.delenv(MODS_DIR_ENV, raising=False)


def _refusal() -> str:
    """The operator-side reason the export was refused. Players never see it (COI-5743)."""
    reason = recipes_mod._load_modded_export()[1]
    assert reason
    return reason


def _export(**overrides: Any) -> dict[str, Any]:
    """A minimal DataExporter-shaped payload — the same shape the vanilla seed has."""
    payload: dict[str, Any] = {
        "Version": 7,
        "ServerName": "Eco via Sirens",
        "ExportedAt": datetime.now(UTC).isoformat(),
        "Skills": [{"Name": "Smelting", "MaxLevel": 7}],
        "Items": [{"Name": "ModdedAlloyItem", "DisplayName": "Modded Alloy"}],
        "Tags": [],
        "Recipes": [
            {
                "Name": "ModdedAlloy",
                "SkillName": "Smelting",
                "CraftingTable": "ModdedFurnaceItem",
                "Ingredients": [{"Name": "IronIngotItem", "Quantity": 4}],
                "Products": [{"Name": "ModdedAlloyItem", "Quantity": 2}],
            }
        ],
    }
    payload.update(overrides)
    return payload


def _write(tmp_path: Path, payload: Any, name: str = "export.json") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(payload) if not isinstance(payload, str) else payload)
    return path


def test_a_valid_modded_export_is_served_and_labelled(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _export())
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    index = load_recipe_index()
    payload = index.to_dict()

    assert payload["sourceKind"] == SOURCE_KIND_MODDED_EXPORT
    assert payload["serverSpecific"] is True
    assert "Eco via Sirens" in payload["source"]
    assert payload["exportedAtISO"]
    assert payload["version"] == 7
    assert any(r["name"] == "ModdedAlloy" for r in payload["recipes"])
    assert not any("vanilla" in w.lower() for w in payload["warnings"])


def test_no_export_configured_serves_the_seed_without_crying_wolf() -> None:
    """The default deploy. Vanilla is correct here, so there is nothing to warn about."""
    payload = load_recipe_index().to_dict()
    assert payload["serverSpecific"] is False
    assert payload["sourceKind"] != SOURCE_KIND_MODDED_EXPORT
    assert VANILLA_FALLBACK_NOTE not in payload["warnings"]


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param("{not json", "not valid JSON", id="malformed"),
        pytest.param({"Version": 1}, "not a DataExporter-shaped export", id="wrong-shape"),
        pytest.param({"Version": 1, "Recipes": []}, "not a DataExporter-shaped", id="no-recipes"),
    ],
)
def test_a_bad_export_falls_back_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, payload: Any, expected: str
) -> None:
    path = _write(tmp_path, payload)
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert VANILLA_FALLBACK_NOTE in result["warnings"]
    assert expected in _refusal()
    assert result["counts"]["recipes"] > 0


def test_the_public_warning_names_no_env_var_or_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The recipes page is public, so a refusal must not print the operator's env var or path."""
    old = (datetime.now(UTC) - timedelta(days=60)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=old))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    payload = json.dumps(load_recipe_index().to_dict())

    assert VANILLA_FALLBACK_NOTE in payload
    assert MODDED_EXPORT_ENV not in payload
    assert str(path) not in payload
    assert str(tmp_path) not in payload


def test_a_missing_export_file_falls_back_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(tmp_path / "does-not-exist.json"))
    result = load_recipe_index().to_dict()
    assert result["serverSpecific"] is False
    assert VANILLA_FALLBACK_NOTE in result["warnings"]
    assert "could not be read" in _refusal()


def test_a_stale_export_is_refused_rather_than_trusted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A modded graph that no longer matches the server is wrong *and* claims not to be."""
    old = (datetime.now(UTC) - timedelta(days=60)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=old))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert VANILLA_FALLBACK_NOTE in result["warnings"]
    assert "freshness bound" in _refusal()
    assert "60." in _refusal()  # names the actual age


def test_an_unparseable_timestamp_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _export(ExportedAt="last tuesday"))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    result = load_recipe_index().to_dict()
    assert result["serverSpecific"] is False
    assert "unparseable ExportedAt" in _refusal()


def test_an_undated_export_reports_its_file_mtime_as_the_generation_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """EcoGnomeMod stamps no ExportedAt, so the file's mtime stands in and says so (COI-5716)."""
    payload = _export()
    del payload["ExportedAt"]
    path = _write(tmp_path, payload)
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is True
    assert result["exportedAtBasis"] == "file-mtime"
    mtime = datetime.fromtimestamp(path.stat().st_mtime, UTC)
    assert abs(datetime.fromisoformat(result["exportedAtISO"]) - mtime) < timedelta(seconds=1)
    assert "by file mtime" in result["source"]


def test_an_undated_export_past_the_bound_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The live failure: an undated file was trusted forever and showed pre-pass-3 numbers."""
    payload = _export()
    del payload["ExportedAt"]
    path = _write(tmp_path, payload)
    old = (datetime.now(UTC) - timedelta(days=30)).timestamp()
    os.utime(path, (old, old))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert "freshness bound" in _refusal()


def test_a_mod_change_after_the_export_makes_it_stale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A restart that installs changed mods leaves the old export behind, so it is refused."""
    hour_ago = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=hour_ago))
    mods = tmp_path / "Mods" / "UserCode" / "Beekeeping"
    mods.mkdir(parents=True)
    (mods / "BeeHive.cs").write_text("// installed at the restart")
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    monkeypatch.setenv(MODS_DIR_ENV, str(tmp_path / "Mods"))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert VANILLA_FALLBACK_NOTE in result["warnings"]
    assert "before the installed mods last changed" in _refusal()


def _staged_mods_with_stamp(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, started_at: datetime | str
) -> Path:
    """An hour-old export, a mod file changed just now, and the server's start stamp beside it."""
    hour_ago = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=hour_ago))
    mods = tmp_path / "Mods" / "UserCode" / "FishingReloaded"
    mods.mkdir(parents=True)
    (mods / "ProcessRawFish.cs").write_text("// staged by hand")
    stamp = started_at if isinstance(started_at, str) else started_at.isoformat()
    (tmp_path / SERVER_START_STAMP).write_text(stamp + "\n")
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    monkeypatch.setenv(MODS_DIR_ENV, str(tmp_path / "Mods"))
    return path


def test_a_mod_staged_after_the_server_started_does_not_stale_the_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """COI-5840: a hand-staged file waits for the next restart, so the export still matches."""
    _staged_mods_with_stamp(tmp_path, monkeypatch, datetime.now(UTC) - timedelta(minutes=30))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is True
    assert VANILLA_FALLBACK_NOTE not in result["warnings"]


def test_a_mod_installed_before_the_server_started_still_stales_an_older_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A restart that loaded changed mods leaves an export written before them behind."""
    _staged_mods_with_stamp(tmp_path, monkeypatch, datetime.now(UTC) + timedelta(minutes=10))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert "before the installed mods last changed" in _refusal()


def test_an_unreadable_start_stamp_keeps_the_older_rule(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _staged_mods_with_stamp(tmp_path, monkeypatch, "not a time")

    assert load_recipe_index().to_dict()["serverSpecific"] is False


def test_a_refusal_is_logged_once_and_stays_on_every_cached_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """Prod proof is a log line, and a cached fallback must still carry the reason, once."""
    hour_ago = (datetime.now(UTC) - timedelta(hours=1)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=hour_ago))
    mods = tmp_path / "Mods"
    mods.mkdir()
    (mods / "BeeHive.cs").write_text("// installed at the restart")
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    monkeypatch.setenv(MODS_DIR_ENV, str(mods))

    with caplog.at_level("WARNING", logger="eco_mcp_app.recipes"):
        answers = [load_recipe_index().to_dict() for _ in range(3)]

    logged = [r.getMessage() for r in caplog.records if "export refused" in r.getMessage()]
    assert len(logged) == 1
    assert "before the installed mods last changed" in logged[0]
    for answer in answers:
        assert answer["warnings"].count(VANILLA_FALLBACK_NOTE) == 1


def test_an_export_newer_than_the_mods_is_served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mods = tmp_path / "Mods"
    mods.mkdir()
    (mods / "BeeHive.cs").write_text("// installed before the export")
    soon = (datetime.now(UTC) + timedelta(minutes=1)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=soon))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    monkeypatch.setenv(MODS_DIR_ENV, str(mods))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is True
    assert result["exportedAtBasis"] == "ExportedAt"


def test_the_freshness_bound_is_configurable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    path = _write(tmp_path, _export(ExportedAt=old))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    monkeypatch.setattr(recipes_mod, "MODDED_EXPORT_MAX_AGE_DAYS", 90.0)

    assert load_recipe_index().to_dict()["serverSpecific"] is True


def test_the_ingestion_never_writes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The contract is read-only: no game, player, store or pricing state is touched."""
    path = _write(tmp_path, _export())
    before = sorted(p.name for p in tmp_path.iterdir())
    stat_before = path.stat().st_mtime_ns
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    load_recipe_index()

    assert sorted(p.name for p in tmp_path.iterdir()) == before
    assert path.stat().st_mtime_ns == stat_before


def test_an_export_that_cannot_be_parsed_falls_back_and_says_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, {"Version": 5, "Recipes": ["not a recipe object"]})
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert "could not be parsed" in _refusal()
    assert result["counts"]["recipes"] > 0


def test_an_export_whose_layout_changed_yields_no_recipes_and_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Renamed keys parse without raising. Serving the empty graph as server-specific is the bug."""
    renamed = [{"Name": f"R{i}", "Outputs": [{"Name": "X", "Quantity": 1}]} for i in range(10)]
    path = _write(tmp_path, _export(Version=5, Recipes=renamed))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is False
    assert "layout may have changed" in _refusal()


def test_a_parseable_export_of_an_unchecked_version_is_served_with_a_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    unchecked = max(recipes_mod.MODDED_EXPORT_CHECKED_VERSIONS) + 1
    path = _write(tmp_path, _export(Version=unchecked))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    result = load_recipe_index().to_dict()

    assert result["serverSpecific"] is True
    assert f"Version {unchecked} has not been checked" in " ".join(result["warnings"])


def test_a_checked_version_carries_no_version_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _export(Version=3))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))

    assert load_recipe_index().to_dict()["warnings"] == []


def _counting_build(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    """Count real builds of the modded index, so a test can tell a parse from a cache hit."""
    calls: list[int] = []
    real = recipes_mod.build_recipe_index

    def counted(*args: Any, **kwargs: Any) -> Any:
        calls.append(1)
        return real(*args, **kwargs)

    monkeypatch.setattr(recipes_mod, "build_recipe_index", counted)
    return calls


def test_an_unchanged_modded_export_is_parsed_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # load_recipe_index must not re-read and re-parse the file on every call.
    path = _write(tmp_path, _export())
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    builds = _counting_build(monkeypatch)

    first = load_recipe_index()
    second = load_recipe_index()

    assert len(builds) == 1
    assert second is first
    assert first.source_kind == SOURCE_KIND_MODDED_EXPORT


def test_a_modded_export_is_reparsed_when_its_mtime_changes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(tmp_path, _export())
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    builds = _counting_build(monkeypatch)
    load_recipe_index()

    replacement = _export()
    replacement["Recipes"][0]["Name"] = "ModdedAlloyTwo"
    path.write_text(json.dumps(replacement))
    stat = path.stat()
    os.utime(path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 5_000_000_000))
    reloaded = load_recipe_index()

    assert len(builds) == 2
    assert any(r.name == "ModdedAlloyTwo" for r in reloaded.recipes)


def test_freshness_is_judged_on_every_call_not_cached_with_the_parse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The file does not change when it ages past the bound, so the clock cannot be cached.
    path = _write(tmp_path, _export())
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    builds = _counting_build(monkeypatch)
    verdicts = iter([None, "was exported 99.0 days ago, past the 30-day freshness bound"])
    monkeypatch.setattr(recipes_mod, "_export_staleness", lambda _iso: next(verdicts))

    fresh = load_recipe_index()
    aged = load_recipe_index()

    assert fresh.source_kind == SOURCE_KIND_MODDED_EXPORT
    assert aged.source_kind != SOURCE_KIND_MODDED_EXPORT
    assert VANILLA_FALLBACK_NOTE in aged.warnings
    assert len(builds) == 1


def test_an_unreadable_export_is_not_cached_so_a_permission_fix_takes_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if os.geteuid() == 0:
        pytest.skip("root reads a mode 000 file")
    path = _write(tmp_path, _export())
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    path.chmod(0o000)
    try:
        refused = load_recipe_index()
    finally:
        path.chmod(0o644)

    assert refused.source_kind != SOURCE_KIND_MODDED_EXPORT
    assert load_recipe_index().source_kind == SOURCE_KIND_MODDED_EXPORT


def _gnome_recipe(
    name: str, products: list[tuple[str, float]], ingredients: list[tuple[str, float]]
) -> dict[str, Any]:
    def entries(pairs: list[tuple[str, float]]) -> list[dict[str, Any]]:
        return [{"ItemOrTag": item, "Quantity": {"BaseValue": qty}} for item, qty in pairs]

    return {
        "Name": name,
        "CraftingTable": "BlastFurnaceItem",
        "Ingredients": entries(ingredients),
        "Products": entries(products),
    }


def _served(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *recipes: dict[str, Any]
) -> dict[str, Any]:
    path = _write(tmp_path, _export(Recipes=list(recipes)))
    monkeypatch.setenv(MODDED_EXPORT_ENV, str(path))
    return {r["name"]: r for r in load_recipe_index().to_dict()["recipes"]}


def _byproducts(recipe: dict[str, Any]) -> list[tuple[str, float]]:
    return [(b["item"], b["quantity"]) for b in recipe["byproducts"]]


def test_a_base_game_recipe_gains_the_garbage_the_export_format_drops(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """COI-6489: IronBar.cs declares GarbageOutput CeramicScrap 0.2, and the export has no field."""
    served = _served(
        tmp_path,
        monkeypatch,
        _gnome_recipe(
            "IronBarRecipe",
            [("IronBarItem", 4), ("SlagItem", 1), ("ClayMoldItem", 2)],
            [("IronConcentrateItem", 1), ("ClayMoldItem", 4)],
        ),
    )
    assert _byproducts(served["IronBarRecipe"]) == [
        ("SlagItem", 1.0),
        ("ClayMoldItem", 2.0),
        ("CeramicScrap", 0.2),
    ]


def test_a_recipe_with_no_base_game_namesake_gains_no_garbage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = _served(
        tmp_path,
        monkeypatch,
        _gnome_recipe("ModdedAlloyRecipe", [("ModdedAlloyItem", 2)], [("IronBarItem", 4)]),
    )
    assert _byproducts(served["ModdedAlloyRecipe"]) == []


def test_garbage_the_export_already_lists_is_not_added_twice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    served = _served(
        tmp_path,
        monkeypatch,
        _gnome_recipe(
            "IronBarRecipe",
            [("IronBarItem", 4), ("SlagItem", 1), ("CeramicScrap", 0.5)],
            [("IronConcentrateItem", 1)],
        ),
    )
    assert _byproducts(served["IronBarRecipe"]) == [("SlagItem", 1.0), ("CeramicScrap", 0.5)]
