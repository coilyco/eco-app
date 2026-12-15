"""Eco's own wording of a law, parsed from the `Description` the game writes (COI-5181).

The game builds a law's plain-language text itself: one block per section, a Header style
line for the title, the author's note, then clauses like `On event ... if ... then ...`.
`/api/v1/laws` returns it as `Description` in Eco's rich-text markup. Nothing here words
a clause: it reads that markup into lines of coloured runs so the card shows Eco's words,
in Eco's order. docs/law-card.md.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

type Colour = tuple[int, int, int]

# Past this the text is not a law's description and is not parsed.
MAX_CHARS = 100_000

# Colours of the game's rich-text styles, read off captures of the law window.
STYLE_COLOURS: dict[str, Colour] = {
    "InfoLight": (118, 186, 238),
    "Positive": (150, 204, 62),
    "Government": (112, 206, 255),
    "Currency": (240, 186, 64),
    "Item": (238, 142, 60),
    "ErrorLight": (240, 106, 94),
}

_TAG = re.compile(r"<(/?)([A-Za-z]+)([^>]*)>")
_ATTR = re.compile(r'(?:=\s*)?"?([^"]*)"?')
_ICON_NAME = re.compile(r'name="([^"]*)"')


@dataclass(frozen=True)
class Run:
    text: str
    colour: Colour | None = None
    underline: bool = False
    italic: bool = False
    icon: str = ""


@dataclass
class Line:
    indent: int
    runs: list[Run]


@dataclass
class SectionText:
    title: str = ""
    note: str = ""
    lines: list[Line] = field(default_factory=list)


def _hex_colour(value: str) -> Colour | None:
    """`#60FFFFFF` is RRGGBBAA in Eco's markup, so the colour is the first three bytes."""
    digits = value.lstrip("#")
    if len(digits) not in (6, 8):
        return None
    try:
        return int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16)
    except ValueError:
        return None


class _Reader:
    def __init__(self) -> None:
        self.sections: list[SectionText] = []
        self.styles: list[str] = []
        self.colours: list[Colour | None] = []
        self.italic = 0
        self.underline = 0
        self.foldout = 0
        self.linktext = 0
        self.header = 0
        self.icon = ""
        self.runs: list[Run] = []
        self.title: list[str] = []

    def _section(self) -> SectionText:
        if not self.sections:
            self.sections.append(SectionText())
        return self.sections[-1]

    def _colour(self) -> Colour | None:
        for colour in reversed(self.colours):
            if colour is not None:
                return colour
        for style in reversed(self.styles):
            if style in STYLE_COLOURS:
                return STYLE_COLOURS[style]
        return None

    def text(self, chunk: str) -> None:
        if self.header:
            self.title.append(chunk)
            return
        if self.foldout and not self.linktext:
            return
        pieces = chunk.replace("\r\n", "\n").split("\n")
        for n, piece in enumerate(pieces):
            if n:
                self.end_line()
            if piece:
                self.runs.append(
                    Run(
                        piece,
                        self._colour(),
                        self.underline > 0 or self.linktext > 0,
                        self.italic > 0,
                        self.icon,
                    )
                )
                self.icon = ""

    def end_line(self) -> None:
        runs, self.runs = self.runs, []
        if not runs:
            return
        first = runs[0]
        stripped = first.text.lstrip(" ")
        indent = len(first.text) - len(stripped)
        if indent and not first.icon:
            runs[0] = Run(stripped, first.colour, first.underline, first.italic, first.icon)
        else:
            indent = 0
        runs[-1] = Run(runs[-1].text.rstrip(), *_rest(runs[-1]))
        section = self._section()
        if not section.lines and not section.note and all(r.italic for r in runs):
            section.note = "".join(r.text for r in runs).strip()
            return
        section.lines.append(Line(indent, runs))

    def tag(self, closing: bool, name: str, attrs: str) -> None:
        name = name.lower()
        if self.foldout and not self.linktext and name in ("icon", "style", "color"):
            return
        if name == "style":
            self._style(closing, attrs)
        elif name == "color":
            if closing:
                if self.colours:
                    self.colours.pop()
            else:
                self.colours.append(_hex_colour(_ATTR.match(attrs.strip()).group(1)))  # type: ignore[union-attr]
        elif name == "i":
            self.italic += -1 if closing and self.italic else (0 if closing else 1)
        elif name == "u":
            self.underline += -1 if closing and self.underline else (0 if closing else 1)
        elif name == "icon" and not closing:
            found = _ICON_NAME.search(attrs)
            self.icon = found.group(1) if found else ""
        elif name == "icon" and self.icon:
            self.runs.append(Run("", None, False, False, self.icon))
            self.icon = ""
        elif name == "foldout":
            self.foldout += -1 if closing and self.foldout else (0 if closing else 1)
        elif name == "linktext":
            self.linktext += -1 if closing and self.linktext else (0 if closing else 1)

    def _style(self, closing: bool, attrs: str) -> None:
        if closing:
            if self.styles and self.styles.pop() == "Header" and self.header:
                self.header -= 1
                self.sections.append(SectionText("".join(self.title).strip()))
                self.title = []
            return
        name = _ATTR.match(attrs.strip()).group(1)  # type: ignore[union-attr]
        self.styles.append(name)
        if name == "Header":
            self.end_line()
            self.header += 1


def _rest(run: Run) -> tuple[Colour | None, bool, bool, str]:
    return run.colour, run.underline, run.italic, run.icon


def parse(description: str | None) -> list[SectionText]:
    """The law's sections as Eco wrote them, one `SectionText` per Header line.

    Text before the first Header (a law written with no section titles) is one untitled
    section, so nothing a law says is dropped.
    """
    raw = (description or "")[:MAX_CHARS]
    reader = _Reader()
    cursor = 0
    for found in _TAG.finditer(raw):
        reader.text(raw[cursor : found.start()])
        reader.tag(bool(found.group(1)), found.group(2), found.group(3))
        cursor = found.end()
    reader.text(raw[cursor:])
    reader.end_line()
    return [s for s in reader.sections if s.title or s.note or s.lines]
