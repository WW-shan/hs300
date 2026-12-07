"""Tests for the R618 leave-one-macro-out ablation runner."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r618_macro_ablation.py"


def _module():
    spec = importlib.util.spec_from_file_location(
        "research_r618_macro_ablation", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


MODULE = _module()


def test_identity_and_contract_declarations() -> None:
    assert MODULE.RESEARCH_ID == "R618"
    assert MODULE.RESEARCH_TYPE == "diagnostic_simulation"
    assert MODULE.RESEARCH_PREREGISTRATION.endswith(
        "r618_macro_ablation_preregistration.json"
    )
    assert MODULE.RUNNER == "scripts/research_r618_macro_ablation.py"


def test_variant_set_is_frozen_18_plus_2() -> None:
    pairs = MODULE._load_base_pairs(ROOT)
    variants = MODULE.variant_definitions(pairs, ROOT)
    assert len(variants) == 20
    assert variants[0]["variant_id"] == "full_baseline"
    assert variants[0]["pair_count"] == 73
    leave_one = [row for row in variants if row["kind"] == "leave_one_macro_out"]
    assert len(leave_one) == 18
    assert len({row["removed_macros"][0] for row in leave_one}) == 18
    assert leave_one[0]["pair_count"] <= 73
    both = variants[-1]
    assert both["variant_id"] == "both_ah_removed"
    assert both["kind"] == "joint_ah_removal"
    assert both["removed_macros"] == ["ah_premium_chg_1m", "ah_premium_z"]
    assert both["pair_count"] == 56


def test_each_leave_one_variant_excludes_only_its_macro() -> None:
    pairs = MODULE._load_base_pairs(ROOT)
    variants = MODULE.variant_definitions(pairs, ROOT)
    macro_counts = {
        macro: sum(row["macro_id"] == macro for row in pairs)
        for macro in {row["macro_id"] for row in pairs}
    }
    for variant in variants:
        variant_pairs = MODULE._variant_pairs(pairs, variant)
        assert len(variant_pairs) == variant["pair_count"]
        if variant["kind"] == "leave_one_macro_out":
            macro = variant["removed_macros"][0]
            assert all(row["macro_id"] != macro for row in variant_pairs)
            assert variant["pair_count"] == 73 - macro_counts[macro]
        elif variant["kind"] == "joint_ah_removal":
            assert all(row["macro_id"] not in MODULE.AH_MACROS for row in variant_pairs)


def test_ah_classification_thresholds() -> None:
    redundant = {"train": {"delta_vs_baseline": 0.0}, "validation": {"delta_vs_baseline": 0.004}, "recent": {"delta_vs_baseline": -0.004}}
    fragile = {"train": {"delta_vs_baseline": -0.03}, "validation": {"delta_vs_baseline": 0.0}, "recent": {"delta_vs_baseline": 0.0}}
    mixed = {"train": {"delta_vs_baseline": -0.01}, "validation": {"delta_vs_baseline": 0.0}, "recent": {"delta_vs_baseline": 0.0}}
    assert MODULE._ah_classification(redundant) == "redundant_under_tolerance"
    assert MODULE._ah_classification(fragile) == "materially_fragile"
    assert MODULE._ah_classification(mixed) == "mixed_non_material"
