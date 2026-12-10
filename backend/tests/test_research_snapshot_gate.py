from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFTEST = Path(__file__).with_name("conftest.py")


def _load_conftest():
    spec = importlib.util.spec_from_file_location("research_snapshot_conftest_test", CONFTEST)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_snapshot_gate_skips_only_exact_local_audits() -> None:
    conftest = _load_conftest()
    missing = {ROOT / "data" / "research" / "macro" / "shibor.parquet"}
    local_node = (
        "tests/test_alt_factor_monthly_diff_direction.py"
        "::test_shibor_3m_chg_20d_remains_backward"
    )
    result_node = (
        "tests/test_research_r662r5_result.py"
        "::test_r662r5_result_has_96_independent_replay_run_ids"
    )
    ordinary_node = "tests/test_date_rule.py::test_parse_date"

    assert conftest._snapshot_skip_reason(local_node, missing) is not None
    assert conftest._snapshot_skip_reason(result_node, missing) is None
    assert conftest._snapshot_skip_reason(ordinary_node, missing) is None
    assert conftest._snapshot_skip_reason(local_node, set()) is None

    contract_nodes = (
        "tests/test_research_r660_execution_budget_attribution.py"
        "::test_preregistration_payload_validates_for_derived_analysis_only",
        "tests/test_research_r662a_recovery.py"
        "::test_r662a_preregistration_preserves_frozen_design",
        "tests/test_research_r662r2_recovery.py"
        "::test_r662r2_preregistration_is_construction_only_and_preserves_design",
        "tests/test_research_r662r3_recovery.py"
        "::test_r662r3_preregistration_binds_r662b_runtime_code_and_r662r2_attempt",
        "tests/test_research_r662r4_recovery.py"
        "::test_r662r4_runtime_code_binding_matches_every_base_prereg_file",
        "tests/test_research_r662r4_recovery.py"
        "::test_r662r4_helper_runner_and_runtime_input_bindings_match_actual_files",
        "tests/test_research_r662r4_recovery.py"
        "::test_r662r4_preregistration_is_construction_only_and_scrubbed",
        "tests/test_research_r662r5_recovery.py"
        "::test_r662r5_preregistration_has_explicit_original_and_recovery_budget_semantics",
    )
    local_expectation_nodes = (
        "tests/test_r578_macro_gated_portfolio.py"
        "::test_build_score_panel_null_vote_semantics_match_declared_support_fraction",
        "tests/test_kline_partition_quarantine.py"
        "::test_daily_and_enriched_partition_sets_are_identical",
        "tests/test_kline_partition_quarantine.py"
        "::test_invariant_violations_is_empty",
    )
    for node in contract_nodes:
        assert conftest._snapshot_skip_reason(node, missing) is None
    for node in local_expectation_nodes:
        assert conftest._snapshot_skip_reason(node, missing) is not None
        assert conftest._snapshot_skip_reason(node, set()) is None
