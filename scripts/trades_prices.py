"""Every sale price per item and cycle from the #eco-trades history (COI-5841).

Builds `data/eco_trades_prices.json.gz` from the same raw dump as the baseline
(`just trades-baseline prices <dump> --latest-cycle N`). The item page lists these numbers
beside the live ledger's, so the file keeps an item, a price, a cycle and a time and nothing
else: no player, store or currency name leaves the dump.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import UTC, datetime

from scripts.trades_norms import _ts, assign, segment

# Prices are the embed's displayed unit price, which Discord rounds to two places.
DECIMALS = 4


def prices(obs: list[dict], latest_cycle: int) -> dict:
    """`items[name][cycle]` holds `[epoch seconds, unit price]` pairs, oldest first."""
    cycles = segment(obs, latest_cycle)
    assign(obs, cycles)
    items: dict[str, dict[str, list[list[float]]]] = defaultdict(lambda: defaultdict(list))
    for o in sorted(obs, key=_ts):
        items[o["item"]][str(o["cycle"])].append(
            [int(_ts(o).timestamp()), round(o["unit"], DECIMALS)]
        )
    return {
        "cycles": [{k: c[k] for k in ("cycle", "start", "end")} for c in cycles],
        "items": {name: dict(by_cycle) for name, by_cycle in sorted(items.items())},
    }


def merge(existing: dict, obs: list[dict]) -> tuple[dict, int]:
    """Append newly fetched observations to the latest cycle, returning the file and rows added.

    Only the latest cycle grows, so an observation older than its start is ignored: a new cycle
    needs a full rebuild, where `segment` can find the boundary. Rows already in the file are
    kept by count, not by identity: two sales in one second at one price are two rows, so a
    fetch that overlaps the file adds only what the file holds fewer of."""
    cycle = existing["cycles"][-1]
    start = int(datetime.fromisoformat(cycle["start"]).replace(tzinfo=UTC).timestamp())
    fresh: dict[str, Counter[tuple[int, float]]] = defaultdict(Counter)
    for o in obs:
        epoch = int(_ts(o).timestamp())
        if epoch >= start:
            fresh[o["item"]][(epoch, round(o["unit"], DECIMALS))] += 1
    items = {
        name: {c: list(rows) for c, rows in by.items()} for name, by in existing["items"].items()
    }
    key, added, newest = str(cycle["cycle"]), 0, 0
    for name, wanted in fresh.items():
        rows = items.setdefault(name, {}).setdefault(key, [])
        have = Counter((int(r[0]), float(r[1])) for r in rows)
        for (epoch, price), n in wanted.items():
            extra = n - have[(epoch, price)]
            rows.extend([[epoch, price]] * max(0, extra))
            added += max(0, extra)
            newest = max(newest, epoch)
        rows.sort(key=lambda r: r[0])
    if newest:
        cycle = {
            **cycle,
            "end": max(cycle["end"], datetime.fromtimestamp(newest, UTC).date().isoformat()),
        }
    return {
        **existing,
        "cycles": [*existing["cycles"][:-1], cycle],
        "items": dict(sorted(items.items())),
    }, added
