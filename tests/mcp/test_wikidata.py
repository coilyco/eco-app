"""Tests for `wikidata.build_ecopedia_card` and the `explain_item` tool.

Mirrors the respx-driven patterns used in `test_fetch_eco_info.py` +
`test_smoke.py`. The SQLite cache is pointed at a per-test temp file so the
real `~/.cache/eco-mcp-app/wikidata.sqlite` is never touched.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import httpx
import mcp.types as mt
import pytest
import respx

from eco_mcp_app.server import build_server
from eco_mcp_app.wikidata import (
    WIKIDATA_SPARQL_URL,
    build_ecopedia_card,
    cache_path,
)


@pytest.fixture(autouse=True)
def _tmp_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    db = tmp_path / "wikidata.sqlite"
    monkeypatch.setenv("ECO_MCP_WIKIDATA_CACHE", str(db))
    yield db


_IRON_SPARQL = {
    "head": {"vars": ["item", "itemLabel", "itemDescription", "image", "Atomic_number"]},
    "results": {
        "bindings": [
            {
                "item": {
                    "type": "uri",
                    "value": "http://www.wikidata.org/entity/Q677",
                },
                "itemLabel": {"type": "literal", "value": "iron"},
                "itemDescription": {
                    "type": "literal",
                    "value": "chemical element with atomic number 26",
                },
                "image": {
                    "type": "uri",
                    "value": "https://upload.wikimedia.org/iron.jpg",
                },
                "Atomic_number": {"type": "literal", "value": "26"},
            }
        ]
    },
}

_WIKIPEDIA_OAK = {
    "title": "Oak",
    "extract": "An oak is a tree or shrub in the genus Quercus.",
    "thumbnail": {"source": "https://upload.wikimedia.org/oak.jpg"},
    "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Oak"}},
    "type": "standard",
}


def _mock_image(url: str) -> None:
    respx.get(url).mock(
        return_value=httpx.Response(
            200, content=b"\xff\xd8\xffFAKEJPG", headers={"content-type": "image/jpeg"}
        )
    )


@respx.mock
@pytest.mark.asyncio
async def test_build_card_iron_via_sparql() -> None:
    respx.get(WIKIDATA_SPARQL_URL).mock(return_value=httpx.Response(200, json=_IRON_SPARQL))
    _mock_image("https://upload.wikimedia.org/iron.jpg")
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Iron").mock(
        return_value=httpx.Response(
            200,
            json={
                "title": "Iron",
                "extract": "Iron is a chemical element; it has symbol Fe.",
                "type": "standard",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Iron"}},
            },
        )
    )

    card = await build_ecopedia_card("Iron", category="material")
    assert card.title.lower() == "iron"
    assert "chemical element" in card.description.lower()
    assert ("Atomic number", "26") in card.facts
    assert card.image_data_uri is not None
    assert card.image_data_uri.startswith("data:image/jpeg;base64,")
    assert card.source == "Wikidata"


@respx.mock
@pytest.mark.asyncio
async def test_build_card_oak_via_wikipedia_fallback() -> None:
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Oak").mock(
        return_value=httpx.Response(200, json=_WIKIPEDIA_OAK)
    )
    _mock_image("https://upload.wikimedia.org/oak.jpg")

    card = await build_ecopedia_card("Oak")
    assert card.title == "Oak"
    assert "oak" in card.description.lower()
    assert card.source == "Wikipedia"
    assert card.image_data_uri is not None
    assert card.source_url == "https://en.wikipedia.org/wiki/Oak"


@respx.mock
@pytest.mark.asyncio
async def test_build_card_wikipedia_404_returns_not_found() -> None:
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Nonexistentium").mock(
        return_value=httpx.Response(404, json={"type": "not_found"})
    )
    # Also mock SPARQL fallback attempts to return empty across all categories.
    respx.get(WIKIDATA_SPARQL_URL).mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )

    card = await build_ecopedia_card("Nonexistentium")
    assert card.not_found is True
    assert card.title == "Nonexistentium"


@respx.mock
@pytest.mark.asyncio
async def test_unsupported_category_returns_helpful_error() -> None:
    card = await build_ecopedia_card("Iron", category="artifact")
    assert card.not_found is True
    assert "Unsupported category" in card.description


@respx.mock
@pytest.mark.asyncio
async def test_sparql_result_is_cached_on_repeat() -> None:
    route = respx.get(WIKIDATA_SPARQL_URL).mock(return_value=httpx.Response(200, json=_IRON_SPARQL))
    _mock_image("https://upload.wikimedia.org/iron.jpg")
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Iron").mock(
        return_value=httpx.Response(404, json={})
    )

    await build_ecopedia_card("Iron", category="material")
    await build_ecopedia_card("Iron", category="material")
    assert route.call_count == 1
    assert cache_path().exists()


@respx.mock
@pytest.mark.asyncio
async def test_explain_item_tool_wraps_card() -> None:
    respx.get(WIKIDATA_SPARQL_URL).mock(return_value=httpx.Response(200, json=_IRON_SPARQL))
    _mock_image("https://upload.wikimedia.org/iron.jpg")
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Iron").mock(
        return_value=httpx.Response(404, json={})
    )

    mcp = build_server()
    handler = mcp.request_handlers[mt.CallToolRequest]
    req = mt.CallToolRequest(
        method="tools/call",
        params=mt.CallToolRequestParams(
            name="explain_item",
            arguments={"name": "Iron", "category": "material"},
        ),
    )
    result = await handler(req)
    blocks = result.root.content
    assert len(blocks) == 2
    assert isinstance(blocks[0], mt.TextContent)
    assert isinstance(blocks[1], mt.TextContent)
    md = blocks[0].text
    payload = json.loads(blocks[1].text)
    assert "iron" in md.lower()
    assert payload["title"].lower() == "iron"
    assert result.root.meta is None


@pytest.mark.asyncio
async def test_explain_item_requires_name() -> None:
    mcp = build_server()
    handler = mcp.request_handlers[mt.CallToolRequest]
    req = mt.CallToolRequest(
        method="tools/call",
        params=mt.CallToolRequestParams(name="explain_item", arguments={"name": "   "}),
    )
    result = await handler(req)
    assert result.root.isError is True


# The category parameter is applied and echoed


@respx.mock
@pytest.mark.asyncio
async def test_category_is_echoed_when_wikipedia_answers() -> None:
    """`explain_item(name="Wheat", category="plant")` echoed `category: null`.

    The Wikipedia branch hardcoded `category=None`, so whenever SPARQL missed
    the caller's hint vanished from the response and the parameter looked
    inert (eco-app#233).
    """
    respx.get(WIKIDATA_SPARQL_URL).mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Wheat").mock(
        return_value=httpx.Response(
            200,
            json={
                "title": "Wheat",
                "extract": "Wheat is a group of wild and domesticated grasses.",
                "type": "standard",
            },
        )
    )
    card = await build_ecopedia_card("Wheat", "plant", include_image=False)
    assert card.category == "plant"
    payload = card.to_dict()
    assert payload["category"] == "plant"


@respx.mock
@pytest.mark.asyncio
async def test_empty_facts_explain_themselves() -> None:
    """A bare `facts: []` against a documented promise read as broken."""
    respx.get(WIKIDATA_SPARQL_URL).mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Wheat").mock(
        return_value=httpx.Response(
            200, json={"title": "Wheat", "extract": "A grass.", "type": "standard"}
        )
    )
    card = await build_ecopedia_card("Wheat", "plant", include_image=False)
    assert card.facts == []
    assert card.facts_note is not None
    assert "plant" in card.facts_note
    assert "Wheat" in card.facts_note
    assert "Taxon rank" in card.facts_note


@respx.mock
@pytest.mark.asyncio
async def test_no_category_says_to_pass_one() -> None:
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Wheat").mock(
        return_value=httpx.Response(
            200, json={"title": "Wheat", "extract": "A grass.", "type": "standard"}
        )
    )
    card = await build_ecopedia_card("Wheat", include_image=False)
    assert card.category is None
    assert card.facts_note is not None
    assert "No category was supplied" in card.facts_note


@respx.mock
@pytest.mark.asyncio
async def test_a_returned_image_carries_a_credit() -> None:
    """image_credit was null while an image was returned (eco-app#233)."""
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Wheat").mock(
        return_value=httpx.Response(
            200,
            json={
                "title": "Wheat",
                "extract": "A grass.",
                "type": "standard",
                "thumbnail": {"source": "https://upload.wikimedia.org/wheat.jpg"},
            },
        )
    )
    card = await build_ecopedia_card("Wheat", include_image=False)
    assert card.image_url == "https://upload.wikimedia.org/wheat.jpg"
    assert card.image_credit == "https://upload.wikimedia.org/wheat.jpg"


# --- Q-id resolution + canonical Eco ids -----------------------------

_BISON_SPARQL = {
    "head": {"vars": ["item", "itemLabel", "itemDescription", "Taxon_rank"]},
    "results": {
        "bindings": [
            {
                "item": {"type": "uri", "value": "http://www.wikidata.org/entity/Q1146279"},
                "itemLabel": {"type": "literal", "value": "Bison"},
                "itemDescription": {"type": "literal", "value": "genus of bovines"},
                "Taxon_rank": {
                    "type": "uri",
                    "value": "http://www.wikidata.org/entity/Q34740",
                },
                "Taxon_rankLabel": {"type": "literal", "value": "genus"},
            }
        ]
    },
}


def test_sparql_query_requests_labels_for_entity_valued_facts() -> None:
    """Without the label companion the fact renders as a raw Q-id (#262)."""
    from eco_mcp_app.wikidata import _sparql_query

    query = _sparql_query("Bison", "animal")
    assert "?Taxon_rankLabel" in query
    assert "?Conservation_statusLabel" in query


@respx.mock
@pytest.mark.asyncio
async def test_entity_valued_fact_resolves_to_its_label() -> None:
    """`Taxon rank: Q34740` is unreadable; it must read `genus`."""
    respx.get(WIKIDATA_SPARQL_URL).mock(return_value=httpx.Response(200, json=_BISON_SPARQL))
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Bison").mock(
        return_value=httpx.Response(404, json={})
    )

    card = await build_ecopedia_card("Bison", category="animal", include_image=False)
    assert ("Taxon rank", "genus") in card.facts
    assert all(not value.startswith("Q") or not value[1:].isdigit() for _, value in card.facts)


@respx.mock
@pytest.mark.asyncio
async def test_falls_back_to_the_raw_qid_when_no_label_comes_back() -> None:
    """A missing label keeps the fact rather than dropping it."""
    unlabelled = json.loads(json.dumps(_BISON_SPARQL))
    del unlabelled["results"]["bindings"][0]["Taxon_rankLabel"]
    respx.get(WIKIDATA_SPARQL_URL).mock(return_value=httpx.Response(200, json=unlabelled))
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Bison").mock(
        return_value=httpx.Response(404, json={})
    )

    card = await build_ecopedia_card("Bison", category="animal", include_image=False)
    assert ("Taxon rank", "Q34740") in card.facts


def test_eco_item_ids_produce_common_name_candidates() -> None:
    """The id every other tool speaks must be a usable input here (#262)."""
    from eco_mcp_app.wikidata import eco_name_candidates

    assert eco_name_candidates("SteelAxeItem")[:2] == ["SteelAxeItem", "Steel Axe"]
    assert eco_name_candidates("IronOreItem")[:2] == ["IronOreItem", "Iron Ore"]
    assert eco_name_candidates("Iron Ore")[0] == "Iron Ore"


@respx.mock
@pytest.mark.asyncio
async def test_canonical_eco_id_resolves_via_its_common_name() -> None:
    """`SteelAxeItem` used to return not_found with no hint why."""
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/SteelAxeItem").mock(
        return_value=httpx.Response(404, json={})
    )
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Steel_Axe").mock(
        return_value=httpx.Response(
            200,
            json={
                "title": "Steel Axe",
                "extract": "An axe with a steel head.",
                "type": "standard",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Axe"}},
            },
        )
    )
    respx.get(WIKIDATA_SPARQL_URL).mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )

    card = await build_ecopedia_card("SteelAxeItem", include_image=False)
    assert card.not_found is False
    # Answers under the id the caller asked about, and says how it got there.
    assert card.name == "SteelAxeItem"
    assert card.resolved_from == "Steel Axe"
    # A renamed id is the same item, so it carries no substitution notice.
    assert not card.description.startswith("No entry for")
    assert "steel head" in card.description.lower()


def test_a_spoken_item_name_falls_back_to_its_stem() -> None:
    """`Fir Log` is not a page, `Fir` is, and the graph knows `Log` is a form word (COI-6397)."""
    from eco_mcp_app.wikidata import eco_name_candidates

    assert eco_name_candidates("Fir Log") == ["Fir Log", "Fir"]
    assert eco_name_candidates("Oak Log") == ["Oak Log", "Oak"]
    assert eco_name_candidates("Iron Ore")[:2] == ["Iron Ore", "Iron"]


def test_a_name_without_a_known_form_word_gets_no_stem() -> None:
    from eco_mcp_app.wikidata import eco_name_candidates

    assert eco_name_candidates("Moonwater") == ["Moonwater"]
    assert eco_name_candidates("Log") == ["Log"]
    assert eco_name_candidates("Frobnicate Zorp") == ["Frobnicate Zorp"]


@respx.mock
@pytest.mark.asyncio
async def test_fir_log_resolves_through_fir_and_says_so() -> None:
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Fir_Log").mock(
        return_value=httpx.Response(404, json={})
    )
    respx.get("https://en.wikipedia.org/api/rest_v1/page/summary/Fir").mock(
        return_value=httpx.Response(
            200,
            json={
                "title": "Fir",
                "extract": "Firs are coniferous trees of the genus Abies.",
                "type": "standard",
                "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Fir"}},
            },
        )
    )
    respx.get(WIKIDATA_SPARQL_URL).mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )

    card = await build_ecopedia_card("Fir Log", include_image=False)
    assert card.not_found is False
    assert card.name == "Fir Log"
    assert card.resolved_from == "Fir"
    # The notice is in the description itself, ahead of the stem's own text.
    assert card.description.startswith("No entry for Fir Log. This is the entry for Fir")
    assert "genus Abies" in card.description


@respx.mock
@pytest.mark.asyncio
async def test_a_real_miss_still_reports_not_found_with_the_names_tried() -> None:
    respx.get(url__regex=r"https://en\.wikipedia\.org/api/rest_v1/page/summary/.*").mock(
        return_value=httpx.Response(404, json={})
    )
    respx.get(WIKIDATA_SPARQL_URL).mock(
        return_value=httpx.Response(200, json={"results": {"bindings": []}})
    )

    card = await build_ecopedia_card("Zorbium Log", include_image=False)
    assert card.not_found is True
    assert card.tried_names == ["Zorbium Log", "Zorbium"]
