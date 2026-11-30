from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest

from app.factor_research.research_windows import (
    ResearchWindow,
    add_forward_return_label,
    assign_research_window,
    equal_weight_forward_return,
)


def _frame() -> pl.DataFrame:
    dates = [date(2024, 12, 20) + timedelta(days=index) for index in range(10)]
    return pl.DataFrame(
        {
            "symbol": ["A"] * len(dates) + ["B"] * len(dates),
            "date": dates + dates,
            "close": [
                10.0,
                11.0,
                12.0,
                13.0,
                14.0,
                15.0,
                16.0,
                17.0,
                18.0,
                19.0,
                20.0,
                22.0,
                24.0,
                26.0,
                28.0,
                30.0,
                32.0,
                34.0,
                36.0,
                38.0,
            ],
        }
    ).sort(["symbol", "date"])


def test_forward_label_uses_global_trading_calendar_and_emits_label_end() -> None:
    frame = _frame()

    labelled = add_forward_return_label(frame, horizon=3)

    first = labelled.filter(
        (pl.col("symbol") == "A") & (pl.col("date") == date(2024, 12, 20))
    ).row(0, named=True)
    assert first["label_end"] == date(2024, 12, 23)
    assert first["forward_return_3d"] == pytest.approx(0.3)
    last = labelled.filter(
        (pl.col("symbol") == "B") & (pl.col("date") == date(2024, 12, 26))
    ).row(0, named=True)
    assert last["label_end"] == date(2024, 12, 29)
    assert last["forward_return_3d"] == pytest.approx(38.0 / 32.0 - 1.0)
    trailing = labelled.filter(
        (pl.col("symbol") == "B") & (pl.col("date") == date(2024, 12, 28))
    ).row(0, named=True)
    assert trailing["label_end"] is None
    assert trailing["forward_return_3d"] is None


def test_forward_label_does_not_shift_across_missing_symbol_sessions() -> None:
    frame = _frame().filter(
        ~(
            (pl.col("symbol") == "A")
            & (pl.col("date") == date(2024, 12, 23))
        )
    )

    labelled = add_forward_return_label(frame, horizon=2)
    row = labelled.filter(
        (pl.col("symbol") == "A") & (pl.col("date") == date(2024, 12, 22))
    ).row(0, named=True)

    assert row["label_end"] == date(2024, 12, 24)
    assert row["forward_return_2d"] == pytest.approx(14.0 / 12.0 - 1.0)


def test_window_assignment_uses_label_end_for_purge_and_recent_is_disclosed_only() -> None:
    window = ResearchWindow(
        train_start=date(2024, 12, 20),
        train_end=date(2024, 12, 24),
        validation_start=date(2024, 12, 25),
        validation_end=date(2024, 12, 27),
        recent_start=date(2024, 12, 28),
        end=date(2024, 12, 29),
        label_horizon=2,
    )
    labelled = add_forward_return_label(_frame(), horizon=window.label_horizon)

    assigned = assign_research_window(labelled, window)

    split = {
        (row["symbol"], row["date"]): row["_research_window"]
        for row in assigned.iter_rows(named=True)
    }
    assert split[("A", date(2024, 12, 22))] == "train"
    assert split[("A", date(2024, 12, 23))] == "excluded"
    assert split[("A", date(2024, 12, 25))] == "validation"
    assert split[("A", date(2024, 12, 27))] == "excluded"
    assert split[("A", date(2024, 12, 28))] == "recent"


def test_equal_weight_forward_return_ignores_missing_labels() -> None:
    frame = pl.DataFrame(
        {
            "date": [date(2024, 1, 2)] * 3,
            "forward_return_5d": [0.1, None, -0.04],
        }
    )

    out = equal_weight_forward_return(frame, return_column="forward_return_5d")

    assert out.row(0, named=True)["equal_weight_forward_return_5d"] == pytest.approx(0.03)


def test_window_contract_rejects_overlapping_or_nonpositive_ranges() -> None:
    with pytest.raises(ValueError, match="train_start"):
        ResearchWindow(
            train_start=date(2024, 1, 2),
            train_end=date(2024, 1, 2),
            validation_start=date(2024, 1, 3),
            validation_end=date(2024, 1, 4),
            recent_start=date(2024, 1, 5),
            end=date(2024, 1, 6),
            label_horizon=5,
        )
    with pytest.raises(ValueError, match="validation_start"):
        ResearchWindow(
            train_start=date(2024, 1, 1),
            train_end=date(2024, 1, 5),
            validation_start=date(2024, 1, 5),
            validation_end=date(2024, 1, 8),
            recent_start=date(2024, 1, 9),
            end=date(2024, 1, 10),
            label_horizon=5,
        )
