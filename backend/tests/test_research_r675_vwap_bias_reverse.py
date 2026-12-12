from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

PATH = ROOT / "scripts/research_r675_vwap_bias_reverse.py"


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r675_runner_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def _point(**updates: Any) -> dict[str, Any]:
    point = {
        "variant": runner.CANDIDATE_VARIANT,
        "mean_incremental_excess_annual": 0.02,
        "compounded_incremental_return": 0.03,
        "mean_incremental_sharpe": 0.1,
        "min_incremental_sharpe": -0.8,
        "worst_fold_max_drawdown": -0.2,
    }
    point.update(updates)
    return point


def test_run_plan_has_twelve_new_and_twelve_control_replays() -> None:
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 12,
        "reuse": 12,
        "total": 24,
        "per_variant": {runner.CONTROL_VARIANT: 12, runner.CANDIDATE_VARIANT: 12},
    }
    assert {row["window"] for row in plan["new_runs"] if row["cost"] == "5x"} == {"full"}
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in plan["reuse_runs"])
    assert runner.scientific_design()["run_budget"] == plan["counts"]


def test_control_is_equal_with_stop_loss_minus_0p12() -> None:
    spec = runner.control_spec()
    assert spec["position_sizing"] == "equal"
    assert spec["stop_loss"] == -0.12
    assert spec["trailing_stop"] is None
    assert spec["top_rank"] == 20
    assert spec["max_positions"] == 10
    assert spec["industry_cap"] == 3
    assert spec["max_hold_days"] == 60


def test_candidate_is_vwap_bias_low_raw_weight_0p05() -> None:
    spec = runner.candidate_spec()
    assert spec["factor_id"] == "vwap_bias"
    assert spec["factor_direction"] == "low"
    assert spec["factor_mode"] == "raw"
    assert spec["candidate_weight"] == 0.05
    assert spec["position_sizing"] == "equal"
    assert spec["stop_loss"] == -0.12
    assert spec["trailing_stop"] is None
    assert spec["missing_policy"] == "skip_candidate_numerator_and_denominator_no_zero_fill"


def test_directional_rank_low_endpoints_and_minimum_cross_section() -> None:
    values = list(range(30))
    ranked = runner.directional_rank(values, direction="low")
    assert ranked[0] == pytest.approx(1.0)
    assert ranked[-1] == pytest.approx(0.0)
    assert runner.directional_rank([None] * 29 + [0.0], direction="low") == [None] * 30


def test_candidate_rank_frame_is_low_direction_and_preserves_nulls() -> None:
    frame = pl.DataFrame(
        {
            "date": [date(2022, 5, 5)] * 32,
            "symbol": [f"S{i:03d}" for i in range(32)],
            "vwap_bias": [0.0, *[float(i) for i in range(1, 30)], None, float("nan")],
        }
    )
    ranked = runner.candidate_rank_frame(frame).sort("symbol")
    rows = ranked.to_dicts()
    assert rows[0][runner.RAW_RANK_FIELD] == pytest.approx(1.0)
    assert rows[30][runner.RAW_RANK_FIELD] is None
    assert rows[31][runner.RAW_RANK_FIELD] is None


def test_materialize_scores_reconstructs_base_and_applies_raw_weight() -> None:
    dates = [date(2022, 5, 5), date(2022, 12, 30), date(2023, 12, 29), date(2024, 12, 31), date(2025, 6, 2), date(2025, 11, 3), date(2026, 11, 5)]
    rows: list[dict[str, Any]] = []
    for day in dates:
        for index in range(30):
            rows.append({
                "date": day,
                "symbol": f"S{index:03d}",
                "core_score": 50.0,
                "vwap_bias": float(index),
                "_core_numerator": 0.2,
                "_core_denominator": 1.5,
                "_r657_rank_ep_raw": 0.6,
                "_r657_rank_cash_quality_residual": 0.4,
                "_fallback": False,
                "_n_active": 13,
            })
    frame = pl.DataFrame(rows)
    numerator = 0.2 + 1.5 * 0.6 + 0.25 * 0.4
    denominator = 1.5 + 1.5 + 0.25
    frame = frame.with_columns(pl.lit(numerator / denominator * 100.0).alias(runner.BASELINE_SCORE_FIELD))
    scored, diagnostics = runner._materialize_candidate_scores(frame)
    assert diagnostics["base_score_reconstruction_max_abs_diff"] <= 1e-9
    first = scored.filter((pl.col("date") == dates[0]) & (pl.col("symbol") == "S000")).row(0, named=True)
    expected = (numerator + 0.05 * 1.0) / (denominator + 0.05) * 100.0
    assert first[runner.SCORE_FIELD] == pytest.approx(expected, rel=1e-9)
    assert first[runner.RAW_RANK_FIELD] == pytest.approx(1.0)


def test_manifest_checks_require_candidate_score_and_stop_loss() -> None:
    manifest = {
        "config": {
            "start": str(runner.FOLDS[0]["start"]),
            "end": str(runner.FOLDS[0]["end"]),
            "position_sizing": "equal",
            "position_policy": None,
            "position_policy_params": None,
            "matching": "open_t+1",
            "entry_fill": "open_t+1",
            "exit_fill": "open_t+1",
            "max_positions": 10,
            "max_exposure_pct": 1.0,
            "hs300": False,
            "params": {
                "scoring": {runner.SCORE_FIELD: 1.0},
                "directions": {runner.SCORE_FIELD: "high"},
                "top_rank": 20,
                "max_industry_positions": 3,
            },
            "overrides": {"max_hold_days": 60, "stop_loss": -0.12, "trailing_stop": None},
            **runner._COST_PROFILES["2x"],
        }
    }
    assert all(runner._manifest_checks(manifest, "f1", "2x").values())
    manifest["config"]["overrides"]["stop_loss"] = None
    assert runner._manifest_checks(manifest, "f1", "2x")["stop_loss_minus_0p12"] is False
    manifest["config"]["overrides"]["stop_loss"] = -0.12
    manifest["config"]["params"]["scoring"] = {"wrong": 1.0}
    assert runner._manifest_checks(manifest, "f1", "2x")["score_field"] is False


def test_control_records_are_exactly_twelve_saved_equal_manifests() -> None:
    records = runner.control_records(ROOT)
    assert len(records) == 12
    assert len({row["run_id"] for row in records}) == 12
    assert len({row["manifest_sha256"] for row in records}) == 12
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in records)
    assert all(runner.control_manifest_checks(row["manifest"], row["window"], row["cost"])["explicit_stop_loss_minus_0p12"] for row in records)
    mutated = {**records[0]["manifest"], "config": {**records[0]["manifest"]["config"], "overrides": {**records[0]["manifest"]["config"]["overrides"], "stop_loss": -0.11}}}
    assert runner.control_manifest_checks(mutated, records[0]["window"], records[0]["cost"])["explicit_stop_loss_minus_0p12"] is False


def test_prepared_matrix_and_score_binding_preserve_axis_close_and_base_score() -> None:
    windows = list(runner.ALL_WINDOWS)
    base_field = runner.BASELINE_SCORE_FIELD
    candidate_field = runner.SCORE_FIELD
    base_array = np.arange(283, dtype=np.float32).reshape(1, 283)

    class FakePrepared:
        def __init__(self, fields: dict[str, Any], signature: str = "sig"):
            self.market_data = SimpleNamespace(fields=fields)
            self.signature = signature

    class FakeP5:
        def _extend_prepared_with_panel(self, prepared: Any, panel: pl.DataFrame, fields: list[str]) -> Any:
            del panel, fields
            return FakePrepared({**prepared.market_data.fields, candidate_field: np.zeros((1, 283), dtype=np.float32)})

    def preview(prepared: Any) -> dict[str, Any]:
        return {
            "symbols": 283, "dates": 1, "rows": 283,
            "symbols_sha256": "a" * 64,
            "dates_sha256": "b" * 64,
            "close_sha256": "c" * 64,
        }

    def digest(array: Any) -> str:
        return hashlib.sha256(np.asarray(array).tobytes()).hexdigest()

    prepared_by_window = {
        window: FakePrepared({base_field: base_array}) for window in windows
    }
    loaded = {"p5": FakeP5(), "prepared_by_window": prepared_by_window}
    monkey_target = SimpleNamespace(_prepared_preview=preview, array_digest=digest)
    original = runner._r630
    runner._r630 = lambda: monkey_target
    try:
        extended, matrix, score_binding = runner._extend_prepared(loaded, pl.DataFrame({"date": [date(2022, 5, 5)]}))
    finally:
        runner._r630 = original
    assert set(extended) == set(windows)
    assert all(row["symbols"] == 283 for row in matrix.values())
    assert all(set(score_binding[window]) == {base_field, candidate_field} for window in windows)
    assert all(row["close_sha256"] == "c" * 64 for row in matrix.values())


@pytest.mark.parametrize("field", ["mean_incremental_excess_annual", "compounded_incremental_return"])
@pytest.mark.parametrize("value", [None, float("nan"), True, 0.0])
def test_invalid_income_is_ineligible_not_zero_filled(field: str, value: Any) -> None:
    selection = runner.select_vwap_bias_increment(_point(**{field: value}))
    assert selection["selected_variant"] is None
    assert selection["selection_eligible"] is False
    assert selection["points"][0]["exclusion_reasons"]


@pytest.mark.parametrize("field", ["mean_incremental_sharpe", "worst_fold_max_drawdown"])
def test_risk_missing_is_disclosed_not_vetoed(field: str) -> None:
    selection = runner.select_vwap_bias_increment(_point(**{field: None}))
    assert selection["selected_variant"] == runner.CANDIDATE_VARIANT
    assert field in selection["risk_unknowns"]


def test_selection_requires_only_positive_mean_and_compounded_returns() -> None:
    assert runner.select_vwap_bias_increment(_point())["selected_variant"] == runner.CANDIDATE_VARIANT
    assert runner.select_vwap_bias_increment(_point(mean_incremental_excess_annual=-0.001))["selected_variant"] is None
    assert runner.select_vwap_bias_increment(_point(compounded_incremental_return=-0.001))["selected_variant"] is None


def test_validation_requires_absolute_and_incremental_positive() -> None:
    selected = runner.CANDIDATE_VARIANT
    control = runner.CONTROL_VARIANT

    def runs(candidate: float, base: float = 0.01) -> dict[str, dict[str, Any]]:
        return {
            f"{selected}|validation|2x": {"metrics": {"excess_hs300_annual": candidate}},
            f"{control}|validation|2x": {"metrics": {"excess_hs300_annual": base}},
        }

    assert runner.validation_confirmation({"selected_variant": selected}, runs(0.02))["validation_confirmed"] is True
    assert runner.validation_confirmation({"selected_variant": selected}, runs(0.005))["validation_confirmed"] is False
    assert runner.validation_confirmation({"selected_variant": selected}, runs(0.02, base=0.03))["validation_confirmed"] is False


def test_no_winner_leaves_validation_not_run_and_recent_unselected() -> None:
    selection = runner.select_vwap_bias_increment(_point(mean_incremental_excess_annual=-0.01))
    validation = runner.validation_confirmation(selection, {})
    assert selection["selected_variant"] is None
    assert selection["no_winner_reason"] == "vwap_bias_failed_positive_train_increment_eligibility"
    assert validation == {
        "selected_variant": None,
        "validation_confirmed": False,
        "not_run_as_confirmation": True,
        "status": "not_run",
        "reselect_performed": False,
    }
    assert selection["selection_uses_validation"] is False
    assert selection["selection_uses_recent"] is False
    assert runner.result_conclusion(validation) == "diagnostic_only"


def test_formal_chain_uses_run_with_evidence_and_manifest_guard() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert "run_with_evidence(" in source
    assert "require_formal_evidence(" in source
    assert "base._require_formal_stats(" in source
    assert "manifest_sha256" in source
    assert "manifest_path.startswith(\"backtest_runs/\")" in source
    assert "_manifest_checks(" in source
    assert "_manifest_result_checks(" in source
    assert "result_summary" in source


def test_publisher_uses_its_own_operation_and_requires_attachments(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_publish(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return SimpleNamespace(
            result_path=ROOT / "data/factor_research/research/r675_vwap_bias_reverse_result.json",
            result_sha256="a" * 64,
            markdown_path=ROOT / "data/factor_research/research/r675_vwap_bias_reverse_result.md",
            markdown_sha256="b" * 64,
            ledger_record_id="ledger-record",
        )

    monkeypatch.setattr(runner, "publish_research_artifacts", fake_publish)
    published = runner._publish_artifacts(data_dir=ROOT / "data", result=object(), markdown="R675", attachments=[("parameter_path.png", b"PNG")])
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r675_vwap_bias_reverse_published"
    assert captured["attachments"] == [("parameter_path.png", b"PNG")]
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(data_dir=ROOT / "data", result=object(), markdown="R675", attachments=[])
