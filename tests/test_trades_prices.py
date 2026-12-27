"""The per-item sale price file keeps every observation and nothing that names a person."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from scripts.trades_prices import prices

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _o(day: float, item: str, unit: float, cur: str = "Souls") -> dict:
    return {
        "item": item,
        "qty": 3.0,
        "unit": unit,
        "cur": cur,
        "side": "sold",
        "ts": (T0 + timedelta(days=day)).isoformat(),
    }


def _two_cycles() -> list[dict]:
    obs = []
    for d in range(40):
        obs += [_o(d, "Lumber", 2.0), *[_o(d, "Brick", 1.0)] * 8]
    for d in range(44, 90):
        obs += [_o(d, "Lumber", 20.0, "Sparks"), *[_o(d, "Brick", 10.0, "Sparks")] * 8]
    return obs


def test_every_observation_is_kept_by_cycle_repeats_included() -> None:
    obs = _two_cycles()
    out = prices(obs, latest_cycle=14)
    lumber = out["items"]["Lumber"]
    assert set(lumber) == {"13", "14"}
    assert len(lumber["13"]) == 40 and len(lumber["14"]) == 46
    assert len(out["items"]["Brick"]["13"]) == 40 * 8
    kept = sum(len(rows) for by_cycle in out["items"].values() for rows in by_cycle.values())
    assert kept == len(obs)


def test_each_row_is_a_time_and_a_price_oldest_first() -> None:
    rows = prices(_two_cycles(), latest_cycle=14)["items"]["Lumber"]["13"]
    assert rows[0] == [int(T0.timestamp()), 2.0]
    assert [r[0] for r in rows] == sorted(r[0] for r in rows)


def test_no_name_leaves_the_dump() -> None:
    out = prices(_two_cycles(), latest_cycle=14)
    text = str(out)
    assert "Souls" not in text and "Sparks" not in text
    assert set(out["cycles"][0]) == {"cycle", "start", "end"}


def test_the_shipped_file_holds_only_items_cycles_times_and_prices() -> None:
    import gzip
    import json
    from pathlib import Path

    data = json.loads(
        gzip.decompress(
            (Path(__file__).parent.parent / "data" / "eco_trades_prices.json.gz").read_bytes()
        )
    )
    assert set(data) == {"_comment", "source", "cycles", "items"}
    assert set(data["source"]) == {
        "channel",
        "messages",
        "observations",
        "unparsedLines",
        "firstTrade",
        "lastTrade",
        "latestCycleAnchor",
    }
    for by_cycle in data["items"].values():
        for cycle, rows in by_cycle.items():
            assert cycle.isdigit()
            assert all(len(r) == 2 and all(isinstance(v, int | float) for v in r) for r in rows)
