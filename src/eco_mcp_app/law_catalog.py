"""The law catalog as public text, for the /laws page (COI-5676).

The deployment mounts eco-ops `docs/law-catalog/variants.yaml` and one `<key>.card.svg` per
law, drawn by eco-ops `scripts/law-render/render_law.py` when the deploy copies the catalog,
into ECO_LAW_CIVICS_DIR beside the law exports (docs/law-card.md). Nothing here fetches
eco-ops. A law keeps only what it says and does. Credits, sources and counts stay behind,
and a credited display name that turns up in a law's own text reads as <citizen>.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import yaml

from .law_card import LAW_DIR_ENV

VARIANTS = "variants.yaml"
CARD_SUFFIX = ".card.svg"
# Discord shows no SVG, so Echo's law board takes the same card as PNG (COI-5709).
RSVG = "rsvg-convert"
KEY_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def _strings(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, list):
        return [str(v) for v in value if v is not None]
    return [str(value)]


def _scrub(text: str, names: list[str]) -> str:
    for name in names:
        text = text.replace(name, "<citizen>")
    return text


def laws_from(doc: dict[str, Any], cards: set[str]) -> list[dict[str, Any]]:
    """Public rows from a parsed variants.yaml, ordered by rank."""
    names = sorted(
        {
            str(s["credit"]["display_name"])
            for s in doc.get("systems") or []
            if (s.get("credit") or {}).get("display_name")
        },
        key=len,
        reverse=True,
    )
    rows = []
    for v in doc.get("variants") or []:
        key = str(v.get("key") or "")
        if not KEY_RE.match(key):
            continue
        guard = v.get("preventguard") or {}

        def clean(value: Any) -> list[str]:
            return [_scrub(s, names) for s in _strings(value)]

        rows.append(
            {
                "key": key,
                "rank": v.get("rank"),
                "title": _scrub(str(v.get("title") or key), names),
                "kinds": clean(v.get("kinds")),
                "trigger": clean(v.get("trigger")),
                "condition": clean(v.get("condition_shape")),
                "effect": clean(v.get("effect")),
                "lawText": _scrub(str(v.get("law_text") or "").rstrip("\n"), names),
                "variations": clean(v.get("sub_variants")),
                "guard": guard.get("verdict"),
                "card": f"/laws/{key}.svg" if key in cards else None,
            }
        )
    rows.sort(key=lambda r: (r["rank"] if isinstance(r["rank"], int) else 10**6, r["key"]))
    return rows


def load_laws(directory: str | None = None) -> list[dict[str, Any]] | None:
    """The catalog rows, or None when no catalog is mounted. Re-read when the file changes."""
    mounted = directory or os.getenv(LAW_DIR_ENV)
    if not mounted:
        return None
    base = Path(mounted)
    path = base / VARIANTS
    if not path.is_file():
        return None
    stamp = path.stat().st_mtime
    cached = _cache.get(str(path))
    if cached and cached[0] == stamp:
        return cached[1]
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cards = {p.name.removesuffix(CARD_SUFFIX) for p in base.glob(f"*{CARD_SUFFIX}")}
    rows = laws_from(doc, cards)
    _cache[str(path)] = (stamp, rows)
    return rows


def card_path(key: str, directory: str | None = None) -> Path | None:
    """The mounted card for a key, or None. The key is checked before it touches a path."""
    base = directory or os.getenv(LAW_DIR_ENV)
    if not base or not KEY_RE.match(key):
        return None
    path = Path(base) / f"{key}{CARD_SUFFIX}"
    return path if path.is_file() else None


def card_png(path: Path) -> bytes | None:
    """The card rasterized to PNG, or None when the image has no rasterizer."""
    exe = shutil.which(RSVG)
    if exe is None:
        return None
    cmd = [exe, "--format=png", str(path)]
    return subprocess.run(cmd, capture_output=True, check=True, timeout=30).stdout
