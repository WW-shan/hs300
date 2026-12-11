from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
RUNNER = ROOT / "scripts/research_r672_skew_reserve_increment.py"
R668_RUNNER = ROOT / "scripts/research_r668_revenue_growth_increment.py"


def _runner() -> Any:
    spec = importlib.util.spec_from_file_location("research_r672_runner_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(RUNNER), *args],
        cwd=BACKEND,
        text=True,
        capture_output=True,
        check=False,
    )


def test_r672_two_fixed_alternatives_and_24_12_budget() -> None:
    runner = _runner()
    rows = runner.variant_specs()
    assert [row["variant"] for row in rows] == list(runner.VARIANT_ORDER)
    assert runner.config.NEW_VARIANTS == (
        "ret_skew_raw_w0p05",
        "ret_skew_residual_w0p05",
    )
    assert {row["variant"]: row["candidate_weight"] for row in rows} == {
        runner.shared.BASE_VARIANT: 0.0,
        "ret_skew_raw_w0p05": 0.05,
        "ret_skew_residual_w0p05": 0.05,
    }
    plan = runner.run_plan()
    assert plan["counts"] == {
        "new": 24,
        "reuse": 12,
        "total": 36,
        "per_variant": {variant: 12 for variant in runner.VARIANT_ORDER},
    }


def test_design_check_is_non_evidence_and_does_not_generate_manifests() -> None:
    result = _run("--design-check")
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    assert payload["status"] == "design_only_no_portfolio_returns"
    assert payload["counts"]["new"] == 24
    assert payload["counts"]["reuse"] == 12
    assert payload["design"]["selection"]["min_incremental_sharpe_role"] == "disclosure_only_no_veto"
    assert payload["design"]["residual_semantics"] == "ranked_core_score_residual"
    assert payload["output_policy"] == {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }
    assert "run_id" not in result.stdout
    assert "formal_evidence" not in result.stdout


def test_runner_rejects_implicit_execution_before_freeze() -> None:
    result = _run()
    assert result.returncode != 0
    assert "only --design-check" in result.stderr


def test_validation_confirmation_requires_absolute_and_incremental_positive() -> None:
    runner = _runner()
    base = runner.shared.BASE_VARIANT
    selected = runner.config.NEW_VARIANTS[0]
    def runs(selected_excess: float, base_excess: float = 0.01) -> dict[str, dict[str, Any]]:
        return {
            f"{selected}|validation|2x": {"metrics": {"excess_hs300_annual": selected_excess}},
            f"{base}|validation|2x": {"metrics": {"excess_hs300_annual": base_excess}},
        }
    confirmed = runner.validation_confirmation({"selected_variant": selected}, runs(0.02))
    assert confirmed["validation_confirmed"] is True
    assert confirmed["status"] == "confirmed_positive"
    weak = runner.validation_confirmation({"selected_variant": selected}, runs(0.005))
    assert weak["validation_confirmed"] is False
    assert weak["status"] == "not_confirmed"
    negative = runner.validation_confirmation({"selected_variant": selected}, runs(-0.001, -0.05))
    assert negative["validation_confirmed"] is False
    no_winner = runner.validation_confirmation({"selected_variant": None}, {})
    assert no_winner["not_run_as_confirmation"] is True


def test_r672_helper_declares_contract_owner() -> None:
    runner = _runner()
    assert runner.config.RESEARCH_TYPE == "diagnostic_simulation"
    assert runner.config.RESEARCH_PREREGISTRATION == runner.RESEARCH_PREREGISTRATION
    assert runner.config.RESEARCH_ID == runner.RESEARCH_ID


def test_result_source_hashes_bind_prior_negative_results_and_preregistrations() -> None:
    runner = _runner()
    hashes = runner._result_source_hashes(ROOT)
    assert runner.R662R5_RESULT_SHA256 in hashes
    assert runner.R662R5_PREREGISTRATION_SHA256 in hashes
    assert runner.R663C_RESULT_SHA256 in hashes
    assert runner.R663C_PREREGISTRATION_SHA256 in hashes
    assert runner.R664B_RESULT_SHA256 in hashes
    assert runner.R664B_PREREGISTRATION_SHA256 in hashes


def test_frozen_r668_runner_bytes_and_r672_source_are_bound() -> None:
    prereg = json.loads((ROOT / "data/factor_research/research/r668_revenue_growth_increment_preregistration.json").read_text())
    assert hashlib.sha256(R668_RUNNER.read_bytes()).hexdigest() == prereg["runner_sha256"]
    runner = _runner()
    source = runner._source_bindings(ROOT)
    assert source["watch_candidate"]["factor_id"] == "ret_skew_20d"
    assert source["watch_candidate"]["direction"] == "low"
    assert source["sha256"]["r671a2_result"] == runner.R671A2_RESULT_SHA256
    assert "r667c_result" not in source["sha256"]
