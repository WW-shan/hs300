from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r673a_runtime_score_weight_recovery.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r673a_runner_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_original_attempt_contains_the_frozen_24_manifest_grid() -> None:
    runner = _runner()
    original = runner.original_attempt(ROOT)
    assert original["sha256"] == runner.base.verify_sidecar(runner.ORIGINAL_ATTEMPT_PATH)
    assert len(original["records"]) == 24
    assert len({row["run_id"] for row in original["records"]}) == 24
    assert len({row["manifest_sha256"] for row in original["records"]}) == 24
    assert {row["key"] for row in original["records"]} == set(runner._expected_specs())


def test_recovery_pre_registration_is_portfolio_bound_and_replay_only() -> None:
    runner = _runner()
    payload = runner.preregistration_payload(ROOT)
    assert payload["research_id"] == runner.RESEARCH_ID
    assert payload["research_type"] == runner.base.RESEARCH_TYPE
    assert payload["parameters"]["portfolio_binding_required"] is True
    assert payload["parameters"]["recovery_binding"]["new_formal_run_count"] == 0
    assert payload["parameters"]["recovery_binding"]["replay_count"] == 24
    assert len(payload["parameters"]["recovery_binding"]["manifest_records"]) == 24
    assert payload["parameters"]["recovery_binding"]["attempt1_sha256"] == runner.base.verify_sidecar(runner.RECOVERY_ATTEMPT1_PATH)
    assert payload["parameters"]["recovery_binding"]["replay_attempt_sha256"] == runner.base.verify_sidecar(runner._paths()["attempt"])


def test_replay_check_requires_summary_and_trade_count_match() -> None:
    runner = _runner()
    manifest = {
        "result_summary": {
            "total_return": 0.2,
            "annual_return": 0.1,
            "max_drawdown": -0.12,
            "sharpe": 1.2,
            "win_rate": 0.6,
            "n_trades": 20,
        }
    }
    stats = {"total_return": 0.2, "annual_return": 0.1, "max_drawdown": -0.12, "sharpe": 1.2, "win_rate": 0.6, "n_trades": 20}
    result = type("R", (), {"stats": stats, "error": None})()
    assert all(runner.replay_checks(manifest, result, stats, [{}] * 20).values())
    manifest["result_summary"]["sharpe"] = 0.9
    assert not runner.replay_checks(manifest, result, stats, [{}] * 20)["manifest_result_summary"]


def test_window_bounds_use_frozen_fold_or_outer_windows() -> None:
    runner = _runner()
    fold_record = {"phase": "train_fold", "window": runner.base.FOLDS[0]["id"]}
    start, end = runner._window_bounds(fold_record)
    assert start == runner.base.FOLDS[0]["start"]
    assert end == runner.base.FOLDS[0]["end"]
    outer_record = {"phase": "outer", "window": "full"}
    assert runner._window_bounds(outer_record) == runner.base.OUTER_WINDOWS["full"]
