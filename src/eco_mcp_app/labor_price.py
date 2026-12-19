"""What one labor calorie costs, the one place cost and ROI read it from (COI-5374).

Eco charges calories for every craft, and a recipe that ignores them overstates
its return. The rate is the community convention players have quoted since
2024, 1 currency per 1,000 calories. A market-derived rate (food price per
1,000 calories from recent sales) can replace `calorie_rate` without touching
its callers, which read only the per-calorie price and the method label.
"""

from __future__ import annotations

from typing import Any

CALORIE_PRICE_PER_1000 = 1.0
CALORIE_PRICE_METHOD = "community convention"


def calorie_price() -> float:
    """Currency per labor calorie."""
    return CALORIE_PRICE_PER_1000 / 1000


def calorie_rate(override: float | None = None) -> dict[str, Any]:
    """The rate in force and how it was set, for a payload to show beside the number."""
    per = calorie_price() if override is None else override
    return {
        "perCalorie": per,
        "per1000Calories": round(per * 1000, 6),
        "method": CALORIE_PRICE_METHOD if override is None else "set in the request",
    }
