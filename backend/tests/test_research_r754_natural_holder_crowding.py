from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r754_natural_holder_crowding.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r754_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _quarter_rows(symbol: str, period_end: date, announce: date, natural: float) -> list[dict[str, Any]]:
    rows = []
    for rank in range(1, 11):
        rows.append(
            {
                "symbol": symbol,
                "period_end": period_end,
                "announce_date": announce,
                "holder_rank": rank,
                "holder_name": f"H{rank}",
                "free_float_ratio": natural if rank == 1 else 1.0,
                "holder_type": "自然人股" if rank == 1 else "境内法人股",
            }
        )
    return rows


def test_natural_holder_change_is_visible_only_after_later_announcement() -> None:
    runner = _runner()
    rows = _quarter_rows("A", date(2024, 3, 31), date(2024, 4, 20), 5.0)
    rows += _quarter_rows("A", date(2024, 6, 30), date(2024, 8, 10), 8.0)
    source = pl.DataFrame(rows)
    dates = [date(2024, 8, 9), date(2024, 8, 12)]
    frame, _ = runner.compute_natural_holder_panel(source, dates, ["A"])
    assert frame["date"].to_list() == [date(2024, 8, 12)]
    assert frame[runner.FACTOR_ID].to_list() == [3.0]


def test_incomplete_new_quarter_clears_old_value_and_never_backfills() -> None:
    runner = _runner()
    rows = _quarter_rows("A", date(2024, 3, 31), date(2024, 4, 20), 5.0)
    rows += _quarter_rows("A", date(2024, 6, 30), date(2024, 8, 10), 8.0)
    rows += _quarter_rows("A", date(2024, 9, 30), date(2024, 10, 25), 10.0)[:-1]
    source = pl.DataFrame(rows)
    dates = [date(2024, 10, 24), date(2024, 10, 28)]
    frame, _ = runner.compute_natural_holder_panel(source, dates, ["A"])
    assert frame.height == 1
    assert frame["date"].to_list() == [date(2024, 10, 24)]


def test_base_module_configures_fixed_low_direction() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_low(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.candidate_spec()["factor_direction"] == runner.DIRECTION


def test_missing_intermediate_quarter_does_not_pair_across_gap() -> None:
    runner = _runner()
    rows = _quarter_rows("A", date(2024, 3, 31), date(2024, 4, 20), 5.0)
    rows += _quarter_rows("A", date(2024, 9, 30), date(2024, 10, 25), 10.0)
    source = pl.DataFrame(rows)
    frame, diag = runner.compute_natural_holder_panel(
        source, [date(2024, 10, 28)], ["A"]
    )
    assert frame.height == 0
    assert diag["paired_complete_quarters"] == 0
