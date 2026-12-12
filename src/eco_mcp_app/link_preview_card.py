"""Draws one URL's facts as its 1200x630 `og:image`.

The background art and the fonts are what `frontend/scripts/og-cards.mjs` puts in
`dist/og/` at build, so a fact card belongs to the same family as the static ones.
A checkout without a frontend build draws on a flat ground in Pillow's own font.
docs/frontend/link-previews.md.
"""

from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from .link_preview import Preview

WIDTH, HEIGHT = 1200, 630
MARGIN = 76
INK = (4, 11, 4)
LEAF_LIGHT = (172, 216, 168)
OCEAN = (69, 170, 222)
TEXT = (241, 245, 240)
DIM = (163, 172, 162)

BACKGROUND = "fact-bg.png"
DISPLAY = "chakra-petch-latin-700-normal.woff"
BODY = "roboto-latin-400-normal.woff"
BOLD = "roboto-latin-700-normal.woff"
# Rows past this go to a second column, and past twice this are counted.
COLUMN = 5

type Font = ImageFont.FreeTypeFont | ImageFont.ImageFont


@lru_cache(maxsize=64)
def _font(assets: str, name: str, size: int) -> Font:
    path = Path(assets) / "fonts" / name
    if path.is_file():
        return ImageFont.truetype(str(path), size)
    return ImageFont.load_default(size)


def _drawable(text: str) -> str:
    """The Latin fonts have no glyph past Latin-1, and a missing one draws as a box."""
    kept = "".join(c for c in text if ord(c) < 256 or c in "\u2019\u2026")
    return " ".join(kept.split())


def _fit(draw: ImageDraw.ImageDraw, text: str, font: Font, width: int) -> str:
    text = _drawable(text)
    if draw.textlength(text, font=font) <= width:
        return text
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text.rstrip() + "…"


def render(preview: Preview, address: str, assets: Path) -> bytes:
    where = str(assets)
    background = assets / BACKGROUND
    if background.is_file():
        image = Image.open(background).convert("RGB")
    else:
        image = Image.new("RGB", (WIDTH, HEIGHT), INK)
    draw = ImageDraw.Draw(image)
    wide = WIDTH - 2 * MARGIN
    if not background.is_file():
        draw.text((MARGIN, 50), "ECO VIA SIRENS", font=_font(where, BOLD, 24), fill=OCEAN)

    subject = _font(where, DISPLAY, 50)
    draw.text((MARGIN, 128), _fit(draw, preview.subject, subject, wide), font=subject, fill=TEXT)
    # The big figure shrinks to fit: it is the part read at a Discord embed's size.
    size = 128
    headline = _drawable(preview.headline)
    while size > 56 and draw.textlength(headline, font=_font(where, DISPLAY, size)) > wide:
        size -= 8
    big = _font(where, DISPLAY, size)
    draw.text(
        (MARGIN, 262), _fit(draw, headline, big, wide), font=big, fill=LEAF_LIGHT, anchor="lm"
    )
    small = _font(where, BODY, 30)
    draw.text((MARGIN, 338), _fit(draw, preview.label, small, wide), font=small, fill=DIM)

    rows = list(preview.rows)
    if len(rows) > 2 * COLUMN:
        rows = [*rows[: 2 * COLUMN - 1], (f"+{len(rows) - 2 * COLUMN + 1} more", "")]
    two = len(rows) > COLUMN
    column = (wide - 40) // 2 if two else wide
    keyed = column * (42 if two else 36) // 100
    name, value = _font(where, BODY, 28), _font(where, BOLD, 28)
    for i, (key, said) in enumerate(rows):
        x = MARGIN + (i // COLUMN) * (column + 40)
        y = 396 + (i % COLUMN) * 37
        room = keyed - 12 if said else column
        draw.text((x, y), _fit(draw, key, name, room), font=name, fill=DIM)
        if said:
            draw.text(
                (x + keyed, y), _fit(draw, said, value, column - keyed), font=value, fill=TEXT
            )

    foot = _font(where, BODY, 22)
    draw.text((MARGIN, 594), _fit(draw, address, foot, 800), font=foot, fill=LEAF_LIGHT)
    if preview.read_at:
        draw.text((WIDTH - MARGIN, 594), preview.read_at, font=foot, fill=DIM, anchor="ra")

    out = io.BytesIO()
    image.save(out, "PNG", optimize=True)
    return out.getvalue()
