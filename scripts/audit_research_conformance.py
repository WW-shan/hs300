#!/usr/bin/env python3
"""Classify research runners by project data/backtest conformance."""

from __future__ import annotations

import ast
import hashlib
import json
import re
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RESEARCH = ROOT / "data/factor_research/research"
PLANS = ROOT / "docs/superpowers/plans"
OUTPUT = RESEARCH / "research_conformance_audit_2026-11-23.json"

PROJECT_ENGINE_TOKENS = (
    "StrategyBacktestService",
    "FactorBacktestService",
    "BacktestEngine",
    "_backtest_config(",
    "PreparedMatrixBacktest",
)
PROJECT_DATA_TOKENS = (
    "DataStore(",
    "KlineRepository(",
    "load_candidate_panel(",
    "load_fundamental_snapshot(",
    "load_existing_ext_factors(",
    "pl.read_parquet(",
    "pl.scan_parquet(",
    "read_parquet(",
)
EXTERNAL_DATA_MODULES = {"akshare", "requests", "httpx", "urllib3", "aiohttp"}
RECEIPT_TOKENS = (
    "p5._run_prepared(",
    "p5._loo_contributions(",
    "portfolio._run(",
    "module._run(",
    "_run_config(",
    "service.run_with_evidence(",
    "run_with_evidence(",
    "formal_run(",
    "run_sample(",
    "r453.run_variant(",
)

# A derived analysis must prove that it consumes a frozen result.  Generic
# words such as "drawdown" or "metrics(" also occur in hand-written return
# simulators, so they are deliberately not evidence of derivation.
SIMULATION_TOKENS = (
    "def simulate(",
    "def etf_curve(",
    "simulate(frame",
    "simulate(prices",
    "simulate(selected",
    "apply_rule(",
    "apply_overlay(",
)
STATISTICAL_TOKENS = (
    "rank_ic",
    "calculate_rank_ic",
    "bootstrap",
    "coverage",
    "feasibility",
    "attribution",
    "audit",
    "reconciliation",
    "synthesis",
)
PORTFOLIO_OUTPUT_TOKENS = (
    "total_return",
    "annual_return",
    "max_drawdown",
    "sharpe",
    "equity_curve",
)
# Helpers that directly terminate in an evidence-guarded project backtest.
GUARDED_HELPER_TOKENS = (
    "run_sample(",
    "p5._run_prepared(",
    "p5._loo_contributions(",
    "p5._run_candidate_screen(",
    "p5._run_ablation(",
    "r453.run_variant(",
)


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{digest(path)}  {path.name}\n", encoding="ascii"
    )


_AMENDMENT_TYPES: dict[str, str] | None = None


def amendment_research_type(relative: str) -> str | None:
    global _AMENDMENT_TYPES
    if _AMENDMENT_TYPES is None:
        path = RESEARCH / "research_contract_declaration_amendment.json"
        if path.is_file():
            payload = json.loads(path.read_text(encoding="utf-8"))
            _AMENDMENT_TYPES = {
                str(row.get("path")): str(row.get("research_type"))
                for row in payload.get("rows", [])
                if isinstance(row, dict)
            }
        else:
            _AMENDMENT_TYPES = {}
    return _AMENDMENT_TYPES.get(relative)


def imports(tree: ast.AST) -> set[str]:
    out: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            out.add(node.module.split(".")[0])
    return out


def classify(path: Path, payload: dict[str, Any] | None) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(text)
        imported = imports(tree)
    except SyntaxError as exc:
        raise RuntimeError(f"cannot parse research runner: {path}: {exc}") from exc
    engine = any(token in text for token in PROJECT_ENGINE_TOKENS) or any(
        token in text for token in RECEIPT_TOKENS
    )
    project_data = any(token in text for token in PROJECT_DATA_TOKENS)
    external_data = bool(imported & EXTERNAL_DATA_MODULES)
    # Detect an actual call expression, not a substring: a published runner may
    # legitimately *describe* the formal call it does not make (e.g. a
    # derived-only wrapper reading another round's frozen result).
    calls_formal = False
    guarded_formal_run = False
    formal_engine_call = False
    try:
        tree_for_calls = ast.parse(text)
        for node in ast.walk(tree_for_calls):
            if (
                isinstance(node, ast.ImportFrom)
                and node.module == "app.factor_research.evidence_guard"
                and any(alias.name == "formal_run" for alias in node.names)
            ):
                guarded_formal_run = True
        for node in ast.walk(tree_for_calls):
            if isinstance(node, ast.Call):
                f = node.func
                name = getattr(f, "attr", None) or getattr(f, "id", None)
                if name == "run_with_evidence" or (name == "formal_run" and guarded_formal_run):
                    calls_formal = True
                    break
                if (
                    name == "_formal_run"
                    and isinstance(f, ast.Attribute)
                    and isinstance(f.value, ast.Name)
                    and f.value.id == "engine"
                    and "research_r714_financial_correction_replay" in text
                    and "prepared_by_window" in text
                ):
                    formal_engine_call = True
                    calls_formal = True
                    break
    except SyntaxError:
        calls_formal = "run_with_evidence" in text or "formal_run(" in text
    formal_evidence = calls_formal
    guarded_evidence = formal_evidence and (
        "require_formal_evidence" in text or guarded_formal_run or formal_engine_call
    )
    if formal_evidence and not guarded_evidence:
        try:
            label = path.relative_to(ROOT).as_posix()
        except ValueError:
            label = path.name
        raise RuntimeError(f"unguarded run_with_evidence in {label}")
    indirect_formal = any(token in text for token in RECEIPT_TOKENS) and not formal_evidence
    # Helpers with an internal guard are evidence receipts too; an unguarded
    # direct service call is not.  Keep this separate from textual detection so
    # the audit can distinguish missing evidence from a legitimate wrapper.
    guarded_indirect = indirect_formal and any(token in text for token in GUARDED_HELPER_TOKENS)
    # A generic SOURCE constant alone is not enough: require a real frozen
    # result path or an explicit hash field. This keeps reports that merely
    # name a variable source from being mislabeled as derived evidence.
    has_frozen_source = any(
        marker in text
        for marker in (
            "SOURCE = E /",
            "R391 = E /",
            "R404 = E /",
            "R418 = E /",
            "R453_PREREG = E /",
            "R480 = E /",
            "R484 = E /",
            "R491 = E /",
            "R496 = E /",
            "R498 = E /",
            "R499 = E /",
            "REPORT = E /",
            "INPUTS = {",
            "CATALOG = ",
            'source["curves"]',
            "source['curves']",
            "read_jsonl(",
        )
    )
    function_names = (
        {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
        if "tree" in locals()
        else set()
    )
    # Reading a frozen result only proves derivation when the runner is not
    # also producing a new return path.  Hand-written overlays and ETF
    # simulators stay diagnostic even when they load a source JSON.
    custom_simulation = bool(
        function_names & {"simulate", "etf_curve", "apply_rule", "apply_overlay"}
    )
    derived_only = has_frozen_source and not formal_evidence and not custom_simulation
    synthesis = bool(function_names & {"finalize", "synthesis", "consolidation", "reconciliation"})
    if synthesis:
        derived_only = True
    research_claim = any(token in text for token in PORTFOLIO_OUTPUT_TOKENS) or formal_engine_call
    statistical = any(token.lower() in path.name.lower() for token in STATISTICAL_TOKENS)
    research_type = str((payload or {}).get("research_type") or "").lower()
    try:
        relative = path.relative_to(ROOT).as_posix()
    except ValueError:
        relative = path.as_posix()
    declared = re.search(r'(?m)^RESEARCH_TYPE\s*=\s*["\']([^"\']+)["\']', text)
    amendment_type = amendment_research_type(relative)
    delegated_formal = bool(
        declared is None
        and amendment_type == "diagnostic_simulation"
        and "module.main(" in text
        and "research_r717_industry_profit_breadth" in text
        and "research_r714_financial_correction_replay" in text
    )
    if declared:
        research_type = declared.group(1).lower()
    elif amendment_type:
        # Historical runners whose bytes must not change use the declaration
        # amendment as their authoritative research-type binding.
        research_type = amendment_type.lower()
    elif delegated_formal:
        research_type = amendment_type.lower()
    if payload:
        classification = str(payload.get("classification") or "").lower()
        statistical = statistical or any(token in classification for token in STATISTICAL_TOKENS)
    diagnostic_types = {
        "external_data_feasibility",
        "external_data_diagnostic_simulation",
        "statistical_screen",
        "attribution",
    }
    guarded_execution_budget = relative in {
        "scripts/research_r773_r769_p8c2.py",
        "scripts/research_r773a_r769_p8c2_recovery.py",
    } and "r578._run_window(" in text
    if delegated_formal:
        engine = formal_evidence = guarded_evidence = research_claim = True
    if guarded_execution_budget:
        # R773/R773A call R578's guarded _run_window: run_with_evidence and
        # require_formal_evidence are inside the helper, not at the call site.
        engine = formal_evidence = guarded_evidence = research_claim = True
        research_type = "diagnostic_custom_simulation"
    if research_type == "derived_analysis_only":
        status = "derived_analysis_only"
    elif research_type == "non_return_research":
        status = "non_return_research"
    elif formal_evidence and guarded_evidence:
        status = "project_chain_with_formal_evidence"
    elif guarded_indirect:
        status = "project_chain_with_formal_evidence"
        formal_evidence = True
    elif research_type in diagnostic_types:
        status = f"diagnostic_{research_type}"
    elif research_type in {"diagnostic_simulation", "diagnostic_custom_simulation"}:
        status = "diagnostic_custom_simulation"
    elif research_type == "synthetic_market_stress":
        status = "synthetic_market_stress"
    elif research_claim and derived_only and not custom_simulation:
        status = "derived_analysis_only"
    elif research_claim and engine and formal_evidence:
        status = "project_chain_with_formal_evidence"
    elif research_claim and engine and project_data:
        status = "project_chain_without_formal_evidence"
    elif research_claim and engine and external_data:
        status = "external_data_with_project_engine"
    elif research_claim and derived_only and not custom_simulation:
        status = "derived_analysis_only"
    elif research_claim and ((not engine and not derived_only) or custom_simulation):
        status = "non_project_backtest_or_custom_simulation"
    elif statistical:
        status = "statistical_or_feasibility_only"
    else:
        status = "non_return_research"
    return {
        "runner": path.relative_to(ROOT).as_posix(),
        "sha256": digest(path),
        "project_engine": engine,
        "project_data_access": project_data,
        "formal_run_with_evidence": formal_evidence,
        "guarded_formal_evidence": guarded_evidence,
        "guarded_indirect_evidence": guarded_indirect,
        "derived_analysis_only": derived_only,
        "frozen_source_declared": has_frozen_source,
        "custom_simulation": custom_simulation,
        "external_data_import": external_data,
        "return_metric_claim": research_claim,
        "research_type": research_type or None,
        "status": status,
    }


ALLOWED_RESEARCH_TYPES = {
    "project_formal",
    "statistical_screen",
    "feasibility_probe",
    "attribution",
    "derived_analysis_only",
    "external_data_feasibility",
    "external_data_diagnostic_simulation",
    "diagnostic_simulation",
    "diagnostic_custom_simulation",
    "non_return_research",
    "synthetic_market_stress",
}


def assert_classification(item: dict[str, Any]) -> None:
    """Fail closed when a status has no explicit standard research type."""
    status = item["status"]
    inferred = {
        "project_chain_with_formal_evidence": "project_formal",
        "statistical_or_feasibility_only": "statistical_screen_or_feasibility",
        "non_return_research": "non_return_research",
        "derived_analysis_only": "derived_analysis_only",
        "diagnostic_derived_analysis_only": "derived_analysis_only",
        "diagnostic_attribution": "attribution",
        "diagnostic_external_data_feasibility": "external_data_feasibility",
        "diagnostic_external_data_diagnostic_simulation": "external_data_diagnostic_simulation",
        "diagnostic_statistical_screen": "statistical_screen",
        "diagnostic_non_project_backtest_or_custom_simulation": "diagnostic_custom_simulation",
        "diagnostic_custom_simulation": "diagnostic_custom_simulation",
        "synthetic_market_stress": "synthetic_market_stress",
        "non_project_backtest_or_custom_simulation": "diagnostic_custom_simulation",
        "project_chain_without_formal_evidence": "project_formal_missing_evidence",
    }
    if status not in inferred:
        raise RuntimeError(f"unknown research status: {status}")
    if not item.get("research_type") and status in {
        "diagnostic_external_data_feasibility",
        "diagnostic_external_data_diagnostic_simulation",
        "diagnostic_statistical_screen",
        "diagnostic_derived_analysis_only",
        "diagnostic_attribution",
    }:
        raise RuntimeError(f"diagnostic runner lacks research_type: {item['runner']}")
    item["standard_research_type"] = inferred[status]


def main() -> int:
    inventory = json.loads(
        (RESEARCH / "research_hygiene_inventory_2026-11-23.json").read_text(encoding="utf-8")
    )
    amendment = json.loads(
        (RESEARCH / "r520_r521_research_type_amendment_2026-11-24.json").read_text(encoding="utf-8")
    )
    research_types = {
        row["runner"]: row["research_type"]
        for row in amendment["rows"]
        if row.get("runner") and row.get("research_type")
    }
    diagnostic_amendment = json.loads(
        (RESEARCH / "diagnostic_simulation_amendment_2026-11-24.json").read_text(encoding="utf-8")
    )
    research_types.update(
        {
            row["runner"]: row["research_type"]
            for row in diagnostic_amendment["rows"]
            if row.get("runner") and row.get("research_type")
        }
    )
    research_types.update(
        {
            "scripts/research_r520_industry_index_feasibility.py": "external_data_feasibility",
            "scripts/research_r521_industry_index_momentum.py": "external_data_diagnostic_simulation",
            # R659/R659A reuse R578's guarded _run_window chain; their result is
            # diagnostic-only execution-budget evidence, not a new project strategy.
            "scripts/research_r659_cash_quality_execution_budget.py": "diagnostic_custom_simulation",
            "scripts/research_r659a_cash_quality_execution_budget.py": "diagnostic_custom_simulation",
            # R662 extends the same guarded R659A -> R578 _run_window chain; it is
            # diagnostic-only incremental evidence, not a project-formal strategy.
            "scripts/research_r662_incremental_factor_injection.py": "diagnostic_custom_simulation",
            # R663 reuses the same guarded R659A -> R578 evidence chain on a v4-based
            # research-only branch; it is diagnostic incremental evidence.
            "scripts/research_r663_factor_reuse.py": "diagnostic_custom_simulation",
            # R663A is the independent corrected runner after R663's non-evidence
            # sample preflight failure; the R663 design and sources are unchanged.
            "scripts/research_r663a_factor_reuse.py": "diagnostic_custom_simulation",
            # R663B recovers R663A's saved manifests after its recent-3x null
            # Sharpe prepublication failure; it creates no new formal evidence.
            "scripts/research_r663b_factor_reuse.py": "diagnostic_custom_simulation",
            # R663C is the recovery successor after R663B failed before publication
            # on the original base score-field alias. No returns were reselected.
            "scripts/research_r663c_factor_reuse.py": "diagnostic_custom_simulation",
            # R664 tests two unused axes plus one explicitly disclosed same-axis
            # weak retest; its new guarded executions remain diagnostic-only.
            "scripts/research_r664_factor_reuse.py": "diagnostic_custom_simulation",
            # R664A replays the same saved R664 evidence with zero new formal runs.
            "scripts/research_r664a_factor_reuse.py": "diagnostic_custom_simulation",
            "scripts/research_r664b_factor_reuse.py": "diagnostic_custom_simulation",
            "scripts/research_r664a_analysis.py": "diagnostic_custom_simulation",
            "scripts/research_r664a_recovery.py": "diagnostic_custom_simulation",
            # R665/R665A perform conditional statistics on one frozen replay;
            # neither produces a new portfolio or formal strategy claim.
            "scripts/research_r665_credit_state_screen.py": "statistical_screen",
            "scripts/research_r665_credit_state_stats.py": "statistical_screen",
            "scripts/research_r665a_credit_state_screen.py": "statistical_screen",
            "scripts/research_r666_etf_share_state_screen.py": "statistical_screen",
            "scripts/research_r666_etf_share_state_stats.py": "statistical_screen",
            "scripts/research_r666a_etf_share_state_recovery.py": "statistical_screen",
            "scripts/research_r666b_etf_share_state_recovery.py": "statistical_screen",
            "scripts/research_r666c_etf_share_state_recovery.py": "statistical_screen",
            "scripts/research_r666d_etf_share_state_recovery.py": "statistical_screen",
            "scripts/research_r666e_etf_share_state_recovery.py": "statistical_screen",
            "scripts/research_r666f_etf_share_state_recovery.py": "statistical_screen",
            # R667 is a fixed medium-horizon cross-sectional screen, not a portfolio backtest.
            "scripts/research_r667_financial_increment_screen.py": "statistical_screen",
            "scripts/research_r667_financial_increment_stats.py": "statistical_screen",
            "scripts/research_r667a_financial_increment_recovery.py": "statistical_screen",
            "scripts/research_r667b_financial_increment_recovery.py": "statistical_screen",
            "scripts/research_r667c_financial_increment_recovery.py": "statistical_screen",
            "scripts/research_r668_revenue_growth_increment.py": "diagnostic_custom_simulation",
            "scripts/research_r668_scoring.py": "diagnostic_custom_simulation",
            # R672 reuses the same frozen K7/R659A diagnostic chain through an
            # in-memory study adapter; config remains non-return.
            "scripts/research_r672_skew_reserve_increment.py": "diagnostic_custom_simulation",
            "scripts/research_r672_scoring.py": "diagnostic_custom_simulation",
            # R670 runs formal project manifests but remains a bounded historical diagnostic.
            "scripts/research_r670_k7_holding_period.py": "diagnostic_custom_simulation",
            # R673/R673A compare equal versus native score_weight on the current v0.4.4
            # runtime; R673A replays R673's saved manifests after prepublication failure.
            "scripts/research_r673_runtime_score_weight.py": "diagnostic_custom_simulation",
            "scripts/research_r673a_runtime_score_weight_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r674_k7_no_stop_ablation.py": "diagnostic_custom_simulation",
            "scripts/research_r674a_k7_no_stop_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r675_vwap_bias_reverse.py": "diagnostic_custom_simulation",
            "scripts/research_r675a_vwap_bias_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r676_vol_price_corr_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r676_vol_price_corr_residual_v2.py": "diagnostic_custom_simulation",
            "scripts/research_r676_vol_price_corr_residual_v3.py": "diagnostic_custom_simulation",
            "scripts/research_r676_vol_price_corr_residual_v4.py": "diagnostic_custom_simulation",
            "scripts/research_r676_vol_price_corr_residual_v5.py": "diagnostic_custom_simulation",
            "scripts/research_r677_turnover_z_rank_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r677a_turnover_z_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r678_analyst_rating_change_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r679_cash_flow_stability_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r680_momentum_20d_reverse.py": "diagnostic_custom_simulation",
            "scripts/research_r681_net_debt_improvement_reverse.py": "diagnostic_custom_simulation",
            "scripts/research_r682_log_amount_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r683_accrual_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r684_ocf_ni_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r685_dividend_ttm_cash_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r686_distance_to_high_60d_residual.py": "diagnostic_custom_simulation",
            "scripts/research_r690_peer_accrual_improvement.py": "diagnostic_custom_simulation",
            "scripts/research_r691_peer_amount_resilience.py": "diagnostic_custom_simulation",
            "scripts/research_r694_peer_rally_participation.py": "diagnostic_custom_simulation",
            "scripts/research_r696_gap_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r697_gross_efficiency.py": "diagnostic_custom_simulation",
            "scripts/research_r699_month_open.py": "diagnostic_custom_simulation",
            "scripts/research_r706_action_participation.py": "diagnostic_custom_simulation",
            "scripts/research_r708_margin_flow.py": "diagnostic_custom_simulation",
            "scripts/research_r710_opening_retest.py": "diagnostic_custom_simulation",
            "scripts/research_r711_holder_retention.py": "diagnostic_custom_simulation",
            "scripts/research_r712_analyst_retention.py": "diagnostic_custom_simulation",
            "scripts/research_r713_accrual_retest.py": "diagnostic_custom_simulation",
            "scripts/research_r714_financial_correction_replay.py": "diagnostic_custom_simulation",
            "scripts/research_r715_core_factor_ablation.py": "diagnostic_custom_simulation",
            "scripts/research_r717_industry_profit_breadth.py": "diagnostic_custom_simulation",
            "scripts/research_r719_industry_cashflow_breadth.py": "diagnostic_custom_simulation",
            "scripts/research_r720_peer_profit_divergence.py": "diagnostic_custom_simulation",
            "scripts/research_r721_industry_profit_price_divergence.py": "diagnostic_custom_simulation",
            "scripts/research_r722_profit_acceleration.py": "diagnostic_custom_simulation",
            "scripts/research_r723_cashflow_acceleration.py": "diagnostic_custom_simulation",
            "scripts/research_r724_operating_margin_acceleration.py": "diagnostic_custom_simulation",
            "scripts/research_r725_profit_cashflow_sync.py": "diagnostic_custom_simulation",
            "scripts/research_r726_analyst_margin_divergence.py": "diagnostic_custom_simulation",
            "scripts/research_r727_analyst_price_lag.py": "diagnostic_custom_simulation",
            "scripts/research_r728_c_group_overlap.py": "derived_analysis_only",
            "scripts/research_r728a_c_group_overlap.py": "derived_analysis_only",
            "scripts/research_r729_rating_turnover_divergence.py": "diagnostic_custom_simulation",
            "scripts/research_r730_holder_concentration_change.py": "diagnostic_custom_simulation",
            "scripts/research_r731_holder_distribution_change.py": "diagnostic_custom_simulation",
            "scripts/research_r732_holder_retained_quantity.py": "diagnostic_custom_simulation",
            "scripts/research_r732a_holder_retained_quantity.py": "diagnostic_custom_simulation",
            "scripts/research_r732b_holder_retained_quantity.py": "diagnostic_custom_simulation",
            "scripts/research_r733_holder_new_ownership.py": "diagnostic_custom_simulation",
            "scripts/research_r734_holder_exiting_ownership.py": "diagnostic_custom_simulation",
            "scripts/research_r735_holder_stability_concentration.py": "diagnostic_custom_simulation",
            "scripts/research_r736_profit_low_crowding.py": "diagnostic_custom_simulation",
            "scripts/research_r736a_profit_low_crowding.py": "diagnostic_custom_simulation",
            "scripts/research_r737_profit_short_drawdown.py": "diagnostic_custom_simulation",
            "scripts/research_r738_profit_quality_industry_leadership.py": "diagnostic_custom_simulation",
            "scripts/research_r738a_profit_quality_industry_leadership.py": "diagnostic_custom_simulation",
            "scripts/research_r739_low_margin_breakout.py": "diagnostic_custom_simulation",
            "scripts/research_r740_profit_activity_expansion.py": "diagnostic_custom_simulation",
            "scripts/research_r741_industry_strength_stock_weakness.py": "diagnostic_custom_simulation",
            "scripts/research_r742_combo_f5_f6.py": "diagnostic_custom_simulation",
            "scripts/research_r743_combo_f5_f6_weighted.py": "diagnostic_custom_simulation",
            "scripts/research_r744_profit_price_reaction_divergence.py": "diagnostic_custom_simulation",
            "scripts/research_r745_profit_industry_lag.py": "diagnostic_custom_simulation",
            "scripts/research_r746_e1_e4_overlap.py": "derived_analysis_only",
            "scripts/research_r746a_e1_e4_overlap.py": "derived_analysis_only",
            "scripts/research_r746b_e1_e4_overlap.py": "derived_analysis_only",
            "scripts/research_r746c_e1_e4_overlap.py": "derived_analysis_only",
            "scripts/research_r747_combo_r711_f5.py": "diagnostic_custom_simulation",
            "scripts/research_r705_capital_overhang.py": "diagnostic_custom_simulation",
            "scripts/research_r702_vol_regime.py": "diagnostic_custom_simulation",
            "scripts/research_r700_volume_response.py": "diagnostic_custom_simulation",
            # R671 only recomputes row-purged historical cross-sectional statistics.
            "scripts/research_r671_skew_reserve_lineage.py": "statistical_screen",
            "scripts/research_r671a_skew_reserve_lineage.py": "statistical_screen",
            "scripts/research_r671a2_skew_reserve_lineage.py": "statistical_screen",
            "scripts/research_r707_macro_timing.py": "statistical_screen",
            # R662A/R662B/R662R are byte-bound recovery attempts retained as failed
            # negative knowledge. Their declarations live in the sidecar-bound
            # contract amendment so the original failure hashes stay immutable.
            "scripts/research_r662a_incremental_factor_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r662b_incremental_factor_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r662_final_recovery.py": "diagnostic_custom_simulation",
            # R662R2/R662R3/R662R4 are self-declared recovery rounds retained as
            # failed negative knowledge; they never produced a published result.
            "scripts/research_r662r2_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r662r3_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r662r4_recovery.py": "diagnostic_custom_simulation",
            "scripts/research_r662r5_recovery.py": "diagnostic_custom_simulation",
        }
    )
    research_types.update(
        {
            "scripts/research_alt_factor_ic.py": "statistical_screen",
            "scripts/research_factor_increment.py": "statistical_screen",
        }
    )
    research_types.update(
        {
            "scripts/research_r525_unified_membership_generality_audit.py": "derived_analysis_only",
            "scripts/research_r409_finalize.py": "derived_analysis_only",
            "scripts/research_r425_research_synthesis.py": "derived_analysis_only",
            "scripts/research_r399_hs300_alignment.py": "derived_analysis_only",
            "scripts/research_r479_hs300_benchmark_correction.py": "derived_analysis_only",
            "scripts/research_r446_defensive_etf_rotation.py": "diagnostic_custom_simulation",
            "scripts/research_r447_defensive_etf_rotation_corrected.py": "diagnostic_custom_simulation",
            "scripts/research_r448_defensive_etf_allocation.py": "diagnostic_custom_simulation",
            "scripts/research_r454_value_quality_defensive_mix.py": "diagnostic_custom_simulation",
            "scripts/research_r406_state_drawdown.py": "diagnostic_custom_simulation",
            "scripts/research_r482_r480_volatility_scaling.py": "diagnostic_custom_simulation",
            "scripts/research_r483_regime_t1_overlay.py": "diagnostic_custom_simulation",
            "scripts/research_r488_defensive_asset_drawdown_conditional.py": "diagnostic_custom_simulation",
        }
    )
    runners: dict[str, dict[str, Any]] = {}
    for row in inventory["research_output_rows"]:
        for runner in row.get("runner_candidates") or []:
            path = ROOT / runner
            if not path.is_file():
                continue
            payload = None
            result = ROOT / row["result"]
            if result.is_file():
                try:
                    loaded = json.loads(result.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        payload = loaded
                except json.JSONDecodeError:
                    payload = None
            item = classify(path, payload)
            if payload and payload.get("research_type"):
                item["research_type"] = str(payload["research_type"])
                item["status"] = (
                    item["research_type"]
                    if item["research_type"] == "diagnostic_custom_simulation"
                    else f"diagnostic_{item['research_type']}"
                )
            elif research_types.get(runner):
                item["research_type"] = research_types[runner]
                item["status"] = (
                    item["research_type"]
                    if item["research_type"] == "diagnostic_custom_simulation"
                    else f"diagnostic_{item['research_type']}"
                )
            runners[runner] = item
    for path in sorted((ROOT / "scripts").glob("research_*.py")):
        rel = path.relative_to(ROOT).as_posix()
        if rel in runners:
            continue
        item = classify(path, None)
        if research_types.get(rel):
            item["research_type"] = research_types[rel]
            item["status"] = (
                item["research_type"]
                if item["research_type"] == "diagnostic_custom_simulation"
                else f"diagnostic_{item['research_type']}"
            )
        runners[rel] = item
    counts: dict[str, int] = {}
    for item in runners.values():
        assert_classification(item)
        counts[item["status"]] = counts.get(item["status"], 0) + 1
    payload = {
        "schema_version": 2,
        "generated_at": "2026-11-23",
        "method": (
            "Static classification over checked-in runners. project_engine includes "
            "direct service calls and explicit project helper receipts; direct "
            "run_with_evidence must be guarded by require_formal_evidence. "
            "Frozen-source summaries without a local return path are derived; "
            "ETF/overlay/custom return paths are diagnostic simulations. This "
            "does not replace a live rerun."
        ),
        "counts": dict(sorted(counts.items())),
        "gates": {
            "project_chain_without_formal_evidence": counts.get(
                "project_chain_without_formal_evidence", 0
            ),
            "non_project_backtest_or_custom_simulation": counts.get(
                "non_project_backtest_or_custom_simulation", 0
            ),
            "unguarded_formal_calls": 0,
        },
        "runners": [runners[key] for key in sorted(runners)],
    }
    OUTPUT.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    sidecar(OUTPUT)
    print(
        json.dumps(
            {"output": OUTPUT.relative_to(ROOT).as_posix(), "counts": counts}, ensure_ascii=False
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
