"""The mounted laws as a browsable catalog: a list, and one law's full plain text (COI-5181).

Reads the directory `law_card` reads (`ECO_LAW_CIVICS_DIR`): `<key>.json` Law exports and
Eco's verbatim `<key>.description.txt`. Every word of a law's text is Eco's own `Description`
parsed by `law_text`. A law with no description file has no text and no summary, since
wording one here would be a paraphrase. docs/laws-section.md.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import law_card, law_text

# More files than this in the directory are not read, so a wrong mount cannot stall a request.
MAX_LAWS = 500
SUMMARY_CHARS = 200


@dataclass(frozen=True)
class LawSection:
    title: str
    note: str
    lines: tuple[str, ...]


@dataclass(frozen=True)
class LawEntry:
    key: str
    title: str
    sections: tuple[LawSection, ...]
    terms: tuple[str, ...]
    text: str
    has_text: bool
    summary: str = field(default="")


_cache: dict[str, tuple[tuple[tuple[str, int, int], ...], dict[str, LawEntry]]] = {}


def humanize_key(key: str) -> str:
    return re.sub(r"\s+", " ", key.replace("-", " ")).strip().title()


def _plain(line: law_text.Line) -> str:
    return " " * line.indent + "".join(run.text for run in line.runs)


def _terms(parsed: list[law_text.SectionText]) -> tuple[str, ...]:
    seen: dict[str, None] = {}
    for section in parsed:
        for line in section.lines:
            for run in line.runs:
                if run.icon and run.text.strip():
                    seen.setdefault(run.text.strip(), None)
    return tuple(seen)


def _text(sections: tuple[LawSection, ...]) -> str:
    blocks = []
    for s in sections:
        head = [part for part in (s.title, s.note) if part]
        blocks.append("\n".join([*head, *s.lines]))
    return "\n\n".join(b for b in blocks if b)


def _entry(key: str, doc: dict[str, Any], description: str | None) -> LawEntry:
    parsed = law_text.parse(description) if description else []
    if parsed:
        sections = tuple(
            LawSection(s.title, s.note, tuple(_plain(line) for line in s.lines)) for s in parsed
        )
    else:
        nodes = (doc.get("properties") or {}).get("Sections") or []
        sections = tuple(
            LawSection(
                str((n.get("properties") or {}).get("Title", "")),
                str((n.get("properties") or {}).get("UserDescription", "")),
                (),
            )
            for n in nodes
            if isinstance(n, dict)
        )
    has_text = any(s.lines for s in sections)
    first = next((s.lines[0].strip() for s in sections if s.lines), "")
    return LawEntry(
        key=key,
        title=next((s.title for s in sections if s.title), "") or humanize_key(key),
        sections=sections,
        terms=_terms(parsed),
        text=_text(sections) if has_text else "",
        has_text=has_text,
        summary=first[:SUMMARY_CHARS],
    )


def _signature(directory: Path) -> tuple[tuple[str, int, int], ...]:
    found = []
    with os.scandir(directory) as entries:
        for item in entries:
            if item.name.endswith((".json", ".description.txt")) and item.is_file():
                stat = item.stat()
                found.append((item.name, stat.st_mtime_ns, stat.st_size))
    return tuple(sorted(found)[: MAX_LAWS * 2])


def catalog(directory: str | None) -> dict[str, LawEntry]:
    """Every Law in the directory by key, re-read only when a file changed. A missing or
    unset directory is an empty catalog, never an error."""
    if not directory:
        return {}
    root = Path(directory)
    try:
        signature = _signature(root)
    except OSError:
        return {}
    hit = _cache.get(directory)
    if hit and hit[0] == signature:
        return hit[1]
    entries: dict[str, LawEntry] = {}
    for name, _, _ in signature:
        if not name.endswith(".json") or name.count(".") != 1:
            continue
        key = name[: -len(".json")]
        loaded = law_card.load_law(directory, key)
        if loaded is not None:
            entries[key] = _entry(key, loaded[0], loaded[1])
    _cache[directory] = (signature, entries)
    return entries


def listing(directory: str | None) -> dict[str, Any]:
    return {
        "laws": [
            {
                "key": e.key,
                "title": e.title,
                "sections": len(e.sections),
                "summary": e.summary,
                "terms": list(e.terms),
            }
            for e in sorted(catalog(directory).values(), key=lambda e: e.title.casefold())
        ]
    }


def detail(directory: str | None, key: str) -> dict[str, Any] | None:
    """One law's full plain text, or None. The key is looked up among the scanned files, so
    it cannot name a path."""
    e = catalog(directory).get(key)
    if e is None:
        return None
    return {
        "key": e.key,
        "title": e.title,
        "sections": [
            {"title": s.title, "note": s.note, "lines": list(s.lines)} for s in e.sections
        ],
        "terms": list(e.terms),
        "text": e.text,
        "has_text": e.has_text,
    }
