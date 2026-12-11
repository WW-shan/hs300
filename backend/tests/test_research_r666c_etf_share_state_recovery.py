from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666c_etf_share_state_recovery as runner  # noqa: E402


def _macro(dates: list[date]) -> pl.DataFrame:
    return pl.DataFrame(
        {
            "symbol": ["000300.SH"] * len(dates),
            "date": dates,
            "etf_share": pl.Series([None] * 200 + [0] * 69 + [-0.035761], dtype=pl.Float64),
            "erp": pl.Series([float(index) for index in range(len(dates))], dtype=pl.Float64),
            "turnover_hhi_z": pl.Series([None] * 200 + [0] * 69 + [-0.649048], dtype=pl.Float64),
            "hs300_turnover_z": pl.Series([None] * 200 + [0] * 69 + [-1.062881], dtype=pl.Float64),
        }
    )


def test_typed_macro_loading_preserves_late_floats_and_nulls(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = [date(2022, 5, 5) + timedelta(days=index) for index in range(270)]
    frame = _macro(dates)
    monkeypatch.setattr(runner, "load_existing_ext_factors", lambda *args, **kwargs: frame)

    rows, audit = runner._load_macro(dates)

    assert len(rows) == len(dates)
    assert rows[0]["etf_share"] is None
    assert rows[-1]["etf_share"] == -0.035761
    assert rows[-1]["turnover_hhi_z"] == -0.649048
    assert rows[-1]["hs300_turnover_z"] == -1.062881
    assert audit["missing_by_field"]["etf_share"] == 200
    assert audit["persistence"]["monthly_carry_is_independent_sample"] is False


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_r666c_binds_r666b_failure_and_unchanged_design() -> None:
    payload = runner._preregistration_payload()
    lineage = payload["parameters"]["recovery_lineage"]
    assert lineage["predecessor_research_id"] == "R666B"
    assert lineage["predecessor_preregistration_sha256"] == (
        runner.EXPECTED_R666B_PREREGISTRATION_SHA256
    )
    assert lineage["predecessor_runner_sha256"] == runner.EXPECTED_R666B_RUNNER_SHA256
    assert lineage["conditional_statistics_computed_by_predecessor"] is False
    assert lineage["readonly_replay_completed_by_predecessor"] is True
    assert lineage["r666_r666a_recovery"]["predecessor_research_id"] == "R666A"
    assert payload["parameters"]["state"] == runner.r666.scientific_design()["state"]
    assert payload["parameters"]["labels"] == runner.r666.scientific_design()["labels"]
    assert payload["parameters"]["controls"] == runner.r666.scientific_design()["controls"]
    assert payload["parameters"]["new_formal_runs"] == 0
    assert payload["output_policy"]["active_version"] is None


def test_preflight_exercises_macro_adapter_before_statistics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(runner, "_load_failed_attempt", lambda: {})
    monkeypatch.setattr(
        runner, "_verify_preregistration", lambda: {"preregistration_sha256": "a" * 64}
    )
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(runner, "_load_macro", lambda dates: ([], {"checked": True}))
    monkeypatch.setattr(sys, "argv", [runner.__file__, "--preflight"])

    assert runner.main() == 0
