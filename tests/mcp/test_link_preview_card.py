"""The fact card carries the unified card frame (COI-5418, spec item 12)."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from eco_mcp_app import link_preview_card as card
from eco_mcp_app.link_preview import Preview

PREVIEW = Preview(
    title="t",
    description="d",
    subject="Eco via Sirens, cycle 16",
    headline="2",
    label="players online now",
    rows=(("Meteor", "meteor in 30 days"),),
    read_at="read 03:58 UTC",
)


def _alpha(image: Image.Image, at: tuple[int, int]) -> int:
    pixel = image.getpixel(at)
    assert isinstance(pixel, tuple)
    return pixel[3]


def _draw(assets: Path) -> Image.Image:
    return Image.open(io.BytesIO(card.render(PREVIEW, "eco.coilyco.ai/", assets)))


def test_the_metrics_are_the_kit_card_at_one_scale() -> None:
    assert card.SCALE == 3
    assert (card.RADIUS, card.BORDER, card.PADDING, card.TITLE_SIZE) == (36, 3, 48, 54)
    assert card.MARGIN == card.BORDER + card.PADDING
    assert "-600-" in card.TITLE


def test_the_frame_rounds_the_corners_and_draws_the_border(tmp_path: Path) -> None:
    image = _draw(tmp_path)
    assert image.mode == "RGBA" and image.size == (card.WIDTH, card.HEIGHT)
    far = card.WIDTH - 1
    # Outside the radius the corner is transparent, inside it the card is opaque.
    out = card.RADIUS // 8
    inside = card.RADIUS // 2
    assert _alpha(image, (out, out)) == 0
    assert _alpha(image, (far - out, card.HEIGHT - 1 - out)) == 0
    assert _alpha(image, (inside, inside)) == 255
    # The border is exactly BORDER wide along each straight edge.
    mid_y, mid_x = card.HEIGHT // 2, card.WIDTH // 2
    border = (*card.BORDER_COLOR, 255)
    for i in range(card.BORDER):
        assert image.getpixel((i, mid_y)) == border
        assert image.getpixel((far - i, mid_y)) == border
        assert image.getpixel((mid_x, i)) == border
        assert image.getpixel((mid_x, card.HEIGHT - 1 - i)) == border
    assert image.getpixel((card.BORDER, mid_y)) != border


def test_the_title_is_drawn_in_the_title_face_at_the_title_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[str, int]] = []
    real: Any = card._font

    def spy(assets: str, name: str, size: int) -> Any:
        seen.append((name, size))
        return real(assets, name, size)

    monkeypatch.setattr(card, "_font", spy)
    _draw(tmp_path)
    assert (card.TITLE, card.TITLE_SIZE) in seen


def test_the_ink_stays_inside_the_padding(tmp_path: Path) -> None:
    image = _draw(tmp_path).convert("RGB")
    flat = Image.new("RGB", image.size, card.INK)
    # Everything inside the border and padding band is the flat ground or text,
    # so the band itself is untouched ground.
    band = card.MARGIN - 1
    for x, y in ((band, card.HEIGHT // 2), (card.WIDTH // 2, band), (card.WIDTH - 1 - band, 300)):
        assert image.getpixel((x, y)) == flat.getpixel((x, y))
