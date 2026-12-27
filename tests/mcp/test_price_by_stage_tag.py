"""`price_by_stage` answers for a tag, not only an item (COI-4522).

The rules were the website search box's (frontend/src/lib/itemSearch.ts), so these
cases are that box's own, run against the bundled norms and recipe graph."""

from __future__ import annotations

from typing import Any

import pytest

from eco_mcp_app import norms, tag_words
from eco_mcp_app.reply_templates import MAX_REPLY_CHARS

LIVE = norms.LiveContext(stage="Modern 4", cycle=14)


@pytest.fixture(scope="module")
def real() -> norms.Norms:
    loaded = norms.load()
    assert loaded is not None, "data/eco_trades_norms.json.gz is not bundled"
    return loaded


def _ask(real: norms.Norms, words: str, ctx: norms.LiveContext = LIVE) -> dict[str, Any]:
    return real.price_by_stage(words, ctx)


@pytest.mark.parametrize(
    ("query", "words"),
    [
        ("wood log pricing", "wood log"),
        ("how much is a birch log worth?", "birch log"),
        ("price check au3", "au3"),
        ("what should I sell iron for", "iron"),
        ("Bag of Price Tags", "Bag of Price Tags"),
    ],
)
def test_asking_words_come_off_the_two_ends_only(query: str, words: str) -> None:
    assert tag_words.strip_asking(query).text == words


def test_a_trailing_tag_is_noticed() -> None:
    assert tag_words.strip_asking("hewn log tag") == tag_words.Phrase("hewn log", True)


@pytest.mark.parametrize(
    ("words", "tag"),
    [
        ("wood", "Wood"),
        ("wood log", "Wood"),
        ("wood logs", "Wood"),
        ("hewn log", "HewnLog"),
        ("Hewn Log", "HewnLog"),
    ],
)
def test_a_tag_answers_to_its_name_and_the_name_its_members_give_it(words: str, tag: str) -> None:
    found = tag_words.find_tag(words)
    assert found is not None and found.tag == tag


@pytest.mark.parametrize("words", ["log", "", "unobtainium"])
def test_a_word_no_tag_owns_names_none(words: str) -> None:
    assert tag_words.find_tag(words) is None


@pytest.mark.parametrize("words", ["wood log", "wood log pricing", "Wood Log tag", "wood"])
def test_wood_log_answers_with_the_wood_members_and_their_prices(
    real: norms.Norms, words: str
) -> None:
    out = _ask(real, words)
    assert (out["kind"], out["tag"], out["resolved"]) == ("tag", "Wood", None)
    names = {m["item"] for m in out["members"]}
    assert {"Birch Log", "Oak Log", "Fir Log"} <= names
    birch = next(m for m in out["members"] if m["item"] == "Birch Log")
    # The item page's own usual price, so the tag and the item cannot disagree.
    assert birch["price"] == real.lookup("BirchLogItem", None, None, LIVE)["referencePrice"]
    assert out["currency"] == "Spectres"
    assert out["pricedCount"] == len([m for m in out["members"] if m["price"] is not None])
    assert out["range"][0] <= out["median"] <= out["range"][1]
    assert out["reply"].startswith("Wood tag, ")
    assert "Birch Log" in out["reply"] or "Fir Log" in out["reply"]


def test_members_are_cheapest_first_and_unpriced_last(real: norms.Norms) -> None:
    prices = [m["price"] for m in _ask(real, "wood log")["members"]]
    priced = [p for p in prices if p is not None]
    assert priced == sorted(priced)
    assert prices == priced + [None] * (len(prices) - len(priced))


def test_the_words_name_an_item_and_a_tag_so_the_item_answers_and_the_tag_is_offered(
    real: norms.Norms,
) -> None:
    out = _ask(real, "hewn log")
    assert out["resolved"] == "Hewn Log"
    assert out["alsoTag"] == {"tag": "HewnLog", "name": "Hewn Log"}


def test_saying_tag_picks_the_tag_over_the_item(real: norms.Norms) -> None:
    out = _ask(real, "hewn log tag")
    assert (out["kind"], out["tag"]) == ("tag", "HewnLog")
    assert {m["item"] for m in out["members"]} >= {"Hewn Log", "Hardwood Hewn Log"}


def test_an_item_question_resolves_after_its_asking_words_come_off(real: norms.Norms) -> None:
    out = _ask(real, "how much is a birch log worth?")
    assert out["resolved"] == "Birch Log"
    assert "kind" not in out
    assert "alsoTag" not in out


def test_an_item_no_tag_shares_a_name_with_carries_no_tag(real: norms.Norms) -> None:
    out = _ask(real, "iron")
    assert out["resolved"] == "Iron Bar" and "alsoTag" not in out


def test_words_naming_neither_still_name_no_item(real: norms.Norms) -> None:
    out = _ask(real, "log")
    assert out["resolved"] is None and "kind" not in out
    assert set(out) == {"query", "resolved", "candidates", "reply"}


def test_a_tag_reply_fits_a_template(real: norms.Norms) -> None:
    # The broadest tags hold the most names to fit under the cap.
    for tag in tag_words.tags():
        out = _ask(real, f"{tag.name} tag")
        assert len(out["reply"]) <= MAX_REPLY_CHARS, tag.tag


def test_a_tag_on_another_server_says_the_norms_do_not_reach_it(real: norms.Norms) -> None:
    out = _ask(real, "wood log", norms.LiveContext(stage="Modern 4", cycle=14, home=False))
    assert out["pricedCount"] == 0 and out["median"] is None
    assert out["reply"] == "Wood tag, 10 items: norms describe the Sirens server only."
    assert norms.price_by_stage_markdown(out) == out["reply"]


def test_the_readable_block_lists_each_member(real: norms.Norms) -> None:
    block = norms.price_by_stage_markdown(_ask(real, "wood log"))
    lines = block.splitlines()
    assert lines[0].startswith("**Wood** tag, 10 items, usual price in Spectres: median ")
    assert any(line.startswith("- Birch Log: ") for line in lines)


def test_a_tag_past_the_cap_lists_the_cap_and_counts_them_all(
    real: norms.Norms, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tag_words, "MEMBER_CAP", 3)
    out = _ask(real, "wood log")
    assert (len(out["members"]), out["memberCount"]) == (3, 10)
    assert norms.price_by_stage_markdown(out).endswith("The first 3 of 10 are listed.")
