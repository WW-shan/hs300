from __future__ import annotations

import ast
import importlib.util
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))
PATH = ROOT / "scripts/research_r671a_skew_reserve_lineage.py"


def _load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r671_runner_test", PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


runner = _load_runner()


def test_only_fixed_low_h5_and_no_portfolio_are_allowed() -> None:
    assert runner.RESEARCH_TYPE == "statistical_screen"
    assert runner.RESEARCH_ID == "R671A"
    assert runner.FACTOR_ID == "ret_skew_20d"
    assert runner.DIRECTION == "low" and runner.SIGN == -1
    assert runner.HORIZON == 5 and runner.SKEW_WINDOW == 20
    assert runner.BASELINE_FIELD == "r657_k7_cq_w0p25_source_score"
    assert runner.DEFINITION_FINGERPRINT == (
        "sha256:8af4dea72315e40dee73b52fbd58b111b9bc87b8ff391702f4c9e6555bb7fda6"
    )
    assert runner.output_policy() == {
        "active_version": None, "orders_generated": False,
        "paper_target_generated": False, "production_enabled": False,
    }


def test_skew_recompute_matches_sample_and_null_policy() -> None:
    frame = pl.DataFrame({
        "date": [date(2024, 1, 1) + __import__("datetime").timedelta(days=index) for index in range(25)] * 2,
        "symbol": ["A"] * 25 + ["B"] * 25,
        "close": [100.0 + index for index in range(25)] + [100.0] * 25,
    })
    result = runner.recompute_skew_20d(frame)
    values = result.filter(pl.col("symbol") == "A").sort("date")
    expected = np.array([(100.0 + index) / (99.0 + index) - 1.0 for index in range(1, 21)])
    expected_skew = float(((expected - expected.mean()) ** 3).mean() / expected.std() ** 3)
    assert values["recomputed_skew_20d"].null_count() == 20
    assert values["recomputed_skew_20d"][20] == pytest.approx(expected_skew)
    assert values["recomputed_skew_20d"][24] != pytest.approx(0.0)
    assert result.filter(pl.col("symbol") == "B")["recomputed_skew_20d"].null_count() == 25
    with pytest.raises(ValueError, match="unique"):
        runner.recompute_skew_20d(pl.concat([frame, frame.head(1)]))


def test_skew_recompute_does_not_fill_missing_returns() -> None:
    days = [date(2024, 1, 1) + __import__("datetime").timedelta(days=index) for index in range(23)]
    frame = pl.DataFrame({
        "date": days, "symbol": ["A"] * len(days),
        "close": [100.0, None, *[100.0 + index for index in range(21)]],
    })
    result = runner.recompute_skew_20d(frame)
    values = result["recomputed_skew_20d"].to_list()
    assert values[:-1] == [None] * (len(days) - 1)
    assert values[-1] is not None and math.isfinite(values[-1])

    days = [
        date(2024, 1, 1) + __import__("datetime").timedelta(days=index)
        for index in range(42)
    ]
    closes = [100.0 + index for index in range(42)]
    closes[1] = None
    recovered = runner.recompute_skew_20d(
        pl.DataFrame({"date": days, "symbol": ["A"] * 42, "close": closes})
    )["recomputed_skew_20d"]
    assert recovered[:22].null_count() == 22
    expected_returns = np.array(
        [closes[index] / closes[index - 1] - 1.0 for index in range(3, 23)]
    )
    expected_skew = float(
        ((expected_returns - expected_returns.mean()) ** 3).mean()
        / expected_returns.std() ** 3
    )
    assert recovered[22] == pytest.approx(expected_skew)
    assert recovered[41] is not None


def test_skew_recompute_checks_each_symbol_and_rejects_bad_prices() -> None:
    days = [
        date(2024, 1, 1) + __import__("datetime").timedelta(days=index)
        for index in range(25)
    ]
    frame = pl.DataFrame({
        "date": days + days,
        "symbol": ["A"] * 25 + ["B"] * 25,
        "close": [100.0 + index for index in range(25)] + [100.0] * 25,
    })
    result = runner.recompute_skew_20d(frame)
    assert result.filter(pl.col("symbol") == "A")["recomputed_skew_20d"].null_count() == 20
    assert result.filter(pl.col("symbol") == "B")["recomputed_skew_20d"].null_count() == 25
    for bad in (None, 0.0, -1.0, float("inf"), float("nan")):
        changed = frame.filter(pl.col("symbol") == "A").with_columns(
            pl.when(pl.int_range(pl.len()) == 15)
            .then(pl.lit(bad)).otherwise(pl.col("close")).alias("close")
        )
        values = runner.recompute_skew_20d(changed)["recomputed_skew_20d"]
        assert values[20] is None

    with pytest.raises(ValueError, match="cutoff"):
        runner.recompute_skew_20d(
            pl.DataFrame({"date": [date(2026, 11, 6)], "symbol": ["A"], "close": [100.0]})
        )


def test_factor_column_comparison_is_fail_closed() -> None:
    left = pl.DataFrame({
        "date": [date(2024, 1, 1), date(2024, 1, 2)],
        "symbol": ["A", "A"], "ret_skew_20d": [1.0, None],
        "recomputed_skew_20d": [1.0, None],
    })
    result = runner.compare_recomputed_factor(left)
    assert result["exact_match"] is True and result["rows"] == 2
    changed = left.with_columns(pl.Series("recomputed_skew_20d", [1.0 + 1e-9, None]))
    assert runner.compare_recomputed_factor(changed)["exact_match"] is False
    with pytest.raises(ValueError, match="maximum absolute"):
        runner.compare_recomputed_factor(changed, raise_on_mismatch=True)


def test_window_purge_keeps_label_end_inside_window() -> None:
    frame = pl.DataFrame({
        "date": [date(2024, 1, index) for index in (1, 2, 3, 4)],
        "ic": [0.1, 0.2, -0.1, 0.3],
        "partial": [0.01, -0.02, 0.03, 0.04],
        "label_end": [date(2024, 1, index) for index in (5, 8, 10, 15)],
    })
    train = runner.purge_label_window(frame, date(2024, 1, 1), date(2024, 1, 9))
    assert train.height == 2
    assert train["date"].to_list() == [date(2024, 1, 1), date(2024, 1, 2)]
    assert runner.purge_label_window(frame.drop("label_end"), date(2024, 1, 1), date(2024, 1, 9)).height == 0


def _partial_label_panel(*, suspended: bool = True, count: int = 31) -> pl.DataFrame:
    dates = [date(2024, 1, 2), date(2024, 1, 3)]
    symbols = [f"S{index:03d}" for index in range(count)]
    return pl.DataFrame({
        "date": dates * count,
        "symbol": [symbol for symbol in symbols for _ in dates],
        "ret_skew_20d": [float(index % 7) for index in range(count) for _ in dates],
        "forward_return_5d": [float(index % 5) for index in range(count) for _ in dates],
        "core_score": [float(index) for index in range(count) for _ in dates],
        "label_end": [
            date(2024, 1, 10) if suspended and index == 0 and day == dates[1]
            else date(2024, 1, 8) if day == dates[0] else date(2024, 1, 9)
            for index in range(count) for day in dates
        ],
    })


def test_partial_purges_individual_suspended_label_not_whole_date() -> None:
    panel = _partial_label_panel()
    end = date(2024, 1, 9)
    assert runner._purged_daily_frame(panel, end, "raw").height == 61
    partial = runner._partial_ic_with_label_end(panel, end)
    assert partial["date"].to_list() == [date(2024, 1, 2), date(2024, 1, 3)]
    assert partial["n"].to_list() == [31, 30]

    historical = runner.r661a._partial_ic_with_label_end(panel, runner.FACTOR_ID)
    purged = runner.purge_label_window(historical, date(2024, 1, 1), end)
    assert purged["date"].to_list() == [date(2024, 1, 2)]
    audit = runner._label_purge_audit(
        panel, {"full": runner._raw_ic_with_label_end(panel, end)},
        {"full": partial},
    )
    assert audit["pass"] is False  # Other frozen windows have no synthetic data.
    audit = runner._label_purge_audit(panel, {"validation": runner._raw_ic_with_label_end(panel, end)}, {"validation": partial})
    assert audit["pass"] is False
    assert panel["label_end"].max() == date(2024, 1, 10)

    assert runner._partial_ic_with_label_end(
        _partial_label_panel(count=30), end
    )["date"].to_list() == [date(2024, 1, 2)]


def test_partial_does_not_reintroduce_cross_boundary_or_null_labels() -> None:
    panel = _partial_label_panel(suspended=False).with_columns(
        pl.when(pl.col("date") == date(2024, 1, 3))
        .then(pl.lit(None, dtype=pl.Date)).otherwise(pl.col("label_end")).alias("label_end")
    )
    assert runner._purged_daily_frame(panel, date(2024, 1, 9), "partial").height == 31


def test_pit_binding_requires_prefix_evidence(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    payload = runner.json.loads(runner.R661A_RESULT.read_text(encoding="utf-8"))
    del payload["metrics"]["lookahead_audit"]["prefix_invariance"]["checks"][0]
    path = tmp_path / "r661a.json"
    path.write_text(runner.json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(runner, "R661A_RESULT", path)
    with pytest.raises(RuntimeError, match="prefix-invariance"):
        runner._candidate_binding()


def test_pit_clear_is_boolean_and_not_inherited_from_metadata() -> None:
    candidate = {
        "future_data_status": "clear", "lookahead_blocked": False,
        "dependencies": ["close"], "source_computable": True,
        "source_prefix_invariance": {
            day: {"pass": True, "mismatches": 0, "null_mismatches": 0}
            for day in ("2024-06-28", "2025-10-13")
        },
    }
    assert runner.pit_clear(candidate, True) is True
    for field, bad in (
        ("future_data_status", None), ("lookahead_blocked", None),
        ("lookahead_blocked", "false"), ("dependencies", []),
        ("source_computable", None),
    ):
        changed = {**candidate, field: bad}
        assert runner.pit_clear(changed, True) is False
    assert runner.pit_clear(candidate, "true") is False
    assert runner.pit_clear(candidate, False) is False
    changed = dict(candidate)
    changed["source_prefix_invariance"] = {
        "2024-06-28": {"pass": True, "mismatches": 0, "null_mismatches": 0}
    }
    assert runner.pit_clear(changed, True) is False


def test_invalid_n_dates_zero_does_not_become_valid_or_crash() -> None:
    assert runner._train_stats({"train": {"n_dates": True}})["n_dates"] is None
    assert runner._train_stats({"train": {"n_dates": "100"}})["n_dates"] is None


def test_window_audit_first_slices_pre_purged_daily_frames() -> None:
    panel = _partial_label_panel()
    end = date(2024, 1, 9)
    raw = runner._raw_ic_with_label_end(panel, end)
    partial = runner._partial_ic_with_label_end(panel, end)
    windows = {"validation": (date(2024, 1, 2), end)}
    original = runner.WINDOWS
    runner.WINDOWS = windows
    try:
        audit = runner._label_purge_audit(
            panel, {"validation": raw}, {"validation": partial}
        )
        assert audit["pass"] is True
        assert audit["checks"]["validation"]["raw_dates"] == 2
        assert audit["checks"]["validation"]["partial_dates"] == 2
        bad = pl.concat([partial, partial.tail(1)])
        assert runner._label_purge_audit(
            panel, {"validation": raw}, {"validation": bad}
        )["pass"] is False
    finally:
        runner.WINDOWS = original


def test_original_r671_is_preserved_and_superseded_only_in_audit_scope() -> None:
    payload = runner._preregistration_payload()
    original = runner.json.loads(runner.R671_RESULT.read_text(encoding="utf-8"))
    assert original["conclusion"] == "inconclusive"
    assert original["metrics"]["integrity"]["label_purge_valid"] is False
    assert payload["parameters"]["supersedes"] == {
        "research_id": "R671", "record_id": runner.ORIGINAL_RECORD_ID,
        "result_sha256": runner.verify_sidecar(runner.R671_RESULT),
        "scope": "audit_window_slicing_only",
        "original_conclusion_preserved": "inconclusive",
        "v2_preregistration_reason": payload["parameters"]["supersedes"]["v2_preregistration_reason"],
    }
    assert runner.RESULT_PATH != runner.R671_RESULT
    assert runner.RESULT_PATH.name == "r671a_skew_reserve_lineage_result.json"
    assert runner.MARKDOWN_PATH.name == "r671a_skew_reserve_lineage_result.md"
    from app.factor_research.research_contract import _result_targets
    assert _result_targets(runner.PREREG_PATH) == (runner.RESULT_PATH, runner.MARKDOWN_PATH)


def test_preregistration_binds_actual_inputs_and_statistical_code() -> None:
    payload = runner._preregistration_payload()
    binding = payload["parameters"]["runtime_code_binding"]
    assert binding["input_file_hashes"]["current_members"] == runner.sha256(runner.r661a.CURRENT_MEMBERS_PATH)
    assert binding["input_file_hashes"]["extension_config"] == runner.sha256(runner.r661a.V8_CONFIG_PATH)
    assert binding["input_file_hashes"]["catalog_snapshot"] == runner.sha256(runner.r661a._catalog_snapshot_path())
    assert payload["input_hashes"]["kline_daily_enriched_through_2026_11_05"]
    assert payload["input_hashes"]["ext_v8_cutoff_timeseries_full"]
    assert payload["input_hashes"]["r671_method_code_binding_sha256"] == binding["aggregate_sha256"]
    assert set(binding["runtime"]) == {"python", "polars", "numpy"}


@pytest.mark.parametrize("bad", [None, True, 1.5, "100", -1])
def test_invalid_train_dates_do_not_crash_or_pass(bad: Any) -> None:
    result = runner.watch_disposition(
        {"coverage_ratio_full": 1.0, "factor_recompute_exact": True,
         "label_purge_valid": True, "pit_clear": True},
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.2, "n_dates": 100}},
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.2, "n_dates": bad}},
    )
    assert result["status"] == "inconclusive"
    assert result["watch_candidate"] is False


def test_disposition_uses_train_only_and_no_vague_vetoes() -> None:
    design = runner.scientific_design()
    assert design["selection"]["validation_recent_full_used_for_selection"] is False
    assert design["followup"]["automatic_r672"] is False
    good = runner.watch_disposition(
        {"coverage_ratio_full": 1.0, "factor_recompute_exact": True,
         "label_purge_valid": True, "pit_clear": True},
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.0, "n_dates": 100}},
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.0, "n_dates": 100}},
    )
    assert good["status"] == "watch_only" and good["watch_candidate"] is True
    validation_negative = runner.watch_disposition(
        {"coverage_ratio_full": 1.0, "factor_recompute_exact": True,
         "label_purge_valid": True, "pit_clear": True},
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.0, "n_dates": 100},
         "validation": {"directional_mean": -1.0, "nw_t_directional": -10.0, "n_dates": 100}},
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.0, "n_dates": 100}},
    )
    assert validation_negative["status"] == "watch_only"


@pytest.mark.parametrize("bad", [None, True, float("nan"), float("inf")])
def test_partial_missing_nonfinite_is_inconclusive_not_zero(bad: Any) -> None:
    integrity = {"coverage_ratio_full": 1.0, "factor_recompute_exact": True,
                 "label_purge_valid": True, "pit_clear": True}
    result = runner.watch_disposition(
        integrity,
        {"train": {"directional_mean": 0.01, "nw_t_directional": 1.2, "n_dates": 100}},
        {"train": {"directional_mean": bad, "nw_t_directional": 1.2, "n_dates": 100}},
    )
    assert result["status"] == "inconclusive"
    assert result["watch_candidate"] is False
    assert any("partial" in reason for reason in result["reasons"])


def test_low_direction_is_not_silently_reversed_or_zero_filled() -> None:
    integrity = {"coverage_ratio_full": 1.0, "factor_recompute_exact": True,
                 "label_purge_valid": True, "pit_clear": True}
    rejected = runner.watch_disposition(
        integrity,
        {"train": {"directional_mean": -0.01, "nw_t_directional": 2.0, "n_dates": 100}},
        {"train": {"directional_mean": 0.02, "nw_t_directional": 2.0, "n_dates": 100}},
    )
    assert rejected["status"] == "rejected"
    assert rejected["watch_candidate"] is False
    assert rejected["automatic_portfolio"] is False
    assert rejected["future_use"] == "retain_negative_knowledge_no_deletion"


def test_prior_lineage_is_explicit_not_erased() -> None:
    lineage = runner.prior_lineage()
    assert lineage["r249"]["window"] == 60
    assert lineage["r249"]["same_as_ret_skew_20d_k7"] is False
    assert "max_ret_20d" in lineage["r261"]["formula_summary"]
    assert "ret_skew_20d" not in lineage["r261"]["factor_id"]
    assert lineage["r663"]["retained_negative_knowledge"] is True


def test_no_formal_backtest_or_active_path_in_runner() -> None:
    text = PATH.read_text(encoding="utf-8")
    assert "run_with_evidence(" not in text
    assert "requests." not in text and "urlopen(" not in text
    tree = ast.parse(text)
    assert not any(isinstance(node, ast.Call) and getattr(node.func, "id", None) == "run_with_evidence" for node in ast.walk(tree))
    payload = runner._attempt_payload(RuntimeError("stop"), "a" * 64, "b" * 64)
    assert payload["impact"]["portfolio_backtests"] == 0
    assert payload["impact"]["new_formal_runs"] == 0
    assert payload["impact"]["active_version"] is None
