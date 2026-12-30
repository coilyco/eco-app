"""The historical price norm, attached wherever a tool or page lists an item price.

Kai's decision on teable:coilyco/eco-app#8368. Reads `data/eco_trades_norms.json.gz`
(built by `scripts/trades_norms.py`) and compares a price against past cycles at
the live world's upgrade stage. Field contract and fallbacks: docs/price-history.md.
"""

from __future__ import annotations

import gzip
import json
import math
import os
import re
import statistics
import time
from collections import Counter
from collections.abc import Awaitable, Callable, Iterable, Sequence
from dataclasses import dataclass, field
from functools import cache
from typing import Any

import httpx

from .crafting import _normalize_admin_base, admin_headers, prettify_eco_name
from .recipes import _bundled_data_path

# The stage is the tier of the highest module seen: Basic, Advanced or Modern (COI-6393, Jev:
# coarse tiers). Eco 14 has one module per tier (`Basic Upgrade`) where older cycles had four
# (`Basic Upgrade 1` to `4`, plus Scholars), so the numbered history folds into its tier.
UPGRADE = re.compile(r"^(?:Scholars )?(Basic|Advanced|Modern) Upgrade(?: [1-4])?$")
TIERS = ("Basic", "Advanced", "Modern")
STAGES = ("none", *TIERS)
# A pre-14 ladder name, `Advanced 2`, as a qualifier or a stored stage key.
LEGACY_STAGE = re.compile(r"^(Basic|Advanced|Modern) [1-4]$", re.I)

# Fewer trades than this behind a stage bucket and the all-stage figure stands in.
MIN_N = 5
LIVE_TTL_S = 600.0
# Recency weighting (COI-5330). A live trade's weight halves every 7 days. Cycles run
# about 25 to 55 days and most stages unlock in the first three weeks, so a week-old
# price still counts while a stage-ago price fades. Past cycles halve every 3 cycles,
# so the newest past cycle outweighs ones from a different mod set or rule set.
# History enters the blend as MIN_N trades of weight, so live trades lead once they
# outweigh the count already called too thin to stand alone.
LIVE_HALF_LIFE_DAYS = 7.0
HISTORY_HALF_LIFE_CYCLES = 3.0
PRIOR_WEIGHT = float(MIN_N)
# The live price level needs this many basket items, each with BASKET_MIN_OBS live
# trades, before live prices can be read in basket units. Same per-item floor as
# scripts/trades_norms.py.
BASKET_MIN_OBS = 5
LIVE_INDEX_MIN_ITEMS = 10
NOT_A_CURRENCY = frozenset({"", "Barter", "unknown"})
CAVEAT = "stage trails the tech level by the time from an upgrade's first craft to its first trade"
_NUMERIC = re.compile(r"^\d+$")
_CYCLE = re.compile(r"\bCycle\s+(\d+)", re.I)
_TAGS = re.compile(r"<[^>]*>")
_LVL = re.compile(r"\s*Lvl\s*(\d)")
_UPGRADE_N = re.compile(r"Upgrade (\d)")
# Recipe-graph items as `eco://vocab/items` entries: an item there with no trades is
# still an item, so it resolves with no price rather than as a miss.
Catalog = Sequence[dict[str, Any]]
# "mining bu5": a specialty word before a tier's 5 names one specialist module.
_SPECIALTY = re.compile(r"^(.+?)\s+([bam])u ?5$", re.I)
_SPECIALTY_AFTER = re.compile(r"^([bam])u ?5\s+(.+)$", re.I)
_DETERMINERS = frozenset({"a", "an", "the", "my", "some", "your", "our"})
# Names members use that no item carries. Checked like a name, plurals included.
_ALIASES = {"solar panel": "Solar Generator"}


@cache
def _specialist_tiers() -> dict[str, int]:
    """`Smelting Upgrade` -> 2. A specialist module's tier is its table entry, not a word in
    its name (Advanced Masonry is Modern), so untiered names like Smelting still place."""
    from .upgrade_words import SPECIALISTS

    return {
        f"{module} Upgrade": TIERS.index(tier) + 1
        for tier, modules in SPECIALISTS.items()
        for module in modules
    }


def upgrade_stage(item: str) -> int:
    """1, 2 or 3 for a Basic, Advanced or Modern module, numbered, Scholars or specialist;
    0 for anything else."""
    if m := UPGRADE.match(item):
        return TIERS.index(m[1]) + 1
    return _specialist_tiers().get(item, 0)


def stage_name(stage: str | None) -> str | None:
    """A stage key as stored or asked, folded onto the ladder: `Advanced 2` -> `Advanced`."""
    if stage is None or stage in STAGES:
        return stage
    m = LEGACY_STAGE.match(stage.strip())
    return m[1].capitalize() if m else None


def _r(x: float) -> float:
    return round(x, 4)


def _wmedian(points: Iterable[tuple[float, float]]) -> float:
    """The weighted median of (value, weight) pairs, the midpoint on an exact tie."""
    pts = sorted((v, w) for v, w in points if w > 0)
    half = sum(w for _, w in pts) / 2
    cum = 0.0
    for i, (v, w) in enumerate(pts):
        cum += w
        if math.isclose(cum, half) and i + 1 < len(pts):
            return (v + pts[i + 1][0]) / 2
        if cum > half:
            return v
    return pts[-1][0]


def _geomean(xs: Sequence[float]) -> float:
    return math.exp(statistics.fmean(math.log(x) for x in xs))


@dataclass(frozen=True)
class LiveTrade:
    """One live-ledger row. `unit_price` is None for a row with no single price (a rollup)."""

    item: str
    unit_price: float | None = None
    currency: str = ""
    day: float = 0.0


@dataclass(frozen=True)
class LiveMarket:
    """The live cycle's trades in its primary currency, per norms item (COI-5330).

    `prices` holds (price in the live currency, recency weight) per trade. `index`
    is the live cycle's basketIndex, None until enough basket items have traded."""

    currency_id: str
    currency: str | None
    trades: int
    index: float | None
    index_items: int
    prices: dict[str, tuple[tuple[float, float], ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class LiveContext:
    """What the live world says about the norm: its cycle, stage, and currency names."""

    stage: str | None
    cycle: int | None
    currency_names: dict[str, str] = field(default_factory=dict)
    home: bool = True
    notes: tuple[str, ...] = ()
    # False when the ledger could not be read, so "no stage" is not "no upgrade yet".
    stage_known: bool = True
    market: LiveMarket | None = None

    @property
    def live_index(self) -> float | None:
        return self.market.index if self.market else None


class Norms:
    """One lookup over the norms file, by item, currency and stage."""

    def __init__(self, data: dict[str, Any], item_ids: dict[str, str]) -> None:
        self.cycles = {c["cycle"]: c for c in data.get("cycles", [])}
        self.latest = max(self.cycles, default=None)
        self.items: dict[str, Any] = data.get("items", {})
        self.built = data.get("source", {})
        self._by_lower = {name.lower(): name for name in self.items}
        self._by_id = {i: n for i, n in item_ids.items() if n in self.items}
        self._aliases = {a: n for a, n in _ALIASES.items() if n in self.items}
        self.all_stages = {name: self._all_stages(name) for name in self.items}
        self._recent_memo: dict[tuple[str, str | None], dict[str, Any] | None] = {}

    def _all_stages(self, name: str) -> dict[str, Any] | None:
        points = []
        for cycle, slot in self.items[name]["cycles"].items():
            meta = self.cycles.get(int(cycle), {})
            entry = slot["byCurrency"].get(meta.get("primaryCurrency") or "")
            if entry and meta.get("basketIndex"):
                points.append((entry["median"] / meta["basketIndex"], entry["n"]))
        if not points:
            return None
        return {
            "median": _r(statistics.median(p for p, _ in points)),
            "cycles": len(points),
            "n": sum(n for _, n in points),
        }

    def recent(self, name: str, stage: str | None) -> dict[str, Any] | None:
        """Past cycles' medians in basket units, weighted to the newest (COI-5330).
        The inputs `crossCycle` and `all_stages` take, with each cycle's point
        halving every HISTORY_HALF_LIFE_CYCLES back from the newest cycle in the file."""
        memo_key = (name, stage)
        if memo_key in self._recent_memo:
            return self._recent_memo[memo_key]
        points, n = [], 0
        for cycle, slot in self.items[name]["cycles"].items():
            meta = self.cycles.get(int(cycle), {})
            cur, index = meta.get("primaryCurrency") or "", meta.get("basketIndex")
            source = slot.get("stages", {}).get(stage, {}) if stage else slot["byCurrency"]
            entry = source.get(cur)
            if not entry or not index:
                continue
            age = (self.latest or int(cycle)) - int(cycle)
            points.append((entry["median"] / index, 0.5 ** (age / HISTORY_HALF_LIFE_CYCLES)))
            n += entry["n"]
        out = {"median": _r(_wmedian(points)), "cycles": len(points), "n": n} if points else None
        self._recent_memo[memo_key] = out
        return out

    def basket_level(self, name: str) -> float | None:
        """An item's price level across past cycles, as scripts/trades_norms.py
        computes it for the basket: the geomean of its well-traded cycle medians."""
        medians = []
        for cycle, slot in self.items.get(name, {}).get("cycles", {}).items():
            cur = self.cycles.get(int(cycle), {}).get("primaryCurrency") or ""
            entry = slot["byCurrency"].get(cur)
            if entry and entry["n"] >= BASKET_MIN_OBS and entry["median"] > 0:
                medians.append(entry["median"])
        return _geomean(medians) if medians else None

    def live_market(
        self, trades: Iterable[LiveTrade], currency_names: dict[str, str]
    ) -> LiveMarket | None:
        """The live cycle's prices, recency-weighted, and its basketIndex chained to
        past cycles over the norms basket. None when no trade has a currency price."""
        priced = [
            t
            for t in trades
            if t.unit_price and t.unit_price > 0 and t.currency not in NOT_A_CURRENCY
        ]
        if not priced:
            return None
        cur = Counter(t.currency for t in priced).most_common(1)[0][0]
        mine = [t for t in priced if t.currency == cur]
        now = max(t.day for t in mine)
        prices: dict[str, list[tuple[float, float]]] = {}
        for t in mine:
            if name := self.key(t.item):
                weight = 0.5 ** (max(now - t.day, 0.0) / LIVE_HALF_LIFE_DAYS)
                prices.setdefault(name, []).append((float(t.unit_price or 0), weight))
        ratios = []
        for name in self.built.get("basket", []):
            got = prices.get(name, [])
            level = self.basket_level(name) if len(got) >= BASKET_MIN_OBS else None
            if level:
                ratios.append(_wmedian(got) / level)
        index = _r(_geomean(ratios)) if len(ratios) >= LIVE_INDEX_MIN_ITEMS else None
        name = currency_names.get(cur) or (None if _NUMERIC.match(cur) else cur)
        return LiveMarket(
            currency_id=cur,
            currency=name,
            trades=len(mine),
            index=index,
            index_items=len(ratios),
            prices={k: tuple(v) for k, v in prices.items()},
        )

    def key(self, item: str | None) -> str | None:
        """The norms name for an Eco id (`LumberItem`) or a display name (`Lumber`)."""
        if not item:
            return None
        if item in self.items:
            return item
        if item in self._by_id:
            return self._by_id[item]
        # Eco ids spell tiers `BasicUpgradeLvl1Item`, where the trade feed says `Basic Upgrade 1`.
        pretty = _LVL.sub(r" \1", prettify_eco_name(item))
        return self._by_lower.get(item.lower()) or self._by_lower.get(pretty.lower())

    def stage_of(self, item: str) -> int:
        name = self.key(item)
        return upgrade_stage(name or prettify_eco_name(item))

    def reference_currency(self, ctx: LiveContext) -> str | None:
        if ctx.market and ctx.market.index:
            return ctx.market.currency
        return self.cycles.get(ctx.cycle or -1, {}).get("primaryCurrency")

    def basket_index(self, ctx: LiveContext) -> tuple[float | None, bool]:
        """The live cycle's basketIndex, and whether it is the typical-cycle 1.0
        standing in for a cycle with no indexed trades yet. Day 0 of every cycle
        lands here, so a player still gets a number (COI-4517). A live index from
        the ledger wins over the file's, since it is the cycle's own (COI-5330)."""
        if ctx.live_index:
            return ctx.live_index, False
        index = self.cycles.get(ctx.cycle or -1, {}).get("basketIndex")
        if index:
            return index, False
        if ctx.home and self.cycles:
            return 1.0, True
        return None, False

    def index_range(self) -> tuple[float, float] | None:
        """How far past cycles' price levels ran from a typical one."""
        seen = [c["basketIndex"] for c in self.cycles.values() if c.get("basketIndex")]
        return (min(seen), max(seen)) if seen else None

    def lookup(
        self,
        item: str | None,
        price: float | None,
        currency: str | None,
        ctx: LiveContext,
    ) -> dict[str, Any]:
        """The per-object norm. `basis` and `n` are always present, the rest only
        when it has a value."""
        if not ctx.home:
            return {"basis": None, "n": 0, "fallback": "norms describe the Sirens server only"}
        name = self.key(item)
        if name is None:
            return {"basis": None, "n": 0, "fallback": "no trade history for this item"}
        out: dict[str, Any] = {}
        bucket = self.items[name]["crossCycle"].get(ctx.stage) if ctx.stage else None
        figure: dict[str, Any] | None
        if bucket and bucket["n"] >= MIN_N:
            out["basis"], figure = "stage", bucket
        else:
            out["basis"], figure = "all", self.all_stages[name]
            if ctx.stage is None and not ctx.stage_known:
                out["fallback"] = "the live stage is unknown, using all stages"
            elif ctx.stage is None:
                out["fallback"] = "no upgrade traded yet this cycle, using all stages"
            elif bucket:
                out["fallback"] = (
                    f"only {bucket['n']} trades at {ctx.stage} in past cycles, using all stages"
                )
            else:
                out["fallback"] = f"no trades at {ctx.stage} in past cycles, using all stages"
        if figure is not None:
            figure = self.recent(name, ctx.stage if out["basis"] == "stage" else None) or figure
        if figure is None:
            out.update(basis=None, n=0)
        else:
            out.update(n=figure["n"], cycles=figure["cycles"])
            index, _ = self.basket_index(ctx)
            if index:
                out["referencePrice"] = _r(self._blend(name, figure["median"], ctx, out) * index)
        cur_name = _currency_name(currency, ctx)
        if (
            price is not None
            and "referencePrice" in out
            and out["referencePrice"] > 0
            and cur_name is not None
            and cur_name == self.reference_currency(ctx)
        ):
            out["multiple"] = round(float(price) / out["referencePrice"], 2)
        if cur_name is not None:
            out.update(self._in_currency(name, cur_name, ctx))
        return out

    def _blend(self, name: str, history: float, ctx: LiveContext, out: dict[str, Any]) -> float:
        """History in basket units, pulled toward this cycle's recency-weighted live
        median by the live trades' total weight against PRIOR_WEIGHT (COI-5330)."""
        market = ctx.market
        got = market.prices.get(name) if market and market.index else None
        if not got or market is None or market.index is None:
            return history
        weight = sum(w for _, w in got)
        live = _wmedian(got) / market.index
        share = weight / (weight + PRIOR_WEIGHT)
        out["live"] = {
            "n": len(got),
            "weight": round(weight, 2),
            "share": round(share, 2),
            "median": _r(live * market.index),
        }
        return share * live + (1 - share) * history

    def _in_currency(self, name: str, cur: str, ctx: LiveContext) -> dict[str, Any]:
        """This cycle's live trades when `cur` is the live currency, else the most
        recent cycle this item traded in this currency, at the stage when that
        bucket is big enough, else the whole cycle."""
        market = ctx.market
        live = market.prices.get(name) if market and market.currency == cur else None
        if live:
            xs = sorted(p for p, _ in live)
            q = statistics.quantiles(xs, n=4, method="inclusive") if len(xs) > 1 else [xs[0]] * 3
            return {
                "median": _r(statistics.median(xs)),
                "p25": _r(q[0]),
                "p75": _r(q[2]),
                "currency": cur,
                "currencyN": len(xs),
                "cycle": ctx.cycle,
            }
        stage = ctx.stage
        cycles = self.items[name]["cycles"]
        for cycle in sorted(cycles, key=int, reverse=True):
            slot = cycles[cycle]
            whole = slot["byCurrency"].get(cur)
            if not whole:
                continue
            staged = slot["stages"].get(stage or "", {}).get(cur)
            pick = staged if staged and staged["n"] >= MIN_N else whole
            return {
                "median": pick["median"],
                "p25": pick["p25"],
                "p75": pick["p75"],
                "currency": cur,
                "currencyN": pick["n"],
                "cycle": int(cycle),
            }
        return {}

    def resolve(self, word: str | None) -> str | None:
        """One player word to one norms item, or None. Exact name or Eco id, then
        the singular of a plural, then a bare metal word as its bar. No fuzzy match:
        a wrong item priced confidently is worse than none (teable:coilyco/eco-app#8423)."""
        query = " ".join((word or "").split())
        if not query:
            return None
        bases = [query]
        # "a basic upgrade 4", "my bricks": a caller may pass the member's words
        # verbatim. Tried second, so The Grasshopper still resolves whole.
        head, _, rest = query.partition(" ")
        if rest and head.lower() in _DETERMINERS:
            bases.append(rest)
        for base in bases:
            if name := self.key(base) or self._resolve_form(base.lower(), self._by_lower):
                return name
        return None

    def _bases(self, word: str | None) -> list[str]:
        query = " ".join((word or "").split())
        if not query:
            return []
        bases = [query]
        head, _, rest = query.partition(" ")
        if rest and head.lower() in _DETERMINERS:
            bases.append(rest)
        return bases

    def _resolve_form(self, lowered: str, by_lower: dict[str, str]) -> str | None:
        forms = [lowered]
        if lowered.endswith("ies"):
            forms.append(lowered[:-3] + "y")
        if lowered.endswith("es"):
            forms.append(lowered[:-2])
        if lowered.endswith("s"):
            forms.append(lowered[:-1])
        for form in forms:
            if name := by_lower.get(form) or self._aliases.get(form):
                return name
            # Only the metals are named `<Word> Bar`, and players say "iron" for the bar.
            if " " not in form and (name := by_lower.get(f"{form} bar")):
                return name
        return None

    def find(self, word: str | None, catalog: Catalog = ()) -> tuple[str | None, dict[str, Any]]:
        """(item name, miss detail) for the whole phrase. The name is a norms item or,
        failing that, a recipe-catalog item with no trades. Upgrade shorthand is read
        first (teable:coilyco/eco-app#8425): `au3`, `mining bu5`, and the xu0/xu5 misses."""
        from . import upgrade_words as uw

        names = {
            form.lower(): e["name"]
            for e in catalog
            for form in (e["name"], e["id"], *e.get("aliases", []))
        }
        names.update(self._by_lower)
        for base in self._bases(word):
            if uw.parse(base):
                if (name := uw.generic_item(base)) and name in names.values():
                    return name, {}
                if note := uw.meaning(base):
                    return None, {"note": note}
                _, tier, _ = uw.parse(base) or (False, "", 0)
                # The specialty words, not full names: 21 Basic names would pass 280.
                listed = ", ".join(uw.specialties(tier))
                article = "an" if tier == "Advanced" else "a"
                note = f"{uw.canonical(base)} is {article} {tier} specialist: {listed}."
                full = sorted(f"{m} Upgrade" for m in uw.SPECIALISTS[tier])
                return None, {"note": note, "candidates": full}
            m = _SPECIALTY.match(base)
            after = _SPECIALTY_AFTER.match(base)
            if m or after:
                words, letter = (m[1], m[2]) if m else (after[2], after[1])  # type: ignore[index]
                modules = uw.specialist_modules(uw.TIERS[letter.lower()], words)
                if len(modules) == 1:
                    return modules[0], {}
                if modules:
                    return None, {"note": f"{base} could be either:", "candidates": modules}
            if name := self.key(base) or self._resolve_form(base.lower(), self._by_lower):
                return name, {}
            if name := self._resolve_form(base.lower(), names):
                return name, {}
            # Exact order won above, so a swap only reaches an item the exact order is not.
            if (swapped := uw.swapped_tier(base)) and (
                name := self._resolve_form(swapped.lower(), names)
            ):
                return name, {}
        return None, {}

    def find_qualified(
        self, word: str | None, catalog: Catalog = (), stage: str | None = None
    ) -> tuple[str | None, dict[str, Any], str | None]:
        """`find`, then "iron at au3": the shorthand qualifies and the rest is the item (#8425).
        The third value is the qualifier, the caller's `stage` when it gave one."""
        from . import upgrade_words as uw

        name, miss = self.find(word, catalog)
        if name is None and not miss and stage is None and word:
            rest, token = uw.split_qualifier(word)
            if token:
                name, miss = self.find(rest, catalog)
                return name, miss, token
        return name, miss, stage

    def is_item(self, name: str, trade_item: str) -> bool:
        """Whether a ledger row's item (an Eco id such as `IronBarItem`) is the resolved item."""
        return self.key(trade_item) == name or prettify_eco_name(trade_item) == name

    def first_traded_stage(self, name: str) -> int | None:
        """The lowest stage the item ever traded at, in any currency or barter.
        `crossCycle` holds primary-currency trades only, so it can read too high."""
        seen = {STAGES.index(s) for s in self.items[name]["crossCycle"]}
        for slot in self.items[name]["cycles"].values():
            seen.update(STAGES.index(s) for s in slot.get("stages", {}) if s in STAGES)
        return min(seen, default=None)

    def _stage_medians(self, name: str, floor: int | None) -> list[tuple[int, float, bool]]:
        """(stage index, basket-unit median, estimated) from the floor to Modern.

        Kai's rule on #8423: a guess beats silence, never below the floor. Method
        per Jev on a holdout backtest (docs/price-history.md): linear on the stage
        index between real medians, flat carry past the outermost one. A stage
        under MIN_N is estimated, and anchors only when no stage reaches MIN_N."""
        if floor is None:
            return []
        cross = self.items[name]["crossCycle"]
        buckets = [(STAGES.index(s), b) for s, b in cross.items() if s in STAGES]
        full = sorted((i, b["median"]) for i, b in buckets if b["n"] >= MIN_N)
        anchors = full or sorted((i, b["median"]) for i, b in buckets)
        if not anchors:
            return []
        real = {i for i, _ in full}
        out = []
        for i in range(floor, len(STAGES)):
            below = [a for a in anchors if a[0] <= i]
            above = [a for a in anchors if a[0] >= i]
            if below and above and below[-1][0] != above[0][0]:
                (lo, v_lo), (hi, v_hi) = below[-1], above[0]
                value = v_lo + (v_hi - v_lo) * (i - lo) / (hi - lo)
            else:
                value = (below[-1] if below else above[0])[1]
            out.append((i, value, i not in real))
        return out

    def vocabulary(self, catalog: Catalog = ()) -> list[dict[str, Any]]:
        """Every item `find` accepts, as `eco://vocab/priced-items` entries: norms items,
        recipe items with no trades, their shorthand, and the shorthand that names no
        item. A caller matching words then fills `item` exactly when this tool would
        resolve it. A plural needs no entry: callers fold s/es."""
        from . import upgrade_words as uw

        ids = {n: i for i, n in self._by_id.items()}
        ids.update({e["name"]: e["id"] for e in catalog if e["name"] not in ids})
        names = sorted(set(self.items) | {e["name"] for e in catalog})
        shorthand = uw.item_aliases(names)
        entries = []
        for name in names:
            aliases = [ids[name]] if name in ids else []
            aliases += shorthand.get(name, [])
            aliases += [a for a, n in self._aliases.items() if n == name]
            head, _, tail = name.rpartition(" ")
            if tail == "Bar" and head and " " not in head:
                aliases.append(head)
            entries.append({"id": ids.get(name, name), "name": name, "aliases": aliases})
        return entries + uw.pseudo_entries()

    def item_ids(self, catalog: Catalog = ()) -> dict[str, str]:
        """An Eco id for each norms item: the baseline's, then the recipe graph's, then
        the id spelled from the name when `key` reads it back to the same item. Names
        no spelling reaches (paint buckets, `Fish N Chips`) are left out."""
        ids = {n: i for i, n in self._by_id.items()}
        for e in catalog:
            if e["name"] in self.items:
                ids.setdefault(e["name"], e["id"])
        for name in self.items:
            guess = _UPGRADE_N.sub(r"UpgradeLvl\1", name).replace(" ", "") + "Item"
            if name not in ids and self.key(guess) == name:
                ids[name] = guess
        return ids

    def candidates(self, word: str | None, catalog: Catalog = ()) -> list[str]:
        """Item names holding the word whole, only when there are 2 to 5 of them."""
        query = " ".join((word or "").split())
        if not query:
            return []
        pattern = re.compile(rf"\b{re.escape(query)}\b", re.I)
        names = set(self.items) | {e["name"] for e in catalog}
        hits = sorted(name for name in names if pattern.search(name))
        return hits if 2 <= len(hits) <= 5 else []

    def price_by_stage(
        self,
        word: str | None,
        ctx: LiveContext,
        stage: str | None = None,
        catalog: Catalog = (),
    ) -> dict[str, Any]:
        """The cross-cycle median per upgrade stage for one item, in the live currency.

        Basis is Jev's pick on #8423: the cross-cycle stage median times the live
        cycle's basketIndex, the same basis as `referencePrice`. Sold and Bought
        lines pool, one observation per trade line."""
        from . import tag_words
        from . import upgrade_words as uw

        # A question names a thing ("wood log pricing"), and the thing may be a tag
        # (COI-4522). The words as given are tried first, so a name holding an asking
        # word still resolves whole.
        asked = tag_words.strip_asking(word or "")
        phrases = list(dict.fromkeys(p for p in (word or "", asked.text) if p))
        tag = next((t for p in phrases if (t := tag_words.find_tag(p))), None)
        name, miss, qualifier = self.find_qualified(word, catalog, stage)
        if name is None and not miss and asked.text and asked.text != word:
            name, miss, qualifier = self.find_qualified(asked.text, catalog, stage)
        if tag is not None and (asked.wants_tag or name is None):
            return tag_words.tag_answer(self, tag, word, ctx)
        if name is None:
            missing: dict[str, Any] = {
                "query": word,
                "resolved": None,
                "candidates": miss.get("candidates", self.candidates(word, catalog)),
            }
            if "note" in miss:
                missing["note"] = miss["note"]
            return {**missing, "reply": _stage_reply(missing)}
        item_id = next((i for i, n in self._by_id.items() if n == name), None)
        item_id = item_id or next((e["id"] for e in catalog if e["name"] == name), None)
        out: dict[str, Any] = {
            "query": word,
            "resolved": name,
            "item": name,
            "itemId": item_id,
            "currency": self.reference_currency(ctx),
            "cycle": ctx.cycle,
            "liveStage": ctx.stage,
            "minN": MIN_N,
            "traded": name in self.items,
            "stages": [],
        }
        if tag is not None:
            # The words name an item and a tag, and only the player knows which they meant.
            out["alsoTag"] = {"tag": tag.tag, "name": tag.name}
        if qualifier is not None:
            out["stageQuery"] = qualifier
            out["stage"] = uw.parse_stage(qualifier)
            if uw.parse(qualifier):
                out["stageShorthand"] = uw.canonical(qualifier)
        if name not in self.items:
            out["reply"] = _stage_reply(out)
            return out
        index, typical = self.basket_index(ctx)
        if not ctx.home:
            out["note"] = "norms describe the Sirens server only"
            return out
        if not index:
            out["note"] = "no past cycle is indexed, so there is no median"
        elif typical:
            out.update(_typical_fields(ctx, self.index_range()))
        else:
            out["basis"] = "cycle"
        floor = self.first_traded_stage(name)
        out["firstTradedStage"] = STAGES[floor] if floor is not None else None
        # Every trade line in any currency, so a reply with no median can say why.
        out["trades"] = sum(
            entry.get("n", 0)
            for slot in self.items[name]["cycles"].values()
            for entry in slot.get("byCurrency", {}).values()
        )
        for i, value, estimated in self._stage_medians(name, floor):
            bucket = self.items[name]["crossCycle"].get(STAGES[i]) or {}
            out["stages"].append(
                {
                    "stage": STAGES[i],
                    "median": round(value * index, 2) if index else None,
                    "estimated": estimated,
                    "n": bucket.get("n", 0),
                    "cycles": bucket.get("cycles", 0),
                }
            )
        out["reply"] = _stage_reply(out)
        return out

    def context(self, ctx: LiveContext) -> dict[str, Any]:
        """Payload-level fields every per-object norm shares."""
        ref = self.reference_currency(ctx)
        ref_id = next((i for i, n in ctx.currency_names.items() if n == ref), None)
        notes = list(ctx.notes)
        index, typical = self.basket_index(ctx)
        extra: dict[str, Any] = {}
        if typical:
            spread = self.index_range()
            extra["indexRange"] = list(spread) if spread else None
            notes.append(
                f"cycle {ctx.cycle} has no indexed trades yet, so reference prices are a typical "
                "past cycle's, in credits, until enough basket items trade live"
            )
        market = ctx.market
        if market is not None:
            extra["live"] = {
                "currency": market.currency,
                "trades": market.trades,
                "index": market.index,
                "indexItems": market.index_items,
                "halfLifeDays": LIVE_HALF_LIFE_DAYS,
                "priorWeight": PRIOR_WEIGHT,
            }
            if market.index:
                notes.append(
                    f"reference prices blend {market.trades:,} live cycle {ctx.cycle} trades, "
                    f"weighted to the last {LIVE_HALF_LIFE_DAYS:g} days, with past cycles"
                )
            else:
                notes.append(
                    f"{market.index_items} of {LIVE_INDEX_MIN_ITEMS} basket items have traded "
                    "enough this cycle to read its price level, so live trades wait"
                )
        return {
            "stage": ctx.stage,
            "cycle": ctx.cycle,
            "referenceCurrency": ref,
            "referenceCurrencyId": ref_id,
            "referenceBasis": ("typical-cycle" if typical else "cycle") if index else None,
            **extra,
            "caveat": CAVEAT,
            "source": (
                f"#eco-trades {self.built.get('firstTrade')} to {self.built.get('lastTrade')}, "
                f"{self.built.get('observations', 0):,} trade lines"
            ),
            "notes": notes,
        }


def _typical_fields(ctx: LiveContext, spread: tuple[float, float] | None) -> dict[str, Any]:
    """What `price_by_stage` says when its medians are a typical cycle's (COI-4517)."""
    note = (
        f"cycle {ctx.cycle} has no indexed trades yet, "
        "so these are a typical past cycle's prices in credits"
    )
    if spread:
        note += f"; past cycles ran {spread[0]:.2f}x to {spread[1]:.2f}x of them"
    return {
        "basis": "typical-cycle",
        "indexRange": list(spread) if spread else None,
        "basisNote": note,
    }


def _unit(payload: dict[str, Any]) -> str:
    """The unit a `price_by_stage` median is in."""
    if payload.get("basis") == "typical-cycle":
        return "typical-cycle credits"
    return str(payload.get("currency"))


def _currency_name(currency: str | None, ctx: LiveContext) -> str | None:
    if not currency or currency in ("Barter", "unknown"):
        return None
    if _NUMERIC.match(currency):
        return ctx.currency_names.get(currency)
    return currency


@cache
def load() -> Norms | None:
    path = _bundled_data_path("eco_trades_norms.json.gz")
    if path is None:
        return None
    data = json.loads(gzip.decompress(path.read_bytes()))
    ids: dict[str, str] = {}
    baseline = _bundled_data_path("eco_trades_baseline.json.gz")
    if baseline is not None:
        for name, entry in json.loads(gzip.decompress(baseline.read_bytes()))["items"].items():
            if entry.get("itemId"):
                ids[entry["itemId"]] = name
    return Norms(data, ids)


_live_cache: dict[str, tuple[float, LiveContext]] = {}


async def _info(server: str | None) -> dict[str, Any]:
    from .server import fetch_eco_info

    return await fetch_eco_info(server)


def _admin_key() -> str | None:
    from .server import ADMIN_API_KEY_ENV, _get_admin_token

    return os.environ.get(ADMIN_API_KEY_ENV) or _get_admin_token()


async def _ledger_trades(server: str | None) -> list[LiveTrade]:
    from .trades import fetch_parsed_trades

    fetched = await fetch_parsed_trades(base_url=server, api_key=_admin_key())
    # A rollup's labels describe one representative event, so it prices nothing.
    return [
        LiveTrade(t.item, None if t.is_rollup else t.unit_price, t.currency, t.day)
        for t in fetched.parsed
        if t.item
    ]


async def _currency_names(server: str | None) -> dict[str, str]:
    from .currency import fetch_currency_id_map

    key = _admin_key()
    headers = admin_headers(server, key)
    async with httpx.AsyncClient(timeout=15.0) as client:
        return await fetch_currency_id_map(client, _normalize_admin_base(server), headers)


def cycle_from_info(info: dict[str, Any]) -> int | None:
    """The cycle number a server's /info description names, or None."""
    m = _CYCLE.search(_TAGS.sub("", str(info.get("Description") or "")))
    return int(m[1]) if m else None


async def live_context(
    server: str | None,
    *,
    fetch_info: Callable[[str | None], Awaitable[dict[str, Any]]] = _info,
    fetch_items: Callable[[str | None], Awaitable[Sequence[str | LiveTrade]]] = _ledger_trades,
    fetch_currency_names: Callable[[str | None], Awaitable[dict[str, str]]] = _currency_names,
) -> LiveContext:
    """The live cycle, stage, and market, cached for ten minutes per server. The stage
    is the highest upgrade in the current cycle's trade ledger, and the market is that
    ledger's priced rows. A fetcher may return bare item names, which price nothing."""
    home = server in (None, "") or _normalize_admin_base(server) == _normalize_admin_base(None)
    key = "" if home else _normalize_admin_base(server)
    hit = _live_cache.get(key)
    if hit and time.monotonic() - hit[0] < LIVE_TTL_S:
        return hit[1]
    norms = load()
    notes: list[str] = []
    cycle = norms.latest if norms else None
    try:
        info = await fetch_info(server)
        named = cycle_from_info(info)
        if named is not None:
            cycle = named
        else:
            notes.append("live cycle not named by the server, assuming the latest in the file")
    except Exception:  # a norm lookup must never break a price tool
        notes.append("server /info unreachable, assuming the latest cycle in the file")
    stage: str | None = None
    stage_known = False
    rows: list[LiveTrade] = []
    try:
        rows = [r if isinstance(r, LiveTrade) else LiveTrade(r) for r in await fetch_items(server)]
        items = [r.item for r in rows]
        if items:
            top = max((norms.stage_of(i) for i in items), default=0) if norms else 0
            stage, stage_known = (STAGES[top] if top else None), True
        else:
            notes.append("the trade ledger returned no rows, so the live stage is unknown")
    except Exception:  # a norm lookup must never break a price tool
        notes.append("trade ledger unreachable, so the live stage is unknown")
    try:
        names = await fetch_currency_names(server)
    except Exception:  # a norm lookup must never break a price tool
        names = {}
    if not names:
        notes.append("currency ids could not be named, so id-keyed prices get no multiple")
    market = norms.live_market(rows, names) if norms and home else None
    ctx = LiveContext(
        stage=stage,
        cycle=cycle,
        currency_names=names,
        home=home,
        notes=tuple(notes),
        stage_known=stage_known,
        market=market,
    )
    _live_cache[key] = (time.monotonic(), ctx)
    return ctx


# Every tool that lists an item price, and where. A path is dot-separated keys, and
# `key[]` walks a list. The object at the path gets `norm`, pricing the named field
# (none when the field is ""). Item and currency come from the object, else from the
# nearest ancestor holding one. A priced object under a normed row for the same item
# (an offer under its item's row) shares that row's norm rather than repeating it.
PriceSpec = tuple[str, str]
PRICE_FIELDS: dict[str, tuple[PriceSpec, ...]] = {
    "get_trades": (("trades[]", "unitPrice"),),
    "get_market": (("markets[]", "medianPrice"),),
    "get_stores": (
        ("stores[].topItems[]", "avgUnitPrice"),
        ("traders[].topSells[]", "avgUnitPrice"),
        ("traders[].topBuys[]", "avgUnitPrice"),
    ),
    "find_trade": (
        ("cheapest[]", "cheapest"),
        ("resale[]", "best"),
        ("arbitrage[]", ""),
        ("supplyGaps[]", "buyPrice"),
        ("marketSummaries[]", "cheapestSell"),
    ),
    "price_recipe": (
        ("recipes[].cost", "perUnitCost"),
        ("recipes[].cost.ingredients[]", "unitCost"),
    ),
    "get_recipes": (
        ("recipes[].cost", "perUnitCost"),
        ("recipes[].cost.ingredients[]", "unitCost"),
    ),
    # SPA data routes, not MCP tools. Their pages show the same prices.
    "/preview/item.json": (("", ""),),
    "/preview/items.json": (("items[]", ""),),
    "/preview/tag-prices.json": (("members[]", ""), ("members[].offer", "price")),
    "/preview/price-history.json": (("", "distribution.median"),),
}

# Every other tool, named so a new tool has to be placed in one list or the other.
NO_PRICE_TOOLS = frozenset(
    {
        "get_server_status",
        "get_currency",
        "get_civics",
        "get_progression",
        "get_world",
        "get_mods",
        "get_species",
        "explain_item",
        "get_crafting_atlas",
        "get_region",
        "get_climate",
        "get_government",
        # Its stages are the norm on one basis. Attaching `norm` would add this
        # cycle own median and quartiles beside them.
        "price_by_stage",
    }
)

_ITEM_KEYS = ("item", "product")
_CURRENCY_KEYS = ("currency",)


def _get(obj: dict[str, Any], dotted: str) -> Any:
    for part in dotted.split("."):
        if not isinstance(obj, dict):
            return None
        obj = obj.get(part)  # type: ignore[assignment]
    return obj


def _visit(node: Any, parts: list[str], inherited: tuple[str | None, str | None], fn: Any) -> None:
    if not isinstance(node, dict):
        return
    item = next((node[k] for k in _ITEM_KEYS if isinstance(node.get(k), str)), inherited[0])
    cur = next((node[k] for k in _CURRENCY_KEYS if isinstance(node.get(k), str)), inherited[1])
    if not parts:
        fn(node, item, cur)
        return
    head, rest = parts[0], parts[1:]
    if head.endswith("[]"):
        for child in node.get(head[:-2]) or []:
            _visit(child, rest, (item, cur), fn)
    else:
        _visit(node.get(head), rest, (item, cur), fn)


def add_past_items(
    payload: dict[str, Any], catalog: Catalog = (), norms: Norms | None = None
) -> None:
    """Rows on the `/items` payload for every item a past cycle priced and this cycle
    has not touched, so the directory lists a usual price for each (COI-5360)."""
    norms = norms or load()
    if norms is None:
        return
    rows = payload["items"]
    have = {norms.key(r["item"]) for r in rows}
    for name, item_id in sorted(norms.item_ids(catalog).items()):
        if name not in have and norms.all_stages.get(name):
            row = {"item": item_id, "tradeCount": 0, "tradeVolume": 0.0, "craftCount": 0.0}
            rows.append({**row, "pastOnly": True})
    payload["totalItems"] = len(rows)


def annotate(route: str, payload: Any, ctx: LiveContext, norms: Norms | None = None) -> bool:
    """Attach `norm` to every priced object `route` lists, and `normContext` once.
    Returns whether the route lists prices at all."""
    specs = PRICE_FIELDS.get(route)
    norms = norms or load()
    if not specs or norms is None or not isinstance(payload, dict):
        return False

    for path, price_key in specs:

        def attach(obj: dict[str, Any], item: str | None, cur: str | None, key: str = price_key):
            price = _get(obj, key) if key else None
            obj["norm"] = norms.lookup(
                item, price if isinstance(price, int | float) else None, cur, ctx
            )

        _visit(payload, [p for p in path.split(".") if p], (None, None), attach)
    payload["normContext"] = norms.context(ctx)
    return True


# Keys that make an object a listed item price, for the check that nothing slips.
PRICE_KEYS = frozenset(
    {
        "unitPrice",
        "medianPrice",
        "avgUnitPrice",
        "price",
        "cheapest",
        "best",
        "buyPrice",
        "cheapestSell",
        "perUnitCost",
        "unitCost",
        "bestUnitPrice",
    }
)


def unnormed(payload: Any) -> list[str]:
    """Paths of priced objects, with an item of their own or an ancestor's, that
    carry no `norm`. The acceptance check: empty for every price-returning payload."""
    misses: list[str] = []

    def walk(node: Any, path: str, item: str | None, normed: str | None) -> None:
        if isinstance(node, list):
            for i, child in enumerate(node):
                walk(child, f"{path}[{i}]", item, normed)
            return
        if not isinstance(node, dict):
            return
        item = next((node[k] for k in _ITEM_KEYS if isinstance(node.get(k), str)), item)
        if "norm" in node:
            normed = item
        priced = any(isinstance(node.get(k), int | float) for k in PRICE_KEYS)
        if priced and item is not None and normed != item:
            misses.append(path or "$")
        for k, v in node.items():
            if k not in ("norm", "normContext"):
                walk(v, f"{path}.{k}", item, normed)

    walk(payload, "", None, None)
    return misses


def _stage_reply(payload: dict[str, Any]) -> str:
    """The one-line answer `{{reply}}` templates. Kept terse so an item with every
    stage traded still fits the 280-character template cap."""
    if payload.get("resolved") is None:
        text = payload.get("note") or f"Couldn't match {payload.get('query')!r} to one Eco item."
        note = payload.get("note") or ""
        if payload.get("candidates") and (not note or note.endswith(":")):
            joiner = " " if note else " Items with that word: "
            text += joiner + ", ".join(payload["candidates"]) + "."
        return str(text)
    if not payload.get("traded", True):
        return f"{payload['item']} has no recorded trades."
    if payload.get("note"):
        return f"{payload['item']}: {payload['note']}."
    if not payload["stages"]:
        # Traded, but only in currencies with no basket index to compare.
        count = payload.get("trades", 0)
        plural = "" if count == 1 else "s"
        return (
            f"{payload['item']} has {count} recorded trade{plural}, none in a comparable "
            "currency, so no median."
        )
    # Grouped by tier so the stage number alone repeats: every item then fits.
    # `~` marks an estimate. Its thin count stays in the payload, not the line.
    tiers: dict[str, list[str]] = {}
    for row in payload["stages"]:
        tier, _, number = row["stage"].partition(" ")
        tiers.setdefault(tier, []).append(f"{number} {_figure(row, short=True)}".lstrip())
    groups = [
        f"no upgrade {rows[0]}" if tier == "none" else f"{tier} " + ", ".join(rows)
        for tier, rows in tiers.items()
    ]
    floor = payload.get("firstTradedStage")
    tail = f" None before {floor}." if floor and floor != STAGES[0] else ""
    # "typical credits" is as long as "median Spectres", so the longest item still
    # fits the cap; `basisNote` carries the full wording.
    typical = payload.get("basis") == "typical-cycle"
    unit = "typical credits" if typical else f"median {payload['currency']}"
    head = f"{payload['item']} {unit} by stage (trades, ~est.): "
    lead = _stage_lead(payload)
    if lead is None:
        return head + ". ".join(groups) + "." + tail
    # A qualifier leads, and the ladder follows while the cap allows.
    text = lead
    for count in range(len(groups), 0, -1):
        longer = f"{lead} By stage (trades, ~est.): " + ". ".join(groups[:count]) + "."
        if len(longer + tail) <= 280:
            return longer + tail
    return text


def _figure(row: dict[str, Any], short: bool = False) -> str:
    if row["median"] is None:
        return "?"
    if row["estimated"]:
        short_form = f"~{row['median']:.2f}"
        return short_form if short else f"{short_form} estimated ({row['n']} trades)"
    return (
        f"{row['median']:.2f} ({row['n']})" if short else f"{row['median']:.2f} ({row['n']} trades)"
    )


def _stage_lead(payload: dict[str, Any]) -> str | None:
    """The qualifier's own line: its median, or why there is none."""
    if "stageQuery" not in payload:
        return None
    asked = payload.get("stage")
    shown = f" ({payload['stageShorthand']})" if payload.get("stageShorthand") else ""
    if asked is None:
        return f"{payload['stageQuery']!r} is not an upgrade stage."
    floor = payload.get("firstTradedStage")
    if floor and STAGES.index(asked) < STAGES.index(floor):
        return (
            f"{payload['item']} was never traded before {floor}, so nothing at {asked}{shown}, "
            "the market price at that world stage, not your cost to craft with that module."
        )
    row = next((r for r in payload["stages"] if r["stage"] == asked), None)
    if row is None or row["median"] is None:
        return f"{payload['item']} has no price at {asked}{shown}."
    return (
        f"{payload['item']} at {asked}{shown}: {_figure(row)} median {_unit(payload)}, "
        "the market price at that world stage, not your cost to craft with that module."
    )


def price_by_stage_markdown(payload: dict[str, Any]) -> str:
    """The readable block for `price_by_stage`: one line per stage, nothing else priced."""
    if payload.get("kind") == "tag":
        from .tag_words import tag_markdown

        return tag_markdown(payload)
    if payload.get("resolved") is None or not payload.get("traded", True):
        return str(payload["reply"])
    head = f"**{payload['item']}**, median trade price per upgrade stage"
    lines = [f"{head} in {_unit(payload)}"]
    for key in ("note", "basisNote"):
        if payload.get(key):
            lines.append(payload[key])
    if (lead := _stage_lead(payload)) is not None:
        lines.append(lead)
    for row in payload["stages"]:
        lines.append(f"- {row['stage']}: {_figure(row)}")
    floor = payload.get("firstTradedStage")
    if floor and floor != STAGES[0]:
        lines.append(f"Never traded before {floor}, so no price below it.")
    return "\n".join(lines)
