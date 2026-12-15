"""Draws a law the way the in-game law view lays it out, from an Eco civics export.

The input is one `/civics export` file of a Law (EcoCivicsImportExportMod): sections,
each with triggers and IfThenBlocks, plus Eco's own wording of the law (law_text.py)
when it is supplied. The picture is laid out and coloured to match the game's window,
in an open font and flat shapes drawn here, with no art or font from the game files.
Every image carries CAPTION, because it is drawn from the file and is not a capture.
docs/law-card.md.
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

from . import law_text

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

REGULAR = "exo-2-latin-600-normal.woff"
BOLD = "exo-2-latin-700-normal.woff"

type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont
# A face and a pixel size. Text is drawn at SUPER times that size and scaled down, which
# keeps small type evenly spaced where the font's hinting would not.
type Spec = tuple[str, int]
SUPER = 3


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
    text: law_text.SectionText | None = None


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


def law_view(doc: dict[str, Any], description: str | None = None) -> LawView:
    """The window's content, from one exported Law and Eco's own text of it. A shape
    this does not know is drawn as the generic rows it carries rather than refused."""
    sections: list[Section] = []
    spoken = law_text.parse(description)
    for n, node in enumerate(_listed((doc.get("properties") or {}).get("Sections") or [])):
        inner = node.get("properties") or {}
        blocks = [_block(i, b) for i, b in enumerate(_listed(inner.get("IfThenBlocks") or []))]
        triggers = _triggers(_listed(inner.get("Triggers") or []))
        sections.append(
            Section(
                str(inner.get("Title", "")),
                str(inner.get("UserDescription", "")),
                triggers,
                blocks,
                spoken[n] if n < len(spoken) else None,
            )
        )
    return LawView(str(doc.get("name", "")), sections)


LAW_DIR_ENV = "ECO_LAW_CIVICS_DIR"
KEY = re.compile(r"[a-z0-9]+(-[a-z0-9]+)*")
# A Law export is a few KB. Past this it is not one, and it is not read.
MAX_FILE_BYTES = 1_000_000


def load_law(directory: str | None, key: str) -> tuple[dict[str, Any], str | None, int] | None:
    """`<directory>/<key>.json`, Eco's text from `<key>.description.txt` when that exists,
    and the newer of their mtimes. None when there is no such Law.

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
    if not isinstance(sections, list):
        return None
    description, stamp = None, stat.st_mtime_ns
    try:
        said = Path(directory) / f"{key}.description.txt"
        said_stat = said.stat()
        if said_stat.st_size <= law_text.MAX_CHARS:
            description = said.read_text(encoding="utf-8")
            stamp = max(stamp, said_stat.st_mtime_ns)
    except (OSError, ValueError):
        pass
    return doc, description, stamp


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


class _Ink:
    """Measures and draws text in the card's faces on one image."""

    def __init__(self, assets: str, image: Image.Image | None = None) -> None:
        self.assets = assets
        self.image = image

    def width(self, text: str, spec: Spec) -> float:
        return _font(self.assets, spec[0], spec[1] * SUPER).getlength(text) / SUPER

    def put(
        self,
        xy: tuple[int, int],
        text: str,
        spec: Spec,
        fill: tuple[int, int, int],
        anchor: str = "la",
        shadow: bool = True,
    ) -> None:
        if not text or self.image is None:
            return
        xy = (round(xy[0]), round(xy[1]))
        font = _font(self.assets, spec[0], spec[1] * SUPER)
        left, top, right, bottom = (round(v) for v in font.getbbox(text, anchor=anchor))
        pad = 3 * SUPER
        ox = pad - (left // SUPER) * SUPER
        oy = pad - (top // SUPER) * SUPER
        size = (-(-(right + ox + pad) // SUPER) * SUPER, -(-(bottom + oy + pad) // SUPER) * SUPER)
        layer = Image.new("RGBA", size, (0, 0, 0, 0))
        ink = ImageDraw.Draw(layer)
        if shadow:
            ink.text((ox + SUPER, oy + SUPER), text, font=font, fill=(*SHADOW, 255), anchor=anchor)
        ink.text((ox, oy), text, font=font, fill=(*fill, 255), anchor=anchor)
        flat = layer.resize((size[0] // SUPER, size[1] // SUPER), Image.Resampling.LANCZOS)
        self.image.paste(flat, (xy[0] - ox // SUPER, xy[1] - oy // SUPER), flat)


def _fit(ink: _Ink, text: str, spec: Spec, width: int) -> str:
    text = _clean(text)
    if ink.width(text, spec) <= width:
        return text
    while text and ink.width(text + "…", spec) > width:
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


SHADOW = (58, 40, 20)
LINE_H = 23
SPACE = 6
ICON = 20
ICON_BG = (28, 52, 64)
NOTE_H = 30
GLYPH_COLOURS = {
    "person": (110, 196, 255),
    "people": (255, 150, 170),
    "coin": (242, 190, 66),
    "tile": (96, 210, 110),
    "leaf": (110, 210, 90),
    "box": (238, 142, 60),
    "scroll": (226, 212, 168),
    "star": (255, 214, 80),
    "pencil": (246, 240, 224),
    "event": (80, 232, 232),
}
# Row kinds that carry an icon in the game's window, and which one.
ROW_ICONS = {"citizen": "User", "account": "Account", "link": "Requirements", "bar": "Requirements"}


def _icon_kind(name: str) -> str:
    n = name.lower()
    if n in ("user", "citizen") or "person" in n:
        return "person"
    if "demographic" in n and "change" not in n:
        return "people"
    if "species" in n or "plant" in n:
        return "leaf"
    if "district" in n:
        return "tile"
    if ("currency" in n or "coin" in n) and "trade" not in n:
        return "coin"
    if "account" in n or "bank" in n:
        return "box"
    if "requirement" in n:
        return "scroll"
    if "title" in n:
        return "star"
    if n == "pencil":
        return "pencil"
    return "event"


def _scrub(text: str) -> str:
    """Drops what the font cannot draw, keeping the spaces a run was written with."""
    return "".join(c for c in text if ord(c) < 256 or c in KEPT_PUNCTUATION)


type Placed = tuple[int, int, str, law_text.Run | None]


def _lay(ink: _Ink, spec: Spec, lines: list[law_text.Line], width: int) -> tuple[list[Placed], int]:
    """Eco's clauses placed word by word and wrapped at `width`, and the height used."""
    placed: list[Placed] = []
    y = 0
    for line in lines:
        start = line.indent * SPACE
        x: float = start
        for run in line.runs:
            if run.icon:
                placed.append((round(x), y, run.icon, None))
                x += ICON + 3
            for word in re.findall(r"\S+\s*|\s+", _scrub(run.text)):
                reach = ink.width(word.rstrip(), spec)
                if x + reach > width and x > start:
                    y += LINE_H
                    x = start + 2 * SPACE
                    word = word.lstrip()
                    if not word:
                        continue
                placed.append((round(x), y, word, run))
                x += ink.width(word, spec)
        y += LINE_H
    return placed, y


class _Painter:
    def __init__(self, assets: str, image: Image.Image) -> None:
        self.ink = _Ink(assets, image)
        self.draw = ImageDraw.Draw(image)
        self.body: Spec = (REGULAR, 15)
        self.bold: Spec = (BOLD, 15)
        self.head: Spec = (BOLD, 28)
        self.said: Spec = (REGULAR, 17)

    def icon(self, x: int, y: int, name: str) -> None:
        """A flat glyph in a dark tile, drawn here and not taken from the game's art."""
        d = self.draw
        kind = _icon_kind(name)
        c = GLYPH_COLOURS[kind]
        d.rounded_rectangle(
            (x, y, x + ICON, y + ICON), radius=3, fill=ICON_BG, outline=(10, 20, 26)
        )
        cx, cy = x + ICON // 2, y + ICON // 2
        if kind in ("person", "people"):
            for dx in (0,) if kind == "person" else (-4, 4):
                d.ellipse((cx + dx - 3, cy - 7, cx + dx + 3, cy - 1), fill=c)
                d.pieslice((cx + dx - 6, cy, cx + dx + 6, cy + 12), 180, 360, fill=c)
        elif kind == "coin":
            d.ellipse((x + 3, y + 3, x + ICON - 3, y + ICON - 3), fill=c, outline=(150, 100, 20))
            d.ellipse((x + 7, y + 7, x + ICON - 7, y + ICON - 7), outline=(150, 100, 20))
        elif kind == "tile":
            for dx, dy in ((0, 0), (1, 0), (0, 1), (1, 1)):
                shade = (c[0] - 30 * (dx + dy), c[1] - 20 * (dx + dy), c[2])
                d.rectangle(
                    (x + 3 + dx * 7, y + 3 + dy * 7, x + 8 + dx * 7, y + 8 + dy * 7), fill=shade
                )
        elif kind == "leaf":
            d.ellipse((x + 4, y + 3, x + ICON - 4, y + ICON - 5), fill=c)
            d.line((cx, cy + 2, cx, y + ICON - 2), fill=(120, 80, 40), width=2)
        elif kind == "box":
            d.rectangle((x + 4, y + 5, x + ICON - 4, y + ICON - 4), fill=c, outline=(120, 60, 16))
            d.line((x + 4, cy, x + ICON - 4, cy), fill=(120, 60, 16))
        elif kind == "scroll":
            d.rectangle((x + 4, y + 3, x + ICON - 4, y + ICON - 3), fill=c)
            for dy in (6, 10, 14):
                d.line((x + 6, y + dy, x + ICON - 6, y + dy), fill=(120, 96, 60))
        elif kind == "star":
            d.polygon(
                [
                    (cx, y + 2),
                    (cx + 3, cy - 3),
                    (x + ICON - 2, cy),
                    (cx + 3, cy + 3),
                    (cx, y + ICON - 2),
                    (cx - 3, cy + 3),
                    (x + 2, cy),
                    (cx - 3, cy - 3),
                ],
                fill=c,
            )
        elif kind == "pencil":
            d.line((x + 5, y + ICON - 5, x + ICON - 5, y + 5), fill=c, width=3)
        else:
            d.polygon([(cx, y + 3), (x + ICON - 3, cy), (cx, y + ICON - 3), (x + 3, cy)], fill=c)

    def summary(self, lines: list[law_text.Line], x: int, y: int, width: int) -> int:
        """Eco's own clauses, in the colours and order the game wrote them."""
        placed, height = _lay(self.ink, self.said, lines, width)
        for n, (px, py, text, run) in enumerate(placed):
            if run is None:
                self.icon(x + px, y + py + 1, text)
                continue
            fill = run.colour or INK
            self.ink.put((x + px, y + py + 2), text, self.said, fill)
            if run.underline:
                after = placed[n + 1] if n + 1 < len(placed) else None
                joined = after is not None and after[3] is run and after[1] == py
                right = x + px + int(self.ink.width(text if joined else text.rstrip(), self.said))
                base = y + py + LINE_H - 3
                self.draw.line((x + px, base, right, base), fill=fill, width=2)
        return y + height

    def title(self, x: int, y: int, text: str, width: int) -> None:
        """The section bar's title in small capitals, as the game sets it."""
        small: Spec = (BOLD, 12)
        cx: float = x
        for word in text.split() or ["UNTITLED"]:
            for ch in _clean(word):
                spec, glyph = (small, ch.upper()) if ch.islower() else (self.bold, ch)
                step = self.ink.width(glyph, spec)
                if cx + step > width:
                    return
                self.ink.put((round(cx), y), glyph, spec, INK, "ls")
                cx += step
            cx += self.ink.width(" ", self.bold)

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
        d, ink = self.draw, self.ink
        mid = ROW_H // 2
        for row in rows:
            left = x + depth * INDENT
            wide = width - depth * INDENT
            if depth:
                d.line((left - 14, y + mid, left - 4, y + mid), fill=ROW_EDGE, width=2)
                d.line((left - 14, y - 6, left - 14, y + mid), fill=ROW_EDGE, width=2)
            d.rectangle((left, y + 1, left + wide, y + ROW_H - 2), fill=ROW, outline=ROW_EDGE)
            text_x = left + 10
            if row.gear:
                self.gear(left + 4, y + 4)
                text_x = left + 38
            glyph = ROW_ICONS.get(row.kind)
            if row.kind == "bar":
                self.icon(text_x, y + 6, glyph or "")
                shown = _fit(ink, row.label, self.body, wide - 120)
                ink.put((text_x + ICON + 4, y + mid), shown, self.body, LINK, "lm")
                self.button(left + wide - 30, y + 4)
            elif row.kind == "more":
                ink.put((text_x, y + mid), row.label, self.body, DIM, "lm", shadow=False)
            else:
                split = left + int(wide * 0.47)
                shown = _fit(ink, row.label, self.body, split - text_x - 8)
                ink.put((text_x, y + mid), shown, self.body, INK, "lm")
                d.line((split - 4, y + 2, split - 4, y + ROW_H - 3), fill=ROW_EDGE)
                room = left + wide - 34 - split
                if row.kind == "number":
                    d.rectangle((split, y + 3, left + wide - 34, y + ROW_H - 4), fill=NUMBER_BG)
                    ink.put(
                        ((split + left + wide - 34) // 2, y + mid),
                        _fit(ink, row.value, self.bold, room),
                        self.bold,
                        INK,
                        "mm",
                        shadow=False,
                    )
                else:
                    colour = {"enum": ENUM, "account": ACCOUNT, "citizen": CITIZEN}.get(
                        row.kind, LINK
                    )
                    shift = 0
                    if glyph:
                        self.icon(split + 4, y + 6, glyph)
                        shift = ICON + 4
                    shown = _fit(ink, row.value, self.body, room - 4 - shift)
                    ink.put((split + 4 + shift, y + mid), shown, self.body, colour, "lm")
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
        self.ink.put((x + width // 2, y + HEAD_H // 2 + 1), title, self.head, INK, "mm")
        if pill:
            left = x + width // 2 + int(self.ink.width(title, self.head) // 2) + 12
            d.rounded_rectangle((left, y + 11, left + 78, y + 31), radius=4, fill=(38, 62, 70))
            self.ink.put((left + 39, y + 21), pill, (REGULAR, 14), INK, "mm", shadow=False)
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


def _note(section: Section) -> str:
    return section.description or (section.text.note if section.text else "")


def render(view: LawView, assets: Path | str) -> bytes:
    """The law as a PNG, one band per section, ending in the caption."""
    where = str(assets)
    shown = view.sections[:MAX_SECTIONS]
    said: Spec = (REGULAR, 17)
    measure = _Ink(where)
    clauses = [
        _lay(measure, said, s.text.lines, WIDTH - 2 * MARGIN)[1] if s.text else 0 for s in shown
    ]
    tops = [
        48 + (NOTE_H if _note(s) else 0) + c + (14 if c else 0)
        for s, c in zip(shown, clauses, strict=True)
    ]
    heights = [t + _section_height(s) + GAP for s, t in zip(shown, tops, strict=True)]
    caption_h = 34
    image = Image.new("RGB", (WIDTH, sum(heights) + caption_h + (36 if not shown else 0)), PAPER)
    p = _Painter(where, image)
    d = p.draw
    y = 0
    for n, section in enumerate(shown, 1):
        d.rectangle((0, y, WIDTH, y + 36), fill=BAR)
        p.ink.put((16, y + 18), f"{n}.", p.body, INK, "lm")
        p.icon(40, y + 8, "pencil")
        p.title(70, y + 25, section.title or "untitled", WIDTH - 140)
        p.button(WIDTH - 40, y + 5)
        cursor = y + 46
        if _note(section):
            p.icon(MARGIN - 8, cursor + 2, "pencil")
            note = _fit(p.ink, _note(section), p.said, WIDTH - 2 * MARGIN - 20)
            p.ink.put((MARGIN + 20, cursor + 4), note, p.said, INK)
            cursor += NOTE_H
        if section.text and section.text.lines:
            p.summary(section.text.lines, MARGIN, cursor, WIDTH - 2 * MARGIN)
        top = y + tops[n - 1]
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
        more = f"+{len(view.sections) - len(shown)} more sections"
        p.ink.put((MARGIN, y), more, p.body, DIM, shadow=False)
    foot = image.height - caption_h
    d.rectangle((0, foot, WIDTH, image.height), fill=BAR)
    p.ink.put((WIDTH - MARGIN, foot + 17), CAPTION, (REGULAR, 16), DIM, "rm", shadow=False)
    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()


def render_law(doc: dict[str, Any], assets: Path | str, description: str | None = None) -> bytes:
    return render(law_view(doc, description), assets)
