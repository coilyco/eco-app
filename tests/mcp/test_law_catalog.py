"""The mounted laws as a list and a full text (docs/laws-section.md), on made-up laws only."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from eco_mcp_app import law_card, law_catalog
from eco_mcp_app.http_app import create_app

LAW_TYPE = "Eco.Gameplay.Civics.Laws.Law"
# Made up in the markup Eco writes, not copied from any server's law.
DESCRIPTION = (
    '<style="Header">Fence rule</style>\n'
    "<color=#FFFFFFFF><i>Keeps goats out</i></color>\n"
    'On event <style="InfoLight"><link="view:1:-1"><icon name="Fence" type="">'
    "<color=#60FFFFFF>Build Fence</color></icon></link> </style>if on owned land\n"
    ' then <style="InfoLight">Prevent.</style>\r\n'
    '<style="Header">Gate rule</style>\n'
    'On event <icon name="Fence" type="">Build Fence</icon> then Ignore Auth\n'
)


def _law(*titles: str) -> dict[str, object]:
    sections = [{"properties": {"Title": t, "UserDescription": ""}} for t in titles]
    return {"type": LAW_TYPE, "properties": {"Sections": sections}}


@pytest.fixture
def mounted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "fence-rule.json").write_text(json.dumps(_law("Fence rule", "Gate rule")))
    (tmp_path / "fence-rule.description.txt").write_text(DESCRIPTION)
    (tmp_path / "bare-law.json").write_text(json.dumps(_law("Bare title")))
    (tmp_path / "untitled.json").write_text(json.dumps(_law()))
    (tmp_path / "an-election.json").write_text(json.dumps({"type": "Eco.Civics.Election"}))
    monkeypatch.setenv(law_card.LAW_DIR_ENV, str(tmp_path))
    return tmp_path


def test_a_law_carries_eco_words_and_terms_in_eco_order(mounted: Path) -> None:
    one = law_catalog.detail(str(mounted), "fence-rule")
    assert one is not None and one["has_text"] and one["title"] == "Fence rule"
    assert one["terms"] == ["Build Fence"]
    first = one["sections"][0]
    assert first["note"] == "Keeps goats out"
    assert first["lines"] == ["On event Build Fence if on owned land", " then Prevent."]
    assert one["text"].startswith("Fence rule\nKeeps goats out\nOn event Build Fence")
    assert one["text"].count("\n\n") == 1


def test_a_law_without_eco_text_gets_no_invented_words(mounted: Path) -> None:
    bare = law_catalog.detail(str(mounted), "bare-law")
    assert bare == {
        "key": "bare-law",
        "title": "Bare title",
        "sections": [{"title": "Bare title", "note": "", "lines": []}],
        "terms": [],
        "text": "",
        "has_text": False,
    }
    listed = {e["key"]: e for e in law_catalog.listing(str(mounted))["laws"]}
    assert listed["bare-law"]["summary"] == "" and listed["untitled"]["title"] == "Untitled"


def test_only_laws_are_listed_and_nothing_leaves_the_directory(mounted: Path) -> None:
    keys = {e["key"] for e in law_catalog.listing(str(mounted))["laws"]}
    assert keys == {"fence-rule", "bare-law", "untitled"}
    for key in ("an-election", "../fence-rule", "fence-rule.description", "missing"):
        assert law_catalog.detail(str(mounted), key) is None


def test_the_catalog_is_empty_when_nothing_is_mounted(tmp_path: Path) -> None:
    assert law_catalog.listing(None) == {"laws": []}
    assert law_catalog.listing(str(tmp_path / "nope")) == {"laws": []}
    assert law_catalog.listing(str(tmp_path)) == {"laws": []}


def test_a_changed_file_is_read_again(mounted: Path) -> None:
    before = law_catalog.catalog(str(mounted))
    assert law_catalog.catalog(str(mounted)) is before
    (mounted / "fence-rule.description.txt").write_text(DESCRIPTION + "extra clause\n")
    assert law_catalog.catalog(str(mounted)) is not before


def test_the_routes_answer_from_the_mounted_directory(mounted: Path) -> None:
    client = TestClient(create_app())
    listed = client.get("/api/laws").json()["laws"]
    assert next(e["key"] for e in listed) == "bare-law"
    assert client.get("/api/laws/fence-rule").json()["has_text"] is True
    assert client.get("/api/laws/an-election").status_code == 404
    assert client.get("/api/laws/..%2Ffence-rule").status_code == 404


def test_an_unset_directory_lists_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(law_card.LAW_DIR_ENV, raising=False)
    client = TestClient(create_app())
    assert client.get("/api/laws").json() == {"laws": []}
    assert client.get("/api/laws/x").status_code == 404


def test_a_shared_law_link_says_that_law_over_its_own_card(
    mounted: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    dist = tmp_path_factory.mktemp("dist")
    (dist / "index.html").write_text(Path("frontend/index.html").read_text(encoding="utf-8"))
    monkeypatch.setenv("FRONTEND_DIST", str(dist))
    client = TestClient(create_app())
    page = client.get("/law?key=fence-rule")
    assert page.status_code == 200
    assert "/og/law.png?key=fence-rule" in page.text
    assert "Fence rule | Eco via Sirens" in page.text
    assert "On event Build Fence if on owned land" in page.text
    other = client.get("/law?key=nope")
    assert "/og/law.png?key=nope" not in other.text
