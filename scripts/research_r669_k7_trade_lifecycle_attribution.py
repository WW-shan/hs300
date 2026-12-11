#!/usr/bin/env python3
"""R669: bounded trade-lifecycle attribution for two published K7 paths.

Exactly four deterministic, non-evidence replays are permitted. Their curve,
selected stats and trade count must match published R659A records before any
attribution is reported. No new formal run, parameter selection or promotion
is produced by this module.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import sys
import time
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.locking import FileLockUnavailableError  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)

RESEARCH_ID = "R669"
RESEARCH_TYPE = "derived_analysis_only"
RUNNER = "scripts/research_r669_k7_trade_lifecycle_attribution.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r669_k7_trade_lifecycle_attribution_preregistration.json"
)
VARIANT_ORDER = ("p10_c3", "p15_c3")
REPLAY_WINDOWS = ("full", "validation")
REPLAY_COST = "2x"
OUTER_WINDOWS = {
    "full": {"start": "2022-05-05", "end": "2026-11-05"},
    "validation": {"start": "2025-01-01", "end": "2025-10-13"},
}
DURATION_SEMANTICS = {
    "unit": "trading_days",
    "entry_counted": False,
    "entry_day_value": 0,
    "exit_day_counted": True,
    "definition": (
        "Matrix simulator hold_days: each elapsed session increments before "
        "entries, entry_date cannot exit and new positions initialize at zero; "
        "therefore an exit on the next session has duration=1. Calendar days "
        "and weekend/holiday dates are not counted; the entry session counter "
        "contribution is zero."
    ),
    "source": "packages/tivelo-backtest/src/tivelo_backtest/legacy/simulator.py",
}


def output_policy() -> dict[str, Any]:
    return {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    }


def replay_plan() -> tuple[dict[str, Any], ...]:
    return tuple(
        {
            "variant": variant,
            "window": window,
            "cost": REPLAY_COST,
            "start": OUTER_WINDOWS[window]["start"],
            "end": OUTER_WINDOWS[window]["end"],
            "max_positions": 10 if variant == "p10_c3" else 15,
            "industry_cap": 3,
        }
        for variant in VARIANT_ORDER
        for window in REPLAY_WINDOWS
    )


@cache
def _load_module(name: str) -> Any:
    path = _project_root() / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@cache
def _r658() -> Any:
    return _load_module("research_r658_high_return_attribution")


@cache
def _r659a() -> Any:
    return _load_module("research_r659a_cash_quality_execution_budget")


@cache
def _r660() -> Any:
    return _load_module("research_r660_execution_budget_attribution")


def _round(value: float, digits: int = 8) -> float:
    return round(float(value), digits)


def _paths(root: Path | None = None) -> dict[str, Path]:
    project = Path(root or _project_root())
    research = project / "data" / "factor_research" / "research"
    return {
        "root": project,
        "data": project / "data",
        "research": research,
        "prereg": project / RESEARCH_PREREGISTRATION,
        "r658_result": research / "r658_high_return_attribution_result.json",
        "r658_runner": project / "scripts" / "research_r658_high_return_attribution.py",
        "r659a_result": research / "r659a_cash_quality_execution_budget_result.json",
        "r659a_prereg": research / "r659a_cash_quality_execution_budget_preregistration.json",
        "r659a_markdown": research / "r659a_cash_quality_execution_budget_result.md",
        "r659a_runner": project / "scripts" / "research_r659a_cash_quality_execution_budget.py",
        "r660_result": research / "r660_execution_budget_attribution_result.json",
        "r660_runner": project / "scripts" / "research_r660_execution_budget_attribution.py",
    }


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    return _r658().verify_sidecar(path)


def _load_verified_result(path: Path, research_id: str) -> tuple[dict[str, Any], str]:
    digest = verify_sidecar(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("research_id") != research_id:
        raise RuntimeError(f"R669 source research id mismatch: {research_id}")
    if (payload.get("output_policy") or {}).get("active_version") is not None:
        raise RuntimeError(f"R669 source unexpectedly active: {research_id}")
    return payload, digest


def _formal_evidence(row: Mapping[str, Any]) -> dict[str, Any]:
    formal = row.get("formal_evidence") or {}
    return {
        "schema_version": formal.get("schema_version"),
        "run_id": formal.get("run_id", row.get("run_id")),
        "manifest_path": formal.get("manifest_path", row.get("manifest_path")),
        "manifest_sha256": formal.get("manifest_sha256", row.get("manifest_sha256")),
        "persistence": formal.get("persistence"),
        "lookahead": formal.get("lookahead"),
        "execution_timing": formal.get("execution_timing"),
    }


def load_source_binding(root: Path | None = None) -> dict[str, Any]:
    """Bind all four public rows, manifests and their execution parameters."""
    root = Path(root or _project_root())
    paths = _paths(root)
    r658_payload, r658_sha = _load_verified_result(paths["r658_result"], "R658")
    r659a_payload, r659a_sha = _load_verified_result(paths["r659a_result"], "R659A")
    r660_payload, r660_sha = _load_verified_result(paths["r660_result"], "R660")
    if r658_payload.get("research_type") != RESEARCH_TYPE:
        raise RuntimeError("R669 R658 is not derived analysis")
    if r659a_payload.get("research_type") != "diagnostic_simulation":
        raise RuntimeError("R669 R659A research type changed")
    if r660_payload.get("research_type") != RESEARCH_TYPE:
        raise RuntimeError("R669 R660 research type changed")

    # This separately validates R657A/R652A lineage, all twelve p10 records and
    # their prepared score bindings. p15 is never inferred from these globals.
    upstream = _r659a().source_binding(root)
    r659a_prereg = ResearchPreregistration.model_validate_json(
        paths["r659a_prereg"].read_bytes()
    )
    r659a_prereg_sha = verify_sidecar(paths["r659a_prereg"])
    if r659a_payload.get("preregistration_sha256") != r659a_prereg_sha:
        raise RuntimeError("R669 R659A result/preregistration hash mismatch")
    if r659a_prereg.runner_sha256 != r659a_payload.get("runner_sha256"):
        raise RuntimeError("R669 R659A runner lineage mismatch")
    r657a_prereg = ResearchPreregistration.model_validate_json(
        (paths["research"] / "r657a_k6_cash_quality_preregistration.json").read_bytes()
    )
    if r659a_prereg.parameters.get("reuse_binding", {}).get(
        "source_research_id"
    ) != "R657A":
        raise RuntimeError("R669 R659A source lineage changed")
    if r659a_prereg.parameters["prepared_matrix_binding"].get(
        "score_binding"
    ) != r657a_prereg.parameters["prepared_matrix_binding"].get("score_binding"):
        # R659A narrows the same frozen source scores to the selected K7 field.
        narrowed = {
            window: {upstream["score_field"]: row[upstream["score_field"]]}
            for window, row in r657a_prereg.parameters["prepared_matrix_binding"][
                "score_binding"
            ].items()
        }
        if r659a_prereg.parameters["prepared_matrix_binding"].get(
            "score_binding"
        ) != narrowed:
            raise RuntimeError("R669 R659A/R657A prepared score binding mismatch")
    if r659a_prereg.parameters["prepared_matrix_binding"].get("windows") != upstream[
        "prepared_matrix"
    ]:
        raise RuntimeError("R669 R659A prepared matrix source changed")
    manifest_rows = _r659a_payload_manifest_rows(r659a_payload)
    runs: dict[str, dict[str, Any]] = {}
    manifest_hashes: dict[str, str] = {}
    for plan in replay_plan():
        variant = plan["variant"]
        window = plan["window"]
        cost = plan["cost"]
        key = f"{variant}|{window}|{cost}"
        outer = r659a_payload["metrics"]["outer"][variant][window][cost]
        row_key = (variant, window, cost)
        if row_key not in manifest_rows:
            raise RuntimeError(f"R669 unique R659A manifest row missing: {key}")
        manifest_row = manifest_rows[row_key]
        if variant == "p10_c3":
            public = upstream["public_runs"][key]
            lineage = "R652A_slot_E_via_R657A_R659A_reuse"
        else:
            public = outer
            lineage = "R659A_formal_new"
        formal = _formal_evidence(public)
        for field in ("run_id", "manifest_path", "manifest_sha256"):
            if str(outer.get(field) or "") != str(public.get(field) or ""):
                raise RuntimeError(f"R669 public lineage mismatch: {key}.{field}")
            if str(manifest_row.get(field) or "") != str(public.get(field) or ""):
                raise RuntimeError(f"R669 manifest-list mismatch: {key}.{field}")
        if manifest_row.get("evidence_origin") != (
            "r657a_reuse_replayed" if variant == "p10_c3" else "r659a_formal_new"
        ):
            raise RuntimeError(f"R669 evidence origin changed: {key}")
        for field in ("max_positions", "industry_cap"):
            if int(manifest_row.get(field) or -1) != int(plan[field]):
                raise RuntimeError(f"R669 execution budget mismatch: {key}.{field}")
        manifest_path = paths["data"] / str(public["manifest_path"])
        if not str(public["manifest_path"]).startswith("backtest_runs/"):
            raise RuntimeError(f"R669 manifest path invalid: {key}")
        manifest_sha = sha256_file(manifest_path)
        if manifest_sha != public["manifest_sha256"]:
            raise RuntimeError(f"R669 manifest hash mismatch: {key}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != public["run_id"]:
            raise RuntimeError(f"R669 manifest run id mismatch: {key}")
        if (
            (manifest.get("persistence") or {}).get("status") != "saved"
            or (manifest.get("lookahead") or {}).get("status") != "passed"
            or (manifest.get("execution_timing") or {}).get("status") != "passed"
        ):
            raise RuntimeError(f"R669 source formal evidence failed: {key}")
        for field in ("persistence", "lookahead", "execution_timing"):
            if formal.get(field) != {"persistence": "saved"}.get(
                field, "passed"
            ):
                raise RuntimeError(f"R669 public formal status changed: {key}.{field}")
        checks = _manifest_execution_gate(manifest, plan=plan, upstream=upstream)
        curve_sha = str(public["metrics"]["comparison"]["curve_sha256"])
        if len(curve_sha) != 64:
            raise RuntimeError(f"R669 curve identity missing: {key}")
        runs[key] = {
            **public,
            **plan,
            "curve_sha256": curve_sha,
            "formal_evidence": formal,
            "execution_checks": checks,
            "evidence_lineage": lineage,
            "manifest_config": manifest["config"],
        }
        manifest_hashes[key] = manifest_sha
    if len(runs) != 4:
        raise RuntimeError("R669 source replay count changed")
    source_result_hashes = sorted({r658_sha, r659a_sha, r660_sha, *manifest_hashes.values()})
    return {
        "root": root,
        "runs": runs,
        "manifest_hashes": manifest_hashes,
        "r658_result_sha256": r658_sha,
        "r658_runner_sha256": sha256_file(paths["r658_runner"]),
        "r658_payload": r658_payload,
        "r659a_result_sha256": r659a_sha,
        "r659a_runner_sha256": sha256_file(paths["r659a_runner"]),
        "r659a_payload": r659a_payload,
        "r659a_preregistration": r659a_prereg,
        "r659a_preregistration_sha256": r659a_prereg_sha,
        "r659a_markdown_sha256": verify_sidecar(paths["r659a_markdown"]),
        "r659a_upstream": upstream,
        "r660_result_sha256": r660_sha,
        "r660_runner_sha256": sha256_file(paths["r660_runner"]),
        "r660_payload": r660_payload,
        "source_result_hashes": source_result_hashes,
        "prepared_matrix": upstream["prepared_matrix"],
        "score_binding": r659a_prereg.parameters["prepared_matrix_binding"]["score_binding"],
        "snapshot_binding": upstream["snapshot_binding"],
        "runtime_code_binding": upstream["runtime_code_binding"],
        "score_fingerprint": upstream["score_fingerprint"],
    }


def _r659a_payload_manifest_rows(payload: Mapping[str, Any]) -> dict[tuple[str, str, str], Any]:
    rows = {}
    for row in (payload.get("metrics") or {}).get("run_manifests") or []:
        key = (str(row.get("variant")), str(row.get("window")), str(row.get("cost")))
        if key in rows:
            raise RuntimeError(f"R669 duplicate R659A manifest row: {key}")
        rows[key] = row
    if len(rows) != 48:
        raise RuntimeError("R669 R659A manifest inventory changed")
    return rows


def _manifest_execution_gate(
    manifest: Mapping[str, Any], *, plan: Mapping[str, Any], upstream: Mapping[str, Any]
) -> dict[str, bool]:
    variant = str(plan["variant"])
    field = (
        "r652a_cash_quality_residual_w0p25_score"
        if variant == "p10_c3"
        else "r657_k7_cq_w0p25_source_score"
    )
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    overrides = config.get("overrides") or {}
    directions = params.get("directions") or {}
    cost = {
        "commission_pct": 0.0004,
        "fees_pct": 0.0004,
        "stamp_tax_pct": 0.0005,
        "slippage_bps": 10.0,
    }
    checks = {
        "window_start": config.get("start") == plan["start"],
        "window_end": config.get("end") == plan["end"],
        "max_positions": config.get("max_positions") == plan["max_positions"],
        "industry_cap": params.get("max_industry_positions") == 3,
        "top_rank": params.get("top_rank") == 20,
        "max_hold_days": overrides.get("max_hold_days") == 60,
        "stop_loss": overrides.get("stop_loss") == -0.12,
        "trailing_stop_none": overrides.get("trailing_stop") is None,
        "matching_open_t1": (
            config.get("matching") == "open_t+1"
            and config.get("entry_fill") == "open_t+1"
            and config.get("exit_fill") == "open_t+1"
        ),
        "max_exposure_1": config.get("max_exposure_pct") == 1.0,
        "equal_sizing": (
            config.get("position_policy") is None
            and config.get("position_policy_params") is None
        ),
        "score_direction_high": directions == {field: "high"},
        "score_weight_one": params.get("scoring") == {field: 1.0},
        "cost_2x": all(config.get(key) == value for key, value in cost.items()),
    }
    if variant == "p10_c3":
        # The alias is admitted only through R657A's exact score-digest lineage;
        # an arbitrary same-direction score name is never accepted here.
        checks["historical_score_alias_bound"] = (
            upstream["source_research_id"] == "R657A"
            and upstream["source_variant"] == "k7_cq_w0p25"
            and upstream["score_field"] == "r657_k7_cq_w0p25_source_score"
        )
    if not all(checks.values()):
        raise RuntimeError(f"R669 manifest execution gate failed: {checks}")
    return checks


def _number(value: Any, *, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"R669 {field} must be numeric")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError(f"R669 {field} must be finite")
    return result


def duration_bucket(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("R669 duration must be an integer session count")
    if value < 1:
        raise ValueError("R669 daily open_t+1 duration must be positive")
    if value <= 5:
        return "1_5"
    if value <= 20:
        return "6_20"
    if value <= 60:
        return "21_60"
    return "over_60"


def _trade_identity(trade: Mapping[str, Any]) -> tuple[Any, ...]:
    return tuple(trade.get(field) for field in ("symbol", "entry_date"))


def trade_key(trade: Mapping[str, Any]) -> str:
    identity = _trade_identity(trade)
    if not identity[0] or not identity[1]:
        raise ValueError("R669 trade key requires symbol and entry date")
    _number(trade.get("pnl_amount"), field="pnl_amount")
    encoded = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def _pnl_reconciliation(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    count = 0
    price_difference = 0.0
    missing_exit_values = 0
    for trade in trades:
        _number(trade.get("pnl_amount"), field="pnl_amount")
        entry = trade.get("entry_value")
        exit_value = trade.get("exit_value")
        if entry is None or exit_value is None:
            missing_exit_values += 1
            continue
        entry = _number(entry, field="entry_value")
        exit_value = _number(exit_value, field="exit_value")
        pnl = _number(trade.get("pnl_amount"), field="pnl_amount")
        price_difference += exit_value - entry - pnl
        count += 1
    return {
        "trade_count": len(trades),
        "entry_exit_value_observations": count,
        "missing_entry_exit_value_count": missing_exit_values,
        "price_minus_pnl_amount": _round(price_difference),
        "interpretation": (
            "pnl_amount is exit_value minus entry_value after both-side fees "
            "and slippage in the matrix path; residual here is serialization "
            "rounding, not an independently identified cost amount."
        ),
    }


def summarize_trades(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    wins: list[float] = []
    losses: list[float] = []
    durations: list[float] = []
    win_durations: list[float] = []
    loss_durations: list[float] = []
    net_pnl = 0.0
    entry_value_sum = 0.0
    missing_entry_value = 0
    for trade in trades:
        amount = _number(trade.get("pnl_amount"), field="pnl_amount")
        duration = duration_bucket(trade.get("duration"))
        value = _number(trade.get("duration"), field="duration")
        durations.append(value)
        net_pnl += amount
        if amount > 0:
            wins.append(amount)
            win_durations.append(value)
        elif amount < 0:
            losses.append(amount)
            loss_durations.append(value)
        if duration == "over_60":
            # Delayed/non-fillable exits may exceed the nominal max_hold; this
            # is retained as its own bucket rather than silently clipped.
            pass
        if trade.get("entry_value") is None:
            missing_entry_value += 1
        else:
            entry_value_sum += _number(trade["entry_value"], field="entry_value")
    gross_profit = sum(wins)
    gross_loss = sum(losses)
    avg_win = gross_profit / len(wins) if wins else None
    avg_loss = gross_loss / len(losses) if losses else None
    return {
        "trade_count": len(trades),
        "win_count": len(wins),
        "loss_count": len(losses),
        "flat_count": len(trades) - len(wins) - len(losses),
        "net_pnl": _round(net_pnl),
        "gross_profit": _round(gross_profit),
        "gross_loss": _round(gross_loss),
        "win_rate": _round(len(wins) / len(trades)) if trades else None,
        "profit_factor": _round(gross_profit / abs(gross_loss)) if gross_loss < 0 else None,
        "avg_win": _round(avg_win) if avg_win is not None else None,
        "avg_loss": _round(avg_loss) if avg_loss is not None else None,
        "avg_win_loss_ratio": (
            _round(avg_win / abs(avg_loss))
            if avg_win is not None and avg_loss is not None and avg_loss != 0
            else None
        ),
        "mean_duration": _round(sum(durations) / len(durations)) if durations else None,
        "winner_mean_duration": (
            _round(sum(win_durations) / len(win_durations)) if win_durations else None
        ),
        "loser_mean_duration": (
            _round(sum(loss_durations) / len(loss_durations)) if loss_durations else None
        ),
        "entry_value_sum": _round(entry_value_sum),
        "entry_value_observations": len(trades) - missing_entry_value,
        "entry_value_turnover_proxy": _round(entry_value_sum),
        "pnl_reconciliation": _pnl_reconciliation(trades),
    }


def _grouped_metrics(
    trades: Sequence[Mapping[str, Any]], key_function: Any
) -> dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for trade in trades:
        groups[str(key_function(trade))].append(trade)
    return {
        key: summarize_trades(groups[key])
        for key in sorted(groups)
    }


def repeated_symbol_metrics(trades: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for trade in trades:
        symbol = str(trade.get("symbol") or "")
        if not symbol:
            raise ValueError("R669 repeated-symbol trade lacks symbol")
        groups[symbol].append(trade)
    rows = []
    first: list[Mapping[str, Any]] = []
    subsequent: list[Mapping[str, Any]] = []
    for symbol, values in groups.items():
        values = sorted(values, key=lambda row: (str(row["entry_date"]), str(row["exit_date"])))
        summary = summarize_trades(values)
        rows.append({
            "symbol": symbol,
            "trade_count": summary["trade_count"],
            "net_pnl": summary["net_pnl"],
            "mean_pnl_per_trade": _round(summary["net_pnl"] / summary["trade_count"]),
            "win_rate": summary["win_rate"],
            "profit_factor": summary["profit_factor"],
        })
        first.append(values[0])
        subsequent.extend(values[1:])
    rows.sort(key=lambda row: (-float(row["net_pnl"]), str(row["symbol"])))
    return {
        "symbol_count": len(groups),
        "repeated_symbol_count": sum(len(values) > 1 for values in groups.values()),
        "repeat_trade_count": sum(len(values) for values in groups.values() if len(values) > 1),
        "subsequent_trade_count": len(subsequent),
        "rows": rows,
        "first_vs_subsequent": {
            "first": summarize_trades(first),
            "subsequent": summarize_trades(subsequent),
        },
        "limitation": "Entry-order grouping is descriptive and does not identify independent repeated alpha.",
    }


def align_trade_sets(
    p10: Sequence[Mapping[str, Any]], p15: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    p10_groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    p15_groups: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for trade in p10:
        p10_groups[trade_key(trade)].append(trade)
    for trade in p15:
        p15_groups[trade_key(trade)].append(trade)
    ambiguous_p10 = sorted(key for key, rows in p10_groups.items() if len(rows) != 1)
    ambiguous_p15 = sorted(key for key, rows in p15_groups.items() if len(rows) != 1)
    common = sorted(set(p10_groups) & set(p15_groups))
    added = sorted(set(p15_groups) - set(p10_groups))
    removed = sorted(set(p10_groups) - set(p15_groups))
    if ambiguous_p10 or ambiguous_p15:
        return {
            "status": "ambiguous",
            "ambiguity": {"p10": ambiguous_p10, "p15": ambiguous_p15},
            "p10": list(p10),
            "p15": list(p15),
            "common": [],
            "added": [],
            "removed": [],
        }
    return {
        "status": "aligned",
        "ambiguity": {"p10": [], "p15": []},
        "p10": list(p10),
        "p15": list(p15),
        "common": [(p10_groups[key][0], p15_groups[key][0]) for key in common],
        "added": [p15_groups[key][0] for key in added],
        "removed": [p10_groups[key][0] for key in removed],
    }


def added_trade_attribution(
    p10: Sequence[Mapping[str, Any]], p15: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    aligned = align_trade_sets(p10, p15)
    return _added_trade_attribution_from_aligned(aligned)


def _added_trade_attribution_from_aligned(aligned: Mapping[str, Any]) -> dict[str, Any]:
    p10 = list(aligned["p10"])
    p15 = list(aligned["p15"])
    p10_summary = summarize_trades(p10)
    p15_summary = summarize_trades(p15)
    common, added, removed = _check_aligned_trade_reconciliation(aligned)
    common_p10 = summarize_trades([pair[0] for pair in common])
    common_p15 = summarize_trades([pair[1] for pair in common])
    added = summarize_trades(added)
    removed = summarize_trades(removed)
    tolerance = 1e-6
    checks = {
        "p10_total_matches": (
            p10_summary["trade_count"] == common_p10["trade_count"] + removed["trade_count"]
            and math.isclose(
                p10_summary["net_pnl"], common_p10["net_pnl"] + removed["net_pnl"],
                rel_tol=0, abs_tol=tolerance,
            )
        ),
        "p15_total_matches": (
            p15_summary["trade_count"] == common_p15["trade_count"] + added["trade_count"]
            and math.isclose(
                p15_summary["net_pnl"], common_p15["net_pnl"] + added["net_pnl"],
                rel_tol=0, abs_tol=tolerance,
            )
        ),
    }
    checks["set_identity_matches"] = all(checks.values())
    if not checks["set_identity_matches"]:
        raise RuntimeError(f"R669 trade set reconciliation failed: {checks}")
    return {
        "status": "aligned",
        "trade_key": "sha256(symbol,entry_date); paired p10/p15 PnL is never assumed equal",
        "counts": {
            "p10": len(p10),
            "p15": len(p15),
            "common": len(common),
            "added": added["trade_count"],
            "removed": removed["trade_count"],
        },
        "common": {
            "p10": common_p10,
            "p15": common_p15,
            "net_pnl_delta": _round(common_p15["net_pnl"] - common_p10["net_pnl"]),
        },
        "added": added,
        "removed": removed,
        "net_pnl_delta": _round(p15_summary["net_pnl"] - p10_summary["net_pnl"]),
        "winner_dilution": {
            "p10_positive_net_pnl": p10_summary["gross_profit"],
            "p15_positive_net_pnl": p15_summary["gross_profit"],
            "p10_win_rate": p10_summary["win_rate"],
            "p15_win_rate": p15_summary["win_rate"],
            "added_win_rate": added["win_rate"],
            "interpretation": "Trade-count and gross-profit decomposition only; not capital-weighted return attribution.",
        },
        "turnover_and_costs": {
            "p10_entry_value_turnover_proxy": p10_summary["entry_value_turnover_proxy"],
            "p15_entry_value_turnover_proxy": p15_summary["entry_value_turnover_proxy"],
            "added_entry_value_turnover_proxy": added["entry_value_turnover_proxy"],
            "removed_entry_value_turnover_proxy": removed["entry_value_turnover_proxy"],
            "costs_in_pnl": True,
            "standalone_cost_amount_available": False,
        },
        "reconciliation": checks,
        "limitation": "Matching closed trades do not establish identical position sizes, cash timing or executable replacement paths.",
    }


def _check_aligned_trade_reconciliation(
    aligned: Mapping[str, Any],
) -> tuple[list[Any], list[Mapping[str, Any]], list[Mapping[str, Any]]]:
    if aligned["status"] != "aligned":
        raise ValueError("R669 ambiguous trade keys cannot be paired")
    p10 = list(aligned["p10"])
    p15 = list(aligned["p15"])
    common = list(aligned["common"])
    added = list(aligned["added"])
    removed = list(aligned["removed"])
    if any(not isinstance(pair, (tuple, list)) or len(pair) != 2 for pair in common):
        raise ValueError("R669 common trade pairs are malformed")
    common_p10 = [pair[0] for pair in common]
    common_p15 = [pair[1] for pair in common]
    p10_keys = Counter(trade_key(trade) for trade in common_p10 + removed)
    p15_keys = Counter(trade_key(trade) for trade in common_p15 + added)
    if p10_keys != Counter(trade_key(trade) for trade in p10):
        raise ValueError("R669 common/removed trade identity does not reconcile p10")
    if p15_keys != Counter(trade_key(trade) for trade in p15):
        raise ValueError("R669 common/added trade identity does not reconcile p15")
    if any(
        trade_key(left) != trade_key(right) for left, right in common
    ):
        raise ValueError("R669 common pair keys do not match")
    for group_name, left, right in (
        ("p10", common_p10 + removed, p10),
        ("p15", common_p15 + added, p15),
    ):
        left_summary = summarize_trades(left)
        right_summary = summarize_trades(right)
        if not math.isclose(
            left_summary["net_pnl"], right_summary["net_pnl"], rel_tol=0, abs_tol=1e-6
        ):
            raise ValueError(f"R669 common/set PnL does not reconcile {group_name}")
    return common, added, removed


def reconcile_partitions(
    trades: Sequence[Mapping[str, Any]],
    partitions: Mapping[str, Mapping[str, Sequence[Mapping[str, Any]]]],
) -> dict[str, Any]:
    total = summarize_trades(trades)
    expected = Counter(trade_key(trade) for trade in trades)
    for dimension, groups in partitions.items():
        observed: Counter[str] = Counter()
        for values in groups.values():
            for trade in values:
                key = trade_key(trade)
                observed[key] += 1
                if observed[key] > expected[key]:
                    raise ValueError(f"R669 duplicate trade in {dimension} partition")
        if observed != expected:
            raise ValueError(f"R669 incomplete trade in {dimension} partition")
    return {
        "valid": True,
        "trade_count": total["trade_count"],
        "net_pnl": total["net_pnl"],
        "dimensions": sorted(partitions),
    }


def positive_concentration(rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    contributions = {str(row["key"]): float(row["net_pnl"]) for row in rows}
    result = _r658().concentration_metrics(contributions)
    shares = [
        (str(key), float(value) / float(result["total_positive_pnl"]))
        for key, value in sorted(contributions.items(), key=lambda item: (-item[1], item[0]))
        if value > 0
    ] if float(result["total_positive_pnl"]) > 0 else []
    result["top3_share"] = _round(sum(value for _, value in shares[:3])) if shares else None
    result["top3"] = [
        {"key": key, "share": _round(value)} for key, value in shares[:3]
    ]
    return result


def loo_accounting(rows: Sequence[Mapping[str, Any]], net_pnl: float) -> list[dict[str, Any]]:
    positive = sorted(
        (row for row in rows if float(row["net_pnl"]) > 0),
        key=lambda row: (-float(row["net_pnl"]), str(row["key"])),
    )
    return [
        {
            "removed_positive_rank": rank,
            "removed_key": row["key"],
            "removed_net_pnl": row["net_pnl"],
            "remaining_accounting_net_pnl": _round(net_pnl - float(row["net_pnl"])),
            "interpretation": "Accounting subtraction only; no replacement equity curve is constructed.",
        }
        for rank, row in enumerate(positive[:5], start=1)
    ]


def build_profile(
    replay: Mapping[str, Any], *, industry_by_symbol: Mapping[str, str],
    benchmark_returns: Mapping[str, float],
) -> dict[str, Any]:
    trades = list(replay["trades"])
    for trade in trades:
        duration_bucket(trade.get("duration"))
        if not str(trade.get("entry_date") or ""):
            raise ValueError("R669 entry_date missing")
    base_profile = _r658().build_profile(
        replay, benchmark_returns=benchmark_returns, industry_by_symbol=industry_by_symbol
    )
    symbol = base_profile["contributions"]["symbol"]
    industry = base_profile["contributions"]["industry"]
    for contribution in (symbol, industry):
        contribution["concentration"] = positive_concentration(contribution["rows"])
        contribution["loo_accounting"] = loo_accounting(
            contribution["rows"], summarize_trades(trades)["net_pnl"]
        )
    partitions = {
        "duration": {
            key: [trade for trade in trades if duration_bucket(trade["duration"]) == key]
            for key in ("1_5", "6_20", "21_60", "over_60")
        },
        "exit_reason": {
            key: [trade for trade in trades if str(trade.get("exit_reason") or "UNKNOWN") == key]
            for key in sorted({str(trade.get("exit_reason") or "UNKNOWN") for trade in trades})
        },
        "entry_year": {
            key: [trade for trade in trades if str(trade["entry_date"])[:4] == key]
            for key in sorted({str(trade["entry_date"])[:4] for trade in trades})
        },
        "entry_quarter": {
            key: [trade for trade in trades if _quarter(str(trade["entry_date"])) == key]
            for key in sorted({_quarter(str(trade["entry_date"])) for trade in trades})
        },
    }
    return {
        "variant": replay["variant"],
        "window": replay["window"],
        "cost": replay["cost"],
        "stats": dict(replay["stats"]),
        "curve_sha256": replay["curve_sha256"],
        "trade_count": len(trades),
        "overall": summarize_trades(trades),
        "contributions": {"symbol": symbol, "industry": industry},
        "duration": _grouped_metrics(trades, lambda row: duration_bucket(row["duration"])),
        "entry_cohorts": {
            "year": _grouped_metrics(trades, lambda row: str(row["entry_date"])[:4]),
            "quarter": _grouped_metrics(trades, lambda row: _quarter(str(row["entry_date"]))),
        },
        "exit_reasons": _grouped_metrics(trades, lambda row: str(row.get("exit_reason") or "UNKNOWN")),
        "repeated_symbols": repeated_symbol_metrics(trades),
        "annual_curve_periods": base_profile["periods"]["annual"],
        "partition_reconciliation": reconcile_partitions(trades, partitions),
    }


def _quarter(day: str) -> str:
    return f"{day[:4]}Q{(int(day[5:7]) - 1) // 3 + 1}"


def build_attribution(
    replays: Mapping[str, Mapping[str, Any]], *, industry_by_symbol: Mapping[str, str],
    benchmark_returns: Mapping[str, float],
) -> dict[str, Any]:
    profiles = {
        key: build_profile(
            replay, industry_by_symbol=industry_by_symbol,
            benchmark_returns=benchmark_returns,
        )
        for key, replay in replays.items()
    }
    comparisons = {}
    for window in REPLAY_WINDOWS:
        p10 = replays[f"p10_c3|{window}|2x"]
        p15 = replays[f"p15_c3|{window}|2x"]
        comparisons[window] = added_trade_attribution(p10["trades"], p15["trades"])
    full = profiles["p10_c3|full|2x"]
    validation = profiles["p10_c3|validation|2x"]
    return {
        "profiles": profiles,
        "p10_to_p15": comparisons,
        "validation_failure_sources": {
            "full_p10_overall": full["overall"],
            "validation_p10_overall": validation["overall"],
            "validation_p10_exit_reasons": validation["exit_reasons"],
            "validation_p10_duration": validation["duration"],
            "validation_p10_entry_cohorts": validation["entry_cohorts"],
            "policy": "descriptive_only_no_parameter_reselection",
        },
        "replay_audit": {
            key: replay["replay_checks"] for key, replay in replays.items()
        },
    }


def run_replays(
    root: Path | None = None, *, source_binding: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    root = Path(root or _project_root())
    source = dict(source_binding or load_source_binding(root))
    r659a = _r659a()
    loaded = r659a._load_prepared(root)
    binding = {**loaded, "root": root, "source_binding": source["r659a_upstream"]}
    service = binding["service"]
    industries = dict((binding.get("runtime_fixed") or {}).get("industries") or {})
    if not industries:
        raise RuntimeError("R669 replay industry map is empty")
    if loaded["prepared_matrix"] != source["prepared_matrix"]:
        raise RuntimeError("R669 prepared matrix differs from source")
    frozen_runtime = {
        key: value
        for key, value in source["runtime_code_binding"].items()
        if key != "measured_before_any_return_run"
    }
    current_runtime = {
        key: value
        for key, value in loaded["runtime_code_binding"].items()
        if key != "measured_before_any_return_run"
    }
    if current_runtime != frozen_runtime:
        raise RuntimeError("R669 runtime code files or aggregate hash differ from source")
    actual_score = {
        window: {_r659a().score_field(): row[_r659a().score_field()]}
        for window, row in loaded["score_binding"].items()
    }
    if actual_score != source["score_binding"]:
        raise RuntimeError("R669 prepared score binding differs from source")
    snapshot_drift = _assert_snapshot_binding(source)
    hs300 = _r659a()._r644()._r554()._load_hs300_returns(service)
    replays = {}
    for plan in replay_plan():
        key = f"{plan['variant']}|{plan['window']}|{plan['cost']}"
        published = source["runs"][key]
        print(f"R669: deterministic non-evidence replay {key}", flush=True)
        prepared = loaded["prepared_by_window"][plan["window"]]
        config = r659a._build_replay_config(
            binding,
            prepared,
            start=date.fromisoformat(plan["start"]),
            end=date.fromisoformat(plan["end"]),
            cost=plan["cost"],
            max_positions=plan["max_positions"],
            industry_cap=3,
        )
        config_checks = _validate_replay_config(
            config, source=published, plan=plan, service=service
        )
        result = service.run(
            config,
            prepared=prepared,
            result_policy=BacktestResultPolicy(include_monte_carlo=False),
        )
        if result.error:
            raise RuntimeError(f"R669 replay error: {key}: {result.error}")
        trades = [
            trade if isinstance(trade, dict) else service._trade_to_dict(trade)
            for trade in result.trades
        ]
        stats = binding["p5"]._select_stats(result.stats)
        curve = list(result.equity_curve)
        curve_sha = _r658()._curve_sha256(curve)
        checks = _r658().validate_replay(
            source=published,
            curve_sha256=curve_sha,
            stats=stats,
            trade_count=len(trades),
        )
        if float(stats.get("n_trades") or -1) != len(trades):
            raise RuntimeError(f"R669 replay stats trade count mismatch: {key}")
        duration_audit = _validate_duration_calendar(
            trades, prepared=prepared, label=key
        )
        if plan["window"] == "full":
            _r658().reconcile_yearly(
                published["metrics"]["comparison"]["yearly"],
                _r658().curve_returns(curve),
                hs300,
            )
        replays[key] = {
            **plan,
            "curve": curve,
            "curve_sha256": curve_sha,
            "stats": stats,
            "trades": trades,
            "trade_count": len(trades),
            "replay_checks": checks,
            "config_checks": config_checks,
            "duration_audit": duration_audit,
            "source_run_id": published["run_id"],
            "source_manifest_path": published["manifest_path"],
            "source_manifest_sha256": published["manifest_sha256"],
            "source": "published_evidence_deterministic_non_evidence_replay",
        }
    if len(replays) != 4:
        raise RuntimeError("R669 replay count changed")
    return {
        "replays": replays,
        "industries": industries,
        "hs300": hs300,
        "snapshot_drift": snapshot_drift,
        "prepared_binding": {
            "prepared_matrix": loaded["prepared_matrix"],
            "score_fingerprint": source["score_fingerprint"],
            "runtime_code_binding": loaded["runtime_code_binding"],
        },
    }


def standard_validation_declaration() -> dict[str, Any]:
    return {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "No new portfolio return path is generated; four replays only validate existing paths.",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "No search, resampling or parameter selection is permitted.",
        },
        "artifacts": [],
    }


def known_limits() -> list[str]:
    return [
        "R669 is derived_analysis_only, not project_formal, independent OOS or a production strategy claim.",
        "The fixed current 283-member HS300 universe has survivorship bias; historical_pit_claim=false and cutoff=2026-11-05.",
        "Exactly four p10/p15 full/validation 2x non-evidence replays are used; train/recent and other cost/position grids are not attributed.",
        "pnl_amount is net of buy/sell fees and slippage in the matrix path. Standalone fee, tax and slippage components are not separately recoverable from trade rows.",
        "duration counts elapsed trading sessions: entry day initializes zero and cannot exit; next-session exit has duration=1. Calendar-day durations are not inferred.",
        "LOO is accounting-only subtraction of realized net trade PnL, not a tradable replacement equity curve or causal alpha estimate.",
        "Stable-key matching of p10/p15 trades does not prove equal capital weights, cash timing or identical holding paths.",
        "Positive-contribution HHI and LOO describe concentration, not automatic rejection; monthly, MDD, bootstrap and concentration are not standalone vetoes.",
        "Validation is descriptive only. Full, validation or recent results cannot reselect parameters or promote a factor.",
        "No network collection, synchronization, scheduled task, order, paper target, active version or production enablement is created.",
    ]


def negative_knowledge() -> list[str]:
    return [
        "R662--R668 have not established a new train-only cross-sectional increment; R669 does not relabel full/recent returns as confirmation.",
        "R668 revenue-growth raw/residual train increments were negative on average and are not reselected by this attribution.",
        "ret_skew_20d low remains only a low-confidence reserve; no weight/horizon grid is authorized by R669.",
        "Rejected, weak and redundant factors remain eligible for separately preregistered reverse, reduced-weight, residual or state reuse.",
        "Trade-level attribution cannot distinguish selection from execution causally without a new, separately preregistered controlled experiment.",
    ]


def preregistration_input_hashes(source: Mapping[str, Any]) -> dict[str, str]:
    result = dict(source["r659a_upstream"]["input_hashes"])
    result.update({
        "r658_result_sha256": source["r658_result_sha256"],
        "r658_runner_sha256": source["r658_runner_sha256"],
        "r659a_result_sha256": source["r659a_result_sha256"],
        "r659a_runner_sha256": source["r659a_runner_sha256"],
        "r659a_preregistration_sha256": source["r659a_preregistration_sha256"],
        "r659a_markdown_sha256": source["r659a_markdown_sha256"],
        "r659a_score_binding_sha256": _canonical_sha256(source["score_binding"]),
        "r660_result_sha256": source["r660_result_sha256"],
        "r660_runner_sha256": source["r660_runner_sha256"],
        "r659a_score_fingerprint": source["score_fingerprint"],
        "r659a_snapshot_binding_sha256": _canonical_sha256(source["snapshot_binding"]),
    })
    for key, value in source["manifest_hashes"].items():
        result[f"manifest_{key.replace('|', '_')}_sha256"] = value
    for window, row in source["prepared_matrix"].items():
        for field in ("symbols", "dates", "rows", "symbols_sha256", "dates_sha256", "close_sha256"):
            result[f"prepared_matrix_{window}_{field}"] = str(row[field])
    for path, value in source["runtime_code_binding"]["files"].items():
        result[f"runtime_{path.removesuffix('.py').replace('/', '_')}_py"] = str(value)
    return result


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _preregistration_drift_binding(source: Mapping[str, Any]) -> dict[str, Any]:
    drift = _assert_snapshot_binding(source)
    return {
        "current_member_cache": drift,
        "runtime_measurement_metadata": {
            "ignored_field": "measured_before_any_return_run",
            "actual_runtime_code_files_and_aggregate_hash_compared_exactly": True,
        },
        "scope": "pre_preregistration_observation_only; all scientific inputs remain exact",
    }


def _refresh_snapshot_binding(source: Mapping[str, Any]) -> dict[str, Any]:
    snapshot = dict(source["snapshot_binding"])
    kline = _r659a()._r644()._r630()
    snapshot["kline_daily_enriched_full"] = kline.tree_hash(kline.KLINE)
    snapshot["kline_daily_enriched_through_2026_11_05"] = kline.tree_hash(
        kline.KLINE, None, kline.END
    )
    windows = {}
    for window, row in source["prepared_matrix"].items():
        start = date.fromisoformat(str(row["start"]))
        end = date.fromisoformat(
            str(source["snapshot_binding"]["kline_daily_enriched_windows"][window]["load_end"])
        )
        windows[window] = {
            **kline.tree_hash(kline.KLINE, start, end),
            "load_start": str(start),
            "load_end": str(end),
        }
    snapshot["kline_daily_enriched_windows"] = windows
    return snapshot


def _assert_snapshot_binding(source: Mapping[str, Any]) -> dict[str, Any]:
    current = _refresh_snapshot_binding(source)
    expected = source["snapshot_binding"]
    if current != expected:
        raise RuntimeError("R669 frozen kline/snapshot binding drift")
    loaded = _r659a()._load_prepared(source["root"])
    universe = dict(loaded["universe"])
    frozen_universe = source["r659a_upstream"]["universe"]
    semantic = {key: value for key, value in universe.items() if key != "current_members"}
    frozen_semantic = {
        key: value for key, value in frozen_universe.items() if key != "current_members"
    }
    if semantic != frozen_semantic:
        raise RuntimeError("R669 fixed universe semantics differ from source")
    if loaded["prepared_matrix"] != source["prepared_matrix"]:
        raise RuntimeError("R669 prepared matrices differ from source")
    score = {
        window: {_r659a().score_field(): row[_r659a().score_field()]}
        for window, row in loaded["score_binding"].items()
    }
    if score != source["score_binding"]:
        raise RuntimeError("R669 score arrays differ from source")
    if current["current_members"] != expected["current_members"]:
        known_pair = {
            expected["current_members"]["sha256"],
            current["current_members"]["sha256"],
        }
        allowed = {
            "8ea0289ab66afc589988b42f86dcd29cf26873b72e0611b0ee3c47fef639010c",
            "45b6540f44e49708a79593a98ada97c9af1bbc4b3efed50d9e26502bd8897b66",
        }
        if known_pair != allowed:
            raise RuntimeError("R669 unregistered current-member cache drift")
    return {
        "status": "wrapper_only_with_exact_fixed_universe" if current["current_members"] != expected["current_members"] else "none",
        "frozen": expected["current_members"],
        "observed": current["current_members"],
        "universe_semantics_exact": True,
        "selected_symbols_sha256": frozen_universe["selected_symbols_sha256"],
        "prepared_matrix_exact": True,
        "score_arrays_exact": True,
        "kline_snapshot_exact": True,
        "prior_disclosure": "docs/research-audits/2026-12-11-r667-test-byte-and-runtime-drift-amendment.md",
    }


def _config_public(config: Any, service: Any) -> dict[str, Any]:
    return service._config_to_dict(config)


def _validate_replay_config(
    config: Any, *, source: Mapping[str, Any], plan: Mapping[str, Any], service: Any
) -> dict[str, Any]:
    expected = source["manifest_config"]
    actual = _config_public(config, service)
    expected_score = "r652a_cash_quality_residual_w0p25_score"
    replay_score = "r657_k7_cq_w0p25_source_score"

    def normalize(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: normalize(item)
                for key, item in value.items()
                if key not in {"industry_by_symbol", "scoring", "directions"}
            }
        if isinstance(value, list):
            return [normalize(item) for item in value]
        return value

    if normalize(actual) != normalize(expected):
        differing = sorted(
            key
            for key in set(actual) | set(expected)
            if normalize(actual.get(key)) != normalize(expected.get(key))
        )
        raise RuntimeError(f"R669 replay config differs from source: {differing}")
    for section in ("params",):
        for field in ("directions", "scoring"):
            expected_values = (expected.get(section) or {}).get(field)
            actual_values = (actual.get(section) or {}).get(field)
            wanted = expected_score if plan["variant"] == "p10_c3" else replay_score
            if expected_values != {wanted: "high" if field == "directions" else 1.0}:
                raise RuntimeError("R669 source scoring identity changed")
            if actual_values != {replay_score: "high" if field == "directions" else 1.0}:
                raise RuntimeError("R669 replay scoring identity changed")
    if not (expected.get("params") or {}).get("industry_by_symbol"):
        raise RuntimeError("R669 source industry map missing")
    return {
        "non_score_config_exact": True,
        "p10_alias_numeric_lineage_bound": plan["variant"] == "p10_c3",
        "score_direction_high": True,
        "score_weight_one": True,
    }


def _validate_duration_calendar(
    trades: Sequence[Mapping[str, Any]], *, prepared: Any, label: str
) -> dict[str, Any]:
    symbols = list(prepared.market_data.symbols)
    dates = [str(value)[:10] for value in prepared.market_data.timestamp_labels]
    indices = {day: index for index, day in enumerate(dates)}
    for trade in trades:
        symbol = str(trade["symbol"])
        if symbol not in symbols:
            raise RuntimeError(f"R669 {label} duration symbol absent from matrix: {symbol}")
        entry = indices.get(str(trade["entry_date"])[:10])
        exit_index = indices.get(str(trade["exit_date"])[:10])
        if entry is None or exit_index is None:
            raise RuntimeError(f"R669 {label} duration date absent from matrix: {symbol}")
        actual = exit_index - entry
        if actual != int(trade["duration"]):
            raise RuntimeError(
                f"R669 {label} duration/calendar mismatch: {symbol} "
                f"expected={actual} actual={trade['duration']}"
            )
    return {
        "matrix_path": "simulate_market_matrix/_simulate_portfolio_matrix",
        "global_session_calendar": True,
        "all_trade_durations_exact": True,
        "trade_count": len(trades),
    }


def preregistration_payload(
    root: Path | None = None, *, source_binding: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    source = dict(source_binding or load_source_binding(root))
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": "K7 high return and p15 dilution arise from which symbols, cohorts, holding periods and exit paths?",
        "hypothesis": "Trade-lifecycle and contribution attribution can identify whether another cross-sectional overlay or a bounded execution hypothesis is more informative, without reselecting on full/validation returns.",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "data_source": "project_historical_frozen_r658_r659a_r660_results",
        "input_hashes": preregistration_input_hashes(source),
        "parameters": {
            "pre_preregistration_drift": _preregistration_drift_binding(source),
            "replay_contract": {
                "replays": list(replay_plan()),
                "replay_count": 4,
                "new_backtests": 0,
                "new_run_ids": 0,
                "curve_sha256_required": True,
                "stats_required": True,
                "trade_count_required": True,
            },
            "analysis_methods": {
                "contributions": "net pnl_amount by symbol/industry; positive-PnL top1/top3/top5/HHI and accounting-only LOO",
                "lifecycle": "1-5,6-20,21-60,over_60 duration; entry year/quarter; exit reason; payoff/profit factor/win rate",
                "repeated_symbols": "retain every round trip and compare first/subsequent entries descriptively",
                "p10_to_p15": "stable-key common/added/removed trade accounting; turnover proxy and embedded-cost limitations",
                "validation": "descriptive sources only; no reselection or confirmation claim",
                "reconciliation": "every partition covers every trade exactly once; entry/exit-value residual is rounding only",
            },
            "duration_semantics": DURATION_SEMANTICS,
            "decision_policy": {
                "allow_reselection": False,
                "no_promotion": True,
                "no_single_window_or_month_veto": True,
                "absolute_return_first_with_risk_compensation": True,
                "reserve_candidate": "ret_skew_20d low only after independent lineage/negative-knowledge review and a new preregistration",
            },
            "source_artifacts": {
                key: {
                    "run_id": row["run_id"],
                    "manifest_path": row["manifest_path"],
                    "manifest_sha256": row["manifest_sha256"],
                    "evidence_lineage": row["evidence_lineage"],
                }
                for key, row in source["runs"].items()
            },
            "standard_validation": standard_validation_declaration(),
        },
        "sample": {
            "start": OUTER_WINDOWS["full"]["start"],
            "end": OUTER_WINDOWS["full"]["end"],
            "pit_end": "2026-11-05",
            "windows": OUTER_WINDOWS,
            "universe": source["r659a_upstream"]["universe"],
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": None,
            "cost_warning_multiplier": None,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": {
            "source_hashes_verified": True,
            "replay_count": 4,
            "all_replays_exact": True,
            "trade_reconciliation_required": True,
            "diagnostic_only": True,
            "reselect_performed": False,
            "factor_promoted": False,
            "output_policy_safe": True,
        },
        "falsification_checks": [
            "four public rows and manifests must bind exact source identity, formal evidence and p10/p15 execution parameters",
            "any curve, selected stats, trade count, prepared matrix, score or runtime drift fails closed",
            "all lifecycle and cohort partitions reconcile exactly to original trades and net PnL",
            "LOO must not publish a replacement return curve or promotion",
            "no new formal backtest/run_id, active version, order, scheduled collection or forward data collection",
        ],
        "output_policy": output_policy(),
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"R669 immutable artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def freeze_preregistration(root: Path | None = None) -> Path:
    payload = preregistration_payload(root)
    ResearchPreregistration.model_validate(payload)
    path = _paths(root)["prereg"]
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    _write_immutable(path, raw)
    return path


def _fmt(value: Any, digits: int = 2) -> str:
    return "n/a" if value is None else f"{float(value):,.{digits}f}"


def render_markdown(payload: Mapping[str, Any]) -> str:
    metrics = payload["metrics"]
    profiles = metrics["attribution"]["profiles"]
    lines = [
        "# R669 K7 交易生命周期归因",
        "",
        "> `derived_analysis_only`；恰好四次非证据 replay；新正式回测和 run_id 均为 0。",
        "> 仅解释历史路径，不重新选参，不晋升；active=null，无订单、采集或定时任务。",
        "",
        "## 总体交易画像",
        "",
        "| variant | window | trades | net PnL | win rate | 逐笔净额PF | avg win/loss | winner duration | loser duration |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for profile in profiles.values():
        row = profile["overall"]
        lines.append(
            f"| {profile['variant']} | {profile['window']} | {row['trade_count']} | "
            f"{_fmt(row['net_pnl'])} | {_fmt(100 * row['win_rate'])}% | "
            f"{_fmt(row['profit_factor'])} | {_fmt(row['avg_win_loss_ratio'])} | "
            f"{_fmt(row['winner_mean_duration'])} | {_fmt(row['loser_mean_duration'])} |"
        )
    lines += ["", "## 正贡献集中度", "", "| variant | window | dimension | top1 | top3 | top5 | HHI |", "|---|---|---|---:|---:|---:|---:|"]
    for profile in profiles.values():
        for dimension, contribution in profile["contributions"].items():
            row = contribution["concentration"]
            lines.append(
                f"| {profile['variant']} | {profile['window']} | {dimension} | "
                f"{_fmt(100 * row['top1_share'])}% | {_fmt(100 * row['top3_share'])}% | "
                f"{_fmt(100 * row['top5_share'])}% | {_fmt(row['hhi'], 4)} |"
            )
    lines += ["", "## p10 到 p15 交易集合差分", ""]
    for window, comparison in metrics["attribution"]["p10_to_p15"].items():
        lines += [
            f"### {window}",
            "",
            f"- counts：`{comparison['counts']}`；净 PnL 差 `{_fmt(comparison['net_pnl_delta'])}`。",
            f"- added：trades={comparison['added']['trade_count']}，net={_fmt(comparison['added']['net_pnl'])}，PF={_fmt(comparison['added']['profit_factor'])}。",
            f"- removed：trades={comparison['removed']['trade_count']}，net={_fmt(comparison['removed']['net_pnl'])}，PF={_fmt(comparison['removed']['profit_factor'])}。",
            "- 成本已含于 PnL；entry-value turnover 只是代理，不宣称独立成本或可交易替代曲线。",
            "",
        ]
    lines += [
        "## 边界",
        "",
        "- duration 为经过交易日计数，建仓日计数为零；不是自然日。",
        "- LOO 只扣除会计 PnL，不生成组合收益路径，也不证明因果。",
        "- validation 只披露失效来源，不回选。月度、单窗回撤、bootstrap 和集中度不单独否决。",
        "",
        "### 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += ["", "### 负知识", ""]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines += ["", f"- 生成时间：`{payload['generated_at']}`", ""]
    return "\n".join(lines)


def build_result_payload(
    root: Path,
    *,
    source_binding: Mapping[str, Any],
    replay_bundle: Mapping[str, Any],
    preregistration_sha256: str,
) -> dict[str, Any]:
    attribution = build_attribution(
        replay_bundle["replays"], industry_by_symbol=replay_bundle["industries"],
        benchmark_returns=replay_bundle["hs300"],
    )
    gate_results = {
        "replay_count": len(replay_bundle["replays"]),
        "all_replays_exact": all(
            all(replay["replay_checks"].values())
            for replay in replay_bundle["replays"].values()
        ),
        "trade_reconciliations_passed": all(
            profile["partition_reconciliation"]["valid"]
            for profile in attribution["profiles"].values()
        ),
        "new_backtests": 0,
        "new_run_ids": 0,
        "reselect_performed": False,
        "factor_promoted": False,
        "output_policy_safe": True,
    }
    if not all((gate_results["all_replays_exact"], gate_results["trade_reconciliations_passed"])):
        raise RuntimeError("R669 publication gate failed")
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "preregistration_sha256": preregistration_sha256,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only",
        "gate_results": gate_results,
        "metrics": {
            "standard_validation": standard_validation_declaration(),
            "attribution": attribution,
            "duration_semantics": DURATION_SEMANTICS,
            "prepared_replay_binding": replay_bundle["prepared_binding"],
            "current_member_cache_drift": replay_bundle["snapshot_drift"],
            "source_run_bindings": {
                key: {
                    "run_id": row["source_run_id"],
                    "manifest_path": row["source_manifest_path"],
                    "manifest_sha256": row["source_manifest_sha256"],
                }
                for key, row in replay_bundle["replays"].items()
            },
        },
        "source_result_hashes": source_binding["source_result_hashes"],
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": negative_knowledge(),
        "output_policy": output_policy(),
    }


def _publish_with_retry(root: Path, *, result: Any, markdown: str) -> Any:
    paths = _paths(root)
    for attempt in range(10):
        try:
            return publish_research_artifacts(
                paths["data"],
                preregistration_path=paths["prereg"],
                result=result,
                markdown=markdown,
                operation="r669_k7_trade_lifecycle_attribution_published",
            )
        except FileLockUnavailableError:
            if attempt == 9:
                raise
            delay = min(30, 5 * (attempt + 1))
            print(f"R669: ledger lock busy; retry {attempt + 2}/10 in {delay}s", file=sys.stderr, flush=True)
            time.sleep(delay)
    raise RuntimeError("unreachable")


def run_study(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or _project_root())
    paths = _paths(root)
    prereg_hash = verify_sidecar(paths["prereg"])
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    if prereg.research_id != RESEARCH_ID or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R669 preregistration identity changed")
    if prereg.runner_sha256 != sha256_file(Path(__file__).resolve()):
        raise RuntimeError("R669 runner hash changed after preregistration")
    source = load_source_binding(root)
    drift = _assert_snapshot_binding(source)
    if prereg.parameters.get("pre_preregistration_drift") != {
        "current_member_cache": drift,
        "runtime_measurement_metadata": {
            "ignored_field": "measured_before_any_return_run",
            "actual_runtime_code_files_and_aggregate_hash_compared_exactly": True,
        },
        "scope": "pre_preregistration_observation_only; all scientific inputs remain exact",
    }:
        raise RuntimeError("R669 observed cache drift differs from preregistration")
    if prereg.input_hashes != preregistration_input_hashes(source):
        raise RuntimeError("R669 preregistration input hashes changed")
    replay_bundle = run_replays(root, source_binding=source)
    payload = build_result_payload(
        root,
        source_binding=source,
        replay_bundle=replay_bundle,
        preregistration_sha256=prereg_hash,
    )
    result = ResearchResultEnvelope.model_validate(payload)
    markdown = render_markdown(payload)
    published = _publish_with_retry(root, result=result, markdown=markdown)
    return {
        **payload,
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def dry_diagnostic(root: Path | None = None) -> dict[str, Any]:
    source = load_source_binding(root)
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "status": "dry_diagnostic_only",
        "replay_plan": list(replay_plan()),
        "source_runs": {
            key: {
                "run_id": row["run_id"],
                "manifest_sha256": row["manifest_sha256"],
                "evidence_lineage": row["evidence_lineage"],
            }
            for key, row in source["runs"].items()
        },
        "duration_semantics": DURATION_SEMANTICS,
        "new_backtests": 0,
        "new_run_ids": 0,
        "output_policy": output_policy(),
    }


def design_check(root: Path | None = None) -> dict[str, Any]:
    source = load_source_binding(root)
    payload = preregistration_payload(root, source_binding=source)
    ResearchPreregistration.model_validate(payload)
    return {
        **dry_diagnostic(root),
        "status": "design_check_passed",
        "preregistration_input_count": len(payload["input_hashes"]),
        "prepared_matrix_windows": sorted(source["prepared_matrix"]),
        "score_fingerprint": source["score_fingerprint"],
        "runtime_code_sha256": source["runtime_code_binding"]["code_sha256"],
        "cache_drift": payload["parameters"]["pre_preregistration_drift"]["current_member_cache"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--dry-diagnostic", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--run", action="store_true")
    parser.add_argument("--status", action="store_true")
    args = parser.parse_args()
    paths = _paths()
    if args.status:
        print(json.dumps({
            "research_id": RESEARCH_ID,
            "preregistration_exists": paths["prereg"].is_file(),
            "result_exists": (paths["research"] / "r669_k7_trade_lifecycle_attribution_result.json").is_file(),
            "active_version": None,
            "orders_generated": False,
        }, ensure_ascii=False, indent=2))
        return 0
    if args.design_check or args.dry_diagnostic:
        payload = design_check() if args.design_check else dry_diagnostic()
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({"research_id": RESEARCH_ID, "preregistration": str(path.relative_to(_project_root())), "preregistration_sha256": verify_sidecar(path)}, ensure_ascii=False, indent=2))
        return 0
    if not args.run:
        parser.error("choose --design-check, --dry-diagnostic, --freeze-preregistration, --run or --status")
    payload = run_study()
    print(json.dumps({"research_id": RESEARCH_ID, "conclusion": payload["conclusion"], "gate_results": payload["gate_results"], "published": payload["published"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
