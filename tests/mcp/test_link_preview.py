"""Per-URL link previews (COI-4524): the facts a Discord paste shows for each route."""

from __future__ import annotations

import asyncio
import io
import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from eco_mcp_app import link_preview, link_preview_pages, link_preview_things, seo
from eco_mcp_app.http_app import create_app
from eco_mcp_app.link_preview import DESCRIPTION_LIMIT, TITLE_LIMIT, Preview, PreviewCache

BOT = {"User-Agent": "Mozilla/5.0 (compatible; Discordbot/2.0; +https://discordapp.com)"}
CASES = Path("frontend/src/test/priceSuggestion.cases.json")


def _part(item: str, name: str, quantity: float = 1, tag: bool = False) -> dict[str, Any]:
    return {"item": item, "displayName": name, "quantity": quantity, "isTag": tag}


def _recipe(name: str, product: str, label: str, *takes: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": name,
        "displayName": label,
        "product": _part(product, label),
        "byproducts": [],
        "ingredients": list(takes),
        "station": "CarpentryTableItem",
        "skill": {"name": "CarpentrySkill", "level": 1},
        "isDefault": True,
    }


RECIPES = [
    _recipe("HewnLog", "HewnLogItem", "Hewn Log", _part("Wood", "Wood", 2, tag=True)),
    _recipe("Board", "BoardItem", "Board", _part("BirchLogItem", "Birch Log", 1)),
]
NORM = {
    "basis": "all",
    "n": 143,
    "cycles": 13,
    "referencePrice": 0.1068,
    "referenceBasis": "typical-cycle",
    "indexRange": [0.7242, 1.5664],
}


def _pivot(item: str, *, on_sale: bool = False) -> dict[str, Any]:
    offers = []
    if on_sale:
        offers = [
            {
                "store": "Ann's <color=#008000>Wood</color>",
                "owner": "Ann",
                "price": 0.5,
                "currency": "Ann Credit",
            }
        ]
    empty = {"offers": [], "totalQuantity": 0, "storeCount": 0, "capped": False}
    supply = {"offers": offers, "totalQuantity": 190, "storeCount": 2, "capped": False}
    return {
        "item": item,
        "trades": [],
        "norm": NORM,
        "craftQuantity": 0,
        "summary": {
            "live": True,
            "crafters": [],
            "supply": supply if offers else empty,
            "demand": empty,
        },
    }


def _tag_prices(tag: str) -> dict[str, Any]:
    on_sale = {"offer": {"price": 0.5, "currency": "Ann Credit", "store": "Ann's Wood"}}
    off: dict[str, Any] = {"offer": None, "quantity": 0, "stores": []}
    held = {**on_sale, "quantity": 190, "stores": ["Ann's Wood", "Bo's Yard"]}
    return {
        "tag": tag,
        "live": True,
        "members": [
            {"item": "BirchLogItem", "norm": NORM, **held},
            {"item": "OakLogItem", "norm": NORM, **off},
        ],
    }


async def fake_fetch(url: str) -> Any:
    split = urlsplit(url)
    query = {k: v[0] for k, v in parse_qs(split.query).items()}
    if split.path == "/preview/recipes.json":
        rows = [r for r in RECIPES if query.get("product") in (None, r["name"])]
        return {
            "recipes": rows,
            "tags": {"Wood": ["BirchLogItem", "OakLogItem"]},
            "bySkill": {"CarpentrySkill": ["HewnLog", "Board"]},
            "byStation": {"CarpentryTableItem": ["HewnLog", "Board"]},
            "counts": {"recipes": 2, "skills": 1, "stations": 1, "tags": 1},
        }
    if split.path == "/preview/laws.json":
        titles = ["Pay citizens for building road", "Sales tax on store trades"]
        return {"laws": [{"title": t} for t in titles]}
    if split.path == "/preview/tag-prices.json":
        return _tag_prices(query["tag"])
    if split.path == "/preview/item.json":
        item = unquote(query["item"])
        return _pivot(item, on_sale=item == "BirchLogItem")
    return None


def build(path: str, **params: str) -> Preview | None:
    return asyncio.run(link_preview_pages.build(fake_fetch, path, params))


def test_every_manifest_route_has_a_preview_answer() -> None:
    answered = (
        set(link_preview_pages.OVERVIEWS)
        | set(link_preview_pages.ENTITIES)
        | {"/find", "/recipes"}
        | link_preview_pages.STATIC
    )
    manifest = json.loads(Path("data/spa_routes.json").read_text(encoding="utf-8"))
    routes = {seo.route_path(route["path"].removesuffix("/*")) for route in manifest["routes"]}
    assert routes <= answered
    for path in link_preview_pages.STATIC:
        head = seo.head_for(path)
        assert head is not None and head.og_title, path
        assert len(head.og_title) <= TITLE_LIMIT
        assert len(head.og_description or head.description or "") <= DESCRIPTION_LIMIT


def test_the_law_catalog_says_how_many_laws_and_names_them() -> None:
    preview = build("/laws")
    assert preview is not None
    assert "2 laws" in preview.title
    assert "Sales tax on store trades" in preview.description


def test_item_says_the_typical_price_with_its_label_and_range() -> None:
    preview = build("/item", id="BirchLog", show="price")
    assert preview is not None
    assert preview.title.startswith("Birch Log: typical past price 0.11 credits per unit")
    assert "190 on sale now at 2 stores, from 0.5 Ann Credit" in preview.title
    assert "past cycles ran from 0.08 to 0.17 credits" in preview.description
    assert "Ann's Wood" in preview.description
    assert preview.label == "typical past cycle, credits per unit"
    assert preview.query == (("id", "BirchLog"), ("show", "price"))
    assert preview.rows[0] == ("Range across past cycles", "0.08 to 0.17 credits")


def test_show_leads_with_the_fact_the_link_aims_at() -> None:
    preview = build("/item", id="BirchLog", show="sale")
    assert preview is not None
    assert preview.title.startswith("Birch Log: 190 on sale now at 2 stores")
    assert preview.headline == "0.5"
    assert ("Typical past price", "0.11 credits, ran 0.08 to 0.17") in preview.rows


def test_tag_lists_each_member_with_its_price_and_stock() -> None:
    preview = build("/tag", id="Wood", show="price")
    assert preview is not None
    assert preview.title.startswith("Wood: typical past price 0.11 credits per unit")
    assert "190 on sale now across 2 stores" in preview.title
    assert preview.description.startswith("Typical past cycle, credits per unit, with live stock:")
    assert "Birch Log 0.11 (190 in 2 stores now), Oak Log 0.11" in preview.description
    assert dict(preview.rows)["Oak Log"] == "0.11 // none on sale"


def test_tag_leads_with_the_median_of_its_members_as_the_page_does() -> None:
    async def dearer_oak(url: str) -> Any:
        payload = await fake_fetch(url)
        if "tag-prices" in url:
            payload["members"][1]["norm"] = {**NORM, "referencePrice": 0.2}
        return payload

    preview = asyncio.run(link_preview_pages.build(dearer_oak, "/tag", {"id": "Wood"}))
    assert preview is not None
    assert preview.headline == "0.15"
    assert "0.15 credits per unit (median, 0.11 to 0.2)" in preview.title


@pytest.mark.parametrize(("path", "ident"), [("/item", "BirchLog"), ("/tag", "Wood")])
def test_capitals_do_not_change_what_a_link_says(path: str, ident: str) -> None:
    typed, spelled = build(path, id=ident.lower()), build(path, id=ident)
    assert typed is not None and spelled is not None
    assert typed.title == spelled.title


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/item", {"id": "Nonsense"}),
        ("/tag", {"id": "Nonsense"}),
        ("/recipe", {"id": "Nonsense"}),
        ("/uses/price", {"item": "Nonsense"}),
        ("/find", {"q": "Nonsense"}),
    ],
)
def test_an_unknown_name_gets_no_preview(path: str, params: dict[str, str]) -> None:
    assert build(path, **params) is None


def test_find_lands_on_the_tag_price_by_stage_names() -> None:
    """Only price_by_stage's answer takes "wood log pricing" to Wood (COI-4522)."""

    async def fetch(url: str) -> Any:
        if urlsplit(url).path == "/preview/price_by_stage.json":
            return {"kind": "tag", "tag": "Wood", "resolved": None}
        return await fake_fetch(url)

    found = asyncio.run(link_preview_pages.build(fetch, "/find", {"q": "wood log pricing"}))
    tag = asyncio.run(link_preview_pages.build(fake_fetch, "/tag", {"id": "Wood"}))
    assert found is not None and tag is not None
    assert (found.title, found.description) == (tag.title, tag.description)


def test_unrecognized_query_words_never_reach_the_url() -> None:
    preview = build("/recipes", skill="Nonsense", ingredient="Wood", utm="x")
    assert preview is not None
    assert preview.query == (("ingredient", "Wood"),)
    aimed = build("/item", id="BirchLog", show="Nonsense")
    assert aimed is not None and aimed.query == (("id", "BirchLog"),)


@pytest.mark.parametrize("case", json.loads(CASES.read_text()), ids=lambda case: case["name"])
def test_suggest_price_matches_the_page(case: dict[str, Any]) -> None:
    got = link_preview_things.suggest_price(case["trades"])
    if case["want"] is None:
        assert got is None
    else:
        assert got is not None
        assert {"ask": got.ask, "bid": got.bid, "sales": got.sales} == case["want"]


def test_pack_keeps_whole_facts_and_skips_one_that_does_not_fit() -> None:
    assert link_preview.pack(["a" * 8, "b" * 20, None, "cc"], 14) == "aaaaaaaa // cc"
    assert link_preview.pack(["a" * 20], 10) == "a" * 9 + "…"


def test_a_slow_read_answers_nothing_now_and_fills_for_the_next_paste() -> None:
    async def run() -> None:
        cache = PreviewCache()
        release = asyncio.Event()

        async def slow() -> Preview:
            await release.wait()
            return Preview("t", "d", "s", "h", "l")

        assert await cache.get("k", slow, budget=0.01) is None
        release.set()
        await asyncio.sleep(0.01)
        found = await cache.get("k", slow, budget=0.01)
        assert found is not None and found.title == "t" and found.read_at.startswith("read ")

    asyncio.run(run())


# ---------- over HTTP ----------


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    seo._load.cache_clear()
    monkeypatch.delenv("ECO_PUBLIC_SITE_URL", raising=False)
    dist = tmp_path / "dist"
    dist.mkdir()
    shell = Path("frontend/index.html").read_text(encoding="utf-8")
    (dist / "index.html").write_text(shell, encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    real = link_preview_pages.build

    async def from_fixtures(_fetch: Any, path: str, params: Any) -> Preview | None:
        return await real(fake_fetch, path, params)

    monkeypatch.setattr(link_preview_pages, "build", from_fixtures)
    return TestClient(create_app())


def _meta(document: str, key: str) -> str:
    found = re.search(rf'<meta property="{key}" content="([^"]*)"', document)
    return found[1].replace("&amp;", "&") if found else ""


def test_discordbot_reads_the_facts_and_the_tab_keeps_its_short_title(served: TestClient) -> None:
    plain_page = served.get("/tag", headers=BOT).text
    page = served.get("/tag?id=Wood&show=price", headers=BOT).text
    assert _meta(page, "og:title").startswith("Wood: typical past price 0.11")
    assert _meta(page, "og:url") == f"{seo.public_site()}/tag?id=Wood&show=price"
    card = f"{seo.public_site()}/og/fact.png?page=%2Ftag&id=Wood"
    assert _meta(page, "og:image").startswith(card)
    assert _meta(page, "og:site_name") == "Eco via Sirens"
    title = re.search(r"<title>.*?</title>", page, re.S)
    assert title and title[0] in plain_page


def test_the_card_is_a_1200x630_picture_of_that_url(served: TestClient) -> None:
    page = served.get("/item?id=BirchLog", headers=BOT).text
    card = served.get(_meta(page, "og:image").removeprefix(seo.public_site()))
    assert card.headers["content-type"] == "image/png"
    assert Image.open(io.BytesIO(card.content)).size == (1200, 630)


def test_a_card_with_no_facts_falls_back_to_the_route_card(served: TestClient) -> None:
    reply = served.get("/og/fact.png?page=/item&id=Nonsense", follow_redirects=False)
    assert reply.status_code == 302 and reply.headers["location"].endswith(".png")
    assert served.get("/og/fact.png?page=/nowhere").status_code == 404
    echoed = served.get("/item?id=Nonsense", headers=BOT).text
    assert "Nonsense" not in _metas(echoed)


def _metas(document: str) -> str:
    return "".join(re.findall(r"<meta [^>]*>", document))


def test_a_gated_page_says_nothing_from_behind_its_password(served: TestClient) -> None:
    page = served.get("/replay", headers=BOT).text
    assert _meta(page, "og:title") == "Eco via Sirens replay: password needed"
    assert "fact.png" not in page


def test_constants_shared_with_the_pages_still_agree() -> None:
    pages = Path("frontend/src/pages")
    shop = (pages / "UsesShopCheck.tsx").read_text(encoding="utf-8")
    assert f"const NOTABLE_PCT = {link_preview_things.NOTABLE_PCT}\n" in shop
    jobs = (pages / "Jobs.tsx").read_text(encoding="utf-8")
    skills = re.search(r"UNIVERSAL_SKILLS = new Set\(\[(.*?)\]\)", jobs)
    assert skills and set(re.findall(r'"([^"]+)"', skills[1])) == set(
        link_preview_things.UNIVERSAL_SKILLS
    )


def test_the_in_process_read_serves_a_preview_without_a_stubbed_fetch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seo._load.cache_clear()
    (tmp_path / "index.html").write_text(Path("frontend/index.html").read_text(encoding="utf-8"))
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    recipes = TestClient(create_app()).get("/recipes", headers=BOT).text
    assert "recipes" in _meta(recipes, "og:title")
    assert "fact.png" in _meta(recipes, "og:image")


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("/item", {"id": "BirchLog"}),
        ("/tag", {"id": "Wood"}),
        ("/trade", {}),
        ("/uses/demand", {}),
        ("/uses/food", {}),
        ("/items", {}),
    ],
)
def test_a_server_that_cannot_be_read_is_never_reported_as_empty(
    path: str, params: dict[str, str]
) -> None:
    async def down(url: str) -> Any:
        if url.startswith("/preview/recipes.json"):
            return await fake_fetch(url)
        return {
            "warnings": ["CurrencyTrade: ConnectError: All connection attempts failed"],
            "items": [],
            "signals": [],
            "supplyGaps": [],
            "markets": [],
            "trades": [],
        }

    assert asyncio.run(link_preview_pages.build(down, path, params)) is None
