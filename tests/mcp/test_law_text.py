"""Eco's own law wording read from its rich-text markup (docs/law-card.md)."""

from __future__ import annotations

import io
import json
from pathlib import Path

from PIL import Image

from eco_mcp_app import law_card, law_text

# Made up in the markup grammar Eco writes, not copied from any server's law.
DESCRIPTION = (
    (
        '<style="Header">First</style>\\n'
        "<color=#FFFFFFFF><i>A note by the author</i></color>\\n"
        'On event <style="InfoLight"><link="view:1:-1"><icon name="ChopTree" type="">'
        "<color=#60FFFFFF>Chop Tree</color></icon></link> </style>if on owned land\\n"
        ' then <style="InfoLight">Tax <style="Positive">2</style> percent of '
        '<foldout><linktext><u>wealth</u></linktext><title>hidden <icon name="X" type="">'
        '</icon>title</title>hidden body\\n\\nmore</foldout> into <icon name="Bank" type="">'
        "Treasury</icon></style>\\r\\n"
        '<style="Header">Second</style>\\n'
        "else if on unowned land\\n"
    )
    .replace("\\n", "\n")
    .replace("\\r", "\r")
)


def _text(line: law_text.Line) -> str:
    return "".join(run.text for run in line.runs)


def test_sections_note_and_clauses_come_out_in_eco_order() -> None:
    first, second = law_text.parse(DESCRIPTION)
    assert (first.title, first.note) == ("First", "A note by the author")
    assert [_text(line) for line in first.lines] == [
        "On event Chop Tree if on owned land",
        "then Tax 2 percent of wealth into Treasury",
    ]
    assert first.lines[1].indent == 1
    assert (second.title, [_text(line) for line in second.lines]) == (
        "Second",
        ["else if on unowned land"],
    )


def test_colours_icons_and_underlines_are_kept() -> None:
    runs = law_text.parse(DESCRIPTION)[0].lines[0].runs
    chop = next(r for r in runs if r.text == "Chop Tree")
    assert (chop.colour, chop.icon) == ((0x60, 0xFF, 0xFF), "ChopTree")
    then = law_text.parse(DESCRIPTION)[0].lines[1].runs
    assert next(r for r in then if r.text == "2").colour == law_text.STYLE_COLOURS["Positive"]
    assert next(r for r in then if r.text == "wealth").underline
    assert not next(r for r in then if r.text.strip() == "Tax").underline


def test_a_foldouts_body_is_not_part_of_the_line() -> None:
    joined = " ".join(_text(line) for s in law_text.parse(DESCRIPTION) for line in s.lines)
    assert "hidden" not in joined and "more" not in joined


def test_text_with_no_header_is_one_untitled_section() -> None:
    (only,) = law_text.parse('then <style="InfoLight">Prevent.</style>')
    assert only.title == "" and [_text(line) for line in only.lines] == ["then Prevent."]
    assert law_text.parse(None) == [] and law_text.parse("") == []


def test_the_sidecar_loads_beside_the_export(tmp_path: Path) -> None:
    law = {"type": "Eco.Gameplay.Civics.Laws.Law", "properties": {"Sections": []}}
    (tmp_path / "x.json").write_text(json.dumps(law))
    assert law_card.load_law(str(tmp_path), "x") == (
        law,
        None,
        (tmp_path / "x.json").stat().st_mtime_ns,
    )
    (tmp_path / "x.description.txt").write_text(DESCRIPTION)
    doc, description, _ = law_card.load_law(str(tmp_path), "x")  # type: ignore[misc]
    assert description == DESCRIPTION.replace("\r\n", "\n") and doc == law


def test_the_summary_is_drawn_only_from_eco_text() -> None:
    doc = {
        "type": "Eco.Gameplay.Civics.Laws.Law",
        "properties": {"Sections": [{"properties": {"Title": "First"}}]},
    }
    bare = Image.open(io.BytesIO(law_card.render_law(doc, "no-such-assets")))
    said = Image.open(io.BytesIO(law_card.render_law(doc, "no-such-assets", DESCRIPTION)))
    assert said.height > bare.height
