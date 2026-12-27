"""Every sale price per item and cycle from the #eco-trades history (COI-5841).

Builds `data/eco_trades_prices.json.gz` from the same raw dump as the baseline
(`just trades-baseline prices <dump> --latest-cycle N`). The item page lists these numbers
beside the live ledger's, so the file keeps an item, a price, a cycle and a time and nothing
else: no player, store or currency name leaves the dump.
"""

from __future__ import annotations

from collections import defaultdict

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
