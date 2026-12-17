from __future__ import annotations

import importlib.util
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r762_holder_increase_persistence.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("r762_synthetic", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _source(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(
        rows,
        schema={
            "代码": pl.String,
            "股东名称": pl.String,
            "持股变动信息-增减": pl.String,
            "持股变动信息-变动数量": pl.Float64,
            "持股变动信息-占总股本比例": pl.Float64,
            "变动截止日": pl.Date,
            "公告日": pl.Date,
        },
    )


def test_pit_excludes_same_day_announcement_and_includes_next_day() -> None:
    runner = _runner()
    source = _source(
        [
            {
                "代码": "000001",
                "股东名称": "A",
                "持股变动信息-增减": "增持",
                "持股变动信息-变动数量": 100.0,
                "持股变动信息-占总股本比例": 1.0,
                "变动截止日": date(2024, 1, 3),
                "公告日": date(2024, 1, 5),
            }
        ]
    )
    frame, _ = runner.holder_increase_panel(
        source, [date(2024, 1, 5), date(2024, 1, 8)], ["000001.SZ"]
    )
    assert frame["holder_increase_persistence_180d"].to_list() == [0.0, 1.0]


def test_dedup_and_completion_date_filtering() -> None:
    runner = _runner()
    duplicate = {
        "代码": "000001",
        "股东名称": "A",
        "持股变动信息-增减": "增持",
        "持股变动信息-变动数量": 100.0,
        "持股变动信息-占总股本比例": 1.0,
        "变动截止日": date(2024, 1, 3),
        "公告日": date(2024, 1, 5),
    }
    invalid = {**duplicate, "公告日": date(2024, 1, 2)}
    source = _source([duplicate, duplicate, invalid])
    frame, diag = runner.holder_increase_panel(
        source, [date(2024, 1, 8)], ["000001.SZ"]
    )
    assert frame["holder_increase_persistence_180d"].to_list() == [1.0]
    assert diag["kept_rows"] == 1
    assert diag["dropped_rows"] == 2


def test_monthly_persistence_multiplier_and_window_boundary() -> None:
    runner = _runner()
    rows = []
    for announce, ratio in [
        (date(2023, 8, 10), 1.0),
        (date(2023, 9, 10), 1.0),
        (date(2023, 10, 10), 1.0),
    ]:
        rows.append(
            {
                "代码": "000001",
                "股东名称": f"H{announce.month}",
                "持股变动信息-增减": "增持",
                "持股变动信息-变动数量": 100.0,
                "持股变动信息-占总股本比例": ratio,
                "变动截止日": announce,
                "公告日": announce,
            }
        )
    source = _source(rows)
    # 2024-01-01 minus 180 days = 2023-07-05; all three events are inside.
    frame, _ = runner.holder_increase_panel(
        source, [date(2024, 1, 1)], ["000001.SZ"]
    )
    assert frame["holder_increase_persistence_180d"].to_list() == [6.0]
    # 2024-04-01 minus 180 days = 2023-10-04; only the October event remains.
    frame2, _ = runner.holder_increase_panel(
        source, [date(2024, 4, 1)], ["000001.SZ"]
    )
    assert frame2["holder_increase_persistence_180d"].to_list() == [1.0]


def test_no_event_is_true_zero() -> None:
    runner = _runner()
    source = _source([])
    frame, diag = runner.holder_increase_panel(
        source, [date(2024, 1, 8)], ["000001.SZ"]
    )
    assert frame["holder_increase_persistence_180d"].to_list() == [0.0]
    assert diag["nonzero_rows"] == 0


def test_base_module_configures_fixed_high_direction() -> None:
    runner = _runner()
    module = runner._base_module()
    module._module = runner._module_high(module)
    arm = module._module()
    assert arm.engine.FACTOR_DIRECTION == runner.DIRECTION
    assert arm.engine.RAW_RANK_FIELD == runner.RAW_RANK_FIELD
    assert arm.engine.candidate_spec()["factor_direction"] == runner.DIRECTION
