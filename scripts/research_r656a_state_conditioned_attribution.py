#!/usr/bin/env python3
"""R656A: read-only attribution for the orphaned R655G state-conditioned runs."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

RESEARCH_TYPE = "derived_analysis_only"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r656a_state_conditioned_attribution_envelope_preregistration.json"
)
STATE_SCORE_TO_VARIANT = {
    "r655_liq_breadth_low_score": "liq_breadth_low",
    "r655_merton_qvix_high_score": "merton_qvix_high",
    "r655_liq_merton_combo_score": "liq_merton_combo",
}
VARIANT_ORDER = ("liq_breadth_low", "merton_qvix_high", "liq_merton_combo")


def _paths() -> dict[str, Path]:
    root = ROOT
    research = root / "data" / "factor_research" / "research"
    return {
        "root": ROOT,
        "data": ROOT / "data",
        "research": research,
        "runs": ROOT / "data" / "backtest_runs",
        "r653a_result": research / "r653a_high_return_risk_budget_result.json",
        "r655_checkpoint": ROOT / "docs" / "research-audits" / "2026-12-09-r652-r655-research-checkpoint.md",
        "result": research / "r656a_state_conditioned_attribution_result.json",
        "markdown": research / "r656a_state_conditioned_attribution_result.md",
        "envelope_prereg": root / RESEARCH_PREREGISTRATION,
        "envelope_result": research / "r656a_state_conditioned_attribution_envelope_result.json",
        "envelope_markdown": research / "r656a_state_conditioned_attribution_envelope_result.md",
        "r653a_markdown": research / "r653a_high_return_risk_budget_result.md",
        "r655_prereg": research / "r655_state_conditioned_reuse_preregistration.json",
        "archive": root / "docs" / "research-audits" / "2026-12-09-r655-adapter-chain-failures.json",
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"immutable artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    sidecar = path.with_name(path.name + ".sha256")
    sidecar.write_text(f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii")


def _window(start: str, end: str) -> str:
    exact = {
        ("2022-05-05", "2022-12-31"): "f1",
        ("2023-01-01", "2023-12-31"): "f2",
        ("2024-01-01", "2024-12-31"): "f3",
        ("2022-05-05", "2024-12-31"): "train",
        ("2025-01-01", "2025-10-13"): "validation",
        ("2025-10-14", "2026-11-05"): "recent",
        ("2022-05-05", "2026-11-05"): "full",
    }
    if (start, end) not in exact:
        raise RuntimeError(f"R656A unknown window: {start}..{end}")
    return exact[(start, end)]


def _cost(commission_pct: float) -> str:
    mapping = {0.0004: "2x", 0.0006: "3x", 0.001: "5x"}
    if float(commission_pct) not in mapping:
        raise RuntimeError(f"R656A unknown commission: {commission_pct}")
    return mapping[float(commission_pct)]


def collect_orphan_manifests(root: Path = ROOT) -> list[dict[str, Any]]:
    runs = Path(root) / "data" / "backtest_runs"
    rows: list[dict[str, Any]] = []
    for path in sorted(runs.glob("*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        config = payload.get("config") or {}
        scoring = (config.get("params") or {}).get("scoring") or {}
        keys = set(scoring)
        if keys not in ({score} for score in STATE_SCORE_TO_VARIANT):
            continue
        created_at = str(payload.get("created_at") or "")
        if not ("2026-12-09T15:42:00" <= created_at < "2026-12-09T15:43:00"):
            continue
        score = next(iter(keys))
        variant = STATE_SCORE_TO_VARIANT[score]
        formal_ok = (
            (payload.get("persistence") or {}).get("status") == "saved"
            and (payload.get("lookahead") or {}).get("status") == "passed"
            and (payload.get("execution_timing") or {}).get("status") == "passed"
        )
        if not formal_ok:
            raise RuntimeError(f"R656A formal evidence failed: {path.name}")
        summary = payload.get("result_summary") or {}
        required = {"annual_return", "max_drawdown", "n_trades", "sharpe", "total_return", "win_rate"}
        missing = sorted(required - set(summary))
        if missing:
            raise RuntimeError(f"R656A summary missing {missing}: {path.name}")
        rows.append(
            {
                "run_id": str(payload["run_id"]),
                "manifest_path": f"data/backtest_runs/{path.name}",
                "manifest_sha256": _sha256(path),
                "variant": variant,
                "score_field": score,
                "window": _window(str(config["start"]), str(config["end"])),
                "cost": _cost(config["commission_pct"]),
                "start": str(config["start"]),
                "end": str(config["end"]),
                "summary": {
                    key: float(summary[key])
                    for key in ("annual_return", "max_drawdown", "sharpe", "total_return", "win_rate")
                }
                | {"n_trades": int(summary["n_trades"])},
                "formal_evidence_ok": formal_ok,
            }
        )
    if len(rows) != 36:
        raise RuntimeError(f"R656A orphan manifest count changed: {len(rows)} != 36")
    if Counter(row["variant"] for row in rows) != Counter(
        {"liq_breadth_low": 12, "merton_qvix_high": 12, "liq_merton_combo": 12}
    ):
        raise RuntimeError("R656A variant counts changed")
    if len({row["run_id"] for row in rows}) != 36:
        raise RuntimeError("R656A run_id collision")
    return rows


def _base_metrics(root: Path) -> tuple[dict[str, Any], str]:
    path = Path(root) / "data" / "factor_research" / "research" / "r653a_high_return_risk_budget_result.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    profile = payload["metrics"]["selected_risk_return_profile"]
    base = {
        "primary_profile": profile["primary_profile"],
        "cost_ladder_full": profile["cost_ladder_full"],
        "selection": payload["metrics"]["selection"],
        "source_result_sha256": _sha256(path),
    }
    return base, _sha256(path)


def _variant_profile(rows: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for variant in VARIANT_ORDER:
        windows: dict[str, Any] = {}
        for window in ("f1", "f2", "f3", "train", "validation", "recent", "full"):
            costs: dict[str, Any] = {}
            for cost in ("2x", "3x", "5x"):
                matches = [
                    row for row in rows
                    if row["variant"] == variant and row["window"] == window and row["cost"] == cost
                ]
                if len(matches) == 1:
                    costs[cost] = {**matches[0]["summary"], "run_id": matches[0]["run_id"]}
                elif len(matches) > 1:
                    raise RuntimeError(f"R656A duplicate group: {variant}/{window}/{cost}")
            if costs:
                windows[window] = costs
        out[variant] = windows
    return out


def _comparisons(variants: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    base_primary = base["primary_profile"]
    base_map = {
        "full": base["cost_ladder_full"]["2x"],
        "train": base_primary["train_2x"],
        "validation": base_primary["validation_2x"],
        "recent": base_primary["recent_2x"],
    }
    out: dict[str, Any] = {}
    for variant in VARIANT_ORDER:
        comparisons: dict[str, Any] = {}
        for window in ("train", "validation", "recent", "full"):
            state = variants[variant][window]["2x"]
            anchor = base_map[window]
            comparisons[window] = {
                "state_annual_return": state["annual_return"],
                "base_annual_return": anchor["annual_return"],
                "annual_return_delta_pp": round((state["annual_return"] - anchor["annual_return"]) * 100.0, 4),
                "state_mdd": state["max_drawdown"],
                "base_mdd": anchor["max_drawdown"],
                "mdd_worsening_pp": round((abs(state["max_drawdown"]) - abs(anchor["max_drawdown"])) * 100.0, 4),
                "state_sharpe": state["sharpe"],
                "base_sharpe": anchor["sharpe"],
                "sharpe_delta": round(state["sharpe"] - anchor["sharpe"], 4),
            }
        out[variant] = comparisons
    return out


def build_attribution(root: Path = ROOT) -> dict[str, Any]:
    rows = collect_orphan_manifests(root)
    base, base_sha = _base_metrics(root)
    variants = _variant_profile(rows)
    comparisons = _comparisons(variants, base)
    best_full = max(VARIANT_ORDER, key=lambda v: variants[v]["full"]["2x"]["annual_return"])
    conclusion = "state_conditioned_variants_fail_to_improve_base"
    payload = {
        "schema_version": 1,
        "research_id": "R656A",
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "active_version": None,
        "source_result_count": len(rows),
        "source_result_hashes": {
            "r653a": base_sha,
            "r655g_orphan_manifests": {row["run_id"]: row["manifest_sha256"] for row in rows},
        },
        "selection": {
            "selected_variant": "base_ref",
            "selection_protocol": "train_only_three_fold_excess_pareto",
            "validation_used_for_selection": False,
            "recent_used_for_selection": False,
            "reselect_performed": False,
            "source": "R655G runtime log; 36 orphan manifests retained read-only",
        },
        "factor_promotion": {
            "promoted": False,
            "deleted": False,
            "active_version": None,
            "status": "state_tested_not_promoted",
        },
        "metrics": {
            "manifest_counts": {
                "total": len(rows),
                "by_variant": dict(Counter(row["variant"] for row in rows)),
                "by_window": dict(Counter(row["window"] for row in rows)),
                "by_cost": dict(Counter(row["cost"] for row in rows)),
            },
            "base_r653a": base,
            "variants": variants,
            "comparisons": comparisons,
            "best_state_full_2x": best_full,
            "incremental_state_edge": False,
        },
        "conclusion": conclusion,
        "negative_knowledge": [
            "R655G orphan runs are not a published R655 result; they are retained only as R656A attribution evidence.",
            "All three state variants are worse than R653A base on full-window 2x annual return and MDD.",
            "The only positive state result is recent Merton relative to the recent base, but it has no train selection support and cannot promote the factor.",
            "State overlap/conditional activation remains diagnostic only; no hard gate is introduced.",
        ],
        "known_limits": [
            "Fixed current HS300 constituent pool with historical_pit_claim=false; survivorship bias remains.",
            "No forward OOS data and no network collection.",
            "Manifest result_summary omits full Sortino, profit factor and transaction-level attribution; those are reported as unavailable rather than inferred.",
            "The 36 orphan manifests are linked by score field and frozen config; they are not rewritten.",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    return payload


def _render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R656A 状态化旧因子只读归因",
        "",
        "> 研究类型：`derived_analysis_only`；只读取 R655G 已完成但未发布的 36 条 manifest；不新增回测。",
        "> `active_version=null`，不生成订单或生产目标。",
        "",
        "## 结论",
        "",
        f"- 训练选择：`{payload['selection']['selected_variant']}`。",
        f"- 36 条 orphan manifests：{payload['metrics']['manifest_counts']['by_variant']}。",
        "- 三个状态变体全窗 2x 均弱于 R653A base；状态增量未成立，标记 `state_tested_not_promoted`。",
        "- Merton 在近期窗口相对 base 有改善，但无 train 选择支持，不能追高或晋升。",
        "",
        "## 全窗 2x 对比",
        "",
        "| 变体 | 年化收益 | 基准年化收益 | 收益差 pp | MDD | 基准 MDD | MDD 恶化 pp | Sharpe | 基准 Sharpe |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        c = payload["metrics"]["comparisons"][variant]["full"]
        lines.append(
            f"| {variant} | {c['state_annual_return']:.2%} | {c['base_annual_return']:.2%} | "
            f"{c['annual_return_delta_pp']:+.2f} | {c['state_mdd']:.2%} | {c['base_mdd']:.2%} | "
            f"{c['mdd_worsening_pp']:+.2f} | {c['state_sharpe']:.3f} | {c['base_sharpe']:.3f} |"
        )
    lines += [
        "",
        "## 逐窗口 2x 收益差",
        "",
        "| 变体 | train | validation | recent | full |",
        "|---|---:|---:|---:|---:|",
    ]
    for variant in VARIANT_ORDER:
        comp = payload["metrics"]["comparisons"][variant]
        lines.append(
            f"| {variant} | {comp['train']['annual_return_delta_pp']:+.2f}pp | "
            f"{comp['validation']['annual_return_delta_pp']:+.2f}pp | "
            f"{comp['recent']['annual_return_delta_pp']:+.2f}pp | "
            f"{comp['full']['annual_return_delta_pp']:+.2f}pp |"
        )
    lines += [
        "",
        "## 成本压力",
        "",
        "全窗 2x/3x/5x 年化收益见结果 JSON `metrics.variants`；R653A 2x/3x/5x 基准分别为 "
        f"{payload['metrics']['base_r653a']['cost_ladder_full']['2x']['annual_return']:.2%} / "
        f"{payload['metrics']['base_r653a']['cost_ladder_full']['3x']['annual_return']:.2%} / "
        f"{payload['metrics']['base_r653a']['cost_ladder_full']['5x']['annual_return']:.2%}。",
        "",
        "## 已知限制",
        "",
    ]
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines += ["", "## 负知识", ""]
    lines.extend(f"- {item}" for item in payload["negative_knowledge"])
    lines += ["", f"- 生成时间：`{payload['generated_at']}`"]
    return "\n".join(lines) + "\n"


def publish(root: Path = ROOT) -> dict[str, Any]:
    from app.factor_research.ledger import ResearchLedger

    root = Path(root)
    paths = _paths()
    payload = build_attribution(root)
    result_path = paths["result"]
    md_path = paths["markdown"]
    if result_path.exists() or md_path.exists():
        raise FileExistsError("R656A result already exists")
    markdown = _render_markdown(payload)
    payload["published"] = {
        "result_path": str(result_path.relative_to(root)),
        "markdown_path": str(md_path.relative_to(root)),
        "runner_sha256": _sha256(Path(__file__)),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
    _write_immutable(result_path, raw)
    _write_immutable(md_path, markdown.encode("utf-8"))
    ledger = ResearchLedger(root / "data")
    source_result_hashes = payload["source_result_hashes"]
    conclusion = payload["conclusion"]
    record = ledger.append(
        "r656a_state_conditioned_attribution_published",
        payload={
            "input_fingerprints": {
                "r653a_result_sha256": source_result_hashes["r653a"],
                "r655g_orphan_count": 36,
            },
            "metrics": {
                "manifest_counts": payload["metrics"]["manifest_counts"],
                "state_variant_conclusion": conclusion,
            },
            "verdict": conclusion,
            "reason": "R655G orphan state variants fail to improve R653A base; no promotion.",
            "evidence_refs": [
                {
                    "kind": "backtest_manifest",
                    "run_id": row["run_id"],
                    "path": row["manifest_path"],
                    "sha256": row["manifest_sha256"],
                }
                for row in collect_orphan_manifests(root)
            ],
            "negative_knowledge": "; ".join(payload["negative_knowledge"]),
        },
    )
    payload["published"].update(
        {
            "result_sha256": _sha256(result_path),
            "markdown_sha256": _sha256(md_path),
            "ledger_record_id": record.record_id,
        }
    )
    market_payload = json.loads(result_path.read_text(encoding="utf-8"))
    market_payload["published"] = payload["published"]
    result_path.write_text(
        json.dumps(market_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    result_path.with_name(result_path.name + ".sha256").write_text(
        f"{_sha256(result_path)}  {result_path.name}\n", encoding="ascii"
    )
    return payload


def _standard_validation() -> dict[str, Any]:
    return {
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "只读归因，不产生组合路径或交易收益",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "不新增参数搜索或选参",
        },
        "schema_version": 1,
        "suite_version": "v1",
    }


def freeze_preregistration(root: Path = ROOT) -> Path:
    from app.factor_research.research_contract import ResearchPreregistration

    root = Path(root)
    paths = _paths()
    path = paths["envelope_prereg"]
    if path.exists():
        raise FileExistsError(f"R656A preregistration already exists: {path}")
    raw = json.loads(paths["result"].read_text(encoding="utf-8"))
    source_files = [
        paths["result"],
        paths["r653a_result"],
        paths["r653a_markdown"],
        paths["r655_prereg"],
        paths["archive"],
    ] + [root / row["manifest_path"] for row in collect_orphan_manifests(root)]
    input_hashes = {str(p.relative_to(root)): _sha256(p) for p in source_files}
    now = datetime.now().astimezone().isoformat(timespec="seconds")
    payload = {
        "schema_version": 1,
        "research_id": "R656A",
        "research_type": RESEARCH_TYPE,
        "question": "R655G 的 36 条未发布状态化回测是否提供超越 R653A base 的增量？",
        "hypothesis": "低成交额与 Merton 的 T-1 状态只作诊断，不直接晋升。",
        "study_scope": "research_only",
        "runner": str(Path(__file__).relative_to(root)),
        "runner_sha256": _sha256(Path(__file__)),
        "data_source": "project_historical_frozen_results",
        "input_hashes": input_hashes,
        "parameters": {"standard_validation": _standard_validation()},
        "sample": {"start": "2022-05-05", "end": "2026-11-05", "result_count": 36},
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1.0,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "synthetic_model": None,
        "gates": {"all_source_manifests_verified": True},
        "falsification_checks": [
            "missing manifest fail",
            "wrong score field fail",
            "unpublished orphan promoted fail",
        ],
        "output_policy": raw["output_policy"],
        "created_at": now,
    }
    prereg = ResearchPreregistration.model_validate(payload)
    raw_bytes = (
        json.dumps(prereg.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    _write_immutable(path, raw_bytes)
    return path


def publish_envelope(root: Path = ROOT) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
    )

    root = Path(root)
    paths = _paths()
    prereg_path = paths["envelope_prereg"]
    prereg_hash = _sha256(prereg_path)
    prereg = ResearchPreregistration.model_validate_json(prereg_path.read_bytes())
    raw = json.loads(paths["result"].read_text(encoding="utf-8"))
    manifest_hashes = raw["source_result_hashes"]["r655g_orphan_manifests"]
    source_hashes = [raw["source_result_hashes"]["r653a"], *manifest_hashes.values()]
    payload = {
        "schema_version": 1,
        "research_id": "R656A",
        "research_type": RESEARCH_TYPE,
        "runner": prereg.runner,
        "runner_sha256": prereg.runner_sha256,
        "preregistration_sha256": prereg_hash,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "conclusion": "diagnostic_only",
        "gate_results": {
            "state_variant_conclusion": raw["conclusion"],
            "orphan_manifest_count": 36,
            "new_backtests_executed": 0,
        },
        "metrics": {
            "standard_validation": _standard_validation(),
            "state_variant_conclusion": raw["conclusion"],
            "manifest_counts": raw["metrics"]["manifest_counts"],
            "comparisons": raw["metrics"]["comparisons"],
        },
        "source_result_hashes": sorted(set(source_hashes)),
        "formal_evidence": None,
        "known_limits": raw["known_limits"],
        "negative_knowledge": raw["negative_knowledge"],
        "output_policy": raw["output_policy"],
    }
    result = ResearchResultEnvelope.model_validate(payload)
    result_path = paths["envelope_result"]
    markdown_path = paths["envelope_markdown"]
    if result_path.exists() or markdown_path.exists():
        raise FileExistsError("R656A envelope result already exists")
    result_raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    markdown = _render_markdown(raw)
    markdown = markdown.replace("# R656A", "# R656A 正式派生 envelope", 1)
    markdown += "\n\n## 正式派生约束\n\n"
    markdown += "- 原始归因 JSON 保持不变；本 envelope 仅用于合同与来源哈希绑定。\n"
    markdown += "- `new_backtests_executed=0`，不新增交易信号或生产目标。\n"
    _write_immutable(result_path, result_raw)
    _write_immutable(markdown_path, markdown.encode("utf-8"))
    return {
        "preregistration": str(prereg_path.relative_to(root)),
        "preregistration_sha256": prereg_hash,
        "result": str(result_path.relative_to(root)),
        "result_sha256": _sha256(result_path),
        "markdown": str(markdown_path.relative_to(root)),
        "markdown_sha256": _sha256(markdown_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--publish-envelope", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": str(path.relative_to(ROOT)), "sha256": _sha256(path)}, ensure_ascii=False, indent=2))
        return 0
    if args.publish_envelope:
        print(json.dumps(publish_envelope(ROOT), ensure_ascii=False, indent=2))
        return 0
    try:
        payload = publish(ROOT)
    except BaseException as exc:
        print(f"R656A failed: {exc}", file=sys.stderr)
        raise
    print(
        json.dumps(
            {
                "research_id": "R656A",
                "conclusion": payload["conclusion"],
                "source_result_count": payload["source_result_count"],
                "selected_variant": payload["selection"]["selected_variant"],
                "published": payload["published"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
