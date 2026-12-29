"""Cycle segmentation, upgrade stage, and norms over synthetic trade lines."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from scripts.trades_norms import STAGES, norms, segment, upgrade_stage

T0 = datetime(2026, 1, 1, tzinfo=UTC)


def _o(day: float, item: str, unit: float, cur: str) -> dict:
    return {
        "item": item,
        "qty": 1.0,
        "unit": unit,
        "cur": cur,
        "side": "sold",
        "ts": (T0 + timedelta(days=day)).isoformat(),
    }


def _two_cycles() -> list[dict]:
    """Cycle A trades in Souls for 40 days, a 4-day gap, then cycle B in Sparks at
    ten times the price. One Lumber and eight Brick trade every day in both, enough
    volume for a turnover window."""
    obs = []
    for d in range(40):
        obs += [_o(d, "Lumber", 2.0, "Souls"), *[_o(d, "Brick", 1.0, "Souls")] * 8]
    for d in range(44, 90):
        obs += [_o(d, "Lumber", 20.0, "Sparks"), *[_o(d, "Brick", 10.0, "Sparks")] * 8]
    return obs


def test_upgrade_stage_folds_every_module_into_its_tier() -> None:
    """COI-6393: numbered, Scholars, Eco 14 and specialist modules all name their tier."""
    assert upgrade_stage("Basic Upgrade 1") == 1
    assert upgrade_stage("Scholars Basic Upgrade 4") == 1
    assert upgrade_stage("Advanced Upgrade 1") == 2
    assert upgrade_stage("Modern Upgrade 4") == 3
    assert upgrade_stage("Basic Upgrade") == 1
    assert upgrade_stage("Mining Advanced Upgrade") == 2
    # The specialist table, not the name: Smelting is Advanced, Advanced Masonry is Modern.
    assert upgrade_stage("Smelting Upgrade") == 2
    assert upgrade_stage("Advanced Masonry Upgrade") == 3
    assert upgrade_stage("Iron Bar") == 0
    assert STAGES == ("none", "Basic", "Advanced", "Modern")


def test_segment_finds_the_currency_turnover_and_snaps_to_the_gap() -> None:
    cycles = segment(_two_cycles(), latest_cycle=14)
    assert [c["cycle"] for c in cycles] == [13, 14]
    assert cycles[1]["start"] == (T0 + timedelta(days=44)).date().isoformat()
    assert cycles[1]["boundary"] == "activity-gap+currency-turnover"
    assert cycles[0]["boundary"] == "first-trade"


def test_a_currency_change_inside_one_cycle_is_not_a_boundary() -> None:
    obs = [_o(d, "Lumber", 2.0, "Souls") for d in range(60) for _ in range(10)]
    obs += [_o(d, "Brick", 3.0, "Sparks") for d in range(30, 60) for _ in range(10)]
    assert len(segment(obs, latest_cycle=14)) == 1


def test_stage_is_the_highest_upgrade_traded_so_far_and_never_falls() -> None:
    obs = _two_cycles()
    obs += [_o(9.5, "Basic Upgrade 2", 50, "Souls"), _o(20.5, "Basic Upgrade 1", 40, "Souls")]
    # An Advanced module on the last day keeps this 40-day cycle staged (COI-6393).
    obs += [_o(39.5, "Advanced Upgrade 1", 60, "Souls")]
    out = norms(obs, latest_cycle=14)
    lumber = out["items"]["Lumber"]["cycles"]["13"]["stages"]
    assert lumber["none"]["Souls"]["n"] == 10
    assert lumber["Basic"]["Souls"]["n"] == 30
    onset = out["cycles"][0]["stageOnsetDay"]
    assert onset == {"Basic": 9.5, "Advanced": 39.5}
    # Cycle 14 never trades an upgrade, so it has no stage onsets and no stage buckets.
    assert out["items"]["Lumber"]["cycles"]["14"]["stages"] == {}
    assert out["items"]["Lumber"]["cycles"]["14"]["byCurrency"]["Sparks"]["n"] == 46


def test_the_cross_cycle_view_cancels_the_currency_level() -> None:
    upgrades = [
        # Advanced modules keep both long cycles staged (COI-6393).
        _o(39.5, "Advanced Upgrade 1", 50, "Souls"),
        _o(89.5, "Advanced Upgrade 1", 500, "Sparks"),
    ]
    out = norms([*_two_cycles(), *upgrades], latest_cycle=14)
    by_cycle = {c["cycle"]: c for c in out["cycles"]}
    assert by_cycle[13]["primaryCurrency"] == "Souls"
    assert by_cycle[14]["primaryCurrency"] == "Sparks"
    ratio = by_cycle[14]["basketIndex"] / by_cycle[13]["basketIndex"]
    assert ratio == pytest.approx(10.0, rel=1e-3)
    cross = out["items"]["Lumber"]["crossCycle"]["none"]
    assert cross["cycles"] == 2
    per = out["items"]["Lumber"]["cycles"]
    assert per["13"]["byCurrency"]["Souls"]["median"] == 2.0
    assert per["14"]["byCurrency"]["Sparks"]["median"] == 20.0
    assert cross["median"] == pytest.approx(2.0 / by_cycle[13]["basketIndex"], rel=1e-3)


def test_a_long_idle_gap_splits_even_when_currency_names_recur() -> None:
    # Personal credits keep their player's name from one cycle to the next.
    obs = [_o(d, "Lumber", 2.0, "Theo Credit") for d in range(40)]
    obs += [_o(d, "Lumber", 3.0, "Theo Credit") for d in range(70, 110)]
    cycles = segment(obs, latest_cycle=14)
    assert [c["boundary"] for c in cycles] == ["first-trade", "activity-gap"]
    assert cycles[1]["idleDaysBefore"] == 30
    assert cycles[0]["end"] == (T0 + timedelta(days=39)).date().isoformat()


def test_a_long_cycle_that_never_trades_past_basic_stays_out_of_the_stage_buckets() -> None:
    """COI-6393: Eco 14 modules rarely sell, so a five-week cycle stuck at Basic is unstaged."""
    obs = _two_cycles()
    obs += [_o(9.5, "Basic Upgrade", 50, "Souls"), _o(50.0, "Basic Upgrade", 50, "Sparks")]
    obs += [_o(60.0, "Mining Advanced Upgrade", 80, "Sparks")]
    out = norms(obs, latest_cycle=14)
    # Cycle 13 runs 40 days and only ever shows Basic, so it keeps no stage buckets.
    assert out["items"]["Lumber"]["cycles"]["13"]["stages"] == {}
    assert out["items"]["Lumber"]["cycles"]["13"]["byCurrency"]["Souls"]["n"] == 40
    # Cycle 14 reaches Advanced through a specialist module, so it is staged.
    assert {"Basic", "Advanced"} <= set(out["items"]["Lumber"]["cycles"]["14"]["stages"])
