"""Draws a law the way the in-game law view lays it out, from an Eco civics export.

The input is one `/civics export` file of a Law (EcoCivicsImportExportMod): sections,
each with triggers and IfThenBlocks. The picture is laid out and coloured to match the
game's window, in Roboto and flat shapes drawn here, with no art or font from the game
files. Every image carries CAPTION, because it is drawn from the file and is not a
capture. docs/law-card.md.
"""

from __future__ import annotations

import io
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

CAPTION = "rendered from the law file"

# Rows past this many in one panel are counted instead of drawn, as are sections.
MAX_ROWS = 40
MAX_SECTIONS = 4

PAPER = (181, 144, 90)
BAR = (138, 109, 66)
ROW = (161, 127, 79)
ROW_EDGE = (120, 94, 56)
INK = (246, 240, 224)
DIM = (226, 208, 170)
BUTTON = (44, 33, 18)
LINK = (74, 230, 232)
ENUM = (244, 226, 64)
CITIZEN = (96, 205, 255)
ACCOUNT = (240, 136, 48)
NUMBER_BG = (14, 10, 6)
PANEL = {
    "Triggers": ((95, 240, 137), (98, 220, 140)),
    "If": ((46, 138, 190), (90, 150, 230)),
    "Else If": ((46, 138, 190), (90, 150, 230)),
    "Then": ((66, 207, 64), (96, 214, 120)),
}

MARGIN = 28
GAP = 22
TRIGGER_W, CONDITION_W, EFFECT_W = 470, 520, 520
WIDTH = MARGIN * 2 + TRIGGER_W + CONDITION_W + EFFECT_W + 2 * GAP
ROW_H = 33
HEAD_H = 40
INDENT = 22

# Properties the game keeps out of the window's rows.
HIDDEN = {"InfoboxOnSuccess", "DisplayText", "TaxName", "UserDescription", "Title"}

REGULAR = "roboto-latin-400-normal.woff"
BOLD = "roboto-latin-700-normal.woff"

type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


@dataclass
class Row:
    label: str
    value: str = ""
    kind: str = "enum"
    kids: list[Row] = field(default_factory=list)
    gear: bool = False


@dataclass
class Block:
    mode: str
    conditions: list[Row]
    effects: list[Row]
    headline: str = ""


@dataclass
class Section:
    title: str
    description: str
    triggers: list[Row]
    blocks: list[Block]


@dataclass
class LawView:
    name: str
    sections: list[Section]


# --- reading the export -----------------------------------------------------------


def humanize(text: str) -> str:
    """`IsOnOwnedDeed` -> `Is On Owned Deed`, dropping the game's type suffixes."""
    text = re.sub(r"_(LegalAction|GameValue|Trigger|Condition)$", "", text.rsplit(".", 1)[-1])
    text = text.replace("_", " ")
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", text).strip()


def _kind_of(node: dict[str, Any]) -> str:
    kind = str(node.get("type", ""))
    return "account" if "Account" in kind else "link"


def _picker(node: dict[str, Any]) -> str:
    names = [e.get("name", "") for e in node.get("entries") or [] if isinstance(e, dict)]
    names = [n for n in names if n]
    if len(names) == 1:
        return names[0]
    if names:
        noun = (
            humanize(str(node.get("requiredTag", ""))) if node.get("requiredTag") != "None" else ""
        )
        return f"{len(names)} {noun or 'Items'}"
    return str(node.get("internalDescription") or "Any")


def _scalar(value: Any) -> tuple[str, str]:
    if isinstance(value, bool):
        return ("Yes" if value else "No"), "enum"
    if isinstance(value, (int, float)):
        return f"{value:g}", "number"
    text = str(value)
    try:
        return f"{float(text):g}", "number"
    except ValueError:
        return humanize(text) if re.fullmatch(r"[A-Za-z]+", text) else text, "enum"


def _props(node: dict[str, Any]) -> list[Row]:
    rows: list[Row] = []
    for key, value in (node.get("properties") or {}).items():
        if key not in HIDDEN:
            rows.extend(_rows(key, value))
    return rows


def _rows(key: str, node: Any) -> list[Row]:
    """One property of a game object, as the rows the window would show."""
    label = humanize(key)
    if isinstance(node, list):
        return [r for item in node for r in _rows(key, item)]
    if not isinstance(node, dict):
        if node is None:
            return []
        value, kind = _scalar(node)
        return [Row(label, value, kind)]
    kind = node.get("type", "")
    if kind == "GameValueWrapper":
        inner = node.get("value")
        if isinstance(inner, dict):
            return [Row(label, str(inner.get("name", "")), _kind_of(inner))]
        value, shown = _scalar(inner)
        return [Row(label, value, shown)]
    if kind == "GameValueContext":
        return [Row(label, str(node.get("_name", "")), "citizen")]
    if kind == "Type":
        return [Row(label, humanize(str(node.get("value", ""))), "link")]
    if kind == "GamePickerList":
        return [Row(label, _picker(node), "link")]
    if node.get("reference") is True:
        return [Row(label, str(node.get("name", "")), _kind_of(node))]
    shown = humanize(kind)
    return [Row(label, shown, "enum" if shown in ("Yes", "No") else "link", _props(node))]


def _bar(node: dict[str, Any]) -> Row:
    """A condition or effect at the top of a panel. A context such as `Dropped` is a
    condition by itself and carries no properties."""
    if node.get("type") == "GameValueContext":
        return Row(str(node.get("_name", "")), kind="bar")
    return Row(humanize(str(node.get("type", ""))), kind="bar", kids=_props(node), gear=True)


def _listed(node: Any) -> list[dict[str, Any]]:
    items = node if isinstance(node, list) else [node]
    return [i for i in items if isinstance(i, dict)]


def _triggers(settings: list[dict[str, Any]]) -> list[Row]:
    rows: list[Row] = []
    for setting in settings:
        inner = setting.get("properties") or {}
        trigger = inner.get("Trigger") or {}
        row = Row("Trigger", humanize(str(trigger.get("value", ""))), "link")
        for config in _listed(inner.get("Configs") or []):
            picker = (config.get("properties") or {}).get("List") or {}
            shown = humanize(str(config.get("propDisplayName", "")))
            row.kids.append(Row(f"With {shown}", _picker(picker), "link"))
        rows.append(row)
    return rows


def _block(index: int, node: dict[str, Any]) -> Block:
    inner = node.get("properties") or {}
    conditions = _listed((inner.get("If") or {}).get("properties", {}).get("List") or [])
    mode = str(((inner.get("If") or {}).get("properties") or {}).get("Comparison", "All"))
    if not conditions and index > 0:
        headline = "Else"
    else:
        headline = "If" if index == 0 else "Else If"
    effects = [_bar(a) for a in _listed(inner.get("Then") or [])]
    return Block(mode, [_bar(c) for c in conditions], effects, headline)


def law_view(doc: dict[str, Any]) -> LawView:
    """The window's content, from one exported Law. A shape this does not know is
    drawn as the generic rows it carries rather than refused."""
    sections: list[Section] = []
    for node in _listed((doc.get("properties") or {}).get("Sections") or []):
        inner = node.get("properties") or {}
        blocks = [_block(i, b) for i, b in enumerate(_listed(inner.get("IfThenBlocks") or []))]
        triggers = _triggers(_listed(inner.get("Triggers") or []))
        sections.append(
            Section(
                str(inner.get("Title", "")), str(inner.get("UserDescription", "")), triggers, blocks
            )
        )
    return LawView(str(doc.get("name", "")), sections)


LAW_DIR_ENV = "ECO_LAW_CIVICS_DIR"
KEY = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# A Law export is a few KB. Past this it is not one, and it is not read.
MAX_FILE_BYTES = 1_000_000


def load_law(directory: str | None, key: str) -> tuple[dict[str, Any], int] | None:
    """`<directory>/<key>.json` and its mtime, or None when there is no such Law.

    The key is matched against a closed pattern before it touches a path, so it
    cannot name anything outside the directory. A file that is not a Law export
    (an election, a demographic) is None too: the window this draws is a Law's.
    """
    if not directory or not KEY.fullmatch(key) or len(key) > 120:
        return None
    path = Path(directory) / f"{key}.json"
    try:
        stat = path.stat()
        if stat.st_size > MAX_FILE_BYTES:
            return None
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    ok = isinstance(doc, dict) and str(doc.get("type", "")).endswith(".Laws.Law")
    sections = (doc.get("properties") or {}).get("Sections") if ok else None
    return (doc, stat.st_mtime_ns) if isinstance(sections, list) else None


# --- drawing ------------------------------------------------------------------------


@lru_cache(maxsize=64)
def _font(assets: str, name: str, size: int) -> Font:
    path = Path(assets) / "fonts" / name
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


# Roboto's Latin cut draws these two past Latin-1.
KEPT_PUNCTUATION = ("\N{RIGHT SINGLE QUOTATION MARK}", "\N{HORIZONTAL ELLIPSIS}")


def _clean(text: str) -> str:
    return " ".join("".join(c for c in text if ord(c) < 256 or c in KEPT_PUNCTUATION).split())


def _fit(draw: ImageDraw.ImageDraw, text: str, font: Font, width: int) -> str:
    text = _clean(text)
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def _height(rows: list[Row]) -> int:
    return sum(ROW_H + _height(r.kids) for r in rows)


def _capped(rows: list[Row]) -> list[Row]:
    count = 0

    def take(items: list[Row]) -> list[Row]:
        nonlocal count
        kept: list[Row] = []
        for r in items:
            if count >= MAX_ROWS:
                break
            count += 1
            kept.append(Row(r.label, r.value, r.kind, take(r.kids), r.gear))
        return kept

    kept = take(rows)
    total = _total(rows)
    if total > count:
        kept.append(Row(f"+{total - count} more rows", kind="more"))
    return kept


def _total(rows: list[Row]) -> int:
    return sum(1 + _total(r.kids) for r in rows)


class _Painter:
    def __init__(self, assets: str, image: Image.Image) -> None:
        self.assets = assets
        self.draw = ImageDraw.Draw(image)
        self.body = _font(assets, REGULAR, 15)
        self.bold = _font(assets, BOLD, 15)
        self.head = _font(assets, BOLD, 28)

    def button(self, x: int, y: int, chevron: bool = True) -> None:
        d = self.draw
        d.rectangle((x, y, x + 25, y + 25), fill=BUTTON, outline=(20, 14, 8))
        if chevron:
            d.polygon([(x + 6, y + 9), (x + 19, y + 9), (x + 12, y + 18)], fill=INK)

    def gear(self, x: int, y: int) -> None:
        d = self.draw
        d.rectangle((x, y, x + 25, y + 25), fill=(90, 70, 40), outline=(40, 30, 16))
        d.ellipse((x + 5, y + 5, x + 20, y + 20), fill=INK)
        d.ellipse((x + 10, y + 10, x + 15, y + 15), fill=(90, 70, 40))

    def rows(self, rows: list[Row], x: int, y: int, width: int, depth: int = 0) -> int:
        """Draws the rows and their children, and returns the y below the last."""
        d = self.draw
        for row in rows:
            left = x + depth * INDENT
            wide = width - depth * INDENT
            if depth:
                d.line(
                    (left - 14, y + ROW_H // 2, left - 4, y + ROW_H // 2), fill=ROW_EDGE, width=2
                )
                d.line((left - 14, y - 6, left - 14, y + ROW_H // 2), fill=ROW_EDGE, width=2)
            d.rectangle((left, y + 1, left + wide, y + ROW_H - 2), fill=ROW, outline=ROW_EDGE)
            text_x = left + 10
            if row.gear:
                self.gear(left + 4, y + 4)
                text_x = left + 38
            if row.kind == "bar":
                shown = _fit(d, row.label, self.body, wide - 90)
                d.text((text_x, y + ROW_H // 2), shown, font=self.body, fill=LINK, anchor="lm")
                self.button(left + wide - 30, y + 4)
            elif row.kind == "more":
                d.text((text_x, y + ROW_H // 2), row.label, font=self.body, fill=DIM, anchor="lm")
            else:
                split = left + int(wide * 0.47)
                d.text(
                    (text_x, y + ROW_H // 2),
                    _fit(d, row.label, self.body, split - text_x - 8),
                    font=self.body,
                    fill=INK,
                    anchor="lm",
                )
                d.line((split - 4, y + 2, split - 4, y + ROW_H - 3), fill=ROW_EDGE)
                room = left + wide - 34 - split
                if row.kind == "number":
                    d.rectangle((split, y + 3, left + wide - 34, y + ROW_H - 4), fill=NUMBER_BG)
                    d.text(
                        ((split + left + wide - 34) // 2, y + ROW_H // 2),
                        _fit(d, row.value, self.bold, room),
                        font=self.bold,
                        fill=INK,
                        anchor="mm",
                    )
                else:
                    colour = {"enum": ENUM, "account": ACCOUNT, "citizen": CITIZEN}.get(
                        row.kind, LINK
                    )
                    d.text(
                        (split + 4, y + ROW_H // 2),
                        _fit(d, row.value, self.body, room - 4),
                        font=self.body,
                        fill=colour,
                        anchor="lm",
                    )
                self.button(left + wide - 30, y + 4)
            y += ROW_H
            y = self.rows(row.kids, x, y, width, depth + 1) if row.kids else y
        return y

    def panel(self, title: str, rows: list[Row], x: int, y: int, width: int, pill: str = "") -> int:
        d = self.draw
        fill, edge = PANEL[title]
        body = _height(rows) + 20
        d.rectangle((x, y, x + width, y + HEAD_H + body), outline=edge, width=2)
        d.rectangle((x + 2, y + 2, x + width - 2, y + HEAD_H), fill=fill)
        d.text((x + width // 2, y + HEAD_H // 2 + 1), title, font=self.head, fill=INK, anchor="mm")
        if pill:
            left = x + width // 2 + int(d.textlength(title, font=self.head) // 2) + 12
            d.rounded_rectangle((left, y + 11, left + 78, y + 31), radius=4, fill=(38, 62, 70))
            d.text(
                (left + 39, y + 21),
                pill,
                font=_font(self.assets, REGULAR, 14),
                fill=INK,
                anchor="mm",
            )
        self.button(x + 8, y + 8)
        self.button(x + width - 34, y + 8, chevron=False)
        d.line((x + width - 28, y + 20, x + width - 14, y + 20), fill=INK, width=3)
        d.line((x + width - 21, y + 13, x + width - 21, y + 27), fill=INK, width=3)
        self.rows(rows, x + 14, y + HEAD_H + 10, width - 28)
        return y + HEAD_H + body


def _section_height(section: Section) -> int:
    triggers = HEAD_H + _height(_capped(section.triggers)) + 20
    blocks = sum(
        max(
            HEAD_H + _height(_capped(b.conditions)) + 20,
            HEAD_H + _height(_capped(b.effects)) + 20,
        )
        + GAP
        for b in section.blocks
    )
    return max(triggers, blocks + 40)


def render(view: LawView, assets: Path | str) -> bytes:
    """The law as a PNG, one band per section, ending in the caption."""
    where = str(assets)
    shown = view.sections[:MAX_SECTIONS]
    heights = [(92 if s.description else 54) + _section_height(s) + GAP for s in shown]
    caption_h = 34
    image = Image.new("RGB", (WIDTH, sum(heights) + caption_h + (36 if not shown else 0)), PAPER)
    p = _Painter(where, image)
    d = p.draw
    y = 0
    for n, section in enumerate(shown, 1):
        d.rectangle((0, y, WIDTH, y + 36), fill=BAR)
        title = _fit(d, section.title.upper() or "UNTITLED", p.bold, WIDTH - 140)
        d.text((16, y + 18), f"{n}.", font=p.body, fill=INK, anchor="lm")
        d.text((60, y + 18), title, font=p.bold, fill=INK, anchor="lm")
        p.button(WIDTH - 40, y + 5)
        d.text(
            (MARGIN, y + 58),
            _fit(d, section.description, p.body, WIDTH - 2 * MARGIN),
            font=p.body,
            fill=INK,
        )
        top = y + (92 if section.description else 54)
        p.panel("Triggers", _capped(section.triggers), MARGIN, top, TRIGGER_W)
        cursor = top
        for block in section.blocks:
            x2 = MARGIN + TRIGGER_W + GAP
            title2 = "If" if block.headline != "Else If" else "Else If"
            if block.headline == "Else":
                title2 = "Else If"
            below_if = p.panel(
                title2,
                _capped(block.conditions),
                x2,
                cursor,
                CONDITION_W,
                pill=block.mode if block.conditions else "",
            )
            below_then = p.panel(
                "Then", _capped(block.effects), x2 + CONDITION_W + GAP, cursor, EFFECT_W
            )
            cursor = max(below_if, below_then) + GAP
        y += heights[n - 1]
    if len(view.sections) > len(shown):
        d.text(
            (MARGIN, y), f"+{len(view.sections) - len(shown)} more sections", font=p.body, fill=DIM
        )
    foot = image.height - caption_h
    d.rectangle((0, foot, WIDTH, image.height), fill=BAR)
    d.text(
        (WIDTH - MARGIN, foot + 17), CAPTION, font=_font(where, REGULAR, 16), fill=DIM, anchor="rm"
    )
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def render_law(doc: dict[str, Any], assets: Path | str) -> bytes:
    return render(law_view(doc), assets)
