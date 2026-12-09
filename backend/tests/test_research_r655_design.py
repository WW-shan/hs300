from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r655_state_conditioned_reuse.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r655_state_conditioned_reuse",
        RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_variant_grid_is_minimal_and_frozen() -> None:
    module = _runner()
    c = module._constants()
    grid = module._variant_grid()

    assert c["research_id"] == "R655"
    assert c["base_source_variant"] == "r653a_k7_w1p5_p10_cap3"
    assert len(grid) == len(c["variants"]) == 4
    assert tuple(row["slot"] for row in grid) == ("B", "L", "M", "LM")
    assert tuple(row["variant"] for row in grid) == (
        "base_ref",
        "liq_breadth_low",
        "merton_qvix_high",
        "liq_merton_combo",
    )
    assert c["expected_outer_runs"] == 36
    assert c["expected_fold_runs"] == 12
    assert c["expected_new_runs"] == 36
    assert c["expected_evidence_runs"] == 48
    assert c["base_reuse_expected"] is True
    assert c["state_weight"] == 0.10
    assert not any("cash_quality" in row["variant"] for row in grid)
    assert not any("quality_value" in row["variant"] for row in grid)
    assert not any("short_term_risk_reversal" in row["variant"] for row in grid)
    assert not any("log_amount" in row["variant"] for row in grid)


def test_state_specs_are_fixed_economic_thresholds_not_expanding_median() -> None:
    module = _runner()
    specs = module._state_specs()

    assert specs["liquidity"]["macro_id"] == "market_breadth_above_ma20"
    assert specs["liquidity"]["threshold"] == 0.50
    assert specs["liquidity"]["direction"] == "low"
    assert specs["liquidity"]["shift_days"] == 1
    assert specs["liquidity"]["missing_weight"] == 0.0

    assert specs["merton"]["macro_id"] == "qvix_z_252"
    assert specs["merton"]["threshold"] == 0.0
    assert specs["merton"]["direction"] == "high"
    assert specs["merton"]["shift_days"] == 1
    assert specs["merton"]["missing_weight"] == 0.0

    assert all("median" not in value["threshold_method"] for value in specs.values())
    assert all(value["threshold_method"] == "fixed_economic" for value in specs.values())
