"""find_trade store= against live store names that carry Unity rich text (COI-6095).

A live name such as `<color=#B72FC1>Dan's<color=Blue>Dives & Dashes</color>` renders in game as
"Dan's Dives & Dashes", and its display form is "<owner>'s <name>". A caller passed that display
string, matched nothing because the tags' letters sat inside the comparison key, and told players
the store had no offers. Names here are fictional.
"""

from __future__ import annotations

from typing import Any

from eco_mcp_app.logistics import build_logistics, logistics_markdown, parse_live_stores
from eco_mcp_app.store_match import norm_store, store_closeness, strip_rich_text

RICH_NAME = "<color=#B72FC1>Dan's<color=Blue>Dives & Dashes</color>"

STORES: list[dict[str, Any]] = [
    {
        "name": RICH_NAME,
        "owner": "Diver Dan",
        "currency": "Credit",
        "offers": [
            {"itemTypeName": "BassItem", "item": "Bass", "price": 4.0, "quantity": 12},
            {"itemTypeName": "CodItem", "item": "Cod", "price": 5.0, "quantity": 3},
        ],
    },
    {
        "name": "Fern & Co",
        "owner": "Fernwick",
        "currency": "Credit",
        "offers": [{"itemTypeName": "BeetItem", "item": "Beet", "price": 1.0, "quantity": 40}],
    },
]


def _shelf(store: str) -> Any:
    return build_logistics(parse_live_stores(STORES), store=store)


def test_rich_text_never_reaches_the_comparison_key() -> None:
    assert strip_rich_text(RICH_NAME) == "Dan'sDives & Dashes"
    assert norm_store(RICH_NAME) == norm_store("Dan's Dives & Dashes")
    assert store_closeness("Dans Dives and Dashes", RICH_NAME) > 0


def test_the_exact_display_string_resolves_to_that_store() -> None:
    report = _shelf("Diver Dan's Dan's Dives & Dashes")

    assert report.stores_matched == 1
    assert {line["item"] for line in report.stores[0]["shelf"]} == {"BassItem", "CodItem"}
    assert report.total_offers == 2


def test_the_tag_stripped_name_alone_resolves() -> None:
    report = _shelf("Dan's Dives & Dashes")

    assert report.stores_matched == 1
    assert report.total_offers == 2


def test_a_nonsense_name_is_an_explicit_miss_with_candidates_not_an_empty_store() -> None:
    report = _shelf("Zyxwv Qrst Emporium")

    assert report.stores_matched == 0
    assert report.total_offers == 0
    assert any("no store matched store='Zyxwv Qrst Emporium'" in w for w in report.warnings)
    assert any("lookup miss, not an empty store" in w for w in report.warnings)
    markdown = logistics_markdown(report)
    assert "no store matched 'Zyxwv Qrst Emporium'" in markdown
    assert "no offers for store" not in markdown


def test_a_near_miss_names_the_closest_store() -> None:
    report = _shelf("Dan's Dives & Dashez")

    assert report.stores_matched == 1
    assert report.store_resolved_from == "Dan's Dives & Dashez"
    assert any("The shelf is the closest store" in w for w in report.warnings)
