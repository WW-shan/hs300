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

PATH = ROOT / "scripts/research_r676_vol_price_corr_residual.py"


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r676_runner_test", PATH)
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


def _score_frame(rows: int = 64, days: tuple[date, ...] | None = None) -> pl.DataFrame:
    days = days or (date(2024, 1, 2),)
    index = np.arange(rows, dtype=float)
    candidate = np.sin(index / 5.0) + 0.02 * index
    core = index**2 + 3.0 * index
    numerator = 0.2 + 1.5 * 0.6 + 0.25 * 0.4
    denominator = 1.5 + 1.5 + 0.25
    records: list[dict[str, Any]] = []
    for day in days:
        for i in range(rows):
            records.append(
                {
                    "date": day,
                    "symbol": f"S{i:03d}",
                    "core_score": float(core[i]),
                    runner.FACTOR_ID: float(candidate[i]),
                    "_core_numerator": 0.2,
                    "_core_denominator": 1.5,
                    "_r657_rank_ep_raw": 0.6,
                    "_r657_rank_cash_quality_residual": 0.4,
                    "_fallback": False,
                    "_n_active": 13,
                    runner.BASELINE_SCORE_FIELD: numerator / denominator * 100.0,
                }
            )
    return pl.DataFrame(records)


def test_run_plan_has_twelve_new_and_twelve_control_replays() -> None:
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 12,
        "reuse": 12,
        "total": 24,
        "per_variant": {runner.CONTROL_VARIANT: 12, runner.CANDIDATE_VARIANT: 12},
    }
    assert {row["window"] for row in plan["new_runs"] if row["cost"] == "5x"} == {"full"}
    assert all(row["variant"] == runner.CANDIDATE_VARIANT for row in plan["new_runs"])
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in plan["reuse_runs"])
    assert runner.scientific_design()["run_budget"] == plan["counts"]


def test_candidate_is_one_residual_mechanism_hypothesis_not_state_inheritance() -> None:
    spec = runner.candidate_spec()
    assert spec["factor_id"] == "vol_price_corr_20d"
    assert spec["factor_direction"] == "low"
    assert spec["factor_mode"] == "rank-core-residual"
    assert spec["candidate_weight"] == 0.05
    assert spec["position_sizing"] == "equal"
    assert spec["stop_loss"] == -0.12
    assert spec["trailing_stop"] is None
    assert spec["missing_policy"] == "skip_candidate_numerator_and_denominator_no_zero_fill"
    assert spec["raw_variant"] is False
    assert spec["high_direction"] is False
    assert spec["weight_grid"] is False
    assert spec["blend"] is False
    assert spec["state_gate"] is False
    assert spec["candidate_lineage"]["r661a_disposition"] == "state_candidate"
    assert spec["candidate_lineage"]["r661a_state_alpha_status"] == "not_validated"
    assert spec["candidate_lineage"]["inherits_posthoc_state_label"] is False
    assert spec["candidate_lineage"]["validates_posthoc_state_label"] is False
    assert spec["candidate_lineage"]["promotes_posthoc_state_label"] is False


def test_control_is_fixed_equal_p10_c3_with_stop_loss_minus_0p12() -> None:
    spec = runner.control_spec()
    assert spec["position_sizing"] == "equal"
    assert spec["stop_loss"] == -0.12
    assert spec["trailing_stop"] is None
    assert spec["top_rank"] == 20
    assert spec["max_positions"] == 10
    assert spec["industry_cap"] == 3
    assert spec["max_hold_days"] == 60


def test_candidate_factor_binding_preserves_r661a_state_candidate_lineage() -> None:
    factor = runner.candidate_factor_binding(ROOT)
    assert factor["factor_id"] == runner.FACTOR_ID
    assert factor["direction"] == "low"
    assert factor["mode"] == "rank-core-residual"
    assert factor["definition_fingerprint"] == runner.EXPECTED_FACTOR_DEFINITION
    assert factor["coverage_full"] == pytest.approx(1.0)
    assert factor["train_partial_nw_t"] == pytest.approx(2.759537)
    assert factor["validation_partial_nw_t"] == pytest.approx(-0.477092)
    assert factor["source_disposition"] == "state_candidate"
    assert factor["source_state_alpha_status"] == "not_validated"
    assert factor["source_candidate_eligible"] is False
    assert factor["candidate_lineage"]["inherits_posthoc_state_label"] is False
    assert factor["candidate_lineage"]["validates_posthoc_state_label"] is False
    assert factor["residual_semantics"] == runner.RESIDUAL_SEMANTICS


def test_known_limits_and_design_disclose_state_candidate_lineage() -> None:
    design = runner.scientific_design()
    assert design["candidate_lineage"] == runner.CANDIDATE_LINEAGE
    assert design["candidate_policy"]["state_gate"] is False
    assert design["selection"]["validation_used_for_selection"] is False
    assert design["selection"]["recent_used_for_selection"] is False
    assert design["residual_semantics"] == runner.RESIDUAL_SEMANTICS
    limits = " ".join(runner.known_limits())
    assert "state_candidate" in limits
    assert "not_validated" in limits
    assert "does not inherit, validate, or promote" in limits
    assert "no raw, high, 0.10" in limits
    assert "rank(core_score)" in limits
    assert "highly correlated" in limits
    assert "not an independent confirmation sample" in limits


def test_preregistration_overrides_inherited_r673_mechanism_fields() -> None:
    payload = runner._preregistration_payload(ROOT)
    params = payload["parameters"]
    assert params["hypothesis"] == runner.MECHANISM_HYPOTHESIS
    assert params["selection"] == runner.selection_protocol()
    assert params["selection_protocol"] == runner.selection_protocol()
    assert params["standard_validation"] == runner.standard_validation_declaration()
    assert params["score_weight_semantics"] == "not_applicable_equal_position_sizing"
    assert params["candidate_score_field"] == runner.SCORE_FIELD
    assert params["baseline_score_field"] == runner.BASELINE_SCORE_FIELD


def _residual_loaded(
    *,
    status_counts: dict[str, int] | None = None,
    coverage: float = 1.0,
    insufficient_date: date = date(2019, 1, 2),
) -> dict[str, Any]:
    counts = status_counts or {"ok": 1880, "insufficient_cross_section": 20}
    dates = [{"date": date(2024, 1, 2).isoformat(), "status": "ok"} for _ in range(1880)] + [
        {"date": insufficient_date.isoformat(), "status": "insufficient_cross_section"}
        for _ in range(20)
    ]
    return {
        "residual_diagnostics_summary": {
            "status_counts": counts,
            "n_dates": 1900,
            "valid_dates": 1880,
        },
        "residual_diagnostics": {"dates": dates},
        "score_diagnostics": {
            "windows": {
                "full": {
                    "score_coverage": coverage,
                    "candidate_coverage": coverage,
                }
            }
        },
    }


def test_residual_preflight_allows_only_prewindow_insufficient_dates() -> None:
    checks = runner._residual_preflight_checks(_residual_loaded())
    assert all(checks.values())


def test_residual_preflight_rejects_insufficient_date_inside_research_window() -> None:
    checks = runner._residual_preflight_checks(_residual_loaded(insufficient_date=date(2024, 1, 2)))
    assert checks["residual_insufficient_dates_outside_research"] is False
    assert not all(checks.values())


def test_residual_preflight_fails_closed_on_unknown_status_or_low_coverage() -> None:
    unknown = runner._residual_preflight_checks(
        _residual_loaded(status_counts={"ok": 1879, "insufficient_cross_section": 20, "unknown": 1})
    )
    assert unknown["residual_status_taxonomy_closed"] is False
    low_coverage = runner._residual_preflight_checks(_residual_loaded(coverage=0.989))
    assert low_coverage["residual_research_windows_valid"] is False
    missing = runner._residual_preflight_checks(
        {
            "residual_diagnostics_summary": {"n_dates": 1900, "valid_dates": 1880},
            "score_diagnostics": {"windows": {}},
        }
    )
    assert missing["residual_status_taxonomy_closed"] is False
    assert missing["residual_status_partition_complete"] is False
    assert missing["residual_research_windows_valid"] is False


def test_candidate_rank_frame_is_low_then_rank_core_residual_then_high() -> None:
    frame = _score_frame()
    raw = runner._candidate_raw_rank_frame(frame).sort("symbol")
    raw_rows = raw.to_dicts()
    assert min(row[runner.RAW_RANK_FIELD] for row in raw_rows) == pytest.approx(0.0)
    assert max(row[runner.RAW_RANK_FIELD] for row in raw_rows) == pytest.approx(1.0)

    residualized = runner.candidate_rank_frame(frame).sort("symbol")
    rows = residualized.to_dicts()
    core_rank = pl.Series("core_rank", frame["core_score"]).rank("average").to_numpy()
    residual = residualized.sort("symbol")[runner.RESIDUAL_RAW_FIELD].to_numpy()
    assert abs(float(np.mean(residual))) < 1e-12
    assert abs(float(np.dot(core_rank, residual))) < 1e-10
    assert min(row[runner.RESIDUAL_RANK_FIELD] for row in rows) == pytest.approx(0.0)
    assert max(row[runner.RESIDUAL_RANK_FIELD] for row in rows) == pytest.approx(1.0)


def test_residual_preserves_missing_pairs_and_minimum_cross_section() -> None:
    frame = _score_frame(rows=32)
    candidate = frame[runner.FACTOR_ID].to_list()
    core = frame["core_score"].to_list()
    candidate[0] = None
    core[1] = None
    frame = frame.with_columns(
        pl.Series(runner.FACTOR_ID, candidate),
        pl.Series("core_score", core),
    )
    residualized = runner.candidate_rank_frame(frame).sort("symbol").to_dicts()
    assert residualized[0][runner.RESIDUAL_RAW_FIELD] is None
    assert residualized[0][runner.RESIDUAL_RANK_FIELD] is None
    assert residualized[1][runner.RESIDUAL_RAW_FIELD] is None
    assert residualized[1][runner.RESIDUAL_RANK_FIELD] is None
    assert all(row[runner.RESIDUAL_RAW_FIELD] is not None for row in residualized[2:])

    short = runner.candidate_rank_frame(_score_frame(rows=29))
    assert short[runner.RESIDUAL_RAW_FIELD].null_count() == 29
    assert short[runner.RESIDUAL_RANK_FIELD].null_count() == 29


def test_materialize_scores_reconstructs_base_and_uses_residual_rank() -> None:
    window_dates = tuple(
        dict.fromkeys(
            [
                *(start for start, _end in runner.OUTER_WINDOWS.values()),
                *(fold["start"] for fold in runner.FOLDS),
            ]
        )
    )
    frame = _score_frame(days=window_dates)
    scored, diagnostics = runner._materialize_candidate_scores(frame)
    assert diagnostics["base_score_reconstruction_max_abs_diff"] <= 1e-9
    assert diagnostics["residual_summary"]["control"] == "rank(core_score)"
    assert (
        diagnostics["residual_summary"]["algorithm"]
        == "daily_low_rank_on_rank_core_ols_then_high_rank"
    )
    assert diagnostics["residual_summary"]["valid_dates"] == len(window_dates)
    assert diagnostics["raw_residual_daily_rank_correlation"]["n_dates"] == len(window_dates)

    row = scored.sort(["date", "symbol"]).row(0, named=True)
    numerator = 0.2 + 1.5 * 0.6 + 0.25 * 0.4
    denominator = 1.5 + 1.5 + 0.25
    expected = (numerator + 0.05 * row[runner.RESIDUAL_RANK_FIELD]) / (denominator + 0.05) * 100.0
    assert row[runner.SCORE_FIELD] == pytest.approx(expected, rel=1e-9)
    raw_expected = (numerator + 0.05 * row[runner.RAW_RANK_FIELD]) / (denominator + 0.05) * 100.0
    assert any(
        abs(
            item[runner.SCORE_FIELD]
            - ((numerator + 0.05 * item[runner.RAW_RANK_FIELD]) / (denominator + 0.05) * 100.0)
        )
        > 1e-6
        for item in scored.to_dicts()
    )
    assert row[runner.SCORE_FIELD] != pytest.approx(raw_expected)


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
    assert all(runner.runner._manifest_checks(manifest, "f1", "2x").values())
    manifest["config"]["overrides"]["stop_loss"] = None
    assert runner.runner._manifest_checks(manifest, "f1", "2x")["stop_loss_minus_0p12"] is False
    manifest["config"]["overrides"]["stop_loss"] = -0.12
    manifest["config"]["params"]["scoring"] = {"wrong": 1.0}
    assert runner.runner._manifest_checks(manifest, "f1", "2x")["score_field"] is False


def test_control_records_are_exactly_twelve_saved_equal_manifests() -> None:
    records = runner.runner.control_records(ROOT)
    assert len(records) == 12
    assert len({row["run_id"] for row in records}) == 12
    assert len({row["manifest_sha256"] for row in records}) == 12
    assert all(row["variant"] == runner.CONTROL_VARIANT for row in records)
    assert all(
        runner.runner.control_manifest_checks(row["manifest"], row["window"], row["cost"])[
            "explicit_stop_loss_minus_0p12"
        ]
        for row in records
    )


@pytest.mark.parametrize(
    "field", ["mean_incremental_excess_annual", "compounded_incremental_return"]
)
@pytest.mark.parametrize("value", [None, float("nan"), True, 0.0, -0.01])
def test_invalid_return_gate_is_ineligible_not_zero_filled(field: str, value: Any) -> None:
    selection = runner.select_candidate_increment(_point(**{field: value}))
    assert selection["selected_variant"] is None
    assert selection["selection_eligible"] is False
    assert selection["points"][0]["exclusion_reasons"]


@pytest.mark.parametrize(
    "field",
    ["mean_incremental_sharpe", "min_incremental_sharpe", "worst_fold_max_drawdown"],
)
def test_risk_missing_is_disclosed_not_vetoed(field: str) -> None:
    selection = runner.select_candidate_increment(_point(**{field: None}))
    assert selection["selected_variant"] == runner.CANDIDATE_VARIANT
    assert field in selection["risk_unknowns"]
    assert selection["risk_metrics_role"] == "disclosure_only_no_veto"
    assert selection["selection_uses_validation"] is False
    assert selection["selection_uses_recent"] is False


def test_selection_requires_only_positive_mean_and_compounded_returns() -> None:
    assert (
        runner.select_candidate_increment(_point())["selected_variant"] == runner.CANDIDATE_VARIANT
    )
    assert (
        runner.select_candidate_increment(_point(mean_incremental_excess_annual=-0.001))[
            "selected_variant"
        ]
        is None
    )
    assert (
        runner.select_candidate_increment(_point(compounded_incremental_return=-0.001))[
            "selected_variant"
        ]
        is None
    )


def test_validation_requires_absolute_and_incremental_positive() -> None:
    selected = runner.CANDIDATE_VARIANT
    control = runner.CONTROL_VARIANT

    def runs(candidate: float, base: float = 0.01) -> dict[str, dict[str, Any]]:
        return {
            f"{selected}|validation|2x": {"metrics": {"excess_hs300_annual": candidate}},
            f"{control}|validation|2x": {"metrics": {"excess_hs300_annual": base}},
        }

    assert (
        runner.runner.validation_confirmation({"selected_variant": selected}, runs(0.02))[
            "validation_confirmed"
        ]
        is True
    )
    assert (
        runner.runner.validation_confirmation({"selected_variant": selected}, runs(0.005))[
            "validation_confirmed"
        ]
        is False
    )
    assert (
        runner.runner.validation_confirmation(
            {"selected_variant": selected}, runs(0.02, base=0.03)
        )["validation_confirmed"]
        is False
    )


def test_no_winner_leaves_validation_not_run_and_recent_unselected() -> None:
    selection = runner.select_candidate_increment(_point(mean_incremental_excess_annual=-0.01))
    validation = runner.runner.validation_confirmation(selection, {})
    assert selection["selected_variant"] is None
    assert (
        selection["no_winner_reason"]
        == "vol_price_corr_20d_residual_failed_positive_train_increment_eligibility"
    )
    assert validation["status"] == "not_run"
    assert validation["not_run_as_confirmation"] is True
    assert selection["selection_uses_validation"] is False
    assert selection["selection_uses_recent"] is False


def test_prepared_matrix_binding_preserves_axis_close_and_base_score() -> None:
    windows = list(runner.ALL_WINDOWS)
    base_field = runner.BASELINE_SCORE_FIELD
    candidate_field = runner.SCORE_FIELD
    base_array = np.arange(283, dtype=np.float32).reshape(1, 283)

    class FakePrepared:
        def __init__(self, fields: dict[str, Any], signature: str = "sig"):
            self.market_data = SimpleNamespace(fields=fields)
            self.signature = signature

    class FakeP5:
        def _extend_prepared_with_panel(
            self, prepared: Any, panel: pl.DataFrame, fields: list[str]
        ) -> Any:
            del panel, fields
            return FakePrepared(
                {
                    **prepared.market_data.fields,
                    candidate_field: np.zeros((1, 283), dtype=np.float32),
                }
            )

    def preview(prepared: Any) -> dict[str, Any]:
        return {
            "symbols": 283,
            "dates": 1,
            "rows": 283,
            "symbols_sha256": "a" * 64,
            "dates_sha256": "b" * 64,
            "close_sha256": "c" * 64,
        }

    def digest(array: Any) -> str:
        return hashlib.sha256(np.asarray(array).tobytes()).hexdigest()

    prepared_by_window = {window: FakePrepared({base_field: base_array}) for window in windows}
    loaded = {"p5": FakeP5(), "prepared_by_window": prepared_by_window}
    monkey_target = SimpleNamespace(_prepared_preview=preview, array_digest=digest)
    original = runner.runner._r630
    runner.runner._r630 = lambda: monkey_target
    try:
        extended, matrix, score_binding = runner.runner._extend_prepared(
            loaded, pl.DataFrame({"date": [date(2022, 5, 5)]})
        )
    finally:
        runner.runner._r630 = original
    assert set(extended) == set(windows)
    assert all(row["symbols"] == 283 for row in matrix.values())
    assert all(set(score_binding[window]) == {base_field, candidate_field} for window in windows)
    assert all(row["close_sha256"] == "c" * 64 for row in matrix.values())


def test_formal_chain_uses_shared_run_with_evidence_and_manifest_guard() -> None:
    source = Path(runner.__file__).read_text(encoding="utf-8")
    assert "research_r675_vwap_bias_reverse.py" in source
    assert "research_r672_scoring" in source
    assert "StrategyBacktestService.run_with_evidence" in source
    assert "require_formal_evidence" in source
    assert "manifest_sha256" in source
    assert "runner._formal_run" in source
    assert "runner.control_records" in source
    assert "recovery._replay_one" in source
    assert "runtime_base._preregistration_payload" in source


def test_publisher_uses_its_own_operation_and_requires_attachments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    captured: dict[str, Any] = {}

    def fake_publish(*args: Any, **kwargs: Any) -> Any:
        captured.update(kwargs)
        return SimpleNamespace(
            result_path=ROOT
            / "data/factor_research/research/r676_vol_price_corr_residual_result.json",
            result_sha256="a" * 64,
            markdown_path=ROOT
            / "data/factor_research/research/r676_vol_price_corr_residual_result.md",
            markdown_sha256="b" * 64,
            ledger_record_id="ledger-record",
        )

    monkeypatch.setattr(runner.runner, "publish_research_artifacts", fake_publish)
    published = runner._publish_artifacts(
        data_dir=ROOT / "data",
        result=object(),
        markdown="R676",
        attachments=[("parameter_path.png", b"PNG")],
    )
    assert published.ledger_record_id == "ledger-record"
    assert captured["operation"] == "r676_vol_price_corr_residual_published"
    assert captured["attachments"] == [("parameter_path.png", b"PNG")]
    with pytest.raises(RuntimeError, match="non-empty parameter artifacts"):
        runner._publish_artifacts(
            data_dir=ROOT / "data",
            result=object(),
            markdown="R676",
            attachments=[],
        )
