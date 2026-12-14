from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest


@pytest.fixture(autouse=True)
def scripts_path(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))


@pytest.mark.parametrize(
    "entry, opening, low, signal, duration, blocked, expected",
    [
        (100, 88, 87, False, 59, 0, "gap"),
        (100.004, 88.001, 87, False, 59, 0, "gap"),  # rounded trade price would miss it
        (100, 89, 88, False, 59, 0, "intraday"),
        (100, 89, 87, True, 59, 0, "scheduled_overlap"),
        (100, 89, 87, False, 60, 0, "scheduled_overlap"),
        (100, 89, 89, False, 61, 1, "deferred"),
        (100, 89, 88.01, False, 59, 0, None),
    ],
)
def test_stop_timing(entry, opening, low, signal, duration, blocked, expected):
    from research_r709_opening_capacity import stop_kind

    shape = (duration + 1, 2)
    matrix = SimpleNamespace(
        open=np.zeros(shape), low=np.zeros(shape), exit=np.zeros(shape, dtype=bool)
    )
    matrix.open[0, 1], matrix.open[duration, 1] = entry, opening
    matrix.low[duration, 1], matrix.exit[duration, 1] = low, signal
    trade = dict(
        exit_reason="stop_loss", entry_price=100, duration=duration, blocked_exit_days=blocked
    )
    if expected is None:
        with pytest.raises(ValueError):
            stop_kind(trade, matrix, 0, duration, 1)
    else:
        assert stop_kind(trade, matrix, 0, duration, 1) == expected


def test_multiple_fills_release_only_opening_capacity_to_the_cent():
    from research_r709_opening_capacity import opening_gap

    at_open = [dict(exit_value=1.15), dict(exit_value=0.29)]
    later = [dict(exit_value=0.71), dict(exit_value=0.31)]
    buys = [dict(entry_value=v) for v in (1.23, 2.22, 1.00, 0.01)]
    gap = opening_gap(10, 200, at_open, later, buys)
    assert (gap["slot_deficit"], gap["cash_deficit_cents"]) == (2, 102)


@pytest.mark.parametrize(
    "positions, cash, expected", [(1, 101, (0, 0)), (2, 100, (1, 0)), (1, 99, (0, 1))]
)
def test_slot_and_cash_deficits_are_independent(positions, cash, expected):
    from research_r709_opening_capacity import opening_gap

    gap = opening_gap(positions, cash, [], [dict(exit_value=0.01)], [dict(entry_value=1)], limit=2)
    assert (gap["slot_deficit"], gap["cash_deficit_cents"]) == expected


@pytest.mark.parametrize("positions, cash", [(3, 200), (2, 99)])
def test_impossible_even_after_intraday_exit_is_rejected(positions, cash):
    from research_r709_opening_capacity import opening_gap

    buys = [dict(entry_value=1), dict(entry_value=1)]
    with pytest.raises(ValueError):
        opening_gap(positions, cash, [], [dict(exit_value=1)], buys, limit=3)


def test_reconciles_daily_cash_and_limits_conflicts_to_unambiguous_stops():
    from research_r709_opening_capacity import attribute

    matrix = SimpleNamespace(
        timestamp_labels=["2024-01-02", "2024-01-03", "2024-01-04"],
        symbols=["A", "B"],
        open=np.full((3, 2), 100.0),
        low=np.full((3, 2), 87.0),
        exit=np.zeros((3, 2), dtype=bool),
    )
    d1, d2, d3 = matrix.timestamp_labels
    trades = [
        dict(
            symbol="A",
            entry_date=d1,
            exit_date=d2,
            entry_value=100,
            exit_value=88,
            duration=1,
            blocked_exit_days=0,
            exit_reason="stop_loss",
        ),
        dict(
            symbol="B",
            entry_date=d2,
            exit_date=d2,
            entry_value=80,
            exit_value=79.15,
            exit_reason="end",
        ),
    ]
    curve = [
        dict(date=d1, positions=1, cash=0),
        dict(date=d2, positions=1, cash=8),
        dict(date=d3, positions=0, cash=87.15),
    ]
    observed = attribute(matrix, curve, trades, 100, 1)
    assert observed["joint_days"] == observed["deficit_days"] == observed["cash_days"] == 1
    assert observed["gaps"][0]["cash_deficit_cents"] == 8000
    assert observed["slot_days"] == 0 and observed["exit_counts"]["settlement"] == 1
    matrix.exit[1, 0] = True
    overlap = attribute(matrix, curve, trades, 100, 1)
    assert overlap["excluded_dates"] == [d2] and not overlap["gaps"]
    curve[1]["cash"] = 8.01
    with pytest.raises(ValueError, match="end-of-day"):
        attribute(matrix, curve, trades, 100, 1)


def test_terminal_checks_use_settlement_day_without_mutating_source_trades():
    from research_r709_opening_capacity import settlement_dates

    trades = [dict(exit_date="2025-05-06"), dict(exit_date="2025-05-07")]
    checked = settlement_dates(trades, 1, "2025-05-09")
    assert checked == [trades[0], dict(exit_date="2025-05-09")]
    assert trades[1]["exit_date"] == "2025-05-07"
    assert settlement_dates(trades, 0, "2025-05-09") == trades
    with pytest.raises(ValueError):
        settlement_dates(trades, 3, "2025-05-09")
