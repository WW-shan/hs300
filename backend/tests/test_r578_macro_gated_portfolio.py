"""Tests for R578 macro-gated conditional factor portfolio runner."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date
from pathlib import Path

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "research_r578_macro_gated_portfolio", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULE = _module()


def test_research_identity_and_contract_declarations() -> None:
    assert MODULE.RESEARCH_ID == "R578"
    assert MODULE.RESEARCH_TYPE == "project_formal"
    assert MODULE.RESEARCH_PREREGISTRATION.endswith(
        "r578_macro_gated_portfolio_preregistration.json"
    )
    assert MODULE.RUNNER == "scripts/research_r578_macro_gated_portfolio.py"


def test_confirmed_pairs_are_frozen_and_complete() -> None:
    pairs = MODULE.load_confirmed_pairs(ROOT)
    assert len(pairs) == 73
    assert len({row["factor_id"] for row in pairs}) == 13
    assert len({row["macro_id"] for row in pairs}) == 18
    assert all(row["pass_pair_gate"] is True for row in pairs)
    assert all(row["direction_matches"] is True for row in pairs)


def test_factor_directions_match_catalog_contract() -> None:
    assert len(MODULE.FACTOR_DIRECTIONS) == 13
    assert MODULE.FACTOR_DIRECTIONS["ext_alt_hs300_cs_spread_60d"] == "low"
    assert all(
        direction == "high"
        for factor, direction in MODULE.FACTOR_DIRECTIONS.items()
        if factor != "ext_alt_hs300_cs_spread_60d"
    )


def test_support_fraction_counts_only_non_null_votes() -> None:
    assert (
        MODULE.support_fraction([1, 1], ["high_state_better", "high_state_better"])
        == 1.0
    )
    assert (
        MODULE.support_fraction([1, 0], ["high_state_better", "high_state_better"])
        == 0.5
    )
    assert (
        MODULE.support_fraction([0, 0], ["low_state_better", "low_state_better"])
        == 1.0
    )
    assert (
        MODULE.support_fraction([None, 1], ["high_state_better", "high_state_better"])
        == 1.0
    )
    assert (
        MODULE.support_fraction(
            [None, None], ["high_state_better", "high_state_better"]
        )
        is None
    )


def test_active_weights_majority_and_fallback() -> None:
    weights = MODULE.active_weights(
        {"a": 1.0, "b": 0.5, "c": 0.0}, minimum_active=2
    )
    assert weights == {"a": 1.0, "b": 1.0}
    fallback = MODULE.active_weights(
        {"a": 1.0, "b": 0.0, "c": 0.0}, minimum_active=2
    )
    assert fallback == {"a": 1.0, "b": 1.0, "c": 1.0}


def test_pair_hash_is_deterministic() -> None:
    pairs = MODULE.load_confirmed_pairs(ROOT)
    assert MODULE.confirmed_pair_hash(pairs) == MODULE.confirmed_pair_hash(pairs)
    assert len(MODULE.confirmed_pair_hash(pairs)) == 64


def test_scientific_design_freezes_primary_and_validation() -> None:
    design = MODULE.scientific_design()
    assert design["primary_variant"] == "conditional_equal"
    assert design["variants"]["conditional_vol14"].startswith("majority-gated")
    assert design["gates"]["full_excess_annual_min"] == 0.08
    assert design["gates"]["excess_sharpe_min"] == 0.4
    assert design["gates"]["validation_excess_noise_floor"] == -0.02
    validation = design["standard_validation"]
    assert validation["gbm"]["required"] is True
    assert validation["gbm"]["path_count"] == 100
    assert validation["parameter_mc"]["status"] == "not_applicable"


def test_score_panel_builds_directional_composite() -> None:
    panel, candidate_panel, coverage = MODULE.build_score_panel(ROOT)
    assert panel.height > 300_000
    assert candidate_panel.height > 300_000
    assert coverage["score_non_null"] > 300_000
    assert coverage["core_non_null"] > 300_000
    assert coverage["active_factor_min"] >= 1
    assert coverage["active_factor_max"] == 13
    assert "score" in panel.columns and "core_score" in panel.columns
    assert (
        panel.filter(pl.col("score").is_not_null()).height
        == coverage["score_non_null"]
    )


def test_excess_p_value_positive_for_positive_mean() -> None:
    values = [0.001] * 100 + [-0.0001] * 20
    assert MODULE._excess_p_value(values) < 0.05
    assert MODULE._excess_p_value([0.0] * 100) >= 0.5


@pytest.mark.xfail(
    reason=(
        "build_score_panel() counts null macro votes as 0 with denominator "
        "len(factor_pairs), while support_fraction() skips null states. The "
        "preregistered state_rule says 'null state is not a vote'. Measured: 17 "
        "dates have null macro states, 124 factor-days differ, 38 active flips, "
        "15 dates differ in active count; train 7.0247 and validation 3.0699 are "
        "unaffected, recent declared 4.2248 vs published 4.0969. Cannot be fixed "
        "here because the runner hash is bound by the published result."
    ),
    strict=True,
)
def test_build_score_panel_null_vote_semantics_match_declared_support_fraction() -> None:
    pairs = MODULE.load_confirmed_pairs(ROOT)
    assert len(pairs) == 73
    panel, _candidate, _coverage = MODULE.build_score_panel(ROOT)
    recent = panel.filter(
        (pl.col("date") >= date(2025, 10, 14)) & (pl.col("date") <= date(2026, 11, 5))
    )
    per_date = recent.group_by("date").agg(pl.col("active_factor_count").first())
    declared_recent_mean = 4.2248
    assert round(float(per_date["active_factor_count"].mean()), 4) == declared_recent_mean


def test_build_score_panel_recent_active_count_is_published_value() -> None:
    panel, _candidate, _coverage = MODULE.build_score_panel(ROOT)
    recent = panel.filter(
        (pl.col("date") >= date(2025, 10, 14)) & (pl.col("date") <= date(2026, 11, 5))
    )
    per_date = recent.group_by("date").agg(pl.col("active_factor_count").first())
    assert round(float(per_date["active_factor_count"].mean()), 4) == 4.0969
