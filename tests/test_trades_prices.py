"""The per-item sale price file keeps every observation and nothing that names a person."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from scripts.trades_baseline import _anonymous
from scripts.trades_prices import merge, prices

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
    assert set(data["source"]) - {"mergedThrough"} == {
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


def _file() -> dict:
    day = lambda d: int((T0 + timedelta(days=d)).timestamp())  # noqa: E731
    return {
        "source": {},
        "cycles": [
            {"cycle": 1, "start": "2025-12-01", "end": "2025-12-20"},
            {"cycle": 2, "start": "2026-01-01", "end": "2026-01-03"},
        ],
        "items": {"Iron Bar": {"1": [[day(-20), 9.0]], "2": [[day(0), 0.6], [day(1), 0.6]]}},
    }


def test_merge_adds_only_what_the_file_holds_fewer_of_and_counts_repeats() -> None:
    existing = _file()
    # The overlap repeats day 0 and day 1 (both held), adds a second sale in one second at
    # one price, a sale of a new item, a new day, and an observation older than the cycle.
    fresh = [
        _o(0, "Iron Bar", 0.6),
        _o(1, "Iron Bar", 0.6),
        _o(1, "Iron Bar", 0.6),
        _o(2, "Iron Bar", 0.88),
        _o(2.5, "Corn", 0.2),
        _o(-30, "Iron Bar", 5.0),
    ]
    merged, added = merge(existing, fresh)
    assert added == 3
    day = lambda d: int((T0 + timedelta(days=d)).timestamp())  # noqa: E731
    assert merged["items"]["Iron Bar"]["2"] == [
        [day(0), 0.6],
        [day(1), 0.6],
        [day(1), 0.6],
        [day(2), 0.88],
    ]
    assert merged["items"]["Corn"]["2"] == [[day(2.5), 0.2]]
    assert merged["items"]["Iron Bar"]["1"] == existing["items"]["Iron Bar"]["1"]
    assert merged["cycles"][-1]["end"] == "2026-01-03"
    # Running it again with the same fetch adds nothing.
    assert merge(merged, fresh)[1] == 0


def test_a_names_free_message_keeps_the_lines_and_drops_title_payer_and_currency() -> None:
    message = {
        "id": "7",
        "timestamp": "2026-12-27T05:00:00+00:00",
        "author": {"username": "eco-sirens"},
        "embeds": [
            {
                "title": "[Admin]someplayer traded at Somebody'sStore",
                "fields": [
                    {"name": "Sold", "value": "3 X Iron Bar * 0.6 = 1.8\n\nTotal = 1.8"},
                    {
                        "name": "Result",
                        "value": "*[Admin]someplayer* paid 1.8 *someplayer Credit*.",
                    },
                ],
            }
        ],
    }
    out = _anonymous(message)
    assert "someplayer" not in str(out) and "Somebody" not in str(out)
    assert out["embeds"][0]["fields"][0]["value"].startswith("3 X Iron Bar * 0.6 = 1.8")
    assert out["id"] == "7" and out["timestamp"] == message["timestamp"]
