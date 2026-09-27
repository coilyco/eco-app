"""Cycle- and upgrade-stage-relative price norms from the #eco-trades history.

Builds `data/eco_trades_norms.json.gz` from the same raw dump as the baseline
(`just trades-baseline norms <dump>`). Kai's spec, method and caveats:
docs/trades-norms.md. teable:coilyco-gaming/eco-app#6215.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta

# Every cycle's players mint their own currencies, so these two never mark one.
NOT_A_CURRENCY = frozenset({"Barter", "unknown"})
WINDOW_DAYS = 7
TURNOVER_MIN = 0.5
MIN_CYCLE_DAYS = 21
GAP_SNAP_DAYS = 3
BASKET_MIN_OBS = 5
BASKET_CYCLE_SHARE = 0.75

UPGRADE = re.compile(r"^(?:Scholars )?(Basic|Advanced|Modern) Upgrade ([1-4])$")
TIERS = ("Basic", "Advanced", "Modern")
STAGES = ("none", *(f"{tier} {n}" for tier in TIERS for n in range(1, 5)))


def _ts(o: dict) -> datetime:
    return datetime.fromisoformat(o["ts"]).astimezone(UTC)


def upgrade_stage(item: str) -> int:
    """1-12 for Basic 1 through Modern 4, Scholars folded in; 0 for anything else."""
    m = UPGRADE.match(item)
    return TIERS.index(m[1]) * 4 + int(m[2]) if m else 0


def _turnover(days: list[date], by_day: dict[date, Counter], first: dict, last: dict) -> dict:
    """Per day, the least of the share of the prior week in currencies that end before
    it and the share of the next week in currencies that start on or after it."""
    scores = {}
    week = timedelta(days=WINDOW_DAYS)
    for b in days:
        before: Counter[str] = Counter()
        after: Counter[str] = Counter()
        for d, cur_counts in by_day.items():
            if b - week <= d < b:
                before.update(cur_counts)
            elif b <= d < b + week:
                after.update(cur_counts)
        nb, na = sum(before.values()), sum(after.values())
        if not nb or not na:
            continue
        gone = sum(n for c, n in before.items() if last[c] < b) / nb
        new = sum(n for c, n in after.items() if first[c] >= b) / na
        scores[b] = min(gone, new)
    return scores


def segment(obs: list[dict], latest_cycle: int) -> list[dict]:
    """Split the history into cycles. Each boundary is a day where currency turnover
    peaks, snapped to the end of an activity gap when one is within a few days."""
    by_day: dict[date, Counter] = defaultdict(Counter)
    first: dict[str, date] = {}
    last: dict[str, date] = {}
    active: set[date] = set()
    for o in obs:
        d = _ts(o).date()
        active.add(d)
        if o["cur"] in NOT_A_CURRENCY:
            continue
        by_day[d][o["cur"]] += 1
        first[o["cur"]] = min(first.get(o["cur"], d), d)
        last[o["cur"]] = max(last.get(o["cur"], d), d)
    if not active:
        return []
    start, end = min(active), max(active)
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    scores = _turnover(days, by_day, first, last)

    # Non-maximum suppression: strongest turnover first, nothing within a cycle length.
    chosen: list[date] = []
    for b, score in sorted(scores.items(), key=lambda kv: -kv[1]):
        if score < TURNOVER_MIN or b == start:
            continue
        if all(abs((b - c).days) >= MIN_CYCLE_DAYS for c in chosen):
            chosen.append(b)
    boundaries = []
    for b in sorted(chosen):
        idle = [
            d
            for d in days
            if abs((d - b).days) <= GAP_SNAP_DAYS and d not in active and d + timedelta(1) in active
        ]
        if idle:
            snapped = max(idle) + timedelta(days=1)
            boundaries.append((snapped, "currency-turnover+activity-gap", scores[b]))
        else:
            boundaries.append((b, "currency-turnover", scores[b]))

    edges = [(start, "first-trade", None), *boundaries]
    cycles = []
    for i, (b, method, score) in enumerate(edges):
        stop = edges[i + 1][0] if i + 1 < len(edges) else end + timedelta(days=1)
        cycles.append(
            {
                "cycle": latest_cycle - (len(edges) - 1 - i),
                "start": b.isoformat(),
                "end": (stop - timedelta(days=1)).isoformat(),
                "boundary": method,
                "turnover": round(score, 3) if score is not None else None,
            }
        )
    return cycles


def assign(obs: list[dict], cycles: list[dict]) -> None:
    """Tag every observation with its cycle and the upgrade stage reached so far."""
    starts = [(date.fromisoformat(c["start"]), c) for c in cycles]
    reached: dict[int, int] = defaultdict(int)
    onsets: dict[int, dict[int, datetime]] = defaultdict(dict)
    for o in sorted(obs, key=_ts):
        when = _ts(o)
        cycle = next(c for s, c in reversed(starts) if s <= when.date())
        n = cycle["cycle"]
        stage = upgrade_stage(o["item"])
        if stage > reached[n]:
            reached[n] = stage
            onsets[n].setdefault(stage, when)
        o["cycle"], o["stage"] = n, reached[n]
    for c in cycles:
        begin = datetime.combine(date.fromisoformat(c["start"]), datetime.min.time(), UTC)
        c["stageOnsetDay"] = {
            STAGES[s]: round((t - begin).total_seconds() / 86400, 1)
            for s, t in sorted(onsets[c["cycle"]].items())
        }


def _q(xs: list[float], q: float) -> float:
    if len(xs) == 1:
        return xs[0]
    return statistics.quantiles(xs, n=4, method="inclusive")[0 if q < 0.5 else 2]


def stats(units: list[float]) -> dict:
    xs = sorted(units)
    return {
        "n": len(xs),
        "median": round(statistics.median(xs), 4),
        "p25": round(_q(xs, 0.25), 4),
        "p75": round(_q(xs, 0.75), 4),
    }


def _geomean(xs: list[float]) -> float:
    return math.exp(statistics.fmean(math.log(x) for x in xs))


def basket_index(obs: list[dict], primary: dict[int, str]) -> tuple[dict[int, float], list[str]]:
    """Each cycle's price level in its primary currency, chained over a common basket
    so a missing item does not move it. 1.0 is the level of a typical cycle."""
    medians: dict[str, dict[int, float]] = defaultdict(dict)
    groups: dict[tuple[str, int], list[float]] = defaultdict(list)
    for o in obs:
        if primary.get(o["cycle"]) == o["cur"]:
            groups[(o["item"], o["cycle"])].append(o["unit"])
    for (item, cycle), units in groups.items():
        m = statistics.median(units)
        if len(units) >= BASKET_MIN_OBS and m > 0:
            medians[item][cycle] = m
    need = math.ceil(BASKET_CYCLE_SHARE * len(primary))
    basket = sorted(i for i, by_cycle in medians.items() if len(by_cycle) >= need)
    ratios: dict[int, list[float]] = defaultdict(list)
    for item in basket:
        level = _geomean(list(medians[item].values()))
        for cycle, m in medians[item].items():
            ratios[cycle].append(m / level)
    return {c: round(_geomean(r), 4) for c, r in ratios.items()}, basket


def norms(obs: list[dict], latest_cycle: int) -> dict:
    cycles = segment(obs, latest_cycle)
    assign(obs, cycles)
    per_cycle_cur: dict[int, Counter] = defaultdict(Counter)
    for o in obs:
        if o["cur"] not in NOT_A_CURRENCY:
            per_cycle_cur[o["cycle"]][o["cur"]] += 1
    primary = {c: cur.most_common(1)[0][0] for c, cur in per_cycle_cur.items()}
    index, basket = basket_index(obs, primary)
    for c in cycles:
        c["primaryCurrency"] = primary.get(c["cycle"])
        c["basketIndex"] = index.get(c["cycle"])
        c["observations"] = sum(per_cycle_cur[c["cycle"]].values())

    cyc: dict[tuple, list[float]] = defaultdict(list)
    stg: dict[tuple, list[float]] = defaultdict(list)
    for o in obs:
        cyc[(o["item"], o["cycle"], o["cur"])].append(o["unit"])
        stg[(o["item"], o["cycle"], o["stage"], o["cur"])].append(o["unit"])
    items: dict[str, dict] = defaultdict(lambda: {"cycles": {}, "crossCycle": {}})
    for (item, cycle, cur), units in cyc.items():
        slot = items[item]["cycles"].setdefault(str(cycle), {"byCurrency": {}, "stages": {}})
        slot["byCurrency"][cur] = stats(units)
    cross: dict[tuple[str, int], list[tuple[float, int]]] = defaultdict(list)
    for (item, cycle, stage, cur), units in stg.items():
        slot = items[item]["cycles"][str(cycle)]["stages"].setdefault(STAGES[stage], {})
        slot[cur] = stats(units)
        if primary.get(cycle) == cur and index.get(cycle):
            cross[(item, stage)].append((statistics.median(units) / index[cycle], len(units)))
    for (item, stage), points in cross.items():
        items[item]["crossCycle"][STAGES[stage]] = {
            "median": round(statistics.median(p for p, _ in points), 4),
            "cycles": len(points),
            "n": sum(n for _, n in points),
        }
    return {
        "cycles": cycles,
        "basket": basket,
        "items": {k: items[k] for k in sorted(items, key=str.lower)},
    }
