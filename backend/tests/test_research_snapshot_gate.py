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


def test_missing_snapshot_is_scoped_to_the_required_local_input() -> None:
    gate = _load_conftest()
    manifest = "tests/test_research_r673a_runtime_score_weight_recovery.py::test_original_attempt_contains_the_frozen_24_manifest_grid"
    candidate = "tests/test_research_r676_vol_price_corr_residual.py::test_candidate_factor_binding_preserves_r661a_state_candidate_lineage"
    membership = "tests/test_research_r790_survivorship_audit.py::test_preregistration_payload_validates"
    pead = "tests/test_research_r779_e2a_pead.py::test_preregistration_payload_validates_contract"
    runs = ROOT / "data/backtest_runs"
    r381 = ROOT / "data/research/r381_membership/daily_snapshots.parquet"
    notices = ROOT / "data/research/r80_financial_notices"
    for node, path in [(manifest, runs), (membership, r381), (pead, notices)]:
        assert gate._snapshot_skip_reason(node, set()) is None
        assert gate._snapshot_skip_reason(node, {runs, r381, notices} - {path}) is None
        assert str(path.relative_to(ROOT).as_posix()) in gate._snapshot_skip_reason(node, {path})
    assert gate._snapshot_skip_reason(candidate, {runs, r381, notices}) is None


def test_asset_turnover_uses_r630_prices_without_the_r661a_v8_panel() -> None:
    gate = _load_conftest()
    turnover = "tests/test_research_r787_asset_turnover.py::test_asset_turnover_panel_coverage_and_axis"
    roe = "tests/test_research_r780_factor_panel_test.py::test_roe_latest_factor_panel_is_available_and_covered"
    missing = {ROOT / "data/ext_data/alt_hs300_v8_cutoff_2026_11_05/timeseries"}
    assert gate._snapshot_skip_reason(turnover, missing) is None
    assert gate._snapshot_skip_reason(roe, missing) is not None
    for path in ("financials", "kline_daily_enriched"):
        assert gate._snapshot_skip_reason(turnover, {ROOT / "data" / path}) is not None


def test_frozen_r630_audits_distinguish_prices_and_alternative_factor_sources() -> None:
    gate = _load_conftest()
    data = ROOT / "data"
    default = data / "ext_data/alt_hs300/timeseries"
    versioned = data / "ext_data/alt_hs300_v3_2026_12_02/timeseries"
    for node in gate._R630_FROZEN_UNIVERSE_TESTS:
        for price in ("kline_daily", "kline_daily_enriched"):
            assert gate._snapshot_skip_reason(node, {data / price}) is not None
        assert gate._snapshot_skip_reason(node, {default, versioned}) is not None
        assert gate._snapshot_skip_reason(node, {default}) is None
        assert gate._snapshot_skip_reason(node, {versioned}) is None
        assert gate._snapshot_skip_reason(node, {default, data / "kline_daily"}) is not None


def test_only_prepared_r630_audits_require_event_and_market_inputs() -> None:
    gate = _load_conftest()
    data = ROOT / "data"
    grid = (
        "tests/test_research_r662a_recovery.py"
        "::test_r662a_recovery_manifest_is_exactly_the_84_run_grid"
    )
    roe = (
        "tests/test_research_r780_factor_panel_test.py"
        "::test_roe_latest_factor_panel_is_available_and_covered"
    )
    turnover = (
        "tests/test_research_r787_asset_turnover.py"
        "::test_asset_turnover_panel_coverage_and_axis"
    )
    for path in (
        "kline_index_daily",
        "instruments/instruments.parquet",
        "research/r74_etf_flow",
        "research/external_r39",
    ):
        missing = {data / path}
        assert gate._snapshot_skip_reason(grid, missing) is not None
        assert gate._snapshot_skip_reason(turnover, missing) is not None
        assert gate._snapshot_skip_reason(roe, missing) is None
    assert gate._snapshot_skip_reason(grid, {data / "financials"}) is None
    assert gate._snapshot_skip_reason(grid, {data / "backtest_runs"}) is not None
    assert gate._snapshot_skip_reason(turnover, {data / "backtest_runs"}) is None


def test_financial_replays_require_only_their_own_local_tables() -> None:
    gate = _load_conftest()
    data = ROOT / "data"
    p8 = "tests/factor_research/test_financial_increment_p8_scan.py::"
    p9 = "tests/factor_research/test_financial_regime_p9_scan.py::"
    panel = p8 + "test_financial_panel_attaches_all_verified_factors"
    increment = p8 + "test_p8_rerun_is_idempotent"
    regime = p9 + "test_p9_rerun_is_idempotent"
    default = data / "ext_data/alt_hs300/timeseries"
    versioned = data / "ext_data/alt_hs300_v3_2026_12_02/timeseries"
    for node in (panel, increment, regime):
        for table in (
            "financials/metrics/part.parquet",
            "kline_daily_enriched",
            "ext_data/ext_hy_ths/part.parquet",
            "hs300/current_members.json",
        ):
            assert gate._snapshot_skip_reason(node, {data / table}) is not None
        assert gate._snapshot_skip_reason(node, {default, versioned}) is not None
        assert gate._snapshot_skip_reason(node, {default, data / "backtest_runs"}) is None
        assert gate._snapshot_skip_reason(node, {versioned}) is None
    missing = {data / "ext_data/alt_hs300/config.json"}
    assert gate._snapshot_skip_reason(panel, missing) is None
    assert gate._snapshot_skip_reason(increment, missing) is not None
    assert gate._snapshot_skip_reason(regime, missing) is not None
    missing = {data / "regime_history/part.parquet"}
    assert gate._snapshot_skip_reason(panel, missing) is None
    assert gate._snapshot_skip_reason(increment, missing) is None
    assert gate._snapshot_skip_reason(regime, missing) is not None
    published = p9 + "test_published_p9_result_is_canonical_and_pit_bound"
    assert gate._snapshot_skip_reason(published, {data / "kline_daily_enriched"}) is None
    # Other audits need the exact historical dataset even if V3 is available.
    strict = "tests/test_alt_factor_monthly_diff_direction.py::test_shibor_3m_chg_20d_remains_backward"
    assert gate._snapshot_skip_reason(strict, {default}) is not None


def test_local_audits_do_not_skip_malformed_or_incomplete_inputs(tmp_path: Path) -> None:
    gate = _load_conftest()
    assert not gate._input_is_missing(tmp_path)
    malformed = tmp_path / "manifest.json"
    malformed.touch()
    assert not gate._input_is_missing(malformed)
    assert not gate._input_is_missing(tmp_path)
    assert gate._input_is_missing(tmp_path / "absent")
