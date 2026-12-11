from __future__ import annotations

import sys
from datetime import date, timedelta
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r666_etf_share_state_screen as runner  # noqa: E402


def test_frozen_state_is_single_etf_axis_and_no_portfolio_output() -> None:
    design = runner.scientific_design()
    assert design["candidate"] == "ext_alt_hs300_etf_share_chg_1m"
    assert design["state"]["lag"] == 1
    assert design["state"]["rolling_window"] == 252
    assert design["labels"]["horizons"] == [20, 60]
    assert design["snapshot_semantics"]["maximum_backward_carry_days"] == 45
    assert design["snapshot_semantics"]["publication_vintage_available"] is False
    assert runner.base.output_policy()["active_version"] is None


def _synthetic_macro(dates: list[date], conflicting: bool = False) -> pl.DataFrame:
    rows = []
    for index, day in enumerate(dates):
        rows.append(
            {
                "date": day,
                "etf_share_chg_1m": float(index) / 1000.0,
                "equity_risk_premium": float(index) / 100.0,
                "turnover_hhi_z": float(index) / 10.0,
                "hs300_turnover_z": float(index) / 20.0,
            }
        )
        if index == 0:
            extra = dict(rows[-1])
            extra["etf_share_chg_1m"] = 0.2 if conflicting else 0.0
            rows.append(extra)
    return pl.DataFrame(rows)


def test_macro_loader_rejects_conflicts_and_uses_persistence_helper(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = [date(2022, 1, 1) + timedelta(days=index) for index in range(270)]
    monkeypatch.setattr(
        runner,
        "load_existing_ext_factors",
        lambda *args, **kwargs: _synthetic_macro(dates, conflicting=True),
    )
    with pytest.raises(ValueError, match="conflicting market factor"):
        runner._load_macro(dates)


def test_macro_loader_preserves_t1_values_and_discloses_repeated_snapshots(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dates = [date(2022, 1, 1) + timedelta(days=index) for index in range(270)]
    frame = _synthetic_macro(dates)
    # Carry one snapshot through five consecutive trading rows.
    frame = frame.with_columns(
        pl.when(pl.col("date").is_between(dates[252], dates[256]))
        .then(pl.lit(0.3))
        .otherwise(pl.col("etf_share_chg_1m"))
        .alias("etf_share_chg_1m")
    )
    monkeypatch.setattr(runner, "load_existing_ext_factors", lambda *args, **kwargs: frame)
    rows, audit = runner._load_macro(dates)
    assert len(rows) == len(dates)
    assert audit["etf_coverage_ratio"] == 1.0
    assert audit["persistence"]["state_switch_count"] == 0
    assert audit["persistence"]["max_unchanged_value_run"]["trading_days"] == 5
    assert audit["persistence"]["monthly_carry_is_independent_sample"] is False
    assert Path(runner.etf_stats._r665.__file__) == Path(runner.base._stats().__file__)
    assert runner.base.sha256(Path(runner.etf_stats._r665.__file__)) == (
        runner.base.sha256(ROOT / runner.base.STATS_RUNNER)
    )


def test_etf_value_maps_explicitly_to_reused_credit_state_slot(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    observed: list[dict] = []
    monkeypatch.setattr(runner.base, "_replay_baseline", lambda: {"curve": [], "benchmark": {}})
    monkeypatch.setattr(runner.base, "_daily_excess", lambda *args: ([], []))
    monkeypatch.setattr(
        runner, "_verify_preregistration", lambda: {"preregistration_sha256": "a" * 64}
    )
    monkeypatch.setattr(
        runner,
        "_load_macro",
        lambda dates: ([{"etf_share": 0.12}], {"sentinel": True}),
    )

    def capture(dates, excess, macro, **kwargs):
        observed.extend(macro)
        raise RuntimeError("stop_before_statistics")

    monkeypatch.setattr(runner.base, "evaluate_condition", capture)
    with pytest.raises(RuntimeError, match="stop_before_statistics"):
        runner.run_and_publish()
    assert observed == [{"etf_share": 0.12, "credit": 0.12}]
