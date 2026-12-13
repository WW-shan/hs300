import importlib.util
from pathlib import Path

import pytest


@pytest.fixture
def runner(monkeypatch):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    monkeypatch.syspath_prepend(str(scripts))
    spec = importlib.util.spec_from_file_location(
        "r698", scripts / "research_r698_holding_overlap.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


DAYS = [f"2024-01-{d:02d}" for d in (2, 3, 4, 5, 8, 9, 10, 11, 12, 15)]


def trade(symbol, pnl, start, end):
    return dict(
        symbol=symbol,
        entry_date=DAYS[start],
        exit_date=DAYS[end],
        duration=end - start,
        pnl_amount=pnl,
        entry_value=100,
        exit_value=100 + pnl,
        exit_reason="end",
    )


def test_half_open_trading_days_and_profit_weighted_majority(runner):
    control = [trade("A", 1, 2, 6), trade("B", 2, 2, 6), trade("C", 3.01, 2, 6)]
    candidate = [
        trade("A", 10, 0, 2),  # Both touching endpoints are outside [2, 6).
        trade("A", 11, 6, 9),
        trade("B", -1.25, 5, 8),
        trade("C", 0.04, 4, 6),  # Two of four sessions despite the weekend.
        trade("X", 50, 1, 7),
    ]
    row = runner.analyze(control, candidate, DAYS, 601)
    assert row["buckets"] == {
        "none": {"count": 1, "profit_cents": 100},
        "partial": {"count": 1, "profit_cents": 200},
        "majority": {"count": 1, "profit_cents": 301},
    }
    assert row["missed_cents"] == 601
    assert row["covered_cents"] == 301
    assert row["supported"] is True
    assert row["overlap_candidate_net_cents"] == -121


def test_union_combines_separate_intervals_without_counting_shared_days_twice(runner):
    control = [trade("A", 3, 1, 9), trade("B", 3, 1, 9)]
    candidate = [
        trade("A", 1, 2, 4),
        trade("A", 2, 6, 8),  # Union covers four of eight.
        trade("B", 3, 2, 4),
        trade("B", 4, 3, 5),  # Union covers three of eight.
    ]
    row = runner.analyze(control, candidate, DAYS, 600)
    assert row["buckets"]["majority"] == {"count": 1, "profit_cents": 300}
    assert row["buckets"]["partial"] == {"count": 1, "profit_cents": 300}
    assert row["covered_cents"] == 300
    assert row["supported"] is False
    assert row["overlap_candidate_net_cents"] == 1000


def test_common_entry_can_cover_multiple_missed_winners_but_its_net_counts_once(runner):
    control = [
        trade("A", 20, 0, 1),
        trade("A", 4, 2, 4),
        trade("A", 5, 5, 7),
        trade("B", -2, 1, 4),
        trade("C", 0, 1, 4),
    ]
    candidate = [trade("A", -3.21, 0, 8), trade("B", 2, 2, 4), trade("C", 3, 2, 4)]
    row = runner.analyze(control, candidate, DAYS, 900)
    assert row["buckets"]["majority"] == {"count": 2, "profit_cents": 900}
    assert row["missed_cents"] == row["covered_cents"] == 900
    assert row["overlap_candidate_net_cents"] == -321


def test_no_missed_profit_is_unsupported(runner):
    row = runner.analyze([trade("A", -1, 1, 4)], [trade("A", 3, 2, 4)], DAYS, 0)
    assert row["missed_cents"] == row["covered_cents"] == 0
    assert row["overlap_candidate_net_cents"] == 0
    assert row["supported"] is False
    assert all(v == {"count": 0, "profit_cents": 0} for v in row["buckets"].values())


@pytest.mark.parametrize("days", [DAYS[::-1], [*DAYS, DAYS[-1]], DAYS[1:], DAYS[:-1]])
def test_reject_bad_calendar_or_missing_endpoints(runner, days):
    with pytest.raises(ValueError):
        runner.analyze([trade("A", 1, 0, 9)], [], days, 100)


@pytest.mark.parametrize("side", ["control", "candidate"])
@pytest.mark.parametrize("fault", ["duration", "duplicate"])
def test_reject_bad_duration_or_duplicate_entry_on_either_side(runner, side, fault):
    control = [trade("A", 1, 1, 6)]
    candidate = [trade("A", 2, 2, 5)]
    rows = control if side == "control" else candidate
    if fault == "duration":
        rows[0]["duration"] += 1
    else:
        # An unrelated duplicate must fail even when missed profit still matches.
        rows.extend([trade("X", -1, 1, 5), trade("X", -2, 1, 7)])
    with pytest.raises(ValueError):
        runner.analyze(control, candidate, DAYS, 100)


def test_reject_one_cent_mismatch_with_r693(runner):
    with pytest.raises(ValueError):
        runner.analyze([trade("A", 1.01, 1, 3)], [], DAYS, 100)
