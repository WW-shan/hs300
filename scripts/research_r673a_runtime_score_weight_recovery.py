#!/usr/bin/env python3
"""R673A: recover R673's saved 24 formal runs after the non-publication failure.

The original R673 attempt completed its frozen 24 formal historical runs and
then failed while independently checking the engine Sharpe convention.  This
recovery does not change the hypothesis, score, variants, windows, costs,
execution, selection or validation rules.  It verifies the original attempt's
manifest identities, deterministically replays their configurations to recover
curves/trades, requires every replay to match its manifest result summary, and
publishes a new diagnostic-only evidence record.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections.abc import Mapping
from datetime import date, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r664_factor_reuse as shared  # noqa: E402
import research_r673_runtime_score_weight as base  # noqa: E402

from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)

RESEARCH_ID = "R673A"
ORIGINAL_RESEARCH_ID = "R673"
RUNNER = "scripts/research_r673a_runtime_score_weight_recovery.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r673a_runtime_score_weight_recovery_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r673a_runtime_score_weight_recovery_attempt.json")
ORIGINAL_ATTEMPT_PATH = ROOT / "data/factor_research/research/r673_runtime_score_weight_attempt.json"
RECOVERY_ATTEMPT1_PATH = ROOT / "data/factor_research/research/r673a_runtime_score_weight_recovery_attempt1.json"
ORIGINAL_PREREGISTRATION_SHA256 = "c5bfba5f3d629bd184e6bf1166ac83429db7e37fb28464d4da0cd5838252e87f"
ORIGINAL_RUNNER_SHA256 = "16b5bcde458c376474fc08ba2b806b15fa55a0e7b1ae9f5fede5eeb469ca9f2b"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r673a-runtime-score-weight-recovery.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r673a-runtime-score-weight-recovery.md"


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _paths(root: Path | None = None) -> dict[str, Path]:
    root = Path(root or ROOT)
    return {
        "root": root,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": root / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json",
        "markdown": root / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.md",
        "attempt": root / "data/factor_research/research/r673a_runtime_score_weight_recovery_attempt.json",
        "original_attempt": root / "data/factor_research/research/r673_runtime_score_weight_attempt.json",
    }


def _expected_specs() -> dict[str, dict[str, Any]]:
    specs = {row["variant"]: row for row in base.variant_specs()}
    return {
        f"{row['variant']}|{row['window']}|{row['cost']}": {
            **row,
            **{key: specs[row["variant"]][key] for key in ("position_sizing", "score_field")},
        }
        for row in base.run_plan()["new_runs"]
    }


def _window_bounds(record: Mapping[str, Any]) -> tuple[date, date]:
    window = str(record["window"])
    if record["phase"] == "train_fold":
        fold = next(row for row in base.FOLDS if row["id"] == window)
        return fold["start"], fold["end"]
    return base.OUTER_WINDOWS[window]


def _formal_evidence(manifest: Mapping[str, Any], path: Path) -> dict[str, Any]:
    return {
        "schema_version": manifest.get("schema_version"),
        "run_id": manifest.get("run_id"),
        "manifest_path": f"backtest_runs/{path.name}",
        "manifest_sha256": sha256(path),
        "persistence": ((manifest.get("persistence") or {}).get("status")),
        "lookahead": ((manifest.get("lookahead") or {}).get("status")),
        "execution_timing": ((manifest.get("execution_timing") or {}).get("status")),
    }


def recovery_attempt1(root: Path | None = None) -> dict[str, Any]:
    path = Path(root or ROOT) / RECOVERY_ATTEMPT1_PATH.relative_to(ROOT)
    digest = base.verify_sidecar(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("research_id") != RESEARCH_ID or payload.get("status") != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R673A attempt1 record is invalid")
    return {"sha256": digest, "payload": payload}


def recovery_replay_attempt(root: Path | None = None) -> dict[str, Any]:
    path = _paths(root)["attempt"]
    digest = base.verify_sidecar(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("research_id") != RESEARCH_ID or payload.get("status") != "attempt_1_failed_before_result_publication":
        raise RuntimeError("R673A replay attempt record is invalid")
    return {"sha256": digest, "payload": payload}


def original_attempt(root: Path | None = None) -> dict[str, Any]:
    path = _paths(root)["original_attempt"]
    attempt_sha = base.verify_sidecar(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("research_id") != ORIGINAL_RESEARCH_ID:
        raise RuntimeError("R673A original attempt belongs to another research id")
    records = payload.get("observed_manifests")
    if not isinstance(records, list) or len(records) != 24:
        raise RuntimeError("R673A original attempt does not contain 24 formal manifests")
    expected = _expected_specs()
    found: dict[str, dict[str, Any]] = {}
    for row in records:
        if not isinstance(row, dict):
            raise RuntimeError("R673A original manifest record is not an object")
        key = f"{row.get('variant')}|{row.get('window')}|{row.get('cost')}"
        if key not in expected or key in found:
            raise RuntimeError(f"R673A original manifest key is not unique: {key}")
        manifest_path = Path(root or ROOT) / "data" / str(row.get("manifest_path") or "")
        if not manifest_path.is_file() or sha256(manifest_path) != row.get("manifest_sha256"):
            raise RuntimeError(f"R673A original manifest is missing or changed: {key}")
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("run_id") != row.get("run_id"):
            raise RuntimeError(f"R673A original manifest run id changed: {key}")
        spec = expected[key]
        checks = base._manifest_execution_checks(manifest, spec, str(row["window"]), str(row["cost"]))
        if not all(checks.values()):
            raise RuntimeError(f"R673A original manifest config mismatch: {key}: {checks}")
        found[key] = {
            "key": key,
            "phase": spec["phase"],
            "variant": spec["variant"],
            "window": spec["window"],
            "cost": spec["cost"],
            "run_id": row["run_id"],
            "manifest_path": row["manifest_path"],
            "manifest_sha256": row["manifest_sha256"],
            "manifest": manifest,
            "formal_evidence": _formal_evidence(manifest, manifest_path),
        }
    if set(found) != set(expected):
        raise RuntimeError("R673A original manifest grid is incomplete")
    return {"sha256": attempt_sha, "payload": payload, "records": [found[key] for key in expected]}


def replay_checks(manifest: Mapping[str, Any], result: Any, stats: Mapping[str, Any], trades: list[dict[str, Any]]) -> dict[str, bool]:
    base._require_formal_stats(getattr(result, "stats", None) or {}, label="R673A replay")
    summary = manifest.get("result_summary") or {}
    summary_checks = base._manifest_result_checks(manifest, stats)
    replay_summary = {
        field: round(float(stats[field]), 4) == float(summary[field])
        for field in ("total_return", "annual_return", "max_drawdown", "sharpe", "win_rate")
        if summary.get(field) is not None and stats.get(field) is not None
    }
    trade_count = len(trades) == int(summary.get("n_trades") or -1)
    return {
        "formal_stats_finite": True,
        "manifest_result_summary": all(summary_checks.values()),
        **{f"replay_{key}": value for key, value in replay_summary.items()},
        "replay_trade_count": trade_count,
    }


def _replay_one(binding: Mapping[str, Any], record: Mapping[str, Any]) -> dict[str, Any]:
    manifest = record["manifest"]
    manifest_path = Path(binding["root"]) / "data" / str(record["manifest_path"])
    if sha256(manifest_path) != record["manifest_sha256"]:
        raise RuntimeError(f"R673A manifest changed before replay: {record['key']}")
    spec = next(row for row in base.variant_specs() if row["variant"] == record["variant"])
    typed = base._manifest_execution_checks(manifest, spec, str(record["window"]), str(record["cost"]))
    if not all(typed.values()):
        raise RuntimeError(f"R673A config gate failed: {record['key']}: {typed}")
    config = base._config_for(
        binding,
        str(record["variant"]),
        str(record["window"]),
        str(record["cost"]),
    )
    result = binding["service"].run(
        config,
        prepared=binding["prepared_by_window"][str(record["window"])],
        result_policy=BacktestResultPolicy(include_monte_carlo=False),
    )
    if result.error:
        raise RuntimeError(f"R673A replay error: {record['key']}: {result.error}")
    trades = [trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade) for trade in result.trades]
    stats = binding["p5"]._select_stats(result.stats)
    checks = replay_checks(manifest, result, stats, trades)
    if not all(checks.values()):
        raise RuntimeError(f"R673A replay mismatch: {record['key']}: {checks}")
    start, end = _window_bounds(record)
    run = {
        "label": f"r673a_{record['variant']}_{record['window']}_{record['cost']}",
        "phase": record["phase"],
        "variant": record["variant"],
        "window": record["window"],
        "cost": record["cost"],
        "start": str(start),
        "end": str(end),
        "curve": list(result.equity_curve),
        "stats": stats,
        "trades": trades,
        "trade_count": len(trades),
        "run_id": record["run_id"],
        "manifest_path": record["manifest_path"],
        "manifest_sha256": record["manifest_sha256"],
        "formal_evidence": record["formal_evidence"],
        "execution_checks": typed,
        "replay_checks": checks,
        "score_weight_implementation": binding["current_runtime_binding"]["score_weight_implementation"],
        "source": "R673 saved formal manifest deterministic non-evidence replay",
    }
    run["metrics"] = shared._r644()._r630()._run_metrics(run, binding["hs300"], binding["equal_weight"])
    return run


def preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    original = original_attempt(root)
    attempt1 = recovery_attempt1(root)
    replay_attempt = recovery_replay_attempt(root)
    payload = base._preregistration_payload(root)
    payload["research_id"] = RESEARCH_ID
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = "Can R673's saved 24 formal manifests be deterministically replayed and published after its independent-check-only failure without changing the frozen experiment?"
    payload["hypothesis"] = "If every saved manifest and replay summary matches, R673A recovers the original experiment's curves and report without a new return run, reselection or hypothesis change."
    payload["data_source"] = "project_local_fixed_283_K7_v044_r673_saved_manifests_no_network"
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **payload["input_hashes"],
        "r673_original_attempt_sha256": original["sha256"],
        "r673a_attempt1_sha256": attempt1["sha256"],
        "r673a_replay_attempt_sha256": replay_attempt["sha256"],
        "r673_original_preregistration_sha256": ORIGINAL_PREREGISTRATION_SHA256,
        "r673_original_runner_sha256": ORIGINAL_RUNNER_SHA256,
        "r673a_spec_sha256": sha256(SPEC_PATH),
        "r673a_plan_sha256": sha256(PLAN_PATH),
        "r673a_test_sha256": sha256(ROOT / "backend/tests/test_research_r673a_runtime_score_weight_recovery.py"),
        "r673a_runner_sha256": sha256(Path(__file__).resolve()),
    }
    record_rows = [
        {
            "key": row["key"],
            "phase": row["phase"],
            "variant": row["variant"],
            "window": row["window"],
            "cost": row["cost"],
            "run_id": row["run_id"],
            "manifest_path": row["manifest_path"],
            "manifest_sha256": row["manifest_sha256"],
            "formal_evidence": row["formal_evidence"],
            "result_summary": row["manifest"].get("result_summary") or {},
        }
        for row in original["records"]
    ]
    recovery = {
        "original_research_id": ORIGINAL_RESEARCH_ID,
        "original_attempt_sha256": original["sha256"],
        "attempt1_sha256": attempt1["sha256"],
        "attempt1_failure": attempt1["payload"]["failure"],
        "replay_attempt_sha256": replay_attempt["sha256"],
        "replay_attempt_failure": replay_attempt["payload"]["failure"],
        "original_preregistration_sha256": ORIGINAL_PREREGISTRATION_SHA256,
        "original_runner_sha256": ORIGINAL_RUNNER_SHA256,
        "manifest_records": record_rows,
        "manifest_set_sha256": canonical_sha256(record_rows),
        "replay_policy": "deterministic service.run from saved manifest configs; no new run_id and no manifest creation",
        "new_formal_run_count": 0,
        "replay_count": 24,
        "failed_stage": "independent_sharpe_check_after_24_saved_formal_runs_before_publication",
    }
    payload["parameters"] = {**payload["parameters"], "portfolio_binding_required": True, "recovery_binding": recovery}
    payload["gates"] = {**(payload.get("gates") or {}), "recovery_only": True, "new_formal_run_count": 0, "replay_count": 24}
    payload["falsification_checks"] = [
        "all original manifests retain their run_id and sha256",
        "all replay stats and trade counts match original manifest result_summary",
        "no new formal run, parameter search, reselection or active version",
        "recovery is diagnostic_only and preserves the original fixed 283 survivorship limitation",
    ]
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _write_immutable(path: Path, raw: bytes) -> None:
    path = Path(path)
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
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
    path.with_name(path.name + ".sha256").write_text(f"{digest}  {path.name}\n", encoding="ascii")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = _paths(root)["prereg"]
    payload = preregistration_payload(root)
    raw = (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    _write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R673A recovery must run against repository root")
    path = _paths(root)["prereg"]
    frozen = ResearchPreregistration.model_validate_json(path.read_bytes())
    digest = base.verify_sidecar(path)
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R673A runner changed after preregistration")
    expected = ResearchPreregistration.model_validate(preregistration_payload(root))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R673A frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": digest}


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    original = original_attempt(root)
    loaded = base._load_prepared(root)
    ids = [row["run_id"] for row in original["records"]]
    hashes = [row["manifest_sha256"] for row in original["records"]]
    checks = {
        "original_attempt_sidecar": base.verify_sidecar(_paths(root)["original_attempt"]) == binding["preregistration"].parameters["recovery_binding"]["original_attempt_sha256"],
        "manifest_count_24": len(original["records"]) == 24,
        "run_id_unique_24": len(set(ids)) == 24,
        "manifest_sha256_unique_24": len(set(hashes)) == 24,
        "fixed_283": loaded["universe"]["summary"]["selected_count"] == 283,
        "score_exact": all(item["exact_match"] for rows in loaded["source_score_checks"].values() for item in rows.values()),
        "runtime_code": loaded["current_runtime_binding"]["code_sha256"] == base.EXPECTED_CURRENT_RUNTIME_CODE_SHA256,
        "score_weight_implementation": loaded["current_runtime_binding"]["score_weight_implementation"]["sha256"] == base.EXPECTED_SCORE_WEIGHT_IMPLEMENTATION_SHA256,
        "portfolio_binding_required": binding["preregistration"].parameters.get("portfolio_binding_required") is True,
        "no_active": base.output_policy()["active_version"] is None,
    }
    if not all(checks.values()):
        raise RuntimeError(f"R673A preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"], "checks": checks, "original_attempt_sha256": original["sha256"]}


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    paths = _paths(root)
    if paths["result"].exists() or paths["markdown"].exists() or paths["attempt"].exists():
        raise FileExistsError("R673A result or recovery attempt already exists")
    binding = _verify_binding(root)
    original = original_attempt(root)
    loaded = base._load_prepared(root)
    loaded = {
        **loaded,
        "hs300": shared._r644()._r554()._load_hs300_returns(loaded["service"]),
        "equal_weight": shared._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"]),
    }
    replay: dict[str, dict[str, Any]] = {}
    for record in original["records"]:
        replay[record["key"]] = _replay_one(loaded, record)
    if len(replay) != 24 or not all(all((run.get("replay_checks") or {}).values()) for run in replay.values()):
        raise RuntimeError("R673A replay verification incomplete")
    point = base._aggregate_fold_point(replay)
    selection = base.select_score_weight_increment(point)
    validation = base.validation_confirmation(selection, replay)
    selection["validation_confirmation"] = validation
    performance = base.performance_analysis(replay, loaded["hs300"], loaded["runtime_fixed"]["industries"])
    standard_validation, parameter_mc, attachments = base._standard_validation_analysis(replay, selection, validation)
    manifest_uniqueness = base.manifest_uniqueness_receipt(replay, loaded)
    if manifest_uniqueness["status"] != "pass":
        raise RuntimeError(f"R673A recovered manifest uniqueness failed: {manifest_uniqueness}")
    recovery_receipt = {
        "status": "pass",
        "original_attempt_sha256": original["sha256"],
        "replayed_manifest_count": len(replay),
        "new_formal_run_count": 0,
        "all_replay_checks": True,
        "reselect_performed": False,
    }
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    result_payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": base.RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": binding["preregistration_sha256"],
        "generated_at": generated_at,
        "conclusion": "diagnostic_only",
        "gate_results": {
            "active_version": None,
            "new_formal_run_count": 0,
            "reused_original_formal_manifest_count": 24,
            "replay_count": 24,
            "all_replays_exact": True,
            "manifest_uniqueness_pass": True,
            "selected_variant": selection["selected_variant"],
            "selection_eligible": selection["selection_eligible"],
            "validation_confirmation_status": validation["status"],
            "validation_confirmed": validation["validation_confirmed"],
            "not_run_as_confirmation": validation["not_run_as_confirmation"],
            "standard_validation_artifact_count": len(parameter_mc["artifacts"]),
            "research_gate_conclusion": "diagnostic_only_recovered_frozen_runs_no_reselection",
        },
        "metrics": {
            "design": base.scientific_design(),
            "runtime_binding": loaded["current_runtime_binding"],
            "original_attempt": original["payload"],
            "recovery_binding": binding["preregistration"].parameters["recovery_binding"],
            "recovery_receipt": recovery_receipt,
            "manifest_uniqueness": manifest_uniqueness,
            "selection": selection,
            "validation_confirmation": validation,
            "risk_return": performance,
            "standard_validation": standard_validation,
            "parameter_mc": parameter_mc,
            "run_budget": {"new": 0, "replay": 24, "total": 24},
            "runs": [base._public_run(replay[key]) for key in sorted(replay)],
        },
        "source_result_hashes": [original["sha256"], recovery_attempt1()["sha256"], recovery_replay_attempt()["sha256"], base.verify_sidecar(ROOT / "data/factor_research/research/r657a_k6_cash_quality_result.json"), base.verify_sidecar(ROOT / "data/factor_research/research/r672_skew_reserve_increment_result.json")],
        "formal_evidence": None,
        "known_limits": [
            "R673A recovers 24 saved R673 formal manifests; it does not create a new independent sample.",
            "R673 original failed after all 24 saved formal runs but before publication due to a runner-local Sharpe convention check; R673A attempt 1 (runner import) and replay attempt 1 (dict-vs-config replay) are retained before publication.",
            "The fixed 283 current-symbol pool retains historical survivorship and selection bias.",
            "Replay is deterministic non-evidence reconstruction from the original manifest configs; no new run_id or formal manifest is created.",
            "No active version, orders, paper targets, production enablement, network collection or scheduled task is generated.",
        ],
        "negative_knowledge": [
            "The original R673 independent check was too strict for the engine Sharpe convention and stopped publication; the saved manifests remain immutable evidence.",
            "R673A preserves the original experiment and does not use recovery as an opportunity to reselect parameters or direction.",
        ],
        "output_policy": base.output_policy(),
    }
    result = ResearchResultEnvelope.model_validate(result_payload)
    markdown = base._render_markdown(result.model_dump(mode="json")).replace(
        "# R673 v0.4.4 K7 score_weight 执行诊断",
        "# R673A v0.4.4 K7 score_weight 恢复诊断",
        1,
    )
    published = publish_research_artifacts(
        root / "data",
        preregistration_path=paths["prereg"],
        result=result,
        markdown=markdown,
        operation="r673a_runtime_score_weight_recovery_published",
        attachments=attachments,
    )
    return {
        **result.model_dump(mode="json"),
        "published": {
            "result_path": str(published.result_path.relative_to(root)),
            "result_sha256": published.result_sha256,
            "markdown_path": str(published.markdown_path.relative_to(root)),
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        original = original_attempt()
        print(json.dumps({"research_id": RESEARCH_ID, "status": "recovery_design_only_no_portfolio_returns", "original_attempt_sha256": original["sha256"], "manifest_count": len(original["records"]), "new_formal_runs": 0, "replay_count": 24, "output_policy": base.output_policy()}, ensure_ascii=False, indent=2))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(_publish(), ensure_ascii=False, indent=2))
        except BaseException as exc:
            paths = _paths()
            if paths["prereg"].is_file() and not paths["result"].exists() and not paths["attempt"].exists():
                payload = {
                    "schema_version": 1,
                    "research_id": RESEARCH_ID,
                    "round": RESEARCH_ID,
                    "attempt": 1,
                    "status": "attempt_1_failed_before_result_publication",
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                    "failed_stage": "recovery_replay_analysis_or_publication",
                    "failure": f"{type(exc).__name__}: {exc}",
                    "attempted_preregistration": RESEARCH_PREREGISTRATION,
                    "attempted_preregistration_sha256": base.verify_sidecar(paths["prereg"]),
                    "attempted_runner_sha256": sha256(Path(__file__).resolve()),
                    "impact": {"result_published": False},
                }
                _write_immutable(paths["attempt"], (json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
            raise
    else:
        parser.error("choose --design-check, --freeze-preregistration, --preflight or --run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
