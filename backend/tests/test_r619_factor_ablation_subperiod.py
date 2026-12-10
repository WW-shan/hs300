"""Tests for the R619 leave-one-factor-out and subperiod robustness runner."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r619_factor_ablation_subperiod.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "research_r619_factor_ablation_subperiod", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULE = _module()


def test_identity_and_contract_declarations() -> None:
    assert MODULE.RESEARCH_ID == "R619"
    assert MODULE.RESEARCH_TYPE == "diagnostic_simulation"
    assert MODULE.RESEARCH_PREREGISTRATION.endswith(
        "r619_factor_ablation_subperiod_preregistration.json"
    )
    assert MODULE.RUNNER == "scripts/research_r619_factor_ablation_subperiod.py"


def test_variant_set_is_frozen_13_plus_baseline() -> None:
    pairs = MODULE._load_base_pairs(ROOT)
    variants = MODULE.variant_definitions(pairs, ROOT)
    assert len(variants) == 14
    assert variants[0]["variant_id"] == "full_baseline"
    assert variants[0]["pair_count"] == 73
    assert variants[0]["remaining_factor_count"] == 13
    leave_one = [row for row in variants if row["kind"] == "leave_one_factor_out"]
    assert len(leave_one) == 13
    assert len({row["removed_factors"][0] for row in leave_one}) == 13
    assert all(row["remaining_factor_count"] == 12 for row in leave_one)


def test_each_leave_one_variant_excludes_only_its_factor() -> None:
    pairs = MODULE._load_base_pairs(ROOT)
    variants = MODULE.variant_definitions(pairs, ROOT)
    counts = MODULE.factor_pair_counts(pairs)
    for variant in variants:
        variant_pairs = MODULE._variant_pairs(pairs, variant)
        assert len(variant_pairs) == variant["pair_count"]
        if variant["kind"] == "leave_one_factor_out":
            factor = variant["removed_factors"][0]
            assert all(row["factor_id"] != factor for row in variant_pairs)
            assert variant["pair_count"] == 73 - counts[factor]
            assert len({row["factor_id"] for row in variant_pairs}) == 12


def test_subperiod_partition_is_contiguous_and_complete() -> None:
    assert MODULE._subperiod_partition_ok()
    names = list(MODULE.SUBPERIODS)
    assert names == ["2022H2", "2023", "2024", "2025", "2026YTD"]
    assert MODULE.SUBPERIODS[names[0]][0] == MODULE.WINDOWS["train"][0]
    assert MODULE.SUBPERIODS[names[-1]][1] == MODULE.WINDOWS["recent"][1]


def test_baseline_variant_panel_matches_r578_exactly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify R619's full-baseline wrapper preserves R578 output exactly."""
    r578 = MODULE._load_module("research_r578_macro_gated_portfolio")
    pairs = [
        {
            "factor_id": factor,
            "macro_id": f"macro_{factor}",
            "direction": "high_state_better",
        }
        for factor, count in MODULE.EXPECTED_FACTOR_PAIR_COUNTS.items()
        for _ in range(count)
    ]
    variants = MODULE.variant_definitions(pairs, ROOT)
    day = date(2024, 1, 2)
    symbols = [f"S{index:03d}" for index in range(30)]
    candidate = pl.DataFrame({"symbol": symbols, "date": [day] * len(symbols)})
    factors = candidate.with_columns(
        [
            pl.Series(factor, list(range(len(symbols))), dtype=pl.Float64)
            for factor in sorted(r578.FACTOR_DIRECTIONS)
        ]
    )
    fake_r576 = SimpleNamespace(
        state_frame=lambda *args, **kwargs: pl.DataFrame({"date": [day], "_high": [1]})
    )
    original_load_module = r578._load_module

    monkeypatch.setattr(r578, "load_confirmed_pairs", lambda root=ROOT: pairs)
    monkeypatch.setattr(r578, "_load_membership", lambda root: candidate)
    monkeypatch.setattr(r578, "_load_price_panel", lambda root, membership: candidate)
    monkeypatch.setattr(r578, "_load_factor_frame", lambda root: factors)
    monkeypatch.setattr(r578, "_load_macro_frame", lambda root: pl.DataFrame({"date": [day]}))
    monkeypatch.setattr(
        r578,
        "_load_module",
        lambda name: fake_r576
        if name == "research_r576_macro_conditional_ic"
        else original_load_module(name),
    )

    reference, _candidates, _coverage = r578.build_score_panel(ROOT)
    baseline, _variant_candidates, _variant_coverage = MODULE.build_variant_panel(
        ROOT, pairs, variants[0]
    )
    check = MODULE.compare_score_panels(reference, baseline)
    assert check["pass"] is True
    assert check["max_abs_score_diff"] == 0.0
    assert check["max_abs_core_score_diff"] == 0.0
    assert check["active_factor_count_equal"] is True


def test_subperiod_stability_classification() -> None:
    stable = {
        "2022H2": {"excess_hs300_annual": 0.10, "excess_hs300_total": 0.08},
        "2023": {"excess_hs300_annual": 0.05, "excess_hs300_total": 0.05},
        "2024": {"excess_hs300_annual": 0.04, "excess_hs300_total": 0.04},
        "2025": {"excess_hs300_annual": -0.01, "excess_hs300_total": -0.01},
        "2026YTD": {"excess_hs300_annual": 0.03, "excess_hs300_total": 0.03},
    }
    concentrated = {
        "2022H2": {"excess_hs300_annual": 0.20, "excess_hs300_total": 0.18},
        "2023": {"excess_hs300_annual": 0.02, "excess_hs300_total": 0.02},
        "2024": {"excess_hs300_annual": -0.01, "excess_hs300_total": -0.01},
        "2025": {"excess_hs300_annual": -0.02, "excess_hs300_total": -0.02},
        "2026YTD": {"excess_hs300_annual": 0.01, "excess_hs300_total": 0.01},
    }
    assert MODULE._subperiod_stability(stable)["classification"] == "stable"
    assert MODULE._subperiod_stability(concentrated)["classification"] == "concentrated"
