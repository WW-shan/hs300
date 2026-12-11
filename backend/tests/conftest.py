"""Shared test preparation for research-contract and runtime-data tests."""

from __future__ import annotations

import copy
import json
from collections.abc import Collection
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
collect_ignore = ["fixtures/r667_frozen_screen_test.py"]


@pytest.fixture(autouse=True)
def historical_research_cache_is_read_only(monkeypatch: pytest.MonkeyPatch):
    """Do not let historical evidence tests refresh the mutable current-member cache."""
    from app.hs300 import current

    original = current.load_current_members

    def read_only_current_members(**kwargs):
        if kwargs.get("cache_path") is None and not kwargs.get("refresh", False):
            cached = current._read_cache(current.default_cache_path())
            if cached is None:
                raise current.CurrentMembersError(
                    "historical research tests require an existing local current-member cache"
                )
            return cached
        return original(**kwargs)

    monkeypatch.setattr(current, "load_current_members", read_only_current_members)


# These tests compare fingerprints/manifests or reconstruct values from the
# complete local research snapshot. The snapshot is intentionally too large
# for git (raw daily bars, alternative-data partitions and prior research
# caches), so a clean CI checkout must skip only these exact integration
# checks instead of failing on absent fixtures. Keep committed result-contract
# tests out of this list even when they live in the same module.
_RESEARCH_SNAPSHOT_INPUTS = (
    DATA / "kline_daily",
    DATA / "kline_daily_enriched",
    DATA / "backtest_runs",
    DATA / "research/r40_engine_data/kline_daily_enriched",
    DATA / "ext_data/alt_hs300/timeseries",
    DATA / "ext_data/alt_hs300_v4_2026_12_04/timeseries",
    DATA / "ext_data/alt_hs300_v8_cutoff_2026_11_05/config.json",
    DATA / "ext_data/ext_auction_scan/timeseries",
    DATA / "ext_data/ext_hy_ths/part.parquet",
    DATA / "research/macro/shibor.parquet",
    DATA / "research/macro/money_supply.parquet",
    DATA / "regime_history/part.parquet",
    DATA / "research/r78_daily_membership/daily_snapshots.parquet",
    DATA / "research/r157_membership/monthly_snapshots.parquet",
    DATA / "instruments/instruments.parquet",
    DATA / "research/r331_defensive_assets",
    DATA / "research/r344_cache",
    DATA / "research/r359_v2_cache",
)

_LOCAL_RESEARCH_SNAPSHOT_TESTS = frozenset(
    {
        "tests/test_r360_industry_fade.py::test_preflight_and_backtest_share_frozen_r360_inputs",
        "tests/test_r362_weak_regime_intraday_5d.py::test_r362_preflight_and_backtest_share_the_frozen_contract",
        "tests/test_r363_weak_reversal_blend.py::test_r363_preflight_and_backtest_share_frozen_input_manifest",
        "tests/test_r364_weak_close_reversal.py::test_r364_preflight_and_runner_share_frozen_manifest",
        "tests/test_r365_weak_reversal_20d.py::test_r365_preflight_and_backtest_share_the_frozen_manifest",
        "tests/test_r366_neutralization.py::test_r366_manifest_hashes_the_inputs_and_rejects_r362_control_substitution",
        "tests/test_r367_neutralization.py::test_r367_preflight_and_runner_use_the_same_frozen_manifest",
        "tests/test_r368_capacity.py::test_r368_manifest_and_runner_preflight_agree",
        "tests/test_r370_monte_carlo_parameter_audit.py::test_audit_reconstructs_r360_and_separates_tested_from_untested_parameters",
        "tests/factor_research/test_automation_p6_scan.py::test_p6_rerun_does_not_change_outputs_or_ledger",
        "tests/test_alt_factor_monthly_diff_direction.py::test_stored_field_equals_trailing_backward_difference",
        "tests/test_alt_factor_monthly_diff_direction.py::test_stored_field_is_not_negated_forward_difference",
        "tests/test_alt_factor_monthly_diff_direction.py::test_builder_live_function_returns_trailing_difference",
        "tests/test_alt_factor_monthly_diff_direction.py::test_level_fields_remain_asof_backward",
        "tests/test_alt_factor_monthly_diff_direction.py::test_shibor_3m_chg_20d_remains_backward",
        "tests/test_alt_factor_monthly_diff_direction.py::test_ext_versions_agree_on_common_non_null_dates",
        "tests/test_kline_partition_quarantine.py::test_polluted_partitions_really_exist_on_disk",
        "tests/test_kline_partition_quarantine.py::test_daily_and_enriched_partition_sets_are_identical",
        "tests/test_kline_partition_quarantine.py::test_invariant_violations_is_empty",
        "tests/test_kline_partition_quarantine.py::test_post_cutoff_quarantine_has_audit_sidecar",
        "tests/test_r578_macro_gated_portfolio.py::test_build_score_panel_recent_active_count_is_published_value",
        "tests/test_r578_macro_gated_portfolio.py::test_build_score_panel_null_vote_semantics_match_declared_support_fraction",
        "tests/test_r620e_regime_conditional_attribution.py::test_source_contract_and_manifest_reconciliation",
        "tests/test_r620e_regime_conditional_attribution.py::test_derived_tables_are_complete",
        "tests/test_r620e_regime_conditional_attribution.py::test_index_paths_recompute_from_official_local_series",
        "tests/test_research_r655_preflight.py::test_r653a_base_manifest_records_are_twelve_and_hash_valid",
        "tests/test_research_r655_preflight.py::test_r655a_base_reuse_replays_all_twelve_curves_exactly",
        "tests/test_research_r656_attribution.py::test_collects_exactly_thirty_six_r655g_orphan_manifests",
        "tests/test_research_r656_attribution.py::test_attribution_never_promotes_state_variants",
        "tests/test_research_r657_k6_cash_quality.py::test_base_and_slot_e_reuse_hashes_match_published_artifacts",
        "tests/test_research_r658_high_return_attribution.py::test_source_binding_reads_and_verifies_exactly_six_r657a_runs",
        "tests/test_research_r659_cash_quality_execution_budget.py::test_source_binding_verifies_twelve_r657a_reuse_records",
        "tests/test_research_r660_execution_budget_attribution.py::test_source_binding_uses_published_r659a_result_only",
        "tests/test_research_r660_execution_budget_attribution.py::test_attribution_reports_core_p15_vs_p10_deltas",
        "tests/test_research_r661_full_library_incremental_screen.py::test_runtime_dependency_detection_finds_exactly_seven_local_gaps",
        "tests/test_research_r661_full_library_incremental_screen.py::test_source_hashes_are_nonempty_and_prereg_points_to_current_runner",
        "tests/test_research_r661a_full_library_incremental_screen.py::test_limit_up_counts_are_computable_and_only_auction_scan_is_missing",
        "tests/test_research_r662a_recovery.py::test_r662a_recovery_manifest_is_exactly_the_84_run_grid",
        "tests/test_research_r662a_recovery.py::test_r662b_restores_real_typed_config_and_matches_signature",
        "tests/test_research_r662r3_recovery.py::test_r662r3_preflight_and_result_boundary_are_frozen",
        "tests/test_research_r663_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663_factor_reuse.py::test_r663_manifest_gate_binds_requested_window_and_real_cost_profile",
        "tests/test_research_r663a_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663a_factor_reuse.py::test_r663_manifest_gate_binds_requested_window_and_real_cost_profile",
        "tests/test_research_r663a_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds",
        "tests/test_research_r663b_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663b_factor_reuse.py::test_r663_manifest_gate_binds_requested_window_and_real_cost_profile",
        "tests/test_research_r663b_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds",
        "tests/test_research_r663b_factor_reuse.py::test_recovery_binding_requires_84_formal_12_base_and_zero_new_runs",
        "tests/test_research_r663b_factor_reuse.py::test_replay_requires_prepared_signature_without_running_result",
        "tests/test_research_r663b_factor_reuse.py::test_replay_result_error_fails_closed_without_creating_evidence",
        "tests/test_research_r663b_factor_reuse.py::test_recovery_report_uses_zero_new_formal_execution_budget",
        "tests/test_research_r663b_factor_reuse.py::test_frozen_predecessor_preregistration_paths_remain_immutable",
        "tests/test_research_r663c_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663c_factor_reuse.py::test_r663_manifest_gate_binds_requested_window_and_real_cost_profile",
        "tests/test_research_r663c_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds",
        "tests/test_research_r663c_factor_reuse.py::test_recovery_binding_requires_84_formal_12_base_and_zero_new_runs",
        "tests/test_research_r663c_factor_reuse.py::test_replay_requires_prepared_signature_without_running_result",
        "tests/test_research_r663c_factor_reuse.py::test_replay_result_error_fails_closed_without_creating_evidence",
        "tests/test_research_r663c_factor_reuse.py::test_recovery_report_uses_zero_new_formal_execution_budget",
        "tests/test_research_r663c_factor_reuse.py::test_predecessor_score_arrays_are_explicitly_rebound",
        "tests/test_research_r663c_factor_reuse.py::test_frozen_predecessor_preregistration_paths_remain_immutable",
        "tests/test_research_r663c_factor_reuse.py::test_base_replay_uses_source_alias_config_and_source_key",
        "tests/test_research_r664_factor_reuse.py::test_r664_candidate_binding_reads_real_lineage_and_coverage",
        "tests/test_research_r664_factor_reuse.py::test_price_delay_resolver_is_bound_from_explicit_extension_spec",
        "tests/test_research_r664_factor_reuse.py::test_prepared_matrix_coverage_and_score_fingerprint",
        "tests/test_research_r664_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds_and_typed_config",
        "tests/test_research_r664_factor_reuse.py::test_sample_candidate_real_replay_checks_typed_config_scoring_and_signature",
        "tests/test_research_r664_factor_set.py::test_independent_resolver_bindings_agree_for_all_three_candidates",
        "tests/test_research_r664_factor_set.py::test_build_version_accepts_factor_research_child_root",
        "tests/test_research_r664_factor_set.py::test_generator_reproduces_v7_with_bound_audit",
        "tests/test_research_r664_factor_set.py::test_generator_builds_identical_versions_for_fixed_timestamp",
        "tests/test_research_r664a_factor_reuse.py::test_source_records_bind_attempt_hashes_and_exact_grid",
    }
)


def _input_is_missing(path: Path) -> bool:
    if not path.exists():
        return True
    if path.is_dir():
        return not any(path.iterdir())
    return False


def _snapshot_skip_reason(
    nodeid: str,
    missing_inputs: Collection[Path],
) -> str | None:
    """Return a skip reason only for an allow-listed local audit with absent data."""
    if not missing_inputs:
        return None
    unparametrized = nodeid.split("[", 1)[0]
    if unparametrized not in _LOCAL_RESEARCH_SNAPSHOT_TESTS:
        return None
    relative = ", ".join(path.relative_to(ROOT).as_posix() for path in sorted(missing_inputs)[:3])
    suffix = "..." if len(missing_inputs) > 3 else ""
    return f"完整研究快照不在当前检出中，跳过本机证据审计: {relative}{suffix}"


@pytest.fixture
def use_committed_recovery_manifests(monkeypatch: pytest.MonkeyPatch):
    """Patch only the local manifest scan with the real records frozen in a prereg."""

    def apply(module: object, preregistration: str) -> list[dict]:
        path = ROOT / preregistration
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload["parameters"]["recovery_binding"]["manifest_records"]
        assert len(records) == 84
        target = getattr(module, "recovery", module)
        monkeypatch.setattr(
            target,
            "recovery_manifest_records",
            lambda root=None: copy.deepcopy(records),
        )
        return records

    return apply


@pytest.fixture
def use_portable_v8_config(monkeypatch: pytest.MonkeyPatch):
    """Use the tracked minimal v8 config only when the local research tree is absent."""
    fixture_path = ROOT / "backend/tests/fixtures/alt_hs300_v8_config.json"

    def apply(module: object) -> bool:
        config_path = getattr(module, "V8_CONFIG_PATH", None)
        if config_path is None or Path(config_path).is_file():
            return False
        monkeypatch.setattr(module, "V8_CONFIG_PATH", fixture_path)
        if hasattr(module, "_specs_cache"):
            monkeypatch.setattr(module, "_specs_cache", None)
        if hasattr(module, "_availability_cache"):
            monkeypatch.setattr(module, "_availability_cache", None)
        return True

    return apply


@pytest.fixture(scope="session", autouse=True)
def seed_default_runtime_signals() -> None:
    """Mirror application startup for tests that resolve built-in signal IDs."""
    from app.strategy.custom_signals import seed_if_empty

    seed_if_empty(DATA)


def pytest_collection_modifyitems(
    config: pytest.Config,
    items: list[pytest.Item],
) -> None:
    del config
    missing = {path for path in _RESEARCH_SNAPSHOT_INPUTS if _input_is_missing(path)}
    if not missing:
        return
    for item in items:
        reason = _snapshot_skip_reason(item.nodeid, missing)
        if reason is not None:
            item.add_marker(pytest.mark.skip(reason=reason))


def test_r663b_local_manifest_audits_are_precisely_snapshot_scoped() -> None:
    expected = {
        "test_recovery_binding_requires_84_formal_12_base_and_zero_new_runs",
        "test_replay_requires_prepared_signature_without_running_result",
        "test_replay_result_error_fails_closed_without_creating_evidence",
        "test_recovery_report_uses_zero_new_formal_execution_budget",
        "test_frozen_predecessor_preregistration_paths_remain_immutable",
    }
    prefix = "tests/test_research_r663b_factor_reuse.py::"
    assert {prefix + name for name in expected} <= _LOCAL_RESEARCH_SNAPSHOT_TESTS


def test_r664_local_research_audits_are_precisely_snapshot_scoped() -> None:
    expected = {
        "test_r664_candidate_binding_reads_real_lineage_and_coverage",
        "test_price_delay_resolver_is_bound_from_explicit_extension_spec",
        "test_prepared_matrix_coverage_and_score_fingerprint",
        "test_sample_only_real_replay_shape_includes_window_bounds_and_typed_config",
        "test_sample_candidate_real_replay_checks_typed_config_scoring_and_signature",
    }
    prefix = "tests/test_research_r664_factor_reuse.py::"
    assert {prefix + name for name in expected} <= _LOCAL_RESEARCH_SNAPSHOT_TESTS
    factor_set_prefix = "tests/test_research_r664_factor_set.py::"
    for name in (
        "test_independent_resolver_bindings_agree_for_all_three_candidates",
        "test_build_version_accepts_factor_research_child_root",
        "test_generator_reproduces_v7_with_bound_audit",
        "test_generator_builds_identical_versions_for_fixed_timestamp",
    ):
        assert factor_set_prefix + name in _LOCAL_RESEARCH_SNAPSHOT_TESTS
    # Pure R664 result/selection/null/config/plan contracts must remain runnable
    # in a clean checkout without the local research snapshot.
    for name in (
        "test_r664_identity_plan_and_candidate_contract",
        "test_r664_selection_is_train_only_and_validation_is_confirm_only",
        "test_all_negative_frontier_has_no_winner",
        "test_r664_standard_validation_is_fixed_frozen",
    ):
        assert prefix + name not in _LOCAL_RESEARCH_SNAPSHOT_TESTS
