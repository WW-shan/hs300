#!/usr/bin/env python3
"""R662B: recover R662/R662A saved runs with typed config replay.

R662 completed its frozen 84 new historical runs and twelve base replays, then
failed before publication because its Markdown renderer read run_budget.counts
instead of the flattened run budget.  This runner changes no hypothesis, score,
direction, weight, window, cost, execution or selection rule.  It verifies and
replays the saved R662 manifests, retains their original evidence identities,
and publishes the corrected report as a new immutable research round.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import traceback
from dataclasses import fields
from datetime import date, datetime
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(ROOT / "scripts"))

import research_r662_incremental_factor_injection as base  # noqa: E402
from app.backtest.entry_inputs import EntryFilters  # noqa: E402
from app.backtest.strategy import StrategyBacktestConfig  # noqa: E402

RESEARCH_ID = "R662B"
ORIGINAL_RESEARCH_ID = "R662"
PREDECESSOR_RESEARCH_ID = "R662A"
RUNNER = "scripts/research_r662b_incremental_factor_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r662b_incremental_factor_recovery_preregistration.json"
)
ORIGINAL_RESEARCH_PREREGISTRATION = base.RESEARCH_PREREGISTRATION
PREDECESSOR_RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r662a_incremental_factor_recovery_preregistration.json"
)
ORIGINAL_RUNNER = ROOT / base.RUNNER
ORIGINAL_RUNNER_SHA256 = base.sha256(ORIGINAL_RUNNER)
ORIGINAL_PREREGISTRATION_SHA256 = base.verify_sidecar(ROOT / base.RESEARCH_PREREGISTRATION)
NON_EVIDENCE_DIAGNOSTIC_RUN_ID = "b1fa2def05"
NEW_VARIANTS = base.NEW_VARIANTS
BASE_VARIANT = base.BASE_VARIANT
run_plan = base.run_plan
_ORIGINAL_FAILURE: dict[str, Any] | None = None


def _paths(root: Path = ROOT) -> dict[str, Path]:
    research = root / "data/factor_research/research"
    return {
        "data": root / "data",
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": research / "r662b_incremental_factor_recovery_result.json",
        "markdown": research / "r662b_incremental_factor_recovery_result.md",
        "attempt": research / "r662b_attempt1_failure.json",
        "original_failure": research / "r662_attempt1_failure.json",
        "predecessor_failure": research / "r662a_attempt1_failure.json",
    }


def _original_failure() -> dict[str, Any]:
    global _ORIGINAL_FAILURE
    if _ORIGINAL_FAILURE is None:
        _ORIGINAL_FAILURE = {
            "schema_version": 1,
            "research_id": ORIGINAL_RESEARCH_ID,
            "round": ORIGINAL_RESEARCH_ID,
            "attempt": 1,
            "status": "attempt_1_failed_before_result_publication",
            "created_at": "2026-12-10T22:01:21+08:00",
            "failed_stage": "markdown_render_before_publication",
            "failure": {
                "error_type": "KeyError",
                "error": "counts",
                "failed_stage": "markdown_render_before_publication",
                "detail": "run_budget is flattened; renderer incorrectly used run_budget.counts",
            },
            "attempted_preregistration": ORIGINAL_RESEARCH_PREREGISTRATION,
            "attempted_preregistration_sha256": ORIGINAL_PREREGISTRATION_SHA256,
            "attempted_runner_sha256": ORIGINAL_RUNNER_SHA256,
            "impact": {"result_published": False},
            "original_preregistration_remains_immutable": True,
            "replacement_research_id": RESEARCH_ID,
            "saved_new_formal_run_count": 84,
            "excluded_nonevidence_diagnostic_run_id": NON_EVIDENCE_DIAGNOSTIC_RUN_ID,
            "output_policy": base.output_policy(),
        }
    return _ORIGINAL_FAILURE


def _write_immutable(path: Path, value: dict[str, Any]) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    raw = (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    digest = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )


def _expected_specs() -> dict[str, dict[str, Any]]:
    specs = {row["variant"]: row for row in base.variant_specs()}
    return {
        f"{row['variant']}|{row['window']}|{row['cost']}": {
            **row,
            "score_field": specs[row["variant"]]["score_field"],
        }
        for row in base.run_plan()["new_runs"]
    }


def _manifest_key(manifest: dict[str, Any]) -> str | list[str] | None:
    config = manifest.get("config") or {}
    params = config.get("params") or {}
    directions = params.get("directions") or {}
    if len(directions) != 1:
        return None
    field, direction = next(iter(directions.items()))
    if direction != "high":
        return None
    matches = [
        key
        for key, spec in _expected_specs().items()
        if spec["score_field"] == field
        and config.get("start") == spec_start(spec)
        and config.get("end") == spec_end(spec)
    ]
    if len(matches) == 1:
        return matches[0]
    if matches:
        return matches
    return None


def _cost_signature(config: dict[str, Any]) -> tuple[float, float, float]:
    return (
        float(config.get("commission_pct") or 0.0),
        float(config.get("slippage_bps") or 0.0),
        float(config.get("stamp_tax_pct") or 0.0),
    )


@cache
def _cost_binding() -> dict[str, tuple[float, float, float]]:
    r533 = base._r659a()._r578()._load_module("research_r533_core_formal_portfolio")
    p5 = base._r644()._r630()._load_fixed_panel_and_prepared(ROOT)["p5"]
    return {
        label: _cost_signature(r533.cost_parameters(p5, label))
        for label in ("2x", "3x", "5x")
    }


def spec_start(spec: dict[str, Any]) -> str:
    window = str(spec["window"])
    if spec["phase"] == "train_fold":
        fold = next(row for row in base.FOLDS if row["id"] == window)
        return str(fold["start"])
    return str(base.OUTER_WINDOWS[window][0])


def spec_end(spec: dict[str, Any]) -> str:
    window = str(spec["window"])
    if spec["phase"] == "train_fold":
        fold = next(row for row in base.FOLDS if row["id"] == window)
        return str(fold["end"])
    return str(base.OUTER_WINDOWS[window][1])


def _formal_evidence(manifest: dict[str, Any], path: Path) -> dict[str, Any]:
    if (
        (manifest.get("persistence") or {}).get("status") != "saved"
        or (manifest.get("lookahead") or {}).get("status") != "passed"
        or (manifest.get("execution_timing") or {}).get("status") != "passed"
    ):
        raise RuntimeError(f"R662B saved manifest evidence invalid: {path}")
    return {
        "schema_version": manifest.get("schema_version"),
        "run_id": manifest.get("run_id"),
        "manifest_path": f"backtest_runs/{path.name}",
        "manifest_sha256": base.sha256(path),
        "persistence": "saved",
        "lookahead": "passed",
        "execution_timing": "passed",
    }


def recovery_manifest_records(root: Path = ROOT) -> list[dict[str, Any]]:
    expected = _expected_specs()
    found: dict[str, dict[str, Any]] = {}
    for path in sorted((root / "data/backtest_runs").glob("*.json")):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        key = _manifest_key(manifest)
        if key is None:
            continue
        candidate_specs = [expected[key]] if isinstance(key, str) else [expected[item] for item in key]
        expected_costs = _cost_binding()
        actual_cost = _cost_signature(manifest.get("config") or {})
        cost_matches = [cost for cost, signature in expected_costs.items() if signature == actual_cost]
        if len(cost_matches) != 1:
            raise RuntimeError(f"R662B ambiguous or missing cost binding: {path}: {cost_matches}")
        matches = sorted({
            f"{spec['variant']}|{spec['window']}|{cost_matches[0]}"
            for spec in candidate_specs
        })
        if len(matches) != 1:
            raise RuntimeError(f"R662B manifest is not uniquely bound: {path}: {matches}")
        key = matches[0]
        run_id = str(manifest.get("run_id") or "")
        if run_id == NON_EVIDENCE_DIAGNOSTIC_RUN_ID:
            continue
        if not base._RUN_ID_RE.fullmatch(run_id) or path.stem != run_id:
            raise RuntimeError(f"R662B run id/path mismatch: {path}")
        if key in found:
            raise RuntimeError(f"R662B duplicate saved run: {key}: {run_id}")
        spec = expected[key]
        checks = base._manifest_execution_gate(
            manifest,
            variant=spec["variant"],
            label=f"R662B recovery {key}",
        )
        if not all(checks.values()):
            raise RuntimeError(f"R662B execution mismatch: {key}")
        found[key] = {
            "key": key,
            "phase": spec["phase"],
            "variant": spec["variant"],
            "window": spec["window"],
            "cost": spec["cost"],
            "run_id": run_id,
            "manifest_path": f"backtest_runs/{path.name}",
            "manifest_sha256": base.sha256(path),
            "formal_evidence": _formal_evidence(manifest, path),
            "result_summary": manifest.get("result_summary") or {},
            "created_at": manifest.get("created_at"),
        }
    missing = sorted(set(expected) - set(found))
    extra = sorted(set(found) - set(expected))
    if missing or extra or len(found) != 84:
        raise RuntimeError(f"R662B recovery grid mismatch: missing={missing}, extra={extra}")
    return [found[key] for key in expected]


def _manifest_config(payload: dict[str, Any]) -> StrategyBacktestConfig:
    """Restore the project's typed config from its saved evidence dictionary."""
    known = {field.name for field in fields(StrategyBacktestConfig)}
    values = {key: value for key, value in payload.items() if key in known}
    values["start"] = date.fromisoformat(str(values["start"]))
    values["end"] = date.fromisoformat(str(values["end"]))
    if values.get("entry_filters") is not None:
        values["entry_filters"] = EntryFilters.model_validate(values["entry_filters"])
    config = StrategyBacktestConfig(**values)
    if not isinstance(config, StrategyBacktestConfig):  # pragma: no cover
        raise RuntimeError("R662B typed config restoration failed")
    return config



def _compare_replay(
    manifest: dict[str, Any],
    result: Any,
    *,
    trades: list[dict[str, Any]],
    stats: dict[str, Any],
) -> dict[str, Any]:
    summary = manifest.get("result_summary") or {}
    mismatches = {
        key: {"manifest": summary.get(key), "replay": stats.get(key)}
        for key in ("annual_return", "max_drawdown", "n_trades", "sharpe", "total_return", "win_rate")
        if summary.get(key) != stats.get(key)
    }
    if mismatches:
        raise RuntimeError(f"R662B replay stats mismatch: {mismatches}")
    if len(trades) != int(summary.get("n_trades") or -1):
        raise RuntimeError("R662B replay trade count mismatch")
    if result.error:
        raise RuntimeError(f"R662B replay error: {result.error}")
    return {"stats_match": True, "trade_count_match": True}


def _replay_one(binding: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    window = str(record["window"])
    manifest_path = binding["root"] / "data" / record["manifest_path"]
    if base.sha256(manifest_path) != record["manifest_sha256"]:
        raise RuntimeError(f"R662B saved manifest changed: {record['key']}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("run_id") != record["run_id"]:
        raise RuntimeError(f"R662B saved run identity changed: {record['key']}")
    result = binding["service"].run(
        _manifest_config(manifest["config"]),
        prepared=binding["prepared_by_window"][window],
        result_policy=base.BacktestResultPolicy(include_monte_carlo=False),
    )
    trades = [
        trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade)
        for trade in result.trades
    ]
    stats = binding["p5"]._select_stats(result.stats)
    checks = _compare_replay(manifest, result, trades=trades, stats=stats)
    return {
        "label": f"r662_{record['variant']}_{window}_{record['cost']}",
        "phase": record["phase"],
        "variant": record["variant"],
        "window": window,
        "cost": record["cost"],
        "start": spec_start(record),
        "end": spec_end(record),
        "curve": list(result.equity_curve),
        "stats": stats,
        "trades": trades,
        "trade_count": len(trades),
        "run_id": record["run_id"],
        "manifest_path": record["manifest_path"],
        "manifest_sha256": record["manifest_sha256"],
        "formal_evidence": record["formal_evidence"],
        "execution_checks": base._manifest_execution_gate(
            manifest, variant=record["variant"], label=record["key"]
        ),
        "replay_checks": checks,
        "source": "r662_saved_manifest_deterministic_replay",
    }


def _preregistration_payload(root: Path = ROOT) -> dict[str, Any]:
    payload = json.loads((root / ORIGINAL_RESEARCH_PREREGISTRATION).read_text())
    records = recovery_manifest_records(root)
    payload["research_id"] = RESEARCH_ID
    payload["runner"] = RUNNER
    payload["runner_sha256"] = base.sha256(Path(__file__).resolve())
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["question"] = (
        "在完全不改变 R662 冻结假设与评分的前提下，能否从保存的 84 条正式 manifest "
        "确定性恢复曲线并修正 Markdown 发布键，保留原实验的真实历史证据？"
    )
    payload["hypothesis"] = (
        "R662 仅发生报告渲染键错误；若原 manifest 网格、执行参数、摘要与 replay 完全匹配，"
        "则可发布同实验的 R662B 修正版，而不产生新参数搜索。"
    )
    payload["input_hashes"] = {
        **payload["input_hashes"],
        "r662_original_preregistration_sha256": ORIGINAL_PREREGISTRATION_SHA256,
        "r662_original_runner_sha256": ORIGINAL_RUNNER_SHA256,
        "r662_attempt1_failure_sha256": base.canonical_sha256(_original_failure()),
        "r662_recovery_manifest_set_sha256": base.canonical_sha256(records),
        "r662b_recovery_runner_sha256": base.sha256(Path(__file__).resolve()),
    }
    payload["parameters"] = {
        **payload["parameters"],
        "recovery_binding": {
            "original_research_id": ORIGINAL_RESEARCH_ID,
            "original_preregistration_sha256": ORIGINAL_PREREGISTRATION_SHA256,
            "original_runner_sha256": ORIGINAL_RUNNER_SHA256,
            "original_failure": _original_failure(),
            "new_formal_runs_reused": 84,
            "base_formal_runs_reused": 12,
            "new_return_runs_executed": 0,
            "nonevidence_replay_runs": 96,
            "excluded_nonevidence_diagnostic_run_id": NON_EVIDENCE_DIAGNOSTIC_RUN_ID,
            "manifest_records": records,
            "manifest_set_sha256": base.canonical_sha256(records),
            "curve_recovery": "deterministic service.run replay with saved manifest config and frozen prepared matrix",
            "report_only_correction": "metrics.run_budget.counts -> metrics.run_budget",
        },
    }
    payload["gates"] = {
        **payload["gates"],
        "known_limits": known_limits(),
        "recovery_policy": "same frozen experiment; no new return run or reselection",
    }
    payload["falsification_checks"] = [
        *payload["falsification_checks"],
        "original R662 attempt binds original preregistration and runner with result_published=false",
        "exactly 84 saved original manifests map one-to-one to the frozen new-run grid",
        "nonevidence diagnostic b1fa2def05 is explicitly excluded",
        "every original manifest is saved/lookahead-passed/execution-timing-passed",
        "all 96 deterministic replay summaries and trade counts match their saved evidence",
    ]
    return base.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def known_limits() -> list[str]:
    return [
        *base.known_limits(),
        "R662 failed only at Markdown rendering before publication; R662B is its report/recovery correction, not a new alpha experiment.",
        "Manifests retain summaries but not curves; R662B uses deterministic service.run replay to recover curves and verifies original summary statistics and trade counts.",
        "The replay labels are descriptive only: manifest evidence identities are selected by exact score field, window, cost and execution config, not an unrecorded label field.",
        "No new return run, factor direction, weight, window, cost, execution, selection or validation decision is introduced by the recovery.",
    ]


def freeze_preregistration(root: Path = ROOT) -> Path:
    path = _paths(root)["prereg"]
    _write_immutable(path, _preregistration_payload(root))
    return path


def _verify_binding(root: Path = ROOT, *, with_prepared: bool = True) -> dict[str, Any]:
    path = _paths(root)["prereg"]
    prereg = base.ResearchPreregistration.model_validate_json(path.read_bytes())
    if prereg.runner_sha256 != base.sha256(Path(__file__).resolve()):
        raise RuntimeError("R662B runner differs from its preregistration")
    if prereg.research_id != RESEARCH_ID:
        raise RuntimeError("R662B research identity mismatch")
    records = recovery_manifest_records(root)
    recovery = prereg.parameters["recovery_binding"]
    if records != recovery["manifest_records"]:
        raise RuntimeError("R662B recovery manifest grid differs from preregistration")
    binding = base._verify_binding(root, with_prepared=with_prepared)
    if with_prepared:
        original = json.loads((root / ORIGINAL_RESEARCH_PREREGISTRATION).read_text())
        for key in ("selection_protocol", "validation_policy", "coverage_policy", "score", "execution"):
            if prereg.parameters[key] != original["parameters"][key]:
                raise RuntimeError(f"R662B changed frozen design: {key}")
        if binding["preregistration_sha256"] != ORIGINAL_PREREGISTRATION_SHA256:
            raise RuntimeError("R662 original preregistration changed")
    return {**binding, "r662b_preregistration_sha256": base.verify_sidecar(path), "recovery": recovery}


def preflight(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root)
    records = binding["recovery"]["manifest_records"]
    return {
        "research_id": RESEARCH_ID,
        "status": "pass",
        "preregistration_sha256": binding["r662b_preregistration_sha256"],
        "saved_original_formal_runs": len(records),
        "new_return_runs_executed": 0,
        "replay_runs": 96,
        "excluded_nonevidence_diagnostic_run_id": NON_EVIDENCE_DIAGNOSTIC_RUN_ID,
        "frozen_design_unchanged": True,
        "output_policy": base.output_policy(),
    }


def _publish(root: Path = ROOT) -> dict[str, Any]:
    binding = _verify_binding(root)
    loaded = binding["prepared"]
    run_binding = {**loaded, "root": root, "source_binding": binding["source_binding"]}
    records = binding["recovery"]["manifest_records"]
    formal_new: dict[str, dict[str, Any]] = {}
    for index, record in enumerate(records, start=1):
        print(f"R662B: replaying saved {index}/84 {record['key']}", flush=True)
        formal_new[record["key"]] = _replay_one(run_binding, record)
    replayed = base.replay_reused_curves(run_binding)
    all_runs = {**replayed, **formal_new}
    if len(all_runs) != 96:
        raise RuntimeError("R662B assembled evidence count changed")
    hs300 = base._r644()._r554()._load_hs300_returns(loaded["service"])
    selection, selection_details = base.train_only_selection(all_runs)
    validation = base.validation_confirmation(selection, all_runs)
    performance = base.performance_analysis(all_runs, hs300, loaded["runtime_fixed"]["industries"])
    standard_validation = base.standard_validation_analysis(all_runs, selection, validation)
    disposition_rows = base.dispositions(selection, validation, performance, loaded["score_diagnostics"])
    status_counts: dict[str, int] = {}
    for row in disposition_rows:
        status_counts[row["status"]] = status_counts.get(row["status"], 0) + 1
    all_replays_exact = all(
        all(bool(value) for value in (run.get("replay_checks") or {}).values())
        for run in all_runs.values()
    )
    if not all_replays_exact:
        raise RuntimeError("R662B replay verification failed")
    negative = [
        "R662 original rendering failed before publication; R662B preserves its 84 original manifest identities and does not rerun the experiment.",
        "Curves and trades were deterministically replayed from the original saved configurations; summary statistics and trade counts must match every manifest.",
        "This correction does not create a new independent sample, remove survivorship bias, or establish forward OOS.",
        "inventory remains coverage_limited; blend renormalizes only across available candidates; no zero fill.",
        "active_version remains null and no orders, paper targets or production enablement are generated.",
    ]
    metrics = {
        "candidates": loaded["candidate_binding"],
        "score": base.score_contract(),
        "score_diagnostics": loaded["score_diagnostics"],
        "selection": selection,
        "selection_details": selection_details,
        "validation_confirmation": validation,
        "risk_return": performance,
        "dispositions": disposition_rows,
        "standard_validation": standard_validation,
        "run_budget": base.run_plan()["counts"],
        "recovery_binding": binding["recovery"],
        "recovery_amendment": {
            "predecessor_research_id": PREDECESSOR_RESEARCH_ID,
            "predecessor_preregistration": PREDECESSOR_RESEARCH_PREREGISTRATION,
            "predecessor_preregistration_sha256": base.verify_sidecar(
                root / PREDECESSOR_RESEARCH_PREREGISTRATION
            ),
            "predecessor_failure": json.loads(
                _paths(root)["predecessor_failure"].read_text(encoding="utf-8")
            ),
            "typed_config_correction": "manifest config dictionary -> StrategyBacktestConfig",
            "one_real_replay_preflight": {
                "run_id": "20596638f4",
                "stats_match": True,
                "trade_count_match": True,
                "prepared_signature_match": True,
                "new_formal_run_created": False,
            },
            "changes_to_frozen_factor_grid": False,
        },
        "runs": [base._public_run(all_runs[key]) for key in sorted(all_runs)],
    }
    gate_results = {
        "active_version": None,
        "new_formal_run_count": 84,
        "new_return_runs_executed": 0,
        "reused_evidence_run_count": 12,
        "published_evidence_records": 96,
        "replay_count": 96,
        "all_replays_exact": all_replays_exact,
        "selected_variant": selection["selected_variant"],
        "selection_policy": selection["selection_policy"],
        "return_pareto_frontier": selection["return_pareto_frontier"],
        "validation_confirmation": validation,
        "disposition_status_counts": status_counts,
        "candidate_coverage": loaded["candidate_coverage"],
        "score_diagnostics": loaded["score_diagnostics"],
        "standard_validation_status": standard_validation["parameter_mc"]["status"],
        "research_gate_conclusion": "diagnostic_only_recovered_frozen_runs_no_reselection",
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result = base.ResearchResultEnvelope.model_validate({
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": base.RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": base.sha256(Path(__file__).resolve()),
        "preregistration_sha256": binding["r662b_preregistration_sha256"],
        "generated_at": generated_at,
        "conclusion": "diagnostic_only",
        "gate_results": gate_results,
        "metrics": metrics,
        "source_result_hashes": [
            loaded["r661a"]["result_sha256"],
            base.verify_sidecar(_paths(root)["data"] / "factor_research/research/r659a_cash_quality_execution_budget_result.json"),
            base.verify_sidecar(_paths(root)["data"] / "factor_research/research/r657a_k6_cash_quality_result.json"),
            base.verify_sidecar(_paths(root)["data"] / "factor_research/research/r652a_factor_reuse_residual_grid_result.json"),
        ],
        "formal_evidence": None,
        "known_limits": known_limits(),
        "negative_knowledge": negative,
        "output_policy": base.output_policy(),
    })
    markdown_payload = {
        "research_id": RESEARCH_ID,
        "generated_at": generated_at,
        "metrics": metrics,
        "known_limits": known_limits(),
        "negative_knowledge": negative,
    }
    markdown = base._render_markdown(markdown_payload).replace(
        "# R662 增量因子注入诊断", "# R662B 增量因子注入恢复诊断", 1
    )
    published = base._publish_with_retry(
        data_dir=root / "data",
        preregistration_path=_paths(root)["prereg"],
        result=result,
        markdown=markdown,
        attachments=[],
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-original-failure", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.write_original_failure:
        path = _paths()["original_failure"]
        _write_immutable(path, _original_failure())
        print(json.dumps({"path": str(path.relative_to(ROOT)), "sha256": base.sha256(path)}, indent=2))
        return 0
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({"path": str(path.relative_to(ROOT)), "sha256": base.sha256(path)}, indent=2))
        return 0
    if args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2))
        return 0
    if not args.run:
        parser.error("choose --write-original-failure, --freeze-preregistration, --preflight or --run")
    try:
        payload = _publish()
    except BaseException as exc:
        if _paths()["prereg"].is_file() and not _paths()["result"].exists():
            failure = {
                "schema_version": 1,
                "research_id": RESEARCH_ID,
                "round": RESEARCH_ID,
                "attempt": 1,
                "status": "attempt_1_failed_before_result_publication",
                "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "failed_stage": "recovery_replay_analysis_or_publication",
                "failure": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(),
                "attempted_preregistration": RESEARCH_PREREGISTRATION,
                "attempted_preregistration_sha256": base.verify_sidecar(_paths()["prereg"]),
                "attempted_runner_sha256": base.sha256(Path(__file__).resolve()),
                "impact": {"result_published": False},
            }
            _write_immutable(_paths()["attempt"], failure)
        raise
    print(json.dumps({"research_id": RESEARCH_ID, "selected_variant": payload["gate_results"]["selected_variant"], "published": payload["published"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
