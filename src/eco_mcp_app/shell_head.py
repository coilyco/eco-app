"""Rewrite the SPA shell's `<head>` for one URL, so a preview scraper sees its words.

Link-preview scrapers read `<head>` and run no script, so the title,
description and `og:*` tags must differ per route in the served HTML. The body
is never touched, which keeps every route's body identical and the
duplicate-content protection in docs/frontend/crawl-surface.md intact.
"""

from __future__ import annotations

import html
import re
from urllib.parse import urlsplit

from .seo import Head

# A tag body that may hold `>` inside a quoted attribute value.
_TAG_BODY = r"""(?:"[^"]*"|'[^']*'|[^>"'])*"""
_TITLE = re.compile(r"<title\b[^>]*>.*?</title>", re.IGNORECASE | re.DOTALL)


def _meta(attr: str, name: str) -> re.Pattern[str]:
    return re.compile(
        rf"""<meta\b(?=[^>]*\b{attr}\s*=\s*["']{re.escape(name)}["']){_TAG_BODY}>""",
        re.IGNORECASE,
    )


def _set_meta(doc: str, attr: str, name: str, value: str) -> str:
    """Replace the tag, or add it before `</head>` when the build dropped it."""
    tag = f'<meta {attr}="{name}" content="{html.escape(value, quote=True)}" />'
    pattern = _meta(attr, name)
    if pattern.search(doc):
        return pattern.sub(lambda _: tag, doc, count=1)
    closing = re.compile(r"</head>", re.IGNORECASE)
    return closing.sub(lambda m: f"    {tag}\n  {m.group(0)}", doc, count=1)


def _rebase(doc: str, attr: str, name: str, site: str) -> str:
    """Move the tag's absolute URL onto `site`, so the built shell's origin never reaches a page."""
    tag = _meta(attr, name).search(doc)
    value = tag and re.search(r"""\bcontent\s*=\s*(?:"([^"]*)"|'([^']*)')""", tag.group(0))
    if not value:
        return doc
    old = urlsplit(html.unescape(value.group(1) or value.group(2) or ""))
    new = f"{site}{old.path}" + (f"?{old.query}" if old.query else "")
    return _set_meta(doc, attr, name, new) if old.netloc else doc


def apply(doc: str, head: Head) -> str:
    """The shell with `head` applied. A field that is None keeps the shell's default,
    except `url`, whose tag is removed so the shell's home-page default names no page.
    A route's own card replaces `og:image` and takes the route's title as its alt.
    `og_title` and `og_description` say more in the preview than the tab does."""
    if head.title:
        title = f"<title>{html.escape(head.title, quote=False)}</title>"
        doc = _TITLE.sub(lambda _: title, doc, count=1)
    if head.og_title or head.title:
        doc = _set_meta(doc, "property", "og:title", head.og_title or head.title or "")
    if head.description:
        doc = _set_meta(doc, "name", "description", head.description)
    if head.og_description or head.description:
        words = head.og_description or head.description or ""
        doc = _set_meta(doc, "property", "og:description", words)
    if head.image:
        doc = _set_meta(doc, "property", "og:image", head.image)
        if head.image_alt or head.title:
            alt = head.image_alt or head.title or ""
            doc = _set_meta(doc, "property", "og:image:alt", alt)
    elif head.site:
        doc = _rebase(doc, "property", "og:image", head.site)
    if head.url:
        doc = _set_meta(doc, "property", "og:url", head.url)
    else:
        dropped = rf"[ \t]*{_meta('property', 'og:url').pattern}[ \t]*\n?"
        doc = re.sub(dropped, "", doc, count=1, flags=re.IGNORECASE)
    return doc
