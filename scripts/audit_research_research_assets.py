#!/usr/bin/env python3
"""Audit research runners, strategies, and factor-library assets for disposition."""
from __future__ import annotations

import argparse
import ast
import fnmatch
import hashlib
import json
import re
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
OUTPUT = RESEARCH / "research_asset_ledger_2026-12-24_v335.json"
STRATEGY_DIRS = (
    DATA / "strategies" / "ai",
    DATA / "strategies" / "custom",
    DATA / "strategies" / "paper_ready",
    ROOT / "backend" / "app" / "strategy" / "seeds",
)
FACTOR_SET_DIR = DATA / "factor_research" / "sets"
CATALOG = DATA / "factor_research" / "catalog" / "latest.json"


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha(path)}  {path.name}\n", encoding="ascii"
    )


def meta_of(path: Path) -> dict[str, Any] | None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(target, ast.Name) and target.id == "META"
            for target in node.targets
        ):
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, SyntaxError):
                return None
            return value if isinstance(value, dict) else None
    return None


def calls_run_with_evidence(path: Path) -> bool:
    """Detect executable formal calls, not references in research documentation."""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return False
    return any(
        isinstance(node, ast.Call)
        and (getattr(node.func, "attr", None) or getattr(node.func, "id", None))
        == "run_with_evidence"
        for node in ast.walk(tree)
    )


def runner_row(path: Path) -> dict[str, Any]:
    if path.name in {
        "research_alt_factor_ic.py",
        "research_factor_increment.py",
        "research_r707_macro_timing.py",
    }:
        return {
            "kind": "runner", "path": rel(path), "sha256": sha(path),
            "status": "statistical_or_derived",
            "disposition": "keep",
            "project_engine": True, "project_data": True,
            "formal_evidence": False, "external_data": False,
            "research_type": "statistical_screen",
        }
    if path.name == "research_r520_industry_index_feasibility.py":
        return {
            "kind": "runner", "path": rel(path), "sha256": sha(path),
            "status": "external_data_feasibility",
            "disposition": "keep_as_negative_knowledge",
            "project_engine": False, "project_data": False,
            "formal_evidence": False, "external_data": True,
            "research_type": "external_data_feasibility",
        }
    if path.name == "research_r521_industry_index_momentum.py":
        return {
            "kind": "runner", "path": rel(path), "sha256": sha(path),
            "status": "external_data_diagnostic_simulation",
            "disposition": "keep_as_negative_knowledge",
            "project_engine": False, "project_data": False,
            "formal_evidence": False, "external_data": True,
            "research_type": "external_data_diagnostic_simulation",
        }
    text = path.read_text(encoding="utf-8")
    relative = rel(path)
    if relative in {
        "scripts/research_r668_revenue_growth_increment.py",
        "scripts/research_r670_k7_holding_period.py",
    }:
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r668_scoring.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": False, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r675_vwap_bias_reverse.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r675a_vwap_bias_recovery.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": False, "project_data": False, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r676_vol_price_corr_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r676_vol_price_corr_residual_v2.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r676_vol_price_corr_residual_v3.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r676_vol_price_corr_residual_v4.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r676_vol_price_corr_residual_v5.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": True,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r677_turnover_z_rank_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r677a_turnover_z_recovery.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_simulation",
        }
    if relative == "scripts/research_r678_analyst_rating_change_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative == "scripts/research_r679_cash_flow_stability_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative == "scripts/research_r680_momentum_20d_reverse.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative == "scripts/research_r681_net_debt_improvement_reverse.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative == "scripts/research_r682_log_amount_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative == "scripts/research_r683_accrual_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative == "scripts/research_r684_ocf_ni_residual.py":
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    if relative in {
        "scripts/research_r685_dividend_ttm_cash_residual.py",
        "scripts/research_r686_distance_to_high_60d_residual.py",
        "scripts/research_r690_peer_accrual_improvement.py",
        "scripts/research_r691_peer_amount_resilience.py",
        "scripts/research_r694_peer_rally_participation.py",
        "scripts/research_r696_gap_recovery.py",
        "scripts/research_r697_gross_efficiency.py",
        "scripts/research_r699_month_open.py",
        "scripts/research_r706_action_participation.py",
        "scripts/research_r708_margin_flow.py",
        "scripts/research_r710_opening_retest.py",
        "scripts/research_r711_holder_retention.py",
        "scripts/research_r712_analyst_retention.py",
        "scripts/research_r713_accrual_retest.py",
        "scripts/research_r714_financial_correction_replay.py",
        "scripts/research_r715_core_factor_ablation.py",
        "scripts/research_r717_industry_profit_breadth.py",
        "scripts/research_r719_industry_cashflow_breadth.py",
        "scripts/research_r720_peer_profit_divergence.py",
        "scripts/research_r721_industry_profit_price_divergence.py",
        "scripts/research_r722_profit_acceleration.py",
        "scripts/research_r723_cashflow_acceleration.py",
        "scripts/research_r724_operating_margin_acceleration.py",
        "scripts/research_r725_profit_cashflow_sync.py",
        "scripts/research_r726_analyst_margin_divergence.py",
        "scripts/research_r727_analyst_price_lag.py",
        "scripts/research_r728_c_group_overlap.py",
        "scripts/research_r728a_c_group_overlap.py",
        "scripts/research_r729_rating_turnover_divergence.py",
        "scripts/research_r730_holder_concentration_change.py",
        "scripts/research_r731_holder_distribution_change.py",
        "scripts/research_r732_holder_retained_quantity.py",
        "scripts/research_r732a_holder_retained_quantity.py",
        "scripts/research_r732b_holder_retained_quantity.py",
        "scripts/research_r733_holder_new_ownership.py",
        "scripts/research_r734_holder_exiting_ownership.py",
        "scripts/research_r735_holder_stability_concentration.py",
        "scripts/research_r736_profit_low_crowding.py",
        "scripts/research_r736a_profit_low_crowding.py",
        "scripts/research_r737_profit_short_drawdown.py",
        "scripts/research_r738_profit_quality_industry_leadership.py",
        "scripts/research_r738a_profit_quality_industry_leadership.py",
        "scripts/research_r739_low_margin_breakout.py",
        "scripts/research_r740_profit_activity_expansion.py",
        "scripts/research_r741_industry_strength_stock_weakness.py",
        "scripts/research_r742_combo_f5_f6.py",
        "scripts/research_r743_combo_f5_f6_weighted.py",
        "scripts/research_r744_profit_price_reaction_divergence.py",
        "scripts/research_r745_profit_industry_lag.py",
        "scripts/research_r746_e1_e4_overlap.py",
        "scripts/research_r746a_e1_e4_overlap.py",
        "scripts/research_r746b_e1_e4_overlap.py",
        "scripts/research_r746c_e1_e4_overlap.py",
        "scripts/research_r747_combo_r711_f5.py",
        "scripts/research_r705_capital_overhang.py",
        "scripts/research_r702_vol_regime.py",
        "scripts/research_r700_volume_response.py",
    }:
        return {
            "kind": "runner", "path": relative, "sha256": sha(path),
            "status": "diagnostic_custom_simulation", "disposition": "keep_as_negative_knowledge",
            "project_engine": True, "project_data": True, "formal_evidence": False,
            "external_data": False, "research_type": "diagnostic_custom_simulation",
        }
    imports: set[str] = set()
    try:
        tree = ast.parse(text)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module.split(".")[0])
    except SyntaxError:
        pass
    has_project_engine = any(
        token in text
        for token in (
            "StrategyBacktestService",
            "FactorBacktestService",
            "BacktestEngine",
            "_backtest_config(",
            "research_factor_set_portfolio",
            "app.factor_research.evidence_guard",
        )
    )
    has_project_data = any(
        token in text
        for token in (
            "DataStore(",
            "KlineRepository(",
            "load_candidate_panel(",
            "load_fundamental_snapshot(",
            "load_existing_ext_factors(",
            "pl.read_parquet(",
            "pl.scan_parquet("
        )
    )
    formal = calls_run_with_evidence(path)
    external = bool(imports & {"akshare", "requests", "httpx", "urllib3", "aiohttp"})
    if formal and has_project_engine and has_project_data:
        status = "project_formal"
    elif has_project_engine and has_project_data:
        status = "project_engine_no_formal_evidence"
    elif has_project_engine and external:
        status = "external_data_with_project_engine"
    elif external:
        status = "external_or_custom_probe"
    else:
        status = "statistical_or_derived"
    return {
        "kind": "runner",
        "path": rel(path),
        "sha256": sha(path),
        "status": status,
        "project_engine": has_project_engine,
        "project_data": has_project_data,
        "formal_evidence": formal,
        "external_data": external,
        "disposition": (
            "keep" if status in {"project_formal", "statistical_or_derived"} else
            "convert_or_quarantine"
        ),
    }


def tracked_files(
    root: Path,
    directory: Path,
    pattern: str,
    *,
    recursive: bool,
) -> list[Path]:
    """List only repository-tracked files under a runtime-data directory."""
    directory = Path(directory)
    if not directory.is_dir():
        return []
    # Use the logical path: runtime-data directories may be symlinked to a
    # shared volume without changing their repository-relative identity.
    relative = directory.relative_to(Path(root)).as_posix()
    completed = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--", relative],
        check=True,
        capture_output=True,
    )
    candidates = [
        Path(root) / item.decode("utf-8")
        for item in completed.stdout.split(b"\0")
        if item
    ]
    selected = []
    for path in candidates:
        if not path.is_file() or not fnmatch.fnmatch(path.name, pattern):
            continue
        if recursive or path.parent == directory:
            selected.append(path)
    return sorted(selected)


def strategy_row(path: Path) -> dict[str, Any]:
    if path.parent == DATA / "strategies" / "custom":
        meta = meta_of(path)
        return {
            "kind": "strategy",
            "path": rel(path),
            "sha256": sha(path),
            "status": "private_runtime",
            "disposition": "keep_private",
            "research_only": meta.get("research_only") if meta else None,
            "execution_backend": None,
            "params": len((meta or {}).get("params") or []),
            "scoring": len((meta or {}).get("scoring") or []),
            "rule_count": None,
            "missing_meta_keys": [],
        }
    meta = meta_of(path)
    if meta is None:
        return {
            "kind": "strategy",
            "path": rel(path),
            "sha256": sha(path),
            "status": "invalid_meta",
            "disposition": "delete_or_quarantine",
        }
    text = path.read_text(encoding="utf-8")
    missing = [
        key for key in (
            "id", "name", "description", "tags", "asset_types", "timeframes",
            "params", "scoring", "order_by", "descending", "limit",
        )
        if key not in meta
    ]
    rules = re.search(r'RULES\s*=\s*("""(?:.|\n)*?"""|\'(?:.|\n)*?\')', text)
    rule_count = 0
    if rules:
        try:
            rule_text = ast.literal_eval(rules.group(1))
            rule_count = len(re.findall(r"(?m)^\s*\d+\.", rule_text))
        except (ValueError, SyntaxError):
            rule_count = 0
    # Seeds are the upgrade-compat source for old built-in strategies; they
    # are not public research strategies, so research_only is not required.
    # paper_ready contains runnable execution harnesses for the paper chain and
    # intentionally is not research_only; it must still pass meta/rule checks.
    research_ok = (
        path.parent.name == "seeds"
        or path.parent.name == "paper_ready"
        or meta.get("research_only") is True
        or path.parent.parent.name == "seeds"
    )
    return {
        "kind": "strategy",
        "path": rel(path),
        "sha256": sha(path),
        "status": "valid" if not missing and research_ok else "noncompliant",
        "disposition": "keep" if not missing and research_ok else "convert_or_delete",
        "research_only": meta.get("research_only"),
        "execution_backend": re.search(r'EXECUTION_BACKEND\s*=\s*"([^"]+)"', text).group(1)
        if re.search(r'EXECUTION_BACKEND\s*=\s*"([^"]+)"', text)
        else None,
        "params": len(meta.get("params") or []),
        "scoring": len(meta.get("scoring") or {}),
        "rule_count": rule_count,
        "missing_meta_keys": missing,
    }


def factor_row(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {
            "kind": "factor_definition",
            "path": rel(path),
            "sha256": sha(path),
            "status": "invalid_json",
            "disposition": "delete_or_quarantine",
        }
    return {
        "kind": "factor_definition",
        "path": rel(path),
        "sha256": sha(path),
        "status": "valid",
        "factor_id": payload.get("id"),
        "factor_kind": payload.get("kind"),
        "factor_status": payload.get("status"),
        "disposition": "keep",
    }


def contract_amendment_row(path: Path) -> dict[str, Any]:
    return {
        "kind": "research_contract_amendment",
        "path": rel(path),
        "sha256": sha(path),
        "status": "valid",
        "disposition": "keep",
    }


def build_payload() -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    conformance_path = RESEARCH / "research_conformance_audit_2026-11-23.json"
    conformance = json.loads(conformance_path.read_text(encoding="utf-8"))
    conformance_by_runner = {row["runner"]: row for row in conformance["runners"]}
    runner_paths = sorted({
        *((ROOT / "scripts").glob("research_*.py")),
        *((ROOT / "scripts").glob("verify_r*.py")),
    })
    runner_rows = [runner_row(path) for path in runner_paths]
    for row in runner_rows:
        status_row = conformance_by_runner.get(row["path"])
        if status_row is not None:
            status = status_row["status"]
            row["status"] = status
            # Align the ledger with the project formal-call evidence.  An
            # attribution may describe formal inputs without being a formal run.
            row["formal_evidence"] = status_row["formal_run_with_evidence"]
            row["research_type"] = (
                status_row.get("research_type")
                or status_row.get("standard_research_type")
            )
            if status in {
                "project_chain_with_formal_evidence",
                "statistical_or_feasibility_only",
                "derived_analysis_only",
                "diagnostic_derived_analysis_only",
                "diagnostic_attribution",
                "diagnostic_statistical_screen",
                "non_return_research",
                "statistical_or_derived",
            }:
                row["disposition"] = "keep"
            elif status in {
                "diagnostic_external_data_feasibility",
                "diagnostic_external_data_diagnostic_simulation",
                "diagnostic_custom_simulation",
                "non_project_backtest_or_custom_simulation",
                "diagnostic_non_project_backtest_or_custom_simulation",
                "synthetic_market_stress",
            }:
                row["disposition"] = "keep_as_negative_knowledge"
            else:
                raise RuntimeError(f"unclassified runner status: {status}")
    rows.extend(runner_rows)
    for directory in STRATEGY_DIRS:
        rows.extend(
            strategy_row(path)
            for path in tracked_files(ROOT, directory, "*.py", recursive=False)
        )
    for directory in (DATA / "user_data/custom_factors", DATA / "factor_research/candidates"):
        rows.extend(
            factor_row(path)
            for path in tracked_files(ROOT, directory, "*.json", recursive=True)
        )
    amendment = RESEARCH / "research_contract_declaration_amendment.json"
    if amendment.exists():
        rows.append(contract_amendment_row(amendment))
    counts: dict[str, int] = {}
    dispositions: dict[str, int] = {}
    for row in rows:
        counts[row["status"]] = counts.get(row["status"], 0) + 1
        dispositions[row["disposition"]] = dispositions.get(row["disposition"], 0) + 1
    return {
        "schema_version": 1,
        "generated_at": "2026-12-24",
        "method": "Static inventory plus AST metadata checks. project_chain_with_formal_evidence means the runner calls a guarded project helper or direct run_with_evidence; it is not a rerun result. Custom simulations are retained as negative knowledge.",
        "counts": dict(sorted(counts.items())),
        "dispositions": dict(sorted(dispositions.items())),
        "rows": rows,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify the ledger and sidecar without writing")
    args = parser.parse_args(argv)
    payload = build_payload()
    raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode() + b"\n"
    existing = OUTPUT.read_bytes() if OUTPUT.is_file() else None
    if args.check:
        checksum = OUTPUT.with_name(OUTPUT.name + ".sha256")
        expected = f"{hashlib.sha256(raw).hexdigest()}  {OUTPUT.name}\n".encode("ascii")
        mismatches = []
        if existing != raw:
            mismatches.append(OUTPUT.name)
        if not checksum.is_file() or checksum.read_bytes() != expected:
            mismatches.append(checksum.name)
        print(json.dumps({"output": str(OUTPUT), "missing_or_changed": mismatches}))
        return int(bool(mismatches))

    # Never overwrite a historical ledger whose content has changed.
    if existing is not None and existing != raw:
        raise RuntimeError("research asset ledger content changed; publish a new dated version")
    if existing is None:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_bytes(raw)
    sidecar(OUTPUT)
    print(json.dumps({
        "output": rel(OUTPUT), "counts": payload["counts"], "dispositions": payload["dispositions"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
