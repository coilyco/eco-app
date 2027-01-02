"""Recipe definitions — the bill-of-materials layer eco-app was missing.

eco-app has the *market* half of the economy (`market.py`, `trades.py`,
`logistics.py`, `stores.py`) and a production-event leaderboard
(`crafting.py`), but no **recipe definitions**: no ingredients-in / product-out,
no station, no required skill, no labor/calorie cost. This module fills that gap
(keystone of the recipe/pricing roadmap on eco-app#98), so every recipe-shaped
surface — the recipes page (B), the cost engine (C), value-per-profession (D),
the pricing page (E) — has a bill-of-materials to read.

Source: **Eco Gnome** (MIT) is itself a recipe exporter, so we ingest its output
rather than build a bespoke Eco `RecipeManager` dumper (eco-app#40, #98). The
vendored `data/eco_gnome_data.json` is the vanilla recipe graph bundled by
`eco-gnome-website` (`ecocraft/eco_gnome_data.json`, MIT), pinned from
`master@28113f2` (2026-07-04): 1,453 recipes / 1,526 items / 43 skills /
142 tags. It is vendored (not fetched live) for reproducible builds and
no-build-time-networking, per the eco-app#105 probe finding. The bundled copy is
trimmed to `en-US` `LocalizedName` only — every other key is left intact, so the
file stays **schema-identical** to what the DataExporter mod emits. When the
self-host + DataExporter path lands (ward#585 / eco-ops#30) the modded export
drops in over this seed with no parser rework: `build_recipe_index` reads the
same shape either way.

Unlike `crafting.py` / `trades.py`, the source here is a **static bundled file**,
not a per-server remote CSV, so the cache is an in-process memo keyed on the
resolved file path (mirroring the shape of those modules — a `RecipeIndex`
dataclass with `to_dict` — without their SQLite/per-server-key machinery, which
would be dead weight against immutable local data).

DTO (eco-app#98):
    Recipe {
        name, displayName, product, ingredients[], byproducts[], station,
        skill{name, level}, laborCost, craftMinutes, tableTierRequired, variants
    }
plus a RecipeIndex { recipes[], byProduct, bySkill, byStation, skills[], tags,
counts, version, source, fetchedAtISO, warnings }.
"""

from __future__ import annotations

import difflib
import gzip
import json
import logging
import os
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from importlib.resources import files
from pathlib import Path
from typing import Any

from .crafting import prettify_eco_name
from .mods import MODS_DIR_ENV

# Where the vendored graph came from, surfaced on the index so a consumer (and a
# human reading /preview/recipes.json) can tell vanilla-seed from modded-export.
# Which tier produced a recipe graph. A pricing surface has to be able to say
# whether its numbers came from the running server or from the vanilla seed;
# presenting one as the other is the failure #179 exists to prevent.
SOURCE_KIND_MODDED_EXPORT = "modded-export"
SOURCE_KIND_AUTOGEN = "autogen"
SOURCE_KIND_VANILLA_SEED = "vanilla-seed"

# Read-only path to a DataExporter-shaped modded recipe export, supplied by the operator. Absent by
# default: deploys without it serve the vanilla seed, labelled as such.
MODDED_EXPORT_ENV = "ECO_MODDED_RECIPE_EXPORT"

# Written by the host beside the export: the server's process start as an ISO-8601 UTC time.
SERVER_START_STAMP = "server-started-at"
# Eco compiles UserCode about 20 s after the process starts (kserv boot log, 12-26), so a change
# inside this window after the stamp is still loaded.
SERVER_COMPILE_GRACE_S = 120.0

# Shown to players when the modded export is refused. Names no env var, path or age (COI-5743).
VANILLA_FALLBACK_NOTE = (
    "These are the base game's recipes, not this server's modded set, "
    "so recipes and prices here may differ from what you see in game."
)

# An export older than this is treated as stale and refused, because a modded
# graph that no longer matches the server is worse than an honest vanilla
# fallback — it is wrong *and* it claims to be server-specific.
# DataExporter layouts the parser has been run against: EcoGnomeMod 1.4.0 writes 3, 1.6.1 writes 5.
# A real v5 export parsed to the same 1,913 recipes as v3.
MODDED_EXPORT_CHECKED_VERSIONS = frozenset({3, 5})

MODDED_EXPORT_MAX_AGE_DAYS = float(os.environ.get("ECO_MODDED_RECIPE_MAX_AGE_DAYS", "14"))

GNOME_DATA_SOURCE = (
    "eco-gnome-website ecocraft/eco_gnome_data.json "
    "(MIT, master@28113f2, 2026-07-04, en-US-trimmed)"
)

_DATA_FILENAME = "eco_gnome_data.json"
# The AutoGen-derived graph from scripts/autogen_refresh.py, already in `RecipeIndex.to_dict` shape
# so it rehydrates rather than re-parses. Stored gzipped: 1.6 MB of generated data would bury every
# grep and diff.
_AUTOGEN_DATA_FILENAME = "eco_autogen_data.json.gz"


# ---------- DTO ----------


@dataclass
class RecipeComponent:
    """One ingredient / product / byproduct entry.

    `item` is the Eco id (`ShaleItem`) or a tag name (`Wood`); `is_tag` says
    which. Ingredients reference tags when any item carrying the tag will do —
    the cost engine (eco-app#98 C) resolves those via `RecipeIndex.tags`.
    """

    item: str
    quantity: float
    is_tag: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "item": self.item,
            "displayName": prettify_eco_name(self.item) if not self.is_tag else self.item,
            "quantity": self.quantity,
            "isTag": self.is_tag,
        }


@dataclass
class Recipe:
    """A single bill-of-materials, JSON-serializable via `to_dict`."""

    name: str
    display_name: str
    product: RecipeComponent
    ingredients: list[RecipeComponent] = field(default_factory=list)
    byproducts: list[RecipeComponent] = field(default_factory=list)
    station: str = ""
    skill_name: str | None = None
    skill_level: int = 0
    labor_cost: float = 0.0
    craft_minutes: float = 0.0
    # Eco Gnome's export carries no explicit crafting-table upgrade tier, so this is null until the
    # cost engine derives it.
    table_tier_required: int | None = None
    variants: list[str] = field(default_factory=list)
    family: str = ""
    is_default: bool = False
    is_blueprint: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "displayName": self.display_name,
            "product": self.product.to_dict(),
            "ingredients": [c.to_dict() for c in self.ingredients],
            "byproducts": [c.to_dict() for c in self.byproducts],
            "station": self.station,
            "stationDisplayName": prettify_eco_name(self.station),
            "skill": (
                {"name": self.skill_name, "level": self.skill_level} if self.skill_name else None
            ),
            "laborCost": self.labor_cost,
            "craftMinutes": self.craft_minutes,
            "tableTierRequired": self.table_tier_required,
            "variants": list(self.variants),
            "family": self.family,
            "isDefault": self.is_default,
            "isBlueprint": self.is_blueprint,
        }


@dataclass
class RecipeIndex:
    """The whole recipe graph plus lookup maps, JSON-serializable."""

    fetched_at_iso: str
    source: str
    # Which tier answered, so a pricing response never presents vanilla numbers as server-specific.
    # One of SOURCE_KIND_*.
    source_kind: str = SOURCE_KIND_VANILLA_SEED
    exported_at_iso: str | None = None
    # Where exported_at_iso came from: "ExportedAt" in the file, or "file-mtime" when the exporter
    # stamped nothing (EcoGnomeMod 1.6.1 never does, COI-5716).
    exported_at_basis: str | None = None
    version: int = 0
    recipes: list[Recipe] = field(default_factory=list)
    by_product: dict[str, list[str]] = field(default_factory=dict)
    by_skill: dict[str, list[str]] = field(default_factory=dict)
    by_station: dict[str, list[str]] = field(default_factory=dict)
    skills: list[dict[str, Any]] = field(default_factory=list)
    tags: dict[str, list[str]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        return {
            "recipes": len(self.recipes),
            "skills": len(self.skills),
            "tags": len(self.tags),
            "products": len(self.by_product),
            "stations": len(self.by_station),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "fetchedAtISO": self.fetched_at_iso,
            "source": self.source,
            "sourceKind": self.source_kind,
            "exportedAtISO": self.exported_at_iso,
            "exportedAtBasis": self.exported_at_basis,
            # The single boolean a pricing consumer needs: is this the running server's own recipe
            # graph?
            "serverSpecific": self.source_kind == SOURCE_KIND_MODDED_EXPORT,
            "version": self.version,
            "counts": self.counts(),
            "recipes": [r.to_dict() for r in self.recipes],
            "byProduct": {k: list(v) for k, v in self.by_product.items()},
            "bySkill": {k: list(v) for k, v in self.by_skill.items()},
            "byStation": {k: list(v) for k, v in self.by_station.items()},
            "skills": list(self.skills),
            "tags": {k: list(v) for k, v in self.tags.items()},
            "warnings": list(self.warnings),
        }


# ---------- parsing ----------


def _base_value(node: Any) -> float:
    """Eco Gnome wraps every quantity as `{BaseValue, Modifiers[]}`.

    We take the un-modified `BaseValue` — the base recipe. Skill/talent/module
    modifiers that shrink labor or ingredient counts are a per-player concern the
    cost engine (eco-app#98 C) will apply on top; the seed is deliberately the
    baseline. Bare numbers (or a missing node) degrade to a float / 0.0.
    """
    if isinstance(node, dict):
        try:
            return float(node.get("BaseValue", 0.0) or 0.0)
        except (TypeError, ValueError):
            return 0.0
    try:
        return float(node or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _en_name(node: Any, fallback: str) -> str:
    """Prefer Eco Gnome's real `en-US` display name over the PascalCase id.

    The export ships human names ("Ashlar Shale") that beat the
    `prettify_eco_name` heuristic; fall back to it when a locale row is blank or
    absent (some modded exports drop `LocalizedName`).
    """
    if isinstance(node, dict):
        ln = node.get("LocalizedName")
        if isinstance(ln, dict):
            en = (ln.get("en-US") or "").strip()
            if en:
                return en
    return prettify_eco_name(fallback)


def build_recipe_index(
    raw: dict[str, Any],
    *,
    source: str = GNOME_DATA_SOURCE,
    source_kind: str = SOURCE_KIND_VANILLA_SEED,
    exported_at_iso: str | None = None,
    exported_at_basis: str | None = None,
) -> RecipeIndex:
    """Fold a parsed Eco Gnome export into a `RecipeIndex`.

    Pure function (no I/O) so tests hand in a minimal dict. Handles the vanilla
    seed and a modded DataExporter dump identically — both carry
    `{Version, Skills[], Items[], Tags[], Recipes[]}`.
    """
    index = RecipeIndex(
        fetched_at_iso=datetime.now(UTC).isoformat(),
        source=source,
        source_kind=source_kind,
        exported_at_iso=exported_at_iso,
        exported_at_basis=exported_at_basis,
    )
    index.version = int(raw.get("Version", 0) or 0)

    tags_raw = raw.get("Tags") or []
    tag_names: set[str] = set()
    for t in tags_raw:
        name = t.get("Name")
        if not name:
            continue
        tag_names.add(name)
        index.tags[name] = list(t.get("AssociatedItems") or [])

    for s in raw.get("Skills") or []:
        name = s.get("Name")
        if not name:
            continue
        talents = []
        for talent in s.get("Talents") or []:
            talent_name = talent.get("Name")
            if not talent_name:
                continue
            description = talent.get("LocalizedDescription") or {}
            talents.append(
                {
                    "name": talent_name,
                    "displayName": _en_name(talent, talent_name),
                    "description": (description.get("en-US") or "").strip(),
                    "level": int(talent.get("Level", 0) or 0),
                    "maxLevel": int(talent.get("MaxLevel", 0) or 0),
                }
            )
        talents.sort(key=lambda d: (d["level"], d["displayName"]))
        index.skills.append(
            {
                "name": name,
                "displayName": _en_name(s, name),
                "profession": s.get("Profession") or None,
                "maxLevel": int(s.get("MaxLevel", 0) or 0),
                "talents": talents,
            }
        )
    index.skills.sort(key=lambda d: d["displayName"])

    def _component(entry: dict[str, Any]) -> RecipeComponent:
        item = entry.get("ItemOrTag", "") or ""
        return RecipeComponent(
            item=item,
            quantity=_base_value(entry.get("Quantity")),
            is_tag=item in tag_names,
        )

    recipes_raw = raw.get("Recipes") or []
    by_family: dict[str, list[str]] = defaultdict(list)
    for r in recipes_raw:
        fam = r.get("FamilyName") or r.get("Name") or ""
        if r.get("Name"):
            by_family[fam].append(r["Name"])

    for r in recipes_raw:
        name = r.get("Name")
        products = r.get("Products") or []
        if not name or not products:
            index.warnings.append(
                f"skipped recipe with no {'name' if not name else 'products'}: {name or '?'}"
            )
            continue
        product = _component(products[0])
        byproducts = [_component(p) for p in products[1:]]
        ingredients = [_component(i) for i in (r.get("Ingredients") or [])]
        fam = r.get("FamilyName") or name
        variants = [n for n in by_family.get(fam, []) if n != name]
        skill = r.get("RequiredSkill") or None

        recipe = Recipe(
            name=name,
            display_name=_en_name(r, name),
            product=product,
            ingredients=ingredients,
            byproducts=byproducts,
            station=r.get("CraftingTable", "") or "",
            skill_name=skill,
            skill_level=int(r.get("RequiredSkillLevel", 0) or 0),
            labor_cost=_base_value(r.get("Labor")),
            craft_minutes=_base_value(r.get("CraftMinutes")),
            variants=variants,
            family=fam,
            is_default=bool(r.get("IsDefault", False)),
            is_blueprint=bool(r.get("IsBlueprint", False)),
        )
        index.recipes.append(recipe)
        index.by_product.setdefault(product.item, []).append(name)
        if recipe.station:
            index.by_station.setdefault(recipe.station, []).append(name)
        if skill:
            index.by_skill.setdefault(skill, []).append(name)

    index.recipes.sort(key=lambda r: r.display_name)
    return index


# ---------- data loading ----------


def _bundled_data_path(filename: str = _DATA_FILENAME) -> Path | None:
    """Resolve a vendored graph, wheel-installed or source-checkout.

    Installed wheels carry it as package data under ``eco_mcp_app/data/`` (see
    ``force-include`` in pyproject.toml). Editable/source checkouts keep it at
    repo-root ``data/`` — the force-include isn't applied then, so we walk up
    from ``__file__``. Mirrors ``ecoregion._load_ecoregions_bundled``.
    """
    try:
        packaged = files("eco_mcp_app").joinpath("data", filename)
        if packaged.is_file():
            return Path(str(packaged))
    except (FileNotFoundError, ModuleNotFoundError):
        pass
    here = Path(__file__).resolve().parent
    for parent in (here.parent.parent, here.parent, here):
        candidate = parent / "data" / filename
        if candidate.exists():
            return candidate
    return None


def index_from_serialized(raw: dict[str, Any]) -> RecipeIndex:
    """Rebuild a `RecipeIndex` from its own `to_dict` output.

    The AutoGen graph (eco-app#242) is parsed out of C# by a maintenance script
    and vendored already in DTO shape, so loading it is a rehydrate rather than
    a second parse — unlike the Eco Gnome export, which needs `build_recipe_index`
    to translate a foreign schema.
    """

    def component(node: dict[str, Any]) -> RecipeComponent:
        return RecipeComponent(
            item=str(node.get("item", "")),
            quantity=float(node.get("quantity", 0.0) or 0.0),
            is_tag=bool(node.get("isTag", False)),
        )

    recipes: list[Recipe] = []
    for node in raw.get("recipes", []):
        skill = node.get("skill") or {}
        recipes.append(
            Recipe(
                name=str(node.get("name", "")),
                display_name=str(node.get("displayName", "")),
                product=component(node.get("product") or {}),
                ingredients=[component(c) for c in node.get("ingredients", [])],
                byproducts=[component(c) for c in node.get("byproducts", [])],
                station=str(node.get("station", "")),
                skill_name=skill.get("name"),
                skill_level=int(skill.get("level", 0) or 0),
                labor_cost=float(node.get("laborCost", 0.0) or 0.0),
                craft_minutes=float(node.get("craftMinutes", 0.0) or 0.0),
                table_tier_required=node.get("tableTierRequired"),
                variants=list(node.get("variants", [])),
                family=str(node.get("family", "")),
                is_default=bool(node.get("isDefault", False)),
                is_blueprint=bool(node.get("isBlueprint", False)),
            )
        )

    return RecipeIndex(
        fetched_at_iso=str(raw.get("fetchedAtISO", "")),
        source=str(raw.get("source", "")),
        source_kind=str(raw.get("sourceKind", SOURCE_KIND_VANILLA_SEED)),
        exported_at_iso=raw.get("exportedAtISO"),
        version=int(raw.get("version", 0) or 0),
        recipes=recipes,
        by_product={k: list(v) for k, v in (raw.get("byProduct") or {}).items()},
        by_skill={k: list(v) for k, v in (raw.get("bySkill") or {}).items()},
        by_station={k: list(v) for k, v in (raw.get("byStation") or {}).items()},
        skills=list(raw.get("skills", [])),
        tags={k: list(v) for k, v in (raw.get("tags") or {}).items()},
        warnings=list(raw.get("warnings", [])),
    )


_INDEX_CACHE: dict[str, RecipeIndex] = {}

logger = logging.getLogger(__name__)
# (reason with its numbers stripped, monotonic time logged), so a refusal is logged once per kind
# per 10 minutes rather than on every recipe call.
_LAST_REFUSAL_LOG: list[tuple[str, float]] = []


def _log_refusal(reason: str) -> None:
    kind = re.sub(r"[0-9.:+T-]+", "#", reason)
    now = time.monotonic()
    if _LAST_REFUSAL_LOG:
        last_kind, last_at = _LAST_REFUSAL_LOG[0]
        if last_kind == kind and now - last_at < 600:
            return
    _LAST_REFUSAL_LOG[:] = [(kind, now)]
    logger.warning("modded recipe export refused, serving the fallback graph: %s", reason)


@dataclass(frozen=True)
class _ModdedParse:
    """One parse of the modded export file. See `_MODDED_CACHE`."""

    early_refusal: str | None
    exported_at_iso: str | None = None
    index: RecipeIndex | None = None
    late_refusal: str | None = None


# The parsed modded export, keyed on path, mtime and size, so an unchanged file is parsed once.
# Freshness is judged on every call, since it depends on the clock and not the file.
_MODDED_CACHE: dict[tuple[str, int, int], _ModdedParse] = {}


def _parse_modded_export(configured: str, path: Path, mtime_ns: int) -> tuple[_ModdedParse, bool]:
    """Parse the export once. The flag says whether the result may be cached.

    A read failure is not cached: a permission fix changes neither mtime nor size.
    Refusals run in the order a reader meets them: unreadable, not JSON, wrong shape
    (early), then, after the freshness check, unparseable or too few recipes (late).
    """
    try:
        raw_text = path.read_text()
    except OSError as e:
        reason = f"{MODDED_EXPORT_ENV}={configured} could not be read ({type(e).__name__})"
        return _ModdedParse(early_refusal=reason), False

    try:
        raw = json.loads(raw_text)
    except ValueError as e:
        reason = f"{MODDED_EXPORT_ENV}={configured} is not valid JSON ({type(e).__name__})"
        return _ModdedParse(early_refusal=reason), True

    if not isinstance(raw, dict) or not raw.get("Recipes"):
        reason = (
            f"{MODDED_EXPORT_ENV}={configured} is not a DataExporter-shaped export (no Recipes[])"
        )
        return _ModdedParse(early_refusal=reason), True

    exported_at = raw.get("ExportedAt") or raw.get("exportedAt")
    if exported_at:
        exported_at_iso, basis, when = str(exported_at), "ExportedAt", str(exported_at)
    else:
        # An undated export used to be trusted forever. The file's mtime is the best generation
        # time left, so it is judged like a stamp and labelled as what it is.
        exported_at_iso = datetime.fromtimestamp(mtime_ns / 1e9, UTC).isoformat()
        basis, when = "file-mtime", f"{exported_at_iso} by file mtime, no ExportedAt in the file"

    server = raw.get("ServerName") or raw.get("serverName") or "unknown server"
    version = raw.get("Version", 0)
    source = f"DataExporter modded export from {server} (version {version}, exported {when})"
    try:
        index = build_recipe_index(
            raw,
            source=source,
            source_kind=SOURCE_KIND_MODDED_EXPORT,
            exported_at_iso=exported_at_iso,
            exported_at_basis=basis,
        )
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        reason = f"{MODDED_EXPORT_ENV}={configured} could not be parsed ({type(e).__name__}: {e})"
        return _ModdedParse(None, exported_at_iso, late_refusal=reason), True
    # A layout change that renames keys parses without raising and yields few or no recipes, so
    # count output against input rather than serve an empty graph as server-specific.
    if len(index.recipes) * 2 < len(raw["Recipes"]):
        reason = (
            f"{MODDED_EXPORT_ENV}={configured} parsed only {len(index.recipes)} of "
            f"{len(raw['Recipes'])} recipes (Version {version}), so its layout may have changed"
        )
        return _ModdedParse(None, exported_at_iso, late_refusal=reason), True
    _backfill_garbage(index)
    if version not in MODDED_EXPORT_CHECKED_VERSIONS:
        checked = sorted(MODDED_EXPORT_CHECKED_VERSIONS)
        index.warnings.append(
            f"Export Version {version} has not been checked against this parser "
            f"(checked: {checked}). It parsed, so verify the recipes."
        )
    return _ModdedParse(None, exported_at_iso, index=index), True


def _recipe_key(name: str) -> str:
    """AutoGen names a family `IronBar`, and the export names the same recipe `IronBarRecipe`."""
    return name.removesuffix("Recipe")


def _backfill_garbage(index: RecipeIndex) -> None:
    """Add each recipe's GarbageOutput, which the Eco Gnome export has no field for (COI-6489).

    The export lists every CraftingElement product, so an output the vendored AutoGen recipe has and
    the export's recipe lacks, as neither a product nor an ingredient, is that recipe's garbage.
    Only recipes that share a name with a base-game one get it. A mod's own GarbageOutput stays
    invisible until the exporter carries it.
    """
    autogen = _autogen_index()
    if autogen is None:
        index.warnings.append(
            f"garbage byproducts are missing: {_AUTOGEN_DATA_FILENAME} could not be read"
        )
        return
    vanilla = {_recipe_key(r.name): r for r in autogen.recipes}
    for recipe in index.recipes:
        base = vanilla.get(_recipe_key(recipe.name))
        if base is None:
            continue
        present = {recipe.product.item}
        present.update(c.item for c in recipe.byproducts)
        present.update(c.item for c in recipe.ingredients)
        recipe.byproducts.extend(
            RecipeComponent(item=c.item, quantity=c.quantity, is_tag=c.is_tag)
            for c in base.byproducts
            if c.item not in present
        )


def _autogen_index() -> RecipeIndex | None:
    """The vendored AutoGen graph, cached, or None when the bundle is missing or unreadable."""
    path = _bundled_data_path(_AUTOGEN_DATA_FILENAME)
    if path is None:
        return None
    key = str(path)
    if key not in _INDEX_CACHE:
        try:
            index = index_from_serialized(
                json.loads(gzip.decompress(path.read_bytes()).decode("utf-8"))
            )
        except (OSError, ValueError, gzip.BadGzipFile):
            return None
        index.source_kind = SOURCE_KIND_AUTOGEN
        _INDEX_CACHE[key] = index
    return _INDEX_CACHE[key]


def _load_modded_export() -> tuple[RecipeIndex | None, str | None]:
    """Load the operator-supplied modded recipe export, if there is a good one.

    Returns ``(index, refusal_reason)``. Exactly one is set. Every refusal
    reason is surfaced as a warning on whichever tier does answer, so the
    fallback is never silent — a pricing surface showing vanilla numbers while
    a modded server is running is the failure this guards (#179).

    Read-only by contract: this opens one file the operator names and writes
    nothing. It never touches game state, player state, store state, or pricing
    configuration.
    """
    configured = (os.environ.get(MODDED_EXPORT_ENV) or "").strip()
    if not configured:
        return None, None

    path = Path(configured)
    try:
        stat = path.stat()
    except OSError as e:
        return None, f"{MODDED_EXPORT_ENV}={configured} could not be read ({type(e).__name__})"
    key = (str(path), stat.st_mtime_ns, stat.st_size)
    parsed = _MODDED_CACHE.get(key)
    if parsed is None:
        parsed, cacheable = _parse_modded_export(configured, path, stat.st_mtime_ns)
        if cacheable:
            _MODDED_CACHE.clear()
            _MODDED_CACHE[key] = parsed
    if parsed.early_refusal:
        return None, parsed.early_refusal
    stale = _export_staleness(parsed.exported_at_iso) or _mods_changed_since(
        parsed.exported_at_iso, path.parent
    )
    if stale is not None:
        return None, f"{MODDED_EXPORT_ENV}={configured} {stale}"
    return parsed.index, parsed.late_refusal


# Newest change under the mods tree, as (computed_at_monotonic, ctime). One walk a minute at most.
_MODS_CHANGED_CACHE: dict[tuple[str, float | None], tuple[float, float | None]] = {}
_MODS_WALK_CAP = 50_000


def _newest_mod_change(root: str, loaded_by: float | None = None) -> float | None:
    """Newest ctime under the mods tree, or None when it cannot be read.

    ctime, not mtime: an install by unzip or `rsync -a` keeps the source mtimes, which can predate
    the export, but nothing can backdate the ctime the install itself sets. With `loaded_by`, a
    change after that instant is skipped: it is on disk but the server has not compiled it yet.
    """
    now = time.monotonic()
    cache_key = (root, loaded_by)
    cached = _MODS_CHANGED_CACHE.get(cache_key)
    if cached is not None and now - cached[0] < 60:
        return cached[1]
    newest: float | None = None
    seen = 0
    stack = [root]
    try:
        while stack and seen < _MODS_WALK_CAP:
            with os.scandir(stack.pop()) as entries:
                for entry in entries:
                    seen += 1
                    st = entry.stat(follow_symlinks=False)
                    if loaded_by is None or st.st_ctime <= loaded_by:
                        newest = st.st_ctime if newest is None else max(newest, st.st_ctime)
                    if entry.is_dir(follow_symlinks=False):
                        stack.append(entry.path)
    except OSError:
        newest = None
    _MODS_CHANGED_CACHE[cache_key] = (now, newest)
    return newest


def _server_loaded_by(export_dir: Path) -> float | None:
    """When the running server compiled its mods, from the stamp the host writes beside the export.

    Eco compiles UserCode once, shortly after the process starts, so a file changed later waits
    for the next restart. None when the stamp is absent or unreadable, which keeps the older rule
    that any change on disk after the export makes it stale.
    """
    try:
        text = (export_dir / SERVER_START_STAMP).read_text().strip()
        started = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (OSError, ValueError):
        return None
    if started.tzinfo is None:
        started = started.replace(tzinfo=UTC)
    return started.timestamp() + SERVER_COMPILE_GRACE_S


def _mods_changed_since(exported_at_iso: str | None, export_dir: Path | None = None) -> str | None:
    """Say the export predates the installed mods, or None when it does not or nobody can tell.

    Needs the mods tree mounted at ECO_MODS_DIR (COI-764). Unmounted, only the age bound applies.
    With a server-start stamp beside the export, only changes the server has loaded count, because
    a hand-staged file that waits for the next restart does not change what the export describes.
    """
    root = (os.environ.get(MODS_DIR_ENV) or "").strip()
    if not root or not exported_at_iso:
        return None
    loaded_by = _server_loaded_by(export_dir) if export_dir is not None else None
    newest = _newest_mod_change(root, loaded_by)
    if newest is None:
        return None
    try:
        exported = datetime.fromisoformat(exported_at_iso.replace("Z", "+00:00"))
    except ValueError:
        return None
    if exported.tzinfo is None:
        exported = exported.replace(tzinfo=UTC)
    changed = datetime.fromtimestamp(newest, UTC)
    if changed <= exported:
        return None
    return (
        f"was exported at {exported.isoformat()}, before the installed mods last changed "
        f"({changed.isoformat()}), so the server's recipes may have moved since"
    )


def _export_staleness(exported_at_iso: str | None) -> str | None:
    """Describe why an export is too old to trust, or None when it is fine."""
    if not exported_at_iso:
        return None
    try:
        exported = datetime.fromisoformat(exported_at_iso.replace("Z", "+00:00"))
    except ValueError:
        return f"has an unparseable ExportedAt ({exported_at_iso!r})"
    if exported.tzinfo is None:
        exported = exported.replace(tzinfo=UTC)
    age_days = (datetime.now(UTC) - exported).total_seconds() / 86400.0
    if age_days > MODDED_EXPORT_MAX_AGE_DAYS:
        return (
            f"was exported {age_days:.1f} days ago, past the "
            f"{MODDED_EXPORT_MAX_AGE_DAYS:.0f}-day freshness bound"
        )
    return None


def load_recipe_index() -> RecipeIndex:
    """Load the vendored recipe graph into a cached `RecipeIndex`.

    Prefers the AutoGen-derived graph (eco-app#242): it is parsed from the
    dedicated server Eco itself ships, so it carries a crafting station and a
    real craft time for every recipe, which the Eco Gnome export does not. The
    Gnome seed stays as the fallback so a checkout without a refreshed AutoGen
    file — or a future Eco layout change that breaks the parse — still serves
    recipes instead of nothing.

    A missing/corrupt bundle yields an empty index carrying a warning rather
    than raising, so the SPA renders "no recipe data" instead of a 500 — the
    same graceful-empty posture the crafting atlas takes.
    """
    # Tier 1: the running server's own recipe graph, when the operator has supplied one. Refused for
    # any reason -> fall through, but the reason travels with whichever tier answers.
    modded_index, modded_refusal = _load_modded_export()
    if modded_index is not None:
        return modded_index
    if modded_refusal:
        _log_refusal(modded_refusal)

    def _with_fallback_note(index: RecipeIndex) -> RecipeIndex:
        """Say this is not the modded graph, on a copy so the cached index never accumulates.

        The page and /preview/recipes.json are public, so the note carries nothing an operator
        configured. The reason, with its env var and path, stays in `_log_refusal`.
        """
        if not modded_refusal:
            return index
        return replace(index, warnings=[*index.warnings, VANILLA_FALLBACK_NOTE])

    autogen_failure: str | None = None
    if (autogen_path := _bundled_data_path(_AUTOGEN_DATA_FILENAME)) is not None:
        key = str(autogen_path)
        if key in _INDEX_CACHE:
            return _with_fallback_note(_INDEX_CACHE[key])
        try:
            index = index_from_serialized(
                json.loads(gzip.decompress(autogen_path.read_bytes()).decode("utf-8"))
            )
        except (OSError, ValueError, gzip.BadGzipFile) as e:
            autogen_failure = f"{type(e).__name__}: {e}"
        else:
            index.source_kind = SOURCE_KIND_AUTOGEN
            _INDEX_CACHE[key] = index
            return _with_fallback_note(index)

    path = _bundled_data_path()
    key = str(path) if path else ""
    if key and key in _INDEX_CACHE:
        return _with_fallback_note(_INDEX_CACHE[key])

    if path is None:
        empty = RecipeIndex(fetched_at_iso=datetime.now(UTC).isoformat(), source=GNOME_DATA_SOURCE)
        empty.warnings.append(f"{_DATA_FILENAME} not found (bundled recipe graph missing)")
        return _with_fallback_note(empty)

    try:
        raw = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        empty = RecipeIndex(fetched_at_iso=datetime.now(UTC).isoformat(), source=GNOME_DATA_SOURCE)
        empty.warnings.append(f"failed to read {_DATA_FILENAME}: {type(e).__name__}: {e}")
        return _with_fallback_note(empty)

    index = build_recipe_index(raw)
    if autogen_failure is not None:
        index.warnings.append(
            f"fell back to the Eco Gnome seed: {_AUTOGEN_DATA_FILENAME} {autogen_failure}"
        )
    _INDEX_CACHE[key] = index
    return _with_fallback_note(index)


def _clear_cache() -> None:
    """Drop the memoized indexes (test hook)."""
    _INDEX_CACHE.clear()
    _MODDED_CACHE.clear()
    _MODS_CHANGED_CACHE.clear()
    global _SEED_TAGS
    _SEED_TAGS = None
    global _ITEM_CALORIES, _MOD_CALORIES
    _ITEM_CALORIES = None
    _MOD_CALORIES = None
    _LAST_REFUSAL_LOG.clear()


def _norm_key(value: str) -> str:
    """Collapse an id or display name to a comparable key.

    `SmeltingSkill`, `Smelting` and `smelting` all fold together, so a caller
    who read a display name off a recipe and reached for it as a filter
    matches the same rows as one who passed the raw id (#255).
    """
    text = (value or "").strip().lower()
    for suffix in ("skill", "item", "recipe"):
        if len(text) > len(suffix) and text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    return "".join(ch for ch in text if ch.isalnum())


_SEED_TAGS: dict[str, list[str]] | None = None


def _seed_tags() -> dict[str, list[str]]:
    """The vanilla seed's tags. The AutoGen graph keeps only tags a recipe names, so
    `Food` (every edible item) exists only here when no modded export is loaded."""
    global _SEED_TAGS
    if _SEED_TAGS is None:
        path = _bundled_data_path()
        try:
            raw = json.loads(path.read_text()) if path else {}
        except (OSError, ValueError):
            raw = {}
        _SEED_TAGS = {
            t["Name"]: list(t.get("AssociatedItems") or [])
            for t in raw.get("Tags") or []
            if t.get("Name")
        }
    return _SEED_TAGS


# Pre-14 tags the seed still carries, listing the retired `<Tier>UpgradeLvl1-4Item` modules. The
# 14.x graph replaces them with BasicModule, AdvancedModule and ModernModule, so they never fill in.
_RETIRED_SEED_TAGS = frozenset({"BasicUpgrade", "AdvancedUpgrade", "ModernUpgrade"})


def known_tags(index: RecipeIndex | None = None) -> dict[str, list[str]]:
    """Every tag with its members: the loaded graph's, then seed tags the graph lacks (COI-6393).

    A tag the graph declares keeps only the graph's members, so the pre-14 seed never adds stale
    items to it. The seed fills in tags no class declares directly, like `Food` and `Skill Books`,
    which Eco assigns through a base class the AutoGen parse cannot see.
    """
    tags = dict((index or load_recipe_index()).tags)
    for name, members in _seed_tags().items():
        if name not in tags and name not in _RETIRED_SEED_TAGS:
            tags[name] = members
    return tags


def resolve_tag(word: str | None) -> tuple[str, list[str]] | None:
    """Eco's own tag a word names, with its member item ids, or None.

    `food`, `Raw Food`, `rawfood` and `vegetables` all resolve. The loaded graph's tags
    replace the vanilla seed's, so a modded server's tag carries its modded members.
    """
    key = _norm_key(word or "")
    if not key:
        return None
    forms = [key]
    if key.endswith("ies"):
        forms.append(key[:-3] + "y")
    if key.endswith("es"):
        forms.append(key[:-2])
    if key.endswith("s"):
        forms.append(key[:-1])
    tags = known_tags()
    by_key = {_norm_key(name): name for name, members in tags.items() if members}
    for form in forms:
        if name := by_key.get(form):
            return name, list(tags[name])
    return None


_ITEM_CALORIES: dict[str, float] | None = None

# The tag whose word players mean as "something to eat" (COI-6095).
EDIBLE_TAG = "Food"


_MOD_CALORIES: tuple[float, str, dict[str, float]] | None = None
_MOD_CALORIES_TTL_S = 600.0


def _installed_calories() -> dict[str, float]:
    """Calories the running server's installed tree declares, when it is mounted at ECO_MODS_DIR.

    The base game first, then UserCode, so a mod's `.override.cs` wins (Sun Butter is 0 in
    vanilla and 200 on Sirens). Read at most once per ten minutes, since mods change only
    at a server restart.
    """
    global _MOD_CALORIES
    from .autogen import item_calories_from_autogen

    root = (os.environ.get(MODS_DIR_ENV) or "").strip()
    if not root:
        return {}
    now = time.monotonic()
    if _MOD_CALORIES and _MOD_CALORIES[1] == root and now - _MOD_CALORIES[0] < _MOD_CALORIES_TTL_S:
        return _MOD_CALORIES[2]
    found: dict[str, float] = {}
    for sub in ("__core__/AutoGen", "UserCode"):
        try:
            found.update(item_calories_from_autogen(Path(root) / sub))
        except OSError:
            continue
    _MOD_CALORIES = (now, root, found)
    return found


def item_calories() -> dict[str, float]:
    """Each item's declared calories: the bundled vanilla file, under what the server runs."""
    global _ITEM_CALORIES
    if _ITEM_CALORIES is None:
        path = _bundled_data_path("eco_item_calories.json")
        try:
            raw = json.loads(path.read_text()) if path else {}
        except (OSError, ValueError):
            raw = {}
        _ITEM_CALORIES = {str(k): float(v) for k, v in (raw.get("calories") or {}).items()}
    return {**_ITEM_CALORIES, **_installed_calories()}


def edible_members(tag_members: list[str]) -> dict[str, Any]:
    """Narrow the Food tag to what can be eaten for calories (COI-6095).

    The tag carries seeds and spores at 0 calories and Amanita Mushrooms below 0, and leaves
    out foods such as Campfire Stew. A member with calories above 0 stays, one at 0 or below
    goes, and an item outside the tag with calories above 0 joins. A modded member the
    vanilla calorie data does not list stays on the tag's word, and is counted as such.
    """
    calories = item_calories()
    tagged = set(tag_members)
    kept = [m for m in tag_members if calories.get(m, 1.0) > 0]
    zero = [m for m in tag_members if calories.get(m) == 0]
    negative = [m for m in tag_members if (calories.get(m) or 0) < 0]
    added = sorted(k for k, v in calories.items() if v > 0 and k not in tagged)
    return {
        "members": kept + added,
        "tagMembers": len(tag_members),
        "droppedZeroCalories": len(zero),
        "droppedNegativeCalories": len(negative),
        "addedUntagged": len(added),
        "keptWithoutCalorieData": sum(1 for m in kept if m not in calories),
    }


def item_tags(item_id: str) -> set[str]:
    """Every tag, from the loaded graph or the seed tags it lacks, that lists this item id."""
    return {name for name, members in known_tags().items() if item_id in members}


def _match_options(index: RecipeIndex, axis: str) -> dict[str, str]:
    """Map every accepted spelling on one filter axis to its canonical id."""
    options: dict[str, str] = {}

    def _offer(spelling: str, canonical: str) -> None:
        key = _norm_key(spelling)
        if key:
            options.setdefault(key, canonical)

    if axis == "skill":
        for name in index.by_skill:
            _offer(name, name)
        for skill in index.skills:
            name = str(skill.get("name") or "")
            if name:
                _offer(name, name)
                _offer(str(skill.get("displayName") or ""), name)
    elif axis == "station":
        for name in index.by_station:
            _offer(name, name)
            _offer(prettify_eco_name(name), name)
    elif axis == "ingredient":
        for recipe in index.recipes:
            for component in recipe.ingredients:
                _offer(component.item, component.item)
                if not component.is_tag:
                    _offer(prettify_eco_name(component.item), component.item)
        # An item a tag carries is a known name even when no recipe lists it directly.
        for members in index.tags.values():
            for member in members:
                _offer(member, member)
                _offer(prettify_eco_name(member), member)
    else:
        for name in index.by_product:
            _offer(name, name)
            _offer(prettify_eco_name(name), name)
    return options


def resolve_filter(index: RecipeIndex, axis: str, value: str) -> tuple[str | None, list[str]]:
    """Resolve one filter value to a canonical id, with near-miss suggestions.

    Returns `(canonical_id, suggestions)`. A `None` id means the value matched
    no known key on that axis — the caller should say so rather than return a
    silent empty result the caller cannot distinguish from "this skill gates no
    recipes" (#255).
    """
    options = _match_options(index, axis)
    key = _norm_key(value)
    if key in options:
        return options[key], []
    near = difflib.get_close_matches(key, list(options), n=5, cutoff=0.6)
    return None, [options[k] for k in near]


def narrow_index_maps(payload: dict[str, Any]) -> dict[str, Any]:
    """Restrict the graph index maps to the recipes still in `payload`.

    `byProduct` / `bySkill` / `byStation` / `tags` / `skills` describe the whole
    ~1,450-recipe graph. Shipping them beside a one-recipe answer put the signal
    at 0.34% of the response and blew the MCP response cap on every filtered
    call (#254). Mutates and returns `payload`.
    """
    recipes: list[dict[str, Any]] = list(payload.get("recipes") or [])
    kept = {r["name"] for r in recipes}

    def _narrow_map(source: Any) -> dict[str, list[str]]:
        narrowed: dict[str, list[str]] = {}
        for key, names in (source or {}).items():
            surviving = [n for n in names if n in kept]
            if surviving:
                narrowed[key] = surviving
        return narrowed

    payload["byProduct"] = _narrow_map(payload.get("byProduct"))
    payload["bySkill"] = _narrow_map(payload.get("bySkill"))
    payload["byStation"] = _narrow_map(payload.get("byStation"))

    referenced: set[str] = set()
    for recipe in recipes:
        for component in list(recipe.get("ingredients") or []) + list(
            recipe.get("byproducts") or []
        ):
            if component.get("isTag"):
                referenced.add(component["item"])
    payload["tags"] = {k: v for k, v in (payload.get("tags") or {}).items() if k in referenced}

    used_skills = {
        (r.get("skill") or {}).get("name") for r in recipes if (r.get("skill") or {}).get("name")
    }
    payload["skills"] = [s for s in (payload.get("skills") or []) if s.get("name") in used_skills]

    payload["indexScope"] = "filtered"
    payload["indexScopeNote"] = (
        "byProduct, bySkill, byStation, tags and skills are restricted to the "
        "recipes in this response. Call without a filter for the whole graph."
    )
    return payload


def filter_index(
    index: RecipeIndex,
    *,
    product: str | None = None,
    skill: str | None = None,
    station: str | None = None,
    ingredient: str | None = None,
    narrow_maps: bool = True,
) -> dict[str, Any]:
    """Serialize the index, optionally narrowed to a product / skill / station / ingredient.

    The full graph is ~1,450 recipes; the recipes page (eco-app#98 B) will often
    want a slice. Filtering happens on the already-parsed index so the memo is
    reused.

    Filter values accept ids or display names. An unresolvable value is reported
    as a warning with near-miss suggestions instead of silently matching nothing.

    With `narrow_maps` (the default) a filtered payload also restricts its lookup
    maps to the surviving recipes. Pass `narrow_maps=False` to keep the whole
    graph index — the recipes page needs it to populate its facet pickers.
    """
    payload = index.to_dict()
    if not (product or skill or station or ingredient):
        return payload

    warnings: list[str] = list(payload.get("warnings") or [])
    resolved: dict[str, str | None] = {}
    axes = (
        ("product", product),
        ("skill", skill),
        ("station", station),
        ("ingredient", ingredient),
    )
    for axis, value in axes:
        if not value:
            resolved[axis] = None
            continue
        canonical, suggestions = resolve_filter(index, axis, value)
        if canonical is None:
            hint = f" Did you mean: {', '.join(suggestions)}?" if suggestions else ""
            warnings.append(
                f"{axis}: no {axis} named {value!r} exists in this recipe graph, so "
                f"the filter matched nothing.{hint}"
            )
            # An unknown value must match nothing rather than everything.
            resolved[axis] = value
        else:
            resolved[axis] = canonical
            if canonical != value:
                warnings.append(f"{axis}: matched {value!r} to {canonical!r}.")

    def _keep(r: dict[str, Any]) -> bool:
        if resolved["product"] and r["product"]["item"] != resolved["product"]:
            return False
        if resolved["skill"] and (r["skill"] or {}).get("name") != resolved["skill"]:
            return False
        if resolved["station"] and r["station"] != resolved["station"]:
            return False
        if resolved["ingredient"] and not any(
            c["item"] == resolved["ingredient"] for c in r["ingredients"]
        ):
            return False
        return True

    payload["recipes"] = [r for r in payload["recipes"] if _keep(r)]
    payload["counts"] = dict(payload["counts"], recipes=len(payload["recipes"]))
    # An item is also taken by recipes that ask for a tag it carries, which a direct match
    # leaves out. Say so beside the list, since the list alone reads as every use.
    held_by = sorted(
        t for t, members in payload["tags"].items() if resolved["ingredient"] in members
    )
    if resolved["ingredient"] and held_by:
        warnings.append(
            f"ingredient: {resolved['ingredient']} is also accepted through the tags "
            f"{', '.join(held_by)}. Recipes that take one of those tags are not in this list."
        )
    payload["warnings"] = warnings
    if narrow_maps:
        narrow_index_maps(payload)
    return payload
