from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/research_r814_v9_strict_past_r775_and_turnover.py"


def module() -> Any:
    spec = importlib.util.spec_from_file_location("r814_research_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


def test_contract_constants_and_run_grid_are_frozen() -> None:
    runner = module()
    assert runner.RESEARCH_ID == "R814"
    assert runner.RESEARCH_TYPE == "project_formal"
    assert runner.PREFIX == "r814_v9_strict_past_r775_and_turnover"
    assert runner.RUNNER == "scripts/research_r814_v9_strict_past_r775_and_turnover.py"
    assert runner.RESEARCH_PREREGISTRATION.endswith(
        "r814_v9_strict_past_r775_and_turnover_preregistration.json"
    )
    assert runner.TRIAL_FAMILY_ID == "r814_v9_strict_past_r775_and_turnover"
    assert runner.VARIANTS == (
        "static13_cq_v9_pit",
        "strict_past_r775_v9_pit",
        "static13_cq_v9_pit_plus_asset_turnover_w0p05",
    )
    assert runner.DATASET_V9 == "alt_hs300_v9_sh_pit_2026_11_05"
    assert runner.COVERAGE_START.isoformat() == "2022-01-05"
    assert runner.START.isoformat() == "2022-05-05"
    assert runner.END.isoformat() == "2026-11-05"
    assert len(runner.WINDOWS) == 7
    assert len(runner.formal_cells() if hasattr(runner, "formal_cells") else runner.r811a.formal_cells()) == 12
    assert runner.design_check()["formal_runs"] == 36


def test_score_composition_preserves_control_when_turnover_is_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = module()
    day = runner.START
    control = pl.DataFrame(
        {
            "date": [day, day, day],
            "symbol": ["000001.SH", "000002.SZ", "000003.SH"],
            "_r811_component_control": [40.0, 60.0, 80.0],
        }
    )
    r775 = pl.DataFrame(
        {
            "date": [day, day, day],
            "symbol": ["000001.SH", "000002.SZ", "000003.SH"],
            runner.axis.CONTROL: [40.0, 60.0, 80.0],
            runner.axis.CANDIDATE: [45.0, 65.0, 85.0],
        }
    )
    turnover = pl.DataFrame(
        {
            "date": [day, day, day],
            "symbol": ["000001.SH", "000002.SZ", "000003.SH"],
            runner.TURNOVER_FIELD: [1.0, None, 3.0],
        }
    )
    monkeypatch.setattr(
        runner,
        "_turnover_rank_expr",
        lambda: (
            pl.col(runner.TURNOVER_FIELD)
            .rank(method="average")
            .over("date")
            .cast(pl.Float64)
            .alias("_at_rank")
        ),
    )

    scores = runner._compose_score_panel(control, r775, turnover)

    missing_rank = scores.filter(pl.col("symbol") == "000002.SZ").row(0, named=True)
    assert missing_rank[runner.TURNOVER] == missing_rank[runner.CONTROL] == 60.0
    valid_rows = scores.filter(pl.col("symbol") != "000002.SZ")
    assert valid_rows.get_column(runner.TURNOVER).to_list() != valid_rows.get_column(
        runner.CONTROL
    ).to_list()
    assert scores.columns == ["date", "symbol", *runner.SCORE_FIELDS]


def test_r811a_control_must_match_r802_static_control() -> None:
    runner = module()
    control = pl.DataFrame(
        {
            "date": [runner.START, runner.START],
            "symbol": ["000001.SH", "000002.SZ"],
            "_r811_component_control": [52.0, 74.0],
        }
    )
    scores = pl.DataFrame(
        {
            "date": [runner.START, runner.START],
            "symbol": ["000001.SH", "000002.SZ"],
            runner.axis.CONTROL: [52.0, 74.0],
            runner.axis.CANDIDATE: [51.0, 75.0],
        }
    )

    result = runner._assert_control_equivalence(control, scores)
    assert result == {"rows": 2, "max_abs_delta": 0.0, "tolerance": 1e-9}

    changed = scores.with_columns(
        pl.when(pl.col("symbol") == "000001.SH")
        .then(pl.lit(52.000001))
        .otherwise(pl.col(runner.axis.CONTROL))
        .alias(runner.axis.CONTROL)
    )
    with pytest.raises(ValueError, match="differ"):
        runner._assert_control_equivalence(control, changed)


def test_schema_and_design_checks_do_not_require_data() -> None:
    runner = module()
    design = runner.design_check()
    schema = runner.schema_preflight()

    assert design["return_free"] is True
    assert design["data_written"] is False
    assert schema["schema_valid"] is True
    assert schema["data_read"] is False
    assert schema["data_written"] is False
    assert schema["score_binding_count"] == 21


def test_pair_deltas_are_candidate_minus_control() -> None:
    runner = module()
    runs = {}
    for variant, value in zip(runner.VARIANTS, (10.0, 12.0, 13.0), strict=True):
        for window, cost in runner.formal_cells():
            runs[(variant, window, cost)] = {
                "profile": {
                    "000300.SH": {"annualized_excess": value},
                    "H00300": {"annualized_excess": value + 1.0},
                }
            }

    deltas = runner.build_pair_deltas(runs)

    assert len(deltas[f"{runner.STRICT_PAST} minus {runner.CONTROL}"]) == 12
    assert (
        deltas[f"{runner.STRICT_PAST} minus {runner.CONTROL}"][0]["delta"][
            "000300.SH"
        ]["annualized_excess"]
        == 2.0
    )
    assert (
        deltas[f"{runner.TURNOVER} minus {runner.CONTROL}"][0]["delta"]["H00300"][
            "annualized_excess"
        ]
        == 3.0
    )
