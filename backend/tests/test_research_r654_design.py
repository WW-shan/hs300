from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r654_high_return_residual_composition.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r654_high_return_residual_composition",
        RUNNER,
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_variant_grid_is_minimal_and_frozen() -> None:
    module = _runner()
    constants = module._constants()
    grid = module._variant_grid()

    assert constants["research_id"] == "R654"
    assert constants["bases"] == ("b6", "b7")
    assert len(grid) == len(constants["variants"]) == 8
    assert len({row["slot"] for row in grid}) == 4
    assert {row["slot"] for row in grid} == {"A", "B", "C", "D"}
    assert constants["expected_outer_run_count"] == 72
    assert constants["expected_fold_run_count"] == 24
    assert constants["expected_total_run_count"] == 96
    assert constants["cash_quality_weight"] == 0.10
    assert constants["high_correlation_threshold"] == 0.85
    assert "dividend_yield_reinforced" not in constants["variants"]
    assert not any("low_amount" in variant for variant in constants["variants"])
    assert all(row["w_ep"] == 1.5 and row["fallback_w"] == 0.0 for row in grid)
    assert {row["base"]: row["K"] for row in grid} == {"b6": 6, "b7": 7}


def test_variant_modes_and_weights_are_exact() -> None:
    module = _runner()
    grid = module._variant_grid()
    by_name = {row["variant"]: row for row in grid}

    assert by_name["b6__ep_raw"]["ep_mode"] == "raw"
    assert by_name["b6__ep_raw"]["ep_mix_raw"] == 1.0
    assert by_name["b6__ep_raw"]["ep_mix_residual"] == 0.0
    assert by_name["b6__ep_residual"]["ep_mode"] == "residual"
    assert by_name["b6__ep_residual"]["ep_mix_residual"] == 1.0
    assert by_name["b7__ep_mix50"]["ep_mode"] == "mix"
    assert by_name["b7__ep_mix50"]["ep_mix_raw"] == 0.5
    assert by_name["b7__ep_mix50"]["ep_mix_residual"] == 0.5
    assert by_name["b7__ep_mix50"]["cash_quality_weight"] == 0.0
    assert by_name["b7__ep_mix50_cq_w0p10"]["cash_quality_weight"] == 0.10
