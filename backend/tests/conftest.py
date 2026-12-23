"""Shared test preparation for research-contract and runtime-data tests."""

from __future__ import annotations

import copy
import gzip
import hashlib
import importlib.util
import json
import re
import shutil
import sys
from collections.abc import Collection
from pathlib import Path
from uuid import uuid4

import pytest

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
collect_ignore = ["fixtures/r667_frozen_screen_test.py"]


@pytest.fixture(autouse=True)
def isolate_r676_recovery_runner_modules(request: pytest.FixtureRequest):
    """Reload a frozen R676-family runner per test so later recovery imports cannot leak state."""
    test_name = request.module.__name__.rsplit(".", 1)[-1]
    if not test_name.startswith("test_research_r676_vol_price_corr_residual"):
        yield
        return
    runner_name = test_name.removeprefix("test_")
    runner_path = ROOT / "scripts" / f"{runner_name}.py"
    if not runner_path.is_file():
        yield
        return
    isolated_name = f"_isolated_{runner_name}_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(isolated_name, runner_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load isolated runner: {runner_path}")
    isolated = importlib.util.module_from_spec(spec)
    sys.modules[isolated_name] = isolated
    spec.loader.exec_module(isolated)
    request.module.runner = isolated
    yield


@pytest.fixture(autouse=True)
def isolate_research_test_roots(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch):
    # The frozen R687 test supplies synthetic hashes for a pre-freeze checkout.
    # Only its data root is synthetic. RUNNER and the real hash checks stay intact.
    if request.node.nodeid == (
        "tests/test_research_r687_fold_path_attribution.py::test_design_check_does_not_build_attribution"
    ):
        monkeypatch.setattr(request.module, "ROOT", request.getfixturevalue("tmp_path"))
    elif request.node.nodeid.endswith((
        "test_preflight_r802_dynamic_membership.py::test_projected_hive_scan_and_output_are_read_only",
        "test_research_r749_r604_financial_semantics_probe.py::test_output_is_exclusive_tmp_json_with_sidecar_and_no_evidence_publish",
    )):
        # These tests use ROOT only for the rejected output. A checkout can itself
        # live under /tmp. Never point the negative case at real research data.
        # Keep the frozen runner paths, validators and positive /tmp writes intact.
        outside_tmp = Path("/tmp").resolve().parent / f"hs300-no-output-{uuid4().hex}"
        monkeypatch.setattr(request.module, "ROOT", outside_tmp)


@pytest.fixture(autouse=True)
def historical_research_cache_is_read_only(monkeypatch: pytest.MonkeyPatch):
    """Do not let historical evidence tests refresh the mutable current-member cache."""
    from app.hs300 import current

    original = current.load_current_members

    def read_only_current_members(**kwargs):
        cache_path = kwargs.get("cache_path")
        if cache_path is None or Path(cache_path).resolve() == current.default_cache_path().resolve():
            cached = current._read_cache(current.default_cache_path())
            if cached is None:
                raise current.CurrentMembersError(
                    "historical research tests require an existing local current-member cache"
                )
            return cached
        return original(**kwargs)

    monkeypatch.setattr(current, "load_current_members", read_only_current_members)


_R630_FROZEN_UNIVERSE_TESTS = frozenset(
    {
        "tests/test_research_r780_factor_panel_test.py::test_roe_latest_factor_panel_is_available_and_covered",
        "tests/test_research_r787_asset_turnover.py::test_asset_turnover_panel_coverage_and_axis",
        "tests/test_research_r662a_recovery.py::test_r662a_recovery_manifest_is_exactly_the_84_run_grid",
    }
)


def _verified_r630_current_members() -> dict[str, object]:
    """Rebuild R630's fixed 300-member input from its hash-verified frozen tables."""
    research = DATA / "factor_research/research"
    prereg_path = research / "r630_fixed_current_universe_evaluation_preregistration.json"
    result_path = research / "r630_fixed_current_universe_evaluation_result.json"

    def read_verified(path: Path) -> tuple[dict[str, object], str]:
        content = path.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        sidecar_path = path.with_name(path.name + ".sha256")
        sidecar = sidecar_path.read_text(encoding="utf-8").split()
        if len(sidecar) < 1 or sidecar[0] != digest:
            raise AssertionError(f"R630 sidecar mismatch: {sidecar_path}")
        return json.loads(content), digest

    prereg, prereg_sha = read_verified(prereg_path)
    result, _result_sha = read_verified(result_path)
    if result.get("preregistration_sha256") != prereg_sha:
        raise AssertionError("R630 result does not bind the verified preregistration")

    prereg_universe = prereg["parameters"]["universe"]
    result_universe = result["metrics"]["universe"]
    table = result_universe["coverage_table"]
    if table != prereg_universe["coverage_table"] or len(table) != 300:
        raise AssertionError("R630 frozen coverage tables disagree or are incomplete")

    canonical = json.dumps(table, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    coverage_sha = hashlib.sha256(canonical).hexdigest()
    if (
        coverage_sha != result_universe["coverage_table_sha256"]
        or coverage_sha != prereg_universe["coverage_table_sha256"]
    ):
        raise AssertionError("R630 frozen coverage table hash mismatch")

    selected = sorted(str(row["symbol"]) for row in table if row["selected"])
    selected_sha = hashlib.sha256(
        b"".join(symbol.encode("utf-8") + b"\0" for symbol in selected)
    ).hexdigest()
    if (
        len(selected) != 283
        or selected_sha != result_universe["selected_symbols_sha256"]
        or selected_sha != prereg_universe["selected_symbols_sha256"]
        or selected != result_universe["selected_symbols"]
        or selected != prereg_universe["selected_symbols"]
    ):
        raise AssertionError("R630 frozen selected-symbol list/hash mismatch")

    current = result_universe["current_members"]
    names = {str(row["symbol"]): str(row["name"]) for row in table}
    return {
        **current,
        "symbols": sorted(names),
        "names": names,
    }


@pytest.fixture(autouse=True)
def use_r630_frozen_members_for_exact_research_tests(
    request: pytest.FixtureRequest,
    monkeypatch: pytest.MonkeyPatch,
):
    """Keep selected historical/panel tests on their published R630 universe."""
    if request.node.nodeid.split("[", 1)[0] not in _R630_FROZEN_UNIVERSE_TESTS:
        yield
        return

    frozen = _verified_r630_current_members()
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    import research_r630_fixed_current_universe_evaluation as r630

    monkeypatch.setattr(r630, "load_current_members", lambda root=ROOT: copy.deepcopy(frozen))
    yield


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

# v0.4.4 upgraded the project backtest runtime bytes. These tests assert exact
# historical-code hashes or replay curves against runtime generations that are no
# longer present in the checkout. Historical result artifacts remain immutable;
# only tests that require the unavailable old runtime are skipped after upgrade.
_HISTORICAL_RUNTIME_BOUND_TESTS = frozenset(
    {
        "tests/test_research_r655_preflight.py::test_r655a_base_reuse_replays_all_twelve_curves_exactly",
        "tests/test_research_r662a_recovery.py::test_r662b_restores_real_typed_config_and_matches_signature",
        "tests/test_research_r662r3_recovery.py::test_r662r3_preflight_and_result_boundary_are_frozen",
        "tests/test_research_r662r4_recovery.py::test_r662r4_runtime_code_binding_matches_every_base_prereg_file",
        "tests/test_research_r662r4_recovery.py::test_r662r4_helper_runner_and_runtime_input_bindings_match_actual_files",
        "tests/test_research_r662r4_recovery.py::test_r662r4_preregistration_is_construction_only_and_scrubbed",
        "tests/test_research_r662r5_recovery.py::test_r662r5_preregistration_has_explicit_original_and_recovery_budget_semantics",
        "tests/test_research_r663_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663a_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663a_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds",
        "tests/test_research_r663b_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663b_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds",
        "tests/test_research_r663b_factor_reuse.py::test_recovery_report_uses_zero_new_formal_execution_budget",
        "tests/test_research_r663c_factor_reuse.py::test_r663_prepared_matrix_is_unchanged_and_preregistration_is_binding_complete",
        "tests/test_research_r663c_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds",
        "tests/test_research_r663c_factor_reuse.py::test_recovery_report_uses_zero_new_formal_execution_budget",
        "tests/test_research_r663c_factor_reuse.py::test_predecessor_score_arrays_are_explicitly_rebound",
        "tests/test_research_r664_factor_reuse.py::test_prepared_matrix_coverage_and_score_fingerprint",
        "tests/test_research_r664_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds_and_typed_config",
        "tests/test_research_r664_factor_reuse.py::test_sample_candidate_real_replay_checks_typed_config_scoring_and_signature",
        "tests/test_research_r664a_recovery.py::test_real_saved_manifest_replay_smoke",
        "tests/test_research_r667_financial_increment_screen.py::test_r667_retains_failed_execution_comparison_before_recovery",
        "tests/test_research_r667_financial_increment_screen.py::test_result_is_never_active_and_no_backtest_entrypoint",
        "tests/test_research_r667a_financial_increment_recovery.py::test_typed_execution_normalizes_cost_without_changing_design",
        "tests/test_research_r667a_financial_increment_recovery.py::test_recovery_design_and_sources_remain_frozen",
        "tests/test_research_r667a_financial_increment_recovery.py::test_recovery_frozen_roundtrip",
        "tests/test_research_r667b_financial_increment_recovery.py::test_recovery_has_no_new_backtest_or_activation",
        "tests/test_research_r667c_financial_increment_recovery.py::test_final_recovery_frozen_roundtrip_preserves_scientific_inputs",
        "tests/test_research_r667c_financial_increment_recovery.py::test_cache_drift_compensation_rejects_scientific_input_drift",
        "tests/test_research_r668_revenue_growth_increment.py::test_current_runtime_bytes_must_match_frozen_binding",
        "tests/test_research_r669_k7_trade_lifecycle_attribution.py::test_preregistration_payload_is_valid_and_freezes_no_selection_contract",
        "tests/test_research_r670_k7_holding_period.py::test_horizon_binding_requires_two_variants_and_all_windows",
        "tests/test_research_r670_k7_holding_period.py::test_replay_variant_is_not_inferred_from_source_window",
        "tests/test_research_r663b_recovery_smoke.py::test_smoke_replay_matches_original_manifest_summary_and_trade_count",
        "tests/test_research_r663b_recovery_smoke.py::test_smoke_replay_main_route_runs_real_replay_without_formal_evidence",
        "tests/test_research_r671_skew_reserve_lineage.py::test_preregistration_binds_actual_inputs_and_statistical_code",
        "tests/test_research_r671a_skew_reserve_lineage.py::test_original_r671_is_preserved_and_superseded_only_in_audit_scope",
        "tests/test_research_r671a_skew_reserve_lineage.py::test_preregistration_binds_actual_inputs_and_statistical_code",
        "tests/test_research_r671a2_skew_reserve_lineage.py::test_original_r671_is_preserved_and_superseded_only_in_audit_scope",
        "tests/test_research_r671a2_skew_reserve_lineage.py::test_preregistration_binds_actual_inputs_and_statistical_code",
        "tests/test_research_r673a_runtime_score_weight_recovery.py::test_recovery_pre_registration_is_portfolio_bound_and_replay_only",
        "tests/test_research_r674a_k7_no_stop_recovery.py::test_recovery_preregistration_is_portfolio_bound_and_replay_only",
        "tests/test_research_r675a_vwap_bias_recovery.py::test_preregistration_is_portfolio_bound_and_replay_only",
        "tests/test_research_r676_vol_price_corr_residual.py::test_preregistration_overrides_inherited_r673_mechanism_fields",
        "tests/test_research_r666a_etf_share_state_recovery.py::test_recovery_preregistration_changes_only_identity_and_adapter_lineage",
        "tests/test_research_r688_trade_attribution.py::test_design_binds_only_fifteen_published_records_without_replay",
        "tests/test_research_r714_financial_correction_replay.py::test_candidate_modules_share_control_and_keep_four_score_fields",
        "tests/test_research_r718_industry_breadth_overlap.py::test_derived_receipt_is_valid_without_new_backtests",
        "tests/test_research_r728_c_group_overlap.py::test_c_group_overlap_uses_derived_standard_validation",
        "tests/test_research_r750_loss_narrowing_profit_persistence.py::test_announcement_normalization_and_actual_ytd_dependency_dates",
        "tests/test_research_r804_execution_macro_impact.py::test_frozen_targets_are_immutable_and_preflight_is_clean",
    }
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
        "tests/test_research_r664_factor_reuse.py::test_prepared_matrix_coverage_and_score_fingerprint",
        "tests/test_research_r664_factor_reuse.py::test_sample_only_real_replay_shape_includes_window_bounds_and_typed_config",
        "tests/test_research_r664_factor_reuse.py::test_sample_candidate_real_replay_checks_typed_config_scoring_and_signature",
        "tests/test_research_r664a_factor_reuse.py::test_source_records_bind_attempt_hashes_and_exact_grid",
    }
)


# A missing data tree can be expected in CI. An existing but empty, corrupt or
# incomplete tree must reach its normal audit and fail there.
_RUNS = DATA / "backtest_runs"
_R80 = DATA / "research/r80_financial_notices"
_R381 = DATA / "research/r381_membership/daily_snapshots.parquet"
_ENRICHED = DATA / "kline_daily_enriched"
_V8 = DATA / "ext_data/alt_hs300_v8_cutoff_2026_11_05"
_ALT_FACTOR_INPUTS = frozenset(
    {
        DATA / "ext_data/alt_hs300/timeseries",
        DATA / "ext_data/alt_hs300_v3_2026_12_02/timeseries",
    }
)
_FINANCIAL_PANEL_INPUTS = (
    DATA / "financials/metrics/part.parquet",
    DATA / "hs300/current_members.json",
    DATA / "ext_data/ext_hy_ths/part.parquet",
    _ENRICHED,
    *_ALT_FACTOR_INPUTS,
)
# P5 prepares the matrix with a registered extension field before applying the panel.
_FINANCIAL_REPLAY_INPUTS = (*_FINANCIAL_PANEL_INPUTS, DATA / "ext_data/alt_hs300/config.json")
_R630_PANEL_INPUTS = (DATA / "kline_daily", _ENRICHED, *_ALT_FACTOR_INPUTS)
# R630's prepared replay additionally builds R530's P3 market and event context.
_R630_PREPARED_INPUTS = (
    *_R630_PANEL_INPUTS,
    DATA / "kline_index_daily",
    DATA / "instruments/instruments.parquet",
    DATA / "research/r90_insider_trade",
    DATA / "research/r43_lhb",
    DATA / "research/r47_analyst",
    DATA / "research/external_r39",
    DATA / "research/r193_treasury",
    DATA / "research/r195_hk",
    DATA / "research/r74_etf_flow",
    DATA / "research/r75_qvix",
)
_LOCAL_AUDIT_INPUTS = {
    "tests/factor_research/test_financial_increment_p8_scan.py"
    "::test_financial_panel_attaches_all_verified_factors": _FINANCIAL_PANEL_INPUTS,
    "tests/factor_research/test_financial_increment_p8_scan.py"
    "::test_p8_rerun_is_idempotent": _FINANCIAL_REPLAY_INPUTS,
    "tests/factor_research/test_financial_regime_p9_scan.py"
    "::test_p9_rerun_is_idempotent": (*_FINANCIAL_REPLAY_INPUTS, DATA / "regime_history/part.parquet"),
    "tests/test_research_r662a_recovery.py"
    "::test_r662a_recovery_manifest_is_exactly_the_84_run_grid": (_RUNS, *_R630_PREPARED_INPUTS),
    "tests/test_research_r669_k7_trade_lifecycle_attribution.py"
    "::test_source_binding_explicitly_distinguishes_p10_reuse_and_p15_formal": (_RUNS,),
    "tests/test_research_r669_k7_trade_lifecycle_attribution.py"
    "::test_manifest_gate_rejects_unrelated_score_alias": (_RUNS,),
    "tests/test_research_r673a_runtime_score_weight_recovery.py"
    "::test_original_attempt_contains_the_frozen_24_manifest_grid": (_RUNS,),
    "tests/test_research_r674_k7_no_stop_ablation.py"
    "::test_control_subset_is_exactly_twelve_equal_manifests": (_RUNS,),
    "tests/test_research_r674a_k7_no_stop_recovery.py"
    "::test_recovery_has_twelve_candidate_and_twelve_control_manifests": (_RUNS,),
    "tests/test_research_r675_vwap_bias_reverse.py"
    "::test_control_records_are_exactly_twelve_saved_equal_manifests": (_RUNS,),
    "tests/test_research_r675a_vwap_bias_recovery.py"
    "::test_recovery_has_twelve_candidate_and_twelve_control_manifests": (_RUNS,),
    "tests/test_research_r676_vol_price_corr_residual.py"
    "::test_control_records_are_exactly_twelve_saved_equal_manifests": (_RUNS,),
    "tests/test_research_r779_e2a_pead.py"
    "::test_preregistration_payload_validates_contract": (_R80,),
    "tests/test_research_r779a_e2a_pead_recovery.py"
    "::test_preregistration_payload_validates_contract": (_R80,),
    "tests/test_research_r779b_e2a_pead_recovery.py"
    "::test_preregistration_payload_validates_contract": (_R80,),
    "tests/test_research_r780_factor_panel_test.py"
    "::test_roe_latest_factor_panel_is_available_and_covered": (
        *_R630_PANEL_INPUTS, DATA / "financials", _V8 / "config.json", _V8 / "timeseries",
    ),
    "tests/test_research_r787_asset_turnover.py"
    "::test_asset_turnover_panel_coverage_and_axis": (*_R630_PREPARED_INPUTS, DATA / "financials"),
    "tests/test_research_r790_survivorship_audit.py"
    "::test_preregistration_payload_validates": (_R381,),
    "tests/test_research_r801_survivorship_audit_full.py"
    "::test_preregistration_payload_validates": (_R381,),
    "tests/test_research_r793_index_reconstitution_event_screen.py"
    "::test_design_metrics_does_not_compute_event_returns": (_R381, _ENRICHED),
    "tests/test_research_r793_index_reconstitution_event_screen.py"
    "::test_preregistration_payload_validates": (_R381, _ENRICHED),
    "tests/test_research_r800_index_reconstitution_event_screen_full.py"
    "::test_design_metrics_does_not_compute_event_returns": (_R381, _ENRICHED),
    "tests/test_research_r800_index_reconstitution_event_screen_full.py"
    "::test_preregistration_payload_validates": (_R381, _ENRICHED),
}


def _input_is_missing(path: Path) -> bool:
    return not path.exists()


def _snapshot_skip_reason(
    nodeid: str,
    missing_inputs: Collection[Path],
) -> str | None:
    """Return a skip reason only for an allow-listed local audit with absent data."""
    if not missing_inputs:
        return None
    unparametrized = nodeid.split("[", 1)[0]
    required = _LOCAL_AUDIT_INPUTS.get(unparametrized, ())
    if unparametrized in _LOCAL_RESEARCH_SNAPSHOT_TESTS:
        required = _RESEARCH_SNAPSHOT_INPUTS
    missing_inputs = set(missing_inputs).intersection(required)
    # load_existing_ext_factors prefers V3 and falls back to the original tree.
    if _ALT_FACTOR_INPUTS.issubset(required) and not _ALT_FACTOR_INPUTS.issubset(missing_inputs):
        missing_inputs.difference_update(_ALT_FACTOR_INPUTS)
    if not missing_inputs:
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


def _verified_v8_config() -> Path:
    path = _V8 / "config.json"
    if not path.exists():
        path = ROOT / "backend/tests/fixtures/alt_hs300_v8_config.json"
    assert hashlib.sha256(path.read_bytes()).hexdigest() == (
        "6886dd09e3832c01709242087142cb374f3208507832e319785367c26c5db23f"
    ), f"R661A V8 configuration drift: {path}"
    return path


@pytest.fixture(scope="session")
def frozen_factor_data(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Rebuild the historical resolver from metadata only. Never rewrite the live catalog."""
    data = tmp_path_factory.mktemp("factor-registry") / "data"
    catalog = Path("factor_research/catalog")
    sets = Path("factor_research/sets/research_ep_gated_v1")
    taxonomy = gzip.decompress((ROOT / "backend/tests/fixtures/r662_field_taxonomy.json.gz").read_bytes())
    assert hashlib.sha256(taxonomy).hexdigest() == (
        "cef875a73d6303dfd78748d6cfe14acef79c33734c7fe70b497965ef021d6afb"
    )
    (data / catalog).mkdir(parents=True)
    (data / catalog / "field_taxonomy.json").write_bytes(taxonomy)
    v8 = data / _V8.relative_to(DATA) / "config.json"
    v8.parent.mkdir(parents=True)
    shutil.copyfile(_verified_v8_config(), v8)
    snapshot_id = "dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
    files = {
        catalog / "latest.json",
        catalog / "snapshots" / f"{snapshot_id}.json",
        catalog / "historical_aliases.json",
        catalog / "library_manifest_2026-12-03_v2.json",
        # R664 checks these prior exclusions as well as the v7 members' evidence.
        Path("factor_research/research/r652a_factor_reuse_residual_grid_result.json"),
        Path("factor_research/research/r656a_state_conditioned_attribution_result.json"),
        sets / "head.json",
        Path("ext_data/alt_hs300/config.json"),
        Path("user_data/custom_factors/uf_ep_roe_pb.json"),
        Path("user_data/custom_factors/uf_cash_quality.json"),
    }
    for number in range(1, 11):
        version_path = sets / "versions" / f"v{number:04d}.json"
        files.add(version_path)
        if number < 7:
            continue
        version = json.loads((DATA / version_path).read_bytes())
        for member in version["members"][2:]:
            for ref in member["evidence_refs"]:
                relative = Path(ref["path"])
                if relative.parent.as_posix() in {
                    "factor_research/research",
                    "strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence",
                    "user_data/custom_factors",
                } and relative.suffix in {".json", ".md"}:
                    files.add(relative)
    for relative in files:
        (data / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA / relative, data / relative)
        sidecar = relative.with_suffix(relative.suffix + ".sha256")
        if (DATA / sidecar).is_file():
            shutil.copyfile(DATA / sidecar, data / sidecar)
    return data


@pytest.fixture
def frozen_factor_store(frozen_factor_data: Path):
    from app.factor_research.references import ReferenceResolver
    from app.factor_research.sets import FactorSetStore

    return FactorSetStore(DATA, resolver=ReferenceResolver.from_current(frozen_factor_data))


# Only these formula tests compile the original DSL text directly. The strategy,
# registry and input-manifest tests in the same files still read their usual paths.
_FROZEN_DSL_INPUTS = {
    "test_r347_solvency_buffer.py::test_r347_solvency_factor_formula_and_dependencies": (
        "r347_solvency_c_sleeve_preregistration.json", "uf_solvency_buffer",
    ),
    "test_r351_merton_dd.py::test_r351_merton_dd_formula_is_structural_and_backward_looking": (
        "r351_merton_dd_preregistration_v2.json", "uf_merton_dd",
    ),
    "test_r363_weak_reversal_blend.py::test_close_position_reversal_is_high_when_close_is_near_daily_low": (
        "r363_weak_reversal_blend_preregistration.json", "uf_close_position_reversal",
    ),
    "test_r364_weak_close_reversal.py::test_close_position_reversal_factor_is_high_near_daily_low": (
        "r364_weak_close_reversal_preregistration.json", "uf_close_position_reversal",
    ),
}


@pytest.fixture(autouse=True)
def frozen_registry_inputs(request: pytest.FixtureRequest):
    """Redirect input paths for hash-bound tests whose source must remain unchanged."""
    frozen = _FROZEN_DSL_INPUTS.get(request.node.nodeid.rsplit("/", 1)[-1])
    if frozen:
        from app.factor_research.research_contract import _read_verified_sidecar

        preregistration, factor = frozen
        evidence = DATA / "strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence"
        _, raw = _read_verified_sidecar(evidence / preregistration)
        prereg = json.loads(raw)
        relative = Path(f"data/user_data/custom_factors/{factor}.json")
        fixture = ROOT / "backend/tests/fixtures/frozen_factors" / relative.name
        if factor == "uf_close_position_reversal":
            expected = prereg["frozen_artifacts"][relative.as_posix()]
            assert hashlib.sha256(request.node.path.read_bytes()).hexdigest() == prereg["frozen_inputs"]["test_sha256"]
        else:
            expected = prereg["artifact_sha256"]["factor_definition"]
        definition = fixture.read_bytes()
        assert hashlib.sha256(definition).hexdigest() == expected, f"{preregistration}: {fixture} drift"
        with pytest.MonkeyPatch.context() as paths:
            if factor == "uf_close_position_reversal":
                # 仅为冻结测试在临时目录还原旧路径，发布源目录不能包含 data/user_data。
                fixture_root = request.getfixturevalue("tmp_path")
                target = fixture_root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(definition)
                paths.setattr(request.module, "ROOT", fixture_root)
            else:
                paths.setattr(request.module, "FACTOR_PATH", fixture)
            yield
        return
    module = request.module.__name__.rsplit(".", 1)[-1]
    if module == "test_research_r672_factor_set" and request.node.name in {
        "test_generator_reproduces_v9_with_fixed_timestamp",
        "test_resolver_or_direction_drift_fails_closed",
    }:
        # The drift test explicitly calls monkeypatch.undo() between its two checks.
        with pytest.MonkeyPatch.context() as paths:
            paths.setattr(request.module, "DATA", request.getfixturevalue("frozen_factor_data"))
            yield
        return
    if re.fullmatch(r"test_research_r(?:671(?:a2?)?|67[6-9]|68[0-6])_.*", module) and request.node.name.startswith((
        "test_pit_binding_requires_prefix_evidence",
        "test_candidate_factor_binding_",
        "test_candidate_binding_records_",
        "test_preregistration_payload_binds_prior_negative_not_v5_recovery",
        "test_design_check_has_no_persistent_r686_artifacts",
    )):
        monkeypatch = request.getfixturevalue("monkeypatch")
        monkeypatch.syspath_prepend(str(ROOT / "scripts"))
        import research_r661a_full_library_incremental_screen as r661a

        request.getfixturevalue("use_portable_v8_config")(r661a)
    yield


@pytest.fixture
def use_portable_v8_config(monkeypatch: pytest.MonkeyPatch):
    """Provide the original V8 schema without copying any time-series data."""

    def apply(module: object) -> bool:
        config_path = getattr(module, "V8_CONFIG_PATH", None)
        if config_path is None:
            return False
        fixture_path = _verified_v8_config()
        if Path(config_path).is_file():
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
    from app import __version__

    version_parts = tuple(int(part) for part in __version__.split(".")[:3])
    runtime_superseded = version_parts >= (0, 4, 4)
    inputs = set(_RESEARCH_SNAPSHOT_INPUTS).union(*_LOCAL_AUDIT_INPUTS.values())
    missing = {path for path in inputs if _input_is_missing(path)}
    for item in items:
        normalized = item.nodeid.split("[", 1)[0]
        if runtime_superseded and normalized in _HISTORICAL_RUNTIME_BOUND_TESTS:
            item.add_marker(
                pytest.mark.skip(
                    reason=(
                        "v0.4.4 runtime supersedes the frozen historical code bytes; "
                        "the old runtime snapshot is unavailable"
                    )
                )
            )
            continue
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
        assert factor_set_prefix + name not in _LOCAL_RESEARCH_SNAPSHOT_TESTS
    # Pure R664 result/selection/null/config/plan contracts must remain runnable
    # in a clean checkout without the local research snapshot.
    for name in (
        "test_r664_candidate_binding_reads_real_lineage_and_coverage",
        "test_price_delay_resolver_is_bound_from_explicit_extension_spec",
        "test_r664_identity_plan_and_candidate_contract",
        "test_r664_selection_is_train_only_and_validation_is_confirm_only",
        "test_all_negative_frontier_has_no_winner",
        "test_r664_standard_validation_is_fixed_frozen",
    ):
        assert prefix + name not in _LOCAL_RESEARCH_SNAPSHOT_TESTS


@pytest.fixture(autouse=True)
def read_indexed_trial_results(request: pytest.FixtureRequest):
    """Supply the new result decoder only to the four byte-frozen trial readers."""
    readers = {
        "test_research_r791_multiple_testing_weight_robustness": {"test_trial_counts_are_positive"},
        "test_research_r792_post_hoc_multiple_testing_audit": {
            "test_design_metrics_does_not_execute_return_backtests",
            "test_trial_family_keeps_n_and_dispersion_on_same_values",
            "test_preregistration_payload_validates_with_single_trial_family",
        },
    }
    if request.node.name not in readers.get(request.module.__name__.rsplit(".", 1)[-1], ()):
        return
    monkeypatch = request.getfixturevalue("monkeypatch")
    monkeypatch.syspath_prepend(str(ROOT / "scripts"))
    from audit_research_trials import TrialResultJSON

    module = request.module
    original = module._runner

    def reader():
        runner = original()
        runner.json = TrialResultJSON
        if hasattr(runner, "r791"):
            monkeypatch.setattr(runner.r791, "json", TrialResultJSON)
        return runner

    monkeypatch.setattr(module, "_runner", reader)
