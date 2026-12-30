"""Wikidata + Wikipedia lookup for `explain_item`.

Backs the `explain_item` MCP tool. Flow:

1. If `category` is provided, run a SPARQL query against `query.wikidata.org`
   scoped to that category's instance-of class and pull out the image (P18),
   short description, and a handful of category-specific facts (atomic number,
   taxon rank, Mohs hardness, etc.).
2. Otherwise, start with Wikipedia's REST `/page/summary/{name}` endpoint —
   it's cheap and always returns *something* (or a 404) — and only fall back
   to SPARQL if the page is a disambiguation stub or unreachable.
3. Cache everything in SQLite at `~/.cache/eco-mcp-app/wikidata.sqlite` with a
   7-day TTL. Wikidata's SPARQL endpoint rate-limits aggressively; the cache
   is not optional.
4. External image URLs are fetched server-side and inlined as `data:` URIs
   so Claude Desktop's CSP (see `claude-ai-mcp#40`) doesn't block them.
"""

from __future__ import annotations

import base64
import json
import os
import sqlite3
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx

WIKIDATA_SPARQL_URL = "https://query.wikidata.org/sparql"
WIKIPEDIA_SUMMARY_URL = "https://en.wikipedia.org/api/rest_v1/page/summary/{name}"

USER_AGENT = "eco-mcp-app/0.1 (coilysiren@gmail.com)"

DEFAULT_TTL_SECONDS = 7 * 24 * 60 * 60

CATEGORY_INSTANCE_OF: dict[str, list[str]] = {
    # Q11344 = chemical element. Eco's "materials" are mostly elements
    # (Iron, Copper, Gold) plus a few compounds; the element filter is a
    # pragmatic default that matches all the vanilla "Bar" items.
    "material": ["Q11344"],
    "plant": ["Q16521"],
    "animal": ["Q16521"],
    "mineral": ["Q7946"],
    # Q2095 = food. Also matches many "ingredient" / "dish" subclasses.
    "food": ["Q2095"],
}

SUPPORTED_CATEGORIES = frozenset(CATEGORY_INSTANCE_OF.keys())

CATEGORY_FACTS: dict[str, list[tuple[str, str]]] = {
    "material": [("Atomic number", "P1086")],
    "plant": [("Taxon rank", "P105")],
    "animal": [("Taxon rank", "P105"), ("Conservation status", "P141")],
    "mineral": [("Mohs hardness", "P1088")],
    "food": [("Main food source", "P186")],
}


def cache_path() -> Path:
    """`~/.cache/eco-mcp-app/wikidata.sqlite` — overridable via env for tests."""
    override = os.environ.get("ECO_MCP_WIKIDATA_CACHE")
    if override:
        return Path(override)
    base = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))
    return base / "eco-mcp-app" / "wikidata.sqlite"


def _connect() -> sqlite3.Connection:
    path = cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cache (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL,
            fetched_at REAL NOT NULL
        )
        """
    )
    return conn


def _cache_get(key: str, ttl_seconds: float = DEFAULT_TTL_SECONDS) -> Any | None:
    conn = _connect()
    try:
        row = conn.execute("SELECT value, fetched_at FROM cache WHERE key = ?", (key,)).fetchone()
    finally:
        conn.close()
    if not row:
        return None
    value_json, fetched_at = row
    if (time.time() - float(fetched_at)) > ttl_seconds:
        return None
    try:
        return json.loads(value_json)
    except json.JSONDecodeError:
        return None


def _cache_put(key: str, value: Any) -> None:
    conn = _connect()
    try:
        conn.execute(
            "INSERT OR REPLACE INTO cache (key, value, fetched_at) VALUES (?, ?, ?)",
            (key, json.dumps(value), time.time()),
        )
        conn.commit()
    finally:
        conn.close()


@dataclass
class EcopediaCard:
    """Rendered payload for the `explain_item` tool."""

    name: str
    category: str | None
    title: str = ""
    description: str = ""
    # The inlined image. ~100 KB of base64 around a three-sentence description blew the MCP response
    # budget, so it is opt-in for MCP callers and `image_url` is populated either way.
    image_data_uri: str | None = None
    image_url: str | None = None
    image_credit: str | None = None
    facts: list[tuple[str, str]] = field(default_factory=list)
    # Why `facts` is empty, when it is: a bare [] beside a promise of "category-specific facts" read
    # as a broken feature.
    facts_note: str | None = None
    source: str = ""
    source_url: str | None = None
    not_found: bool = False
    # Set when a canonical Eco id (`SteelAxeItem`) was resolved to the common name that actually
    # matched (`Steel Axe`), so the swap is visible.
    resolved_from: str | None = None
    tried_names: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["facts"] = [list(p) for p in self.facts]
        return d


def _sparql_query(name: str, category: str) -> str:
    """Build a SPARQL query that returns at most one row for `name` in `category`.

    The query is intentionally conservative: exact English label match, instance
    of (or subclass of) the category's anchor class, and a single row via LIMIT 1
    so we don't surprise the rate limiter. The item label always comes back in
    English — non-English servers can add a fallback later.
    """
    anchors = CATEGORY_INSTANCE_OF.get(category, [])
    if not anchors:
        raise ValueError(f"Unsupported category: {category}")
    values_clause = " ".join(f"wd:{qid}" for qid in anchors)
    facts = CATEGORY_FACTS.get(category, [])
    optional_clauses = "\n".join(
        f"  OPTIONAL {{ ?item wdt:{pid} ?{label.replace(' ', '_')}. }}" for label, pid in facts
    )
    # Select the label service's companion `?xLabel` alongside each raw value: an entity-valued
    # property comes back as a Q-id ("Taxon rank: Q34740"). The label service resolves it in the
    # same request; a literal labels to itself.
    select_vars = " ".join(
        f"?{label.replace(' ', '_')} ?{label.replace(' ', '_')}Label" for label, _pid in facts
    )
    name_escaped = name.replace('"', '\\"')
    return f"""
SELECT ?item ?itemLabel ?itemDescription ?image {select_vars} WHERE {{
  VALUES ?anchor {{ {values_clause} }}
  ?item wdt:P31/wdt:P279* ?anchor.
  ?item rdfs:label "{name_escaped}"@en.
  OPTIONAL {{ ?item wdt:P18 ?image. }}
{optional_clauses}
  SERVICE wikibase:label {{ bd:serviceParam wikibase:language "en". }}
}}
LIMIT 1
""".strip()


async def _fetch_sparql(
    client: httpx.AsyncClient, name: str, category: str
) -> dict[str, Any] | None:
    """Run the SPARQL query. Returns the first binding or None."""
    query = _sparql_query(name, category)
    cache_key = f"sparql::{category}::{name.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached if cached else None

    try:
        resp = await client.get(
            WIKIDATA_SPARQL_URL,
            params={"query": query, "format": "json"},
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/sparql-results+json",
            },
            timeout=15.0,
        )
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, json.JSONDecodeError):
        return None

    bindings = data.get("results", {}).get("bindings", [])
    first = bindings[0] if bindings else None
    # Cache empty result as `{}` (falsy) so we don't re-hammer the endpoint
    # looking up a name that legitimately has no hit.
    _cache_put(cache_key, first or {})
    return first


async def _fetch_wikipedia_summary(client: httpx.AsyncClient, name: str) -> dict[str, Any] | None:
    """GET the Wikipedia REST summary. Returns the parsed body or None on miss."""
    cache_key = f"wiki::{name.lower()}"
    cached = _cache_get(cache_key)
    if cached is not None:
        return cached if cached else None

    url = WIKIPEDIA_SUMMARY_URL.format(name=name.replace(" ", "_"))
    try:
        resp = await client.get(
            url,
            headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
            timeout=10.0,
        )
        if resp.status_code == 404:
            _cache_put(cache_key, {})
            return None
        resp.raise_for_status()
        data = resp.json()
    except (httpx.HTTPError, json.JSONDecodeError):
        return None

    _cache_put(cache_key, data)
    return data


async def _inline_image(client: httpx.AsyncClient, image_url: str) -> str | None:
    """Fetch an external image and return it as a `data:` URI.

    Claude Desktop's CSP blocks external origins (claude-ai-mcp#40), so any
    image the iframe renders has to be inlined. Cached with the same 7-day
    TTL because Wikimedia thumbnails are content-addressed and don't change
    under the same URL.
    """
    cache_key = f"img::{image_url}"
    cached = _cache_get(cache_key)
    if isinstance(cached, str) and cached:
        return cached
    try:
        resp = await client.get(image_url, headers={"User-Agent": USER_AGENT}, timeout=15.0)
        resp.raise_for_status()
    except httpx.HTTPError:
        return None
    mime = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip()
    b64 = base64.b64encode(resp.content).decode()
    data_uri = f"data:{mime};base64,{b64}"
    _cache_put(cache_key, data_uri)
    return data_uri


def _extract_sparql_value(binding: dict[str, Any], var: str) -> str | None:
    v = binding.get(var)
    if isinstance(v, dict):
        val = v.get("value")
        if isinstance(val, str) and val:
            return val
    return None


def _build_card_from_sparql(name: str, category: str, binding: dict[str, Any]) -> EcopediaCard:
    title = _extract_sparql_value(binding, "itemLabel") or name
    description = _extract_sparql_value(binding, "itemDescription") or ""
    entity = _extract_sparql_value(binding, "item")
    facts: list[tuple[str, str]] = []
    for label, _pid in CATEGORY_FACTS.get(category, []):
        var = label.replace(" ", "_")
        # Prefer the resolved label. Falling back to the bare Q-id keeps the fact rather than
        # dropping it, but a readable value always wins.
        value = _extract_sparql_value(binding, f"{var}Label") or _extract_sparql_value(binding, var)
        if value:
            if value.startswith("http://") or value.startswith("https://"):
                value = value.rsplit("/", 1)[-1]
            facts.append((label, value))
    return EcopediaCard(
        name=name,
        category=category,
        title=title,
        description=description,
        facts=facts,
        source="Wikidata",
        source_url=entity,
    )


def _build_card_from_wikipedia(
    name: str, data: dict[str, Any], category: str | None = None
) -> EcopediaCard:
    title = str(data.get("title") or name)
    description = str(data.get("extract") or data.get("description") or "")
    # `type == "disambiguation"` means the name is ambiguous — treat it as a
    # miss so the caller can fall back to SPARQL with an explicit category.
    page_type = data.get("type")
    source_url = None
    content_urls = data.get("content_urls") or {}
    desktop = content_urls.get("desktop") or {}
    if isinstance(desktop, dict):
        source_url = desktop.get("page")
    return EcopediaCard(
        name=name,
        # Echo the caller's category. Hardcoding None discarded the hint whenever the Wikipedia path
        # won, so `explain_item(name="Wheat", category="plant")` answered `category: null`.
        category=category,
        title=title,
        description=description,
        # Wikipedia's summary endpoint carries prose, not structured claims.
        # Category-specific facts come from the Wikidata/SPARQL path; when that
        # misses, `facts_note` says so rather than leaving a bare [].
        facts=[],
        source="Wikipedia",
        source_url=source_url,
        not_found=(page_type == "disambiguation"),
    )


def _looks_like_eco_id(name: str) -> bool:
    """Whether `name` looks like a canonical Eco item id rather than a word.

    Eco ids are PascalCase and space-free (`SteelAxeItem`, `IronOreItem`). A
    single capitalised word like `Iron` is ambiguous, but it costs nothing to
    treat it as a real-world name first and only fall back.
    """
    return bool(name) and " " not in name and name[:1].isupper()


def _item_stem(name: str) -> str:
    """`Fir Log` -> `Fir` when the graph names several items ending in `Log` (COI-6397).

    A form word is a last word two or more differently-stemmed items share, read
    from the recipe graph so a mod's own form words count. Empty when `name` has
    no such ending or the graph is unavailable.
    """
    stem, _, last = name.strip().rpartition(" ")
    if not stem.strip() or not last:
        return ""
    try:
        from .crafting import prettify_eco_name
        from .recipes import load_recipe_index

        index = load_recipe_index()
    except Exception:
        return ""
    stems: dict[str, set[str]] = {}
    for recipe in index.recipes:
        for part in (recipe.product, *recipe.ingredients):
            front, _, tail = prettify_eco_name(part.item).rpartition(" ")
            if front and not part.is_tag:
                stems.setdefault(tail.lower(), set()).add(front.lower())
    return stem.strip() if len(stems.get(last.lower(), ())) > 1 else ""


def eco_name_candidates(name: str) -> list[str]:
    """Ordered lookup names for a possibly-canonical Eco item id.

    `explain_item` rejected the exact ids every other tool speaks: a caller who
    found an interesting item via get_recipes / price_recipe / find_trade /
    get_market and passed the id straight here got `not_found` with no hint
    that it needed de-suffixing first (#262).
    """
    candidates = [name]

    def _add(value: str) -> None:
        if value and value not in candidates:
            candidates.append(value)

    if not _looks_like_eco_id(name):
        # Last, so an item the exact name finds is never answered as its stem.
        _add(_item_stem(name))
        return candidates

    from .crafting import prettify_eco_name

    _add(prettify_eco_name(name))

    # The recipe graph's own display name covers ids the heuristic cannot,
    # where the pretty form still is not what the thing is called.
    try:
        from .recipes import load_recipe_index

        index = load_recipe_index()
        for recipe in index.recipes:
            if recipe.product.item == name:
                _add(recipe.display_name)
                break
    except Exception:
        pass
    return candidates


def _stem_notice(name: str, stem: str, description: str) -> str:
    """Say in the card text that this is the stem's entry, not the item's own (COI-6397).

    `resolved_from` is a field a reply can leave out, and the description is what
    gets quoted, so the substitution rides on the text.
    """
    return f"No entry for {name}. This is the entry for {stem}, what it comes from. {description}"


async def build_ecopedia_card(
    name: str, category: str | None = None, *, include_image: bool = True
) -> EcopediaCard:
    """Resolve `name` to a card, retrying canonical Eco ids as common names.

    Delegates to :func:`_build_ecopedia_card_exact` for each candidate spelling
    and returns the first hit, so `SteelAxeItem` resolves the same way
    `Steel Axe` does (#262).
    """
    candidates = eco_name_candidates(name.strip())
    stem = _item_stem(name.strip())
    card: EcopediaCard | None = None
    for candidate in candidates:
        card = await _build_ecopedia_card_exact(candidate, category, include_image=include_image)
        if not card.not_found:
            if candidate != name:
                # Answer under the id the caller asked about, and say how it
                # was resolved rather than silently swapping the name.
                card.name = name
                card.resolved_from = candidate
                if candidate == stem:
                    card.description = _stem_notice(name, candidate, card.description)
            return card
    if card is not None and len(candidates) > 1:
        card.name = name
        card.tried_names = candidates
    return card or EcopediaCard(name=name, category=category, title=name, not_found=True)


async def _build_ecopedia_card_exact(
    name: str, category: str | None = None, *, include_image: bool = True
) -> EcopediaCard:
    """Look one exact name up. Returns `not_found=True` on total miss.

    Shape of the flow matches the spec in #15:
      - category given -> SPARQL first, Wikipedia as fallback for description
      - no category -> Wikipedia first (cheap), SPARQL only if disambiguation

    ``include_image`` controls whether the Wikimedia image is downloaded and
    inlined as a base64 ``data:`` URI. The web surfaces want it; MCP callers do
    not, because the inlined bytes dwarf the text and blow the response cap
    (#230). ``image_url`` is set either way.
    """
    name = name.strip()
    if not name:
        return EcopediaCard(name="", category=category, not_found=True)

    if category and category not in SUPPORTED_CATEGORIES:
        return EcopediaCard(
            name=name,
            category=category,
            title=name,
            description=(
                f"Unsupported category '{category}'. "
                f"Try one of: {', '.join(sorted(SUPPORTED_CATEGORIES))}."
            ),
            not_found=True,
        )

    async with httpx.AsyncClient() as client:
        card: EcopediaCard | None = None
        sparql_binding: dict[str, Any] | None = None

        if category:
            sparql_binding = await _fetch_sparql(client, name, category)
            if sparql_binding:
                card = _build_card_from_sparql(name, category, sparql_binding)

        if card is None or not card.description:
            wiki = await _fetch_wikipedia_summary(client, name)
            if wiki:
                wiki_card = _build_card_from_wikipedia(name, wiki, category)
                if card is None:
                    # No SPARQL result — if Wikipedia returned a disambiguation
                    # page and we don't have a category, fall through to SPARQL
                    # with each supported category until something hits.
                    if wiki_card.not_found and not category:
                        for cat in ("material", "mineral", "food", "plant", "animal"):
                            binding = await _fetch_sparql(client, name, cat)
                            if binding:
                                card = _build_card_from_sparql(name, cat, binding)
                                sparql_binding = binding
                                break
                    if card is None:
                        card = wiki_card
                else:
                    if wiki_card.description:
                        card.description = wiki_card.description
                    if not card.source_url:
                        card.source_url = wiki_card.source_url

        if card is None:
            return EcopediaCard(name=name, category=category, title=name, not_found=True)

        image_url: str | None = None
        if sparql_binding:
            image_url = _extract_sparql_value(sparql_binding, "image")
        if not image_url:
            wiki_cached = _cache_get(f"wiki::{name.lower()}")
            if isinstance(wiki_cached, dict) and wiki_cached:
                thumb = wiki_cached.get("thumbnail") or {}
                if isinstance(thumb, dict):
                    image_url = thumb.get("source")
        if image_url:
            card.image_url = image_url
            # Attribution for an image we did return. Wikimedia's summary endpoint carries no
            # licence string, so the file URL is the honest credit: a link beats a null next to a
            # rendered image.
            if not card.image_credit:
                card.image_credit = image_url
            if include_image:
                card.image_data_uri = await _inline_image(client, image_url)

        if not card.facts:
            if card.category is None:
                card.facts_note = (
                    "No category was supplied, so no category-specific facts were looked up. "
                    f"Pass one of: {', '.join(sorted(SUPPORTED_CATEGORIES))}."
                )
            else:
                card.facts_note = (
                    f"Wikidata returned no {card.category} facts for {card.name!r} "
                    f"(looked for: "
                    f"{', '.join(label for label, _ in CATEGORY_FACTS.get(card.category, []))}"
                    "). The description above comes from Wikipedia, which carries prose "
                    "rather than structured claims."
                )

        return card
