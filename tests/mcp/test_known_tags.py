"""The tag set lookups read: the loaded graph first, the seed only to fill in (COI-6393)."""

from __future__ import annotations

import pytest

from eco_mcp_app import recipes
from eco_mcp_app.recipes import RecipeIndex, item_tags, known_tags, resolve_tag


@pytest.fixture
def graph(monkeypatch: pytest.MonkeyPatch) -> RecipeIndex:
    index = RecipeIndex(
        fetched_at_iso="t",
        source="test",
        tags={"BasicModule": ["BasicUpgradeItem"], "Usable": ["ChairItem"]},
    )
    seed = {
        "BasicUpgrade": ["BasicUpgradeLvl1Item", "BasicUpgradeLvl4Item"],
        "Usable": ["ChairItem", "RetiredThingItem"],
        "Food": ["BassItem"],
    }
    monkeypatch.setattr(recipes, "load_recipe_index", lambda *a, **k: index)
    monkeypatch.setattr(recipes, "_seed_tags", lambda: seed)
    return index


def test_a_tag_the_graph_declares_keeps_only_the_graphs_members(graph: RecipeIndex) -> None:
    assert known_tags()["Usable"] == ["ChairItem"]
    assert "Usable" not in item_tags("RetiredThingItem")


def test_the_seed_fills_in_a_tag_the_graph_lacks(graph: RecipeIndex) -> None:
    assert known_tags()["Food"] == ["BassItem"]
    assert resolve_tag("food") == ("Food", ["BassItem"])


def test_the_retired_pre_14_upgrade_tags_never_fill_in(graph: RecipeIndex) -> None:
    tags = known_tags()
    assert "BasicUpgrade" not in tags
    assert item_tags("BasicUpgradeLvl1Item") == set()
    assert resolve_tag("BasicModule") == ("BasicModule", ["BasicUpgradeItem"])
