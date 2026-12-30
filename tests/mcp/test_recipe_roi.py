"""Recipe ROI at typical market prices, and the mod each recipe came from (COI-4773)."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from eco_mcp_app import recipe_roi
from eco_mcp_app.http_app import create_app
from eco_mcp_app.recipes import Recipe, RecipeComponent, RecipeIndex

PRICES = {"LogItem": 1.0, "SoftwoodLogItem": 0.5, "LumberItem": 3.0, "NailItem": 0.2}


def _price(item: str) -> float | None:
    return PRICES.get(item)


def _recipe(name: str, product: str, qty: float, *ingredients: tuple[str, float, bool]) -> Recipe:
    return Recipe(
        name=name,
        display_name=name.removesuffix("Recipe"),
        product=RecipeComponent(product, qty),
        ingredients=[RecipeComponent(i, q, t) for i, q, t in ingredients],
        family=product,
        labor_cost=60,
        craft_minutes=2,
    )


LUMBER = _recipe("LumberRecipe", "LumberItem", 1, ("Wood", 2, True))
WAX_LUMBER = _recipe("WaxLumberRecipe", "LumberItem", 1, ("LogItem", 8, False))
EVEN = _recipe("EvenRecipe", "LumberItem", 1, ("LogItem", 3, False))
WEIRD = _recipe("WeirdRecipe", "LumberItem", 1, ("UnobtainiumItem", 1, False))
WEIRD.family = "Weird"
TAGS = {"Wood": ["LogItem", "SoftwoodLogItem", "UnpricedLogItem"]}


def _index() -> RecipeIndex:
    return RecipeIndex(
        fetched_at_iso="t", source="test", recipes=[LUMBER, WAX_LUMBER, WEIRD], tags=TAGS
    )


def test_a_tag_takes_its_cheapest_priced_member_and_the_net_is_flat() -> None:
    roi = recipe_roi.recipe_roi(LUMBER, TAGS, _price, calorie_price=0.0)
    wood = next(ln for ln in roi["lines"] if ln["role"] == "ingredient")
    assert wood["pricedAs"] == "SoftwoodLogItem"
    assert (roi["outputValue"], roi["inputCost"], roi["net"]) == (3.0, 1.0, 2.0)
    assert (roi["netLow"], roi["netHigh"]) == (1.0, 3.0)
    assert roi["roiPct"] == 200.0
    assert roi["verdict"] == "positive"
    assert roi["netOfLabor"] is None


def test_a_loss_is_negative_and_labor_prices_add_a_second_figure() -> None:
    roi = recipe_roi.recipe_roi(WAX_LUMBER, TAGS, _price, calorie_price=0.01, minute_price=0.1)
    # 60 calories at 0.01 is a 0.6 labor line inside the net, the same at both ends.
    assert roi["net"] == -5.6
    assert (roi["netLow"], roi["netHigh"]) == (-8.35, -2.85)
    assert roi["verdict"] == "negative"
    assert roi["netOfLabor"] == -5.8


def test_a_range_that_spans_zero_is_neutral() -> None:
    # Thin data: each line takes the +-25% fallback band.
    roi = recipe_roi.recipe_roi(EVEN, TAGS, _price, calorie_price=0.0)
    assert (roi["net"], roi["netLow"], roi["netHigh"]) == (0.0, -1.5, 1.5)
    assert roi["verdict"] == "neutral"
    assert {ln["spread"] for ln in roi["lines"] if ln["role"] != "labor"} == {"fallback"}


def test_a_quote_carries_its_own_trade_spread() -> None:
    def quoted(item: str) -> recipe_roi.Quote | None:
        return {"LumberItem": (3.0, 2.9, 3.1, "iqr"), "LogItem": (1.0, 0.9, 1.1, "iqr")}.get(item)

    roi = recipe_roi.recipe_roi(EVEN, TAGS, quoted, calorie_price=0.0)
    assert (roi["netLow"], roi["netHigh"]) == (-0.4, 0.4)
    tight = recipe_roi.recipe_roi(LUMBER, {"Wood": ["LogItem"]}, quoted)
    assert tight["verdict"] == "positive"


def test_calories_are_a_cost_line_at_the_default_rate() -> None:
    # COI-5374: 60 labor calories at 1 per 1,000 is 0.06, added to the inputs.
    roi = recipe_roi.recipe_roi(LUMBER, TAGS, _price)
    labor = next(ln for ln in roi["lines"] if ln["role"] == "labor")
    assert (labor["quantity"], labor["unitPrice"], labor["subtotal"]) == (60, 0.001, 0.06)
    assert (roi["outputValue"], roi["inputCost"], roi["net"]) == (3.0, 1.06, 1.94)
    assert (roi["netLow"], roi["netHigh"]) == (0.94, 2.94)
    payload = recipe_roi.roi_payload(_index(), _price, mods_root="/none")
    assert payload["calorieRate"] == {
        "perCalorie": 0.001,
        "per1000Calories": 1.0,
        "method": "community convention",
    }


def test_an_unpriced_line_makes_it_unknown_and_never_a_number() -> None:
    roi = recipe_roi.recipe_roi(WEIRD, TAGS, _price)
    assert roi["verdict"] == "unknown"
    assert roi["unpriced"] == ["UnobtainiumItem"]
    assert roi["net"] is None and roi["outputValue"] is None and roi["roiPct"] is None
    assert roi["netLow"] is None and roi["netHigh"] is None


def _mods(tmp_path: Path) -> Path:
    core = tmp_path / "__core__" / "AutoGen"
    core.mkdir(parents=True, exist_ok=True)
    (core / "Lumber.cs").write_text("public partial class LumberRecipe : RecipeFamily {}")
    bees = tmp_path / "UserCode" / "Beekeeping" / "Recipes"
    bees.mkdir(parents=True, exist_ok=True)
    (bees / "Wax.cs").write_text(
        "public class WaxLumberRecipe : RecipeFamily {}\n"
        "public class LumberRecipe : RecipeFamily {} // an override stays vanilla\n"
        "var x = typeof(WeirdRecipe);"
    )
    return tmp_path


def test_mods_come_from_declarations_then_mentions(tmp_path: Path) -> None:
    mods = recipe_roi.recipe_mods(_index(), str(_mods(tmp_path)))
    assert mods["byRecipe"] == {
        "LumberRecipe": "vanilla",
        "WaxLumberRecipe": "Beekeeping",
        "WeirdRecipe": "Beekeeping",
    }


def test_no_mounted_tree_leaves_everything_unattributed() -> None:
    payload = recipe_roi.roi_payload(_index(), _price, mods_root="/no/such/dir")
    assert payload["modAttribution"]["available"] is False
    assert {r["mod"] for r in payload["recipes"]} == {"unattributed"}


def test_the_payload_counts_coverage_and_sorts_the_flagged_list(tmp_path: Path) -> None:
    payload = recipe_roi.roi_payload(
        _index(), _price, mods_root=str(_mods(tmp_path)), calorie_price=0.0
    )
    assert payload["basis"] == "at typical market prices (past cycles)"
    assert payload["coverage"] == {
        "total": 3,
        "positive": 1,
        "neutral": 0,
        "negative": 1,
        "unknown": 1,
        "skill": 0,
        "research": 0,
    }
    bees = next(m for m in payload["byMod"] if m["mod"] == "Beekeeping")
    assert (bees["negative"], bees["unknown"], bees["totalLoss"]) == (1, 1, -5.0)
    flagged = recipe_roi.roi_payload(
        _index(), _price, verdict="negative", mods_root=str(_mods(tmp_path))
    )
    assert [r["recipe"] for r in flagged["recipes"]] == ["WaxLumberRecipe"]
    one = recipe_roi.roi_payload(_index(), _price, product="Lumber", mods_root="/none")
    assert len(one["recipes"]) == 3


def test_the_route_answers_and_refuses_a_bad_verdict() -> None:
    client = TestClient(create_app())
    resp = client.get("/preview/recipe-roi.json?product=LumberItem")
    assert resp.status_code == 200
    body = resp.json()
    assert body["view"] == "recipeRoi"
    assert body["recipes"] and all(r["product"] == "LumberItem" for r in body["recipes"])
    assert set(body["coverage"]) == {
        "total",
        "positive",
        "neutral",
        "negative",
        "unknown",
        "skill",
        "research",
    }
    assert client.get("/preview/recipe-roi.json?verdict=maybe").status_code == 400


def test_a_skill_book_or_scroll_takes_no_verdict_and_never_counts_as_a_loss() -> None:
    book = _recipe("CarpentrySkillBookRecipe", "CarpentrySkillBook", 1, ("LogItem", 50, False))
    scroll = _recipe("ScrollRecipe", "OddlyNamedItem", 1, ("LogItem", 50, False))
    paper = _recipe("PaperRecipe", "ResearchPaperItem", 1, ("LogItem", 50, False))
    tags = {**TAGS, "Skill Scrolls": ["OddlyNamedItem"]}
    skill = recipe_roi.skill_items(tags)
    for r in (book, scroll):
        roi = recipe_roi.recipe_roi(r, tags, _price, skill=skill)
        assert roi["verdict"] == "skill"
        assert roi["note"] == "not market-priced: skill unlock"
        assert roi["net"] is None
    # A research paper is not a skill unlock: it takes the research verdict, never skill.
    assert recipe_roi.recipe_roi(paper, tags, _price, skill=skill)["verdict"] == "research"
    index = RecipeIndex(fetched_at_iso="t", source="test", recipes=[book, WAX_LUMBER], tags=tags)
    payload = recipe_roi.roi_payload(index, _price, mods_root="/none", verdict="negative")
    assert [r["recipe"] for r in payload["recipes"]] == ["WaxLumberRecipe"]
    assert payload["coverage"]["skill"] == 1


def test_a_research_paper_keeps_its_numbers_but_takes_the_research_verdict() -> None:
    """COI-6393: papers stay priced (COI-4773) but are labelled, never judged as market goods."""
    tagged = _recipe("TaggedRecipe", "OddPaperItem", 1, ("LogItem", 1, False))
    named = _recipe("GeoPaperRecipe", "GeologyResearchPaperBasicItem", 1, ("LogItem", 1, False))
    tags = {**TAGS, "Basic Research": ["OddPaperItem"], "Research Table Things": ["LogItem"]}
    research = recipe_roi.research_items(tags)
    assert research == frozenset({"OddPaperItem"})

    def priced(item: str) -> float:
        return 4.0 if item in ("OddPaperItem", "GeologyResearchPaperBasicItem") else 1.0

    for r in (tagged, named):
        roi = recipe_roi.recipe_roi(r, tags, priced, research=research)
        assert roi["verdict"] == "research"
        assert roi["note"] == recipe_roi.RESEARCH_NOTE
        assert roi["outputValue"] is not None and roi["net"] is not None
    index = RecipeIndex(fetched_at_iso="t", source="test", recipes=[tagged, named], tags=tags)
    payload = recipe_roi.roi_payload(index, priced, mods_root="/none")
    assert payload["coverage"]["research"] == 2
    assert payload["coverage"]["positive"] == 0
    positive = recipe_roi.roi_payload(index, priced, mods_root="/none", verdict="positive")
    assert positive["recipes"] == []


def test_roi_prices_ignore_the_live_stage() -> None:
    """The balance pass reads one all-stages average, never a stage bucket (COI-6391)."""
    from eco_mcp_app import norms as norms_mod
    from eco_mcp_app.recipe_roi import reference_prices

    whole = {"n": 30, "median": 1.0, "p25": 0.8, "p75": 1.2}
    basic = {"n": 12, "median": 0.5, "p25": 0.4, "p75": 0.6}
    data = {
        "cycles": [{"cycle": 14, "primaryCurrency": "Spectres", "basketIndex": 1.0}],
        "items": {
            "Lumber": {
                "cycles": {
                    "14": {
                        "byCurrency": {"Spectres": whole},
                        "stages": {"Basic": {"Spectres": basic}},
                    }
                },
                "crossCycle": {"Basic": {"median": 0.5, "cycles": 1, "n": 12}},
            }
        },
    }
    table = norms_mod.Norms(data, {"LumberItem": "Lumber"})
    ctx = norms_mod.LiveContext(stage="Basic", cycle=14)
    assert table.lookup("Lumber", None, None, ctx)["referencePrice"] == 0.5
    quote = reference_prices(table, ctx)("Lumber")
    assert isinstance(quote, tuple) and quote[0] == 1.0
