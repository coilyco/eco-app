"""`/preview/laws.json` and `/laws/<key>.svg`: the law catalog as text, with cards (COI-5676)."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from eco_mcp_app import law_card, law_catalog
from eco_mcp_app.http_app import create_app

# A made-up catalog in the shape of eco-ops docs/law-catalog/variants.yaml (schema v2).
CATALOG = {
    "schema_version": 2,
    "systems": [{"id": "s", "credit": {"display_name": "Some Mayor"}, "variants": ["b-law"]}],
    "variants": [
        {
            "key": "b-law",
            "rank": 2,
            "title": "Pay for road",
            "kinds": ["Pay"],
            "trigger": ["Tamp Road"],
            "condition_shape": ["Action Location inside <road district>"],
            "effect": ["Pay Citizen <amount> from Treasury"],
            "law_text": "On event Tamp Road\n then Pay Citizen 1 Some Mayor Credit\n",
            "sub_variants": ["tool restriction"],
            "preventguard": {"verdict": "pass", "basis": "no Prevent"},
            "sources": [{"origin": "discord #eco-chat", "date": "2025-01-01"}],
            "counts": {"mentions": 3},
        },
        {"key": "a-law", "rank": 1, "title": "No tree felling", "effect": ["Prevent"]},
        {"key": "../escape", "rank": 3, "title": "Never listed"},
    ],
}


@pytest.fixture
def mounted(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "variants.yaml").write_text(yaml.safe_dump(CATALOG), encoding="utf-8")
    (tmp_path / "a-law.card.svg").write_text("<svg/>", encoding="utf-8")
    monkeypatch.setenv(law_card.LAW_DIR_ENV, str(tmp_path))
    return tmp_path


def test_every_law_is_listed_by_rank_with_only_its_own_words(mounted: Path) -> None:
    laws = TestClient(create_app()).get("/preview/laws.json").json()["laws"]
    assert [law["key"] for law in laws] == ["a-law", "b-law"]
    road = laws[1]
    assert road["trigger"] == ["Tamp Road"]
    assert road["condition"] == ["Action Location inside <road district>"]
    assert road["variations"] == ["tool restriction"]
    assert road["guard"] == "pass"
    assert road["card"] is None
    assert laws[0]["card"] == "/laws/a-law.svg"
    for dropped in ("sources", "counts", "credit", "systems"):
        assert dropped not in road


def test_a_credited_name_never_reaches_the_page(mounted: Path) -> None:
    body = TestClient(create_app()).get("/preview/laws.json").text
    assert "Some Mayor" not in body
    assert "Pay Citizen 1 <citizen> Credit" in body


def test_the_card_is_served_and_cannot_run_anything(mounted: Path) -> None:
    r = TestClient(create_app()).get("/laws/a-law.svg")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("image/svg+xml")
    policy = r.headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "frame-ancestors" in policy
    assert TestClient(create_app()).get("/laws/b-law.svg").status_code == 404


@pytest.mark.parametrize("key", ["..%2Fvariants", "A-LAW", "a_law", "a--law"])
def test_a_key_cannot_leave_the_directory(mounted: Path, key: str) -> None:
    assert law_catalog.card_path(key) is None
    assert TestClient(create_app()).get(f"/laws/{key}.svg").status_code == 404


def test_no_mounted_catalog_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(law_card.LAW_DIR_ENV, str(tmp_path))
    r = TestClient(create_app()).get("/preview/laws.json")
    assert r.status_code == 404
    assert "no law catalog" in r.json()["error"]
