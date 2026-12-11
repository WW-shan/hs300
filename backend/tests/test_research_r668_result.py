from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESULT = ROOT / "data/factor_research/research/r668_revenue_growth_increment_result.json"
PREREG = ROOT / "data/factor_research/research/r668_revenue_growth_increment_preregistration.json"


def test_r668_published_no_winner_is_bound_to_frozen_evidence() -> None:
    raw = RESULT.read_bytes()
    assert hashlib.sha256(raw).hexdigest() == "ef599402c0c568074f2bbb88f9ca56357350f4d9fd6d53f49902da45e63fa70f"
    result = json.loads(raw)
    prereg = json.loads(PREREG.read_bytes())
    assert result["preregistration_sha256"] == hashlib.sha256(PREREG.read_bytes()).hexdigest()
    assert result["conclusion"] == "diagnostic_only"
    assert result["gate_results"]["new_formal_run_count"] == 24
    assert result["gate_results"]["reused_base_run_count"] == 12
    assert result["gate_results"]["selected_variant"] is None
    selection = result["metrics"]["selection"]
    assert selection["eligible_points"] == []
    assert selection["risk_return_pareto_frontier"] == []
    assert result["metrics"]["parameter_mc"]["bootstrap"]["status"] == "not_run_as_confirmation"
    assert result["metrics"]["design"]["selection_protocol"] == prereg["parameters"]["selection_protocol"]
    assert result["metrics"]["selection_details"]["policy"] == prereg["parameters"]["selection_protocol"]
    assert prereg["parameters"]["selection_protocol"] == prereg["gates"]["selection_protocol"]
    assert result["gate_results"]["selection_protocol_sha256"] == prereg["parameters"]["selection_protocol_sha256"]
    assert result["gate_results"]["risk_return_pareto_frontier"] == selection["risk_return_pareto_frontier"]
    assert result["output_policy"] == {
        "active_version": None, "orders_generated": False,
        "paper_target_generated": False, "production_enabled": False,
    }


def test_r668_full_window_difference_does_not_override_train_failure() -> None:
    result = json.loads(RESULT.read_bytes())
    profiles = result["metrics"]["risk_return"]["profiles"]
    base = profiles["base_k7_cq_w0p25_p10_c3"]["full"]["2x"]
    raw = profiles["revenue_growth_raw_w0p05"]["full"]["2x"]
    assert raw["annualized_excess"] > base["annualized_excess"]
    assert raw["max_drawdown"] < base["max_drawdown"]
    point = next(p for p in result["metrics"]["selection"]["points"] if p["variant"] == "revenue_growth_raw_w0p05")
    assert point["fold_incremental_excess_annual"] == {"f1": 0.01131563, "f2": 0.00380428, "f3": -0.08490969}
    assert point["mean_incremental_excess_annual"] < 0
    assert result["metrics"]["selection"]["selected_variant"] is None
