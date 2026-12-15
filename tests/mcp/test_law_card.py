"""The law window drawn from a Law export (docs/law-card.md)."""

from __future__ import annotations

import io
import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from eco_mcp_app import law_card
from eco_mcp_app.http_app import create_app

LAW = "Eco.Gameplay.Civics.Laws.Law"
VALUES = "Eco.Gameplay.Civics.GameValues"


def _context(name: str) -> dict[str, Any]:
    return {"type": "GameValueContext", "_name": name}


def _picker(*names: str, tag: str = "None", any_text: str = "Any") -> dict[str, Any]:
    return {
        "type": "GamePickerList",
        "requiredTag": tag,
        "internalDescription": any_text,
        "entries": [{"type": "Item", "name": n, "reference": True} for n in names],
    }


def _law() -> dict[str, Any]:
    """A made-up law in the shape `/civics export` writes, not a copy of any real one."""
    config = {
        "type": "Eco.Gameplay.GameActions.SelectTriggerConfig",
        "propDisplayName": "Tool Used",
        "properties": {"List": _picker("A", "B", "C", tag="Logging")},
    }
    trigger = {
        "type": "Eco.Gameplay.Civics.Laws.TriggerSettings",
        "properties": {
            "Trigger": {"type": "Type", "value": "Eco.GameActions.ChopTree"},
            "Configs": [config],
        },
    }
    blocks = [
        {
            "properties": {
                "If": {
                    "properties": {
                        "Comparison": "Any",
                        "List": [
                            {
                                "type": f"{VALUES}.Not",
                                "properties": {
                                    "NotValue": {
                                        "type": f"{VALUES}.IsOnOwnedDeed",
                                        "properties": {},
                                    }
                                },
                            }
                        ],
                    }
                },
                "Then": {
                    "type": "Eco.Gameplay.Civics.LegalActions.Prevent_LegalAction",
                    "properties": {"InfoboxOnSuccess": {"type": f"{VALUES}.Yes", "properties": {}}},
                },
            }
        },
        {
            "properties": {
                "If": {"properties": {"List": [_context("Dropped")]}},
                "Then": [
                    {
                        "type": "Eco.Gameplay.Civics.LegalActions.Pay_LegalAction",
                        "properties": {
                            "PreventIfUnableToPay": {"type": f"{VALUES}.No", "properties": {}},
                            "Amount": {"type": "GameValueWrapper", "value": "50.0"},
                            "Target": _context("Citizen"),
                        },
                    }
                ],
            }
        },
        {"properties": {"If": {"properties": {"List": []}}, "Then": []}},
    ]
    section = {
        "properties": {
            "Title": "Made up",
            "UserDescription": "a note",
            "Triggers": [trigger],
            "IfThenBlocks": blocks,
        }
    }
    return {"type": LAW, "name": "x", "properties": {"Sections": [section]}}


def test_the_export_becomes_the_windows_rows() -> None:
    view = law_card.law_view(_law())
    (section,) = view.sections
    assert (section.title, section.description) == ("Made up", "a note")
    trigger = section.triggers[0]
    assert (trigger.label, trigger.value) == ("Trigger", "Chop Tree")
    assert (trigger.kids[0].label, trigger.kids[0].value) == ("With Tool Used", "3 Logging")
    assert [b.headline for b in section.blocks] == ["If", "Else If", "Else"]
    first = section.blocks[0]
    assert first.mode == "Any" and first.conditions[0].label == "Not"
    assert first.conditions[0].kids[0].label == "Not Value"
    assert first.conditions[0].kids[0].value == "Is On Owned Deed"
    assert first.effects[0].label == "Prevent" and first.effects[0].kids == []
    pay = section.blocks[1].effects[0]
    rows = {r.label: r for r in pay.kids}
    assert (rows["Amount"].value, rows["Amount"].kind) == ("50", "number")
    assert (rows["Prevent If Unable To Pay"].value, rows["Prevent If Unable To Pay"].kind) == (
        "No",
        "enum",
    )
    assert (rows["Target"].value, rows["Target"].kind) == ("Citizen", "citizen")
    assert section.blocks[1].conditions[0].label == "Dropped"


def test_a_shape_it_does_not_know_still_draws() -> None:
    odd = {"type": LAW, "properties": {"Sections": [{"properties": {"Title": "T", "Mystery": 1}}]}}
    image = Image.open(io.BytesIO(law_card.render_law(odd, "no-such-assets")))
    assert image.width == law_card.WIDTH and image.height > 0


def test_every_image_carries_the_caption_bar() -> None:
    assert law_card.CAPTION == "rendered from the law file"
    image = Image.open(io.BytesIO(law_card.render_law(_law(), "no-such-assets"))).convert("RGB")
    assert image.getpixel((2, image.height - 2)) == law_card.BAR


def test_a_huge_law_is_capped_rather_than_drawn_whole() -> None:
    doc = _law()
    section = doc["properties"]["Sections"][0]
    section["properties"]["IfThenBlocks"][0]["properties"]["Then"] = [
        {"type": "Eco.Gameplay.Civics.LegalActions.Prevent_LegalAction"} for _ in range(500)
    ]
    doc["properties"]["Sections"] = [section] * 9
    image = Image.open(io.BytesIO(law_card.render_law(doc, "no-such-assets")))
    assert image.height < 12000


@pytest.mark.parametrize("key", ["../x", "X", "a/b", "a..b", "", "a" * 130, "-a", "a--b"])
def test_a_key_cannot_leave_the_directory(tmp_path: Path, key: str) -> None:
    (tmp_path / "x.json").write_text(json.dumps(_law()))
    assert law_card.load_law(str(tmp_path), key) is None


def test_only_a_law_export_loads(tmp_path: Path) -> None:
    (tmp_path / "ok.json").write_text(json.dumps(_law()))
    (tmp_path / "election.json").write_text(
        json.dumps({"type": "Eco.Gameplay.Civics.ElectionProcess"})
    )
    (tmp_path / "bad.json").write_text("{not json")
    (tmp_path / "big.json").write_text(" " * (law_card.MAX_FILE_BYTES + 1))
    assert law_card.load_law(str(tmp_path), "ok") is not None
    for key in ("election", "bad", "big", "missing"):
        assert law_card.load_law(str(tmp_path), key) is None
    assert law_card.load_law(None, "ok") is None


@pytest.fixture
def served(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    (tmp_path / "made-up.json").write_text(json.dumps(_law()))
    monkeypatch.setenv(law_card.LAW_DIR_ENV, str(tmp_path))
    return TestClient(create_app())


def test_the_route_serves_the_law_as_a_cached_png(served: TestClient) -> None:
    reply = served.get("/og/law.png?key=made-up")
    assert reply.status_code == 200 and reply.headers["content-type"] == "image/png"
    assert "max-age" in reply.headers["cache-control"]
    assert Image.open(io.BytesIO(reply.content)).width == law_card.WIDTH
    assert served.get("/og/law.png?key=made-up").content == reply.content


def test_the_route_refuses_what_it_cannot_draw(
    served: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert served.get("/og/law.png?key=nope").status_code == 404
    assert served.get("/og/law.png?key=../made-up").status_code == 404
    assert served.get("/og/law.png").status_code == 404
    monkeypatch.delenv(law_card.LAW_DIR_ENV)
    assert served.get("/og/law.png?key=made-up").status_code == 404
