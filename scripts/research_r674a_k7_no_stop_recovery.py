#!/usr/bin/env python3
"""R674A: recover R674's saved 12 no-stop formal runs after a prepublication analysis failure."""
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
import research_r673a_runtime_score_weight_recovery as control  # noqa: E402
import research_r674_k7_no_stop_ablation as base  # noqa: E402

from app.backtest.strategy import BacktestResultPolicy  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_parameter_mc import (  # noqa: E402
    bootstrap_equity_curve,
    build_standard_parameter_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R674A"
RESEARCH_TYPE = base.RESEARCH_TYPE
RUNNER = "scripts/research_r674a_k7_no_stop_recovery.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r674a_k7_no_stop_recovery_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r674a_k7_no_stop_recovery_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESULT_PATH.with_name("r674a_k7_no_stop_recovery_attempt.json")
ORIGINAL_ATTEMPT_PATH = ROOT / "data/factor_research/research/r674_k7_no_stop_ablation_attempt.json"
SPEC_PATH = ROOT / "docs/superpowers/specs/2026-12-12-r674a-k7-no-stop-recovery.md"
PLAN_PATH = ROOT / "docs/superpowers/plans/2026-12-12-r674a-k7-no-stop-recovery.md"
CANDIDATE_VARIANT = base.CANDIDATE_VARIANT
CONTROL_VARIANT = base.CONTROL_VARIANT


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = Path(path).with_name(Path(path).name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").split()
    digest = sha256(path)
    if len(parts) < 2 or parts[0] != digest or parts[1] != Path(path).name:
        raise RuntimeError(f"sidecar mismatch: {path}")
    return digest


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def _paths(root: Path | None = None) -> dict[str, Path]:
    root = Path(root or ROOT)
    return {
        "root": root,
        "prereg": root / RESEARCH_PREREGISTRATION,
        "result": root / "data/factor_research/research/r674a_k7_no_stop_recovery_result.json",
        "markdown": root / "data/factor_research/research/r674a_k7_no_stop_recovery_result.md",
        "attempt": root / "data/factor_research/research/r674a_k7_no_stop_recovery_attempt.json",
        "original_attempt": root / "data/factor_research/research/r674_k7_no_stop_ablation_attempt.json",
    }


def _expected_specs() -> dict[str, dict[str, Any]]:
    return {f"{row['variant']}|{row['window']}|{row['cost']}": row for row in base.run_plan()["new_runs"]}


def _cost(manifest: Mapping[str, Any]) -> str | None:
    config = manifest.get("config") or {}
    matches = [name for name, values in base._COST_PROFILES.items() if all(base.base.base._float_matches(config.get(key), value) for key, value in values.items())]
    return matches[0] if len(matches) == 1 else None


def _manifest_key(manifest: Mapping[str, Any]) -> str | None:
    config = manifest.get("config") or {}
    if (config.get("overrides") or {}).get("stop_loss", "missing") is not None:
        return None
    params = config.get("params") or {}
    if params.get("scoring") != {base.base.SCORE_FIELD: 1.0}:
        return None
    if (params.get("directions") or {}).get(base.base.SCORE_FIELD) != "high":
        return None
    window = next((name for name, (start, end) in base.OUTER_WINDOWS.items() if config.get("start") == str(start) and config.get("end") == str(end)), None)
    if window is None:
        for fold in base.FOLDS:
            if config.get("start") == str(fold["start"]) and config.get("end") == str(fold["end"]):
                window = fold["id"]
                break
    cost = _cost(manifest)
    if window is None or cost is None:
        return None
    return f"{CANDIDATE_VARIANT}|{window}|{cost}"


def candidate_records(root: Path | None = None) -> list[dict[str, Any]]:
    root = Path(root or ROOT)
    expected = _expected_specs()
    found: dict[str, dict[str, Any]] = {}
    for path in sorted((root / "data/backtest_runs").glob("*.json")):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        key = _manifest_key(manifest)
        if key is None or key not in expected:
            continue
        if key in found:
            raise RuntimeError(f"R674A duplicate candidate manifest: {key}")
        checks = base._manifest_checks(manifest, str(expected[key]["window"]), str(expected[key]["cost"]))
        if not all(checks.values()):
            raise RuntimeError(f"R674A candidate manifest config mismatch: {key}: {checks}")
        run_id = str(manifest.get("run_id") or "")
        if not base._RUN_ID_RE.fullmatch(run_id) or path.stem != run_id:
            raise RuntimeError(f"R674A candidate run id mismatch: {path}")
        found[key] = {
            "key": key,
            "phase": expected[key]["phase"],
            "variant": CANDIDATE_VARIANT,
            "window": expected[key]["window"],
            "cost": expected[key]["cost"],
            "run_id": run_id,
            "manifest_path": f"backtest_runs/{path.name}",
            "manifest_sha256": sha256(path),
            "manifest": manifest,
            "formal_evidence": {"schema_version": manifest.get("schema_version"), "run_id": run_id, "manifest_path": f"backtest_runs/{path.name}", "manifest_sha256": sha256(path), "persistence": ((manifest.get("persistence") or {}).get("status")), "lookahead": ((manifest.get("lookahead") or {}).get("status")), "execution_timing": ((manifest.get("execution_timing") or {}).get("status"))},
        }
    if set(found) != set(expected):
        raise RuntimeError(f"R674A candidate manifest grid mismatch: missing={sorted(set(expected) - set(found))}")
    return [found[key] for key in expected]


def original_attempt(root: Path | None = None) -> dict[str, Any]:
    path = _paths(root)["original_attempt"]
    return {"sha256": verify_sidecar(path), "payload": json.loads(path.read_text(encoding="utf-8"))}


def _window_bounds(record: Mapping[str, Any]) -> tuple[date, date]:
    fold = next((row for row in base.FOLDS if row["id"] == record["window"]), None)
    if fold is not None:
        return fold["start"], fold["end"]
    return base.OUTER_WINDOWS[str(record["window"])]


def replay_candidate(binding: Mapping[str, Any], record: Mapping[str, Any]) -> dict[str, Any]:
    manifest = record["manifest"]
    config = base._config_for(binding, str(record["window"]), str(record["cost"]))
    prepared = base._prepare_for_candidate(binding, str(record["window"]), config)
    checks = base._config_checks(config, prepared, str(record["window"]), str(record["cost"]), binding["service"])
    if not all(checks.values()):
        raise RuntimeError(f"R674A typed config failed: {record['key']}: {checks}")
    result = binding["service"].run(config, prepared=prepared, result_policy=BacktestResultPolicy(include_monte_carlo=False))
    if result.error:
        raise RuntimeError(f"R674A replay error: {record['key']}: {result.error}")
    base.base._require_formal_stats(getattr(result, "stats", None) or {}, label=f"R674A:{record['key']}")
    stats = binding["p5"]._select_stats(result.stats)
    summary_checks = base.base._manifest_result_checks(manifest, stats)
    if not all(summary_checks.values()):
        raise RuntimeError(f"R674A replay summary mismatch: {record['key']}: {summary_checks}")
    trades = [trade if isinstance(trade, dict) else binding["service"]._trade_to_dict(trade) for trade in result.trades]
    if any(str(trade.get("exit_reason") or "") == "stop_loss" for trade in trades):
        raise RuntimeError(f"R674A replay contains stop_loss exits: {record['key']}")
    start, end = _window_bounds(record)
    run = {
        "label": f"r674a_{record['key']}",
        "phase": record["phase"],
        "variant": CANDIDATE_VARIANT,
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
        "execution_checks": checks,
        "replay_checks": {"stats_finite": True, "summary_match": True, "no_stop_exits": True},
        "source": "R674 saved candidate manifest deterministic replay",
        "score_weight_implementation": binding["current_runtime_binding"]["score_weight_implementation"],
    }
    run["metrics"] = shared._r644()._r630()._run_metrics(run, binding["hs300"], binding["equal_weight"])
    return run


def _parameter_artifacts(parameter_mc: Mapping[str, Any], output: Path) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    display, _risk_unknown = base.base._parameter_display_points(points)
    plot_points = [
        {
            "parameter": row.get("parameter"),
            "train_return": ((row.get("train") or {}).get("stats") or {}).get("annual_return") or 0.0,
            "validation_return": ((row.get("validation") or {}).get("stats") or {}).get("annual_return") or 0.0,
            "mdd": ((row.get("train") or {}).get("stats") or {}).get("max_drawdown") or 0.0,
        }
        for row in display
    ]
    built = build_standard_parameter_artifacts({"points": plot_points, "bootstrap": parameter_mc.get("bootstrap") or {}}, output, prefix="r674a_k7_no_stop")
    if len(built) != 3:
        raise RuntimeError("R674A requires exactly three parameter PNGs")
    paths = [output / str(item["path"]) for item in built]
    manifest = [{"kind": str(item["kind"]), "path": path.name, "sha256": sha256(path)} for item, path in zip(built, paths, strict=True)]
    return manifest, [(str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)]


def standard_analysis(all_runs: Mapping[str, Mapping[str, Any]], selection: Mapping[str, Any], validation: Mapping[str, Any], artifact_directory: Path | None = None) -> Any:
    selected = selection.get("selected_variant")
    if selected is None:
        bootstrap = {"status": "not_run_as_confirmation", "selected_variant": None, "reason": "no_train_eligible_candidate"}
    else:
        bootstrap = {"status": "complete", "method": "moving_block_bootstrap", "block_size": 20, "bootstrap_paths": 2000, "not_gated": True, "selected_variant": selected, "windows": {f"{window}_2x": bootstrap_equity_curve(all_runs[f"{selected}|{window}|2x"]["curve"], block_size=20, bootstrap_paths=2000, seed=67400 + index) for index, window in enumerate(base.OUTER_WINDOWS, start=1)}}
    points = []
    for variant in base.VARIANTS:
        fold_runs = [all_runs[f"{variant}|{fold['id']}|2x"] for fold in base.FOLDS]
        mdd_values = [base._number(run["stats"].get("max_drawdown")) for run in fold_runs]
        points.append({"parameter": variant, "params": {"variant": variant, "top_rank": 20, "max_positions": 10, "industry_cap": 3}, "train": {"stats": {"annual_return": sum(float(run["stats"]["annual_return"]) for run in fold_runs) / 3, "max_drawdown": min(float(value) for value in mdd_values if value is not None) if all(value is not None for value in mdd_values) else None}, "metrics": {"excess_hs300_annual": sum(float(run["metrics"]["excess_hs300_annual"]) for run in fold_runs) / 3}, "unknown_reasons": {f"{fold['id']}.stats.max_drawdown": "missing_or_nonfinite" for fold, value in zip(base.FOLDS, mdd_values, strict=True) if value is None}}, "validation": shared._cost_view(all_runs[f"{variant}|validation|2x"], cost="2x"), "recent": shared._cost_view(all_runs[f"{variant}|recent|2x"], cost="2x"), "full": shared._cost_view(all_runs[f"{variant}|full|2x"], cost="2x")})
    parameter_mc = {"status": "fixed_frozen", "reason": "R674A recovers two fixed stop variants.", "selection_policy": base.selection_protocol()["version"], "selection_protocol": base.selection_protocol(), "selection_protocol_sha256": canonical_sha256(base.selection_protocol()), "recent_used_for_selection": False, "grid_size": 2, "grid": points, "selected": selection.get("selected_point"), "chart_status": "no_selected_candidate" if selected is None else "selected_candidate", "constraints": {"validation_confirmed": bool(validation.get("validation_confirmed")), "validation_confirmation_status": str(validation.get("status")), "not_run_as_confirmation": bool(validation.get("not_run_as_confirmation")), "min_incremental_sharpe_not_veto": True}, "bootstrap": bootstrap, "artifacts": []}
    if artifact_directory is None:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="r674a_parameter_plots_") as raw:
            manifest, attachments = _parameter_artifacts(parameter_mc, Path(raw))
    else:
        manifest, attachments = _parameter_artifacts(parameter_mc, Path(artifact_directory))
    parameter_mc["artifacts"] = manifest
    receipt = build_standard_validation_receipt({"required": False, "status": "not_applicable", "reason": "R674A is a fixed historical diagnostic_simulation."}, parameter_mc, artifacts=manifest)
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R674A standard validation failed: {checked['errors']}")
    return receipt, parameter_mc, attachments


def preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    original = original_attempt(root)
    candidates = candidate_records(root)
    controls = base.control_records(root)
    payload = base._preregistration_payload(root)
    payload["research_id"] = RESEARCH_ID
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["question"] = "Can R674's saved 12 no-stop formal manifests be replayed and published after its prepublication standard-analysis failure without changing the frozen experiment?"
    payload["hypothesis"] = "If every saved no-stop manifest and deterministic replay summary matches, R674A recovers the original ablation evidence without new formal runs or reselection."
    payload["data_source"] = "project_local_fixed_283_K7_v044_R674_saved_manifests_no_network"
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    candidate_rows = [{"key": row["key"], "run_id": row["run_id"], "manifest_path": row["manifest_path"], "manifest_sha256": row["manifest_sha256"], "formal_evidence": row["formal_evidence"], "result_summary": row["manifest"].get("result_summary") or {}} for row in candidates]
    control_rows = [{"key": f"{row['variant']}|{row['window']}|{row['cost']}", "run_id": row["run_id"], "manifest_path": row["manifest_path"], "manifest_sha256": row["manifest_sha256"]} for row in controls]
    payload["input_hashes"] = {**payload["input_hashes"], "r674_original_attempt_sha256": original["sha256"], "r674_candidate_manifest_set_sha256": canonical_sha256(candidate_rows), "r674_control_subset_sha256": canonical_sha256(control_rows), "r674a_spec_sha256": sha256(SPEC_PATH), "r674a_plan_sha256": sha256(PLAN_PATH), "r674a_test_sha256": sha256(ROOT / "backend/tests/test_research_r674a_k7_no_stop_recovery.py"), "r674a_runner_sha256": sha256(Path(__file__).resolve())}
    payload["parameters"] = {**payload["parameters"], "portfolio_binding_required": True, "recovery_binding": {"original_research_id": "R674", "original_attempt_sha256": original["sha256"], "candidate_manifest_records": candidate_rows, "candidate_manifest_set_sha256": canonical_sha256(candidate_rows), "control_manifest_records": control_rows, "control_subset_sha256": canonical_sha256(control_rows), "replay_policy": "deterministic service.run from saved configs; no new run_id or manifest", "new_formal_run_count": 0, "replay_count": 24}}
    payload["gates"] = {**(payload.get("gates") or {}), "recovery_only": True, "new_formal_run_count": 0, "replay_count": 24}
    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(path)
    tmp = path.with_name(f".{path.name}.tmp")
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.link(tmp, path)
    tmp.unlink()
    path.with_name(path.name + ".sha256").write_text(f"{sha256(path)}  {path.name}\n", encoding="ascii")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = _paths(root)["prereg"]
    _write_immutable(path, (json.dumps(preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R674A must run against repository root")
    frozen = ResearchPreregistration.model_validate_json(_paths(root)["prereg"].read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R674A runner changed after preregistration")
    expected = ResearchPreregistration.model_validate(preregistration_payload(root))
    for field in ("input_hashes", "parameters", "sample", "execution", "gates", "falsification_checks"):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R674A frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(_paths(root)["prereg"])}


def preflight(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    binding = _verify_binding(root)
    candidates = candidate_records(root)
    controls = base.control_records(root)
    checks = {"candidate_12_unique": len(candidates) == 12 and len({row["run_id"] for row in candidates}) == 12, "control_12_unique": len(controls) == 12 and len({row["run_id"] for row in controls}) == 12, "candidate_stop_none": all(row["manifest"]["config"]["overrides"]["stop_loss"] is None for row in candidates), "control_no_stop_manifest_disjoint": set(row["run_id"] for row in candidates).isdisjoint(set(row["run_id"] for row in controls)), "portfolio_binding_required": binding["preregistration"].parameters.get("portfolio_binding_required") is True, "no_active": base.output_policy()["active_version"] is None}
    if not all(checks.values()):
        raise RuntimeError(f"R674A preflight failed: {[key for key, value in checks.items() if not value]}")
    return {"research_id": RESEARCH_ID, "status": "pass", "preregistration_sha256": binding["preregistration_sha256"], "checks": checks}


def _publish(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    paths = _paths(root)
    if paths["result"].exists() or paths["markdown"].exists():
        raise FileExistsError("R674A result already exists")
    binding = _verify_binding(root)
    loaded = base.base._load_prepared(root)
    loaded = {**loaded, "hs300": shared._r644()._r554()._load_hs300_returns(loaded["service"]), "equal_weight": shared._r644()._r554()._load_equal_weight_returns(loaded["candidate_panel"])}
    candidates = candidate_records(root)
    controls = base.control_records(root)
    runs: dict[str, dict[str, Any]] = {}
    for record in controls:
        runs[f"{CONTROL_VARIANT}|{record['window']}|{record['cost']}"] = control._replay_one(loaded, record)
    for record in candidates:
        runs[f"{CANDIDATE_VARIANT}|{record['window']}|{record['cost']}"] = replay_candidate(loaded, record)
    if len(runs) != 24:
        raise RuntimeError("R674A replay grid incomplete")
    point = base.aggregate_fold_point(runs)
    selection = base.select_no_stop_increment(point)
    validation = base.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    performance = base.performance_analysis(runs, loaded["hs300"], loaded["runtime_fixed"]["industries"])
    standard_validation, parameter_mc, attachments = standard_analysis(runs, selection, validation)
    result = ResearchResultEnvelope.model_validate({"schema_version": 1, "research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "runner": RUNNER, "runner_sha256": sha256(Path(__file__).resolve()), "preregistration_sha256": binding["preregistration_sha256"], "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"), "conclusion": "diagnostic_only", "gate_results": {"active_version": None, "new_formal_run_count": 0, "replay_count": 24, "all_replays_exact": True, "selected_variant": selection["selected_variant"], "selection_eligible": selection["selection_eligible"], "validation_confirmed": validation["validation_confirmed"], "validation_status": validation["status"], "not_run_as_confirmation": validation["not_run_as_confirmation"]}, "metrics": {"runtime_binding": loaded["current_runtime_binding"], "recovery_binding": binding["preregistration"].parameters["recovery_binding"], "selection": selection, "validation_confirmation": validation, "risk_return": performance, "standard_validation": standard_validation, "parameter_mc": parameter_mc, "run_budget": {"new": 0, "replay": 24, "total": 24}, "runs": [base._public_run(runs[key]) for key in sorted(runs)]}, "source_result_hashes": [original_attempt(root)["sha256"], verify_sidecar(ROOT / "data/factor_research/research/r673a_runtime_score_weight_recovery_result.json")], "formal_evidence": None, "known_limits": ["R674A recovers 12 saved R674 no-stop formal manifests and 12 R673 equal control replays; it is not a new independent sample.", "The fixed 283 current-symbol pool retains survivorship/selection bias.", "R674A creates no new formal run or manifest and does not reselect parameters.", "No active, orders, paper targets, network collection or scheduled task."], "negative_knowledge": ["R674 failed in its prepublication standard-analysis path before result publication; its saved manifests remain immutable evidence."], "output_policy": base.output_policy()})
    markdown = "\n".join(["# R674A K7 no-stop 恢复诊断", "", "- 结论：`diagnostic_only`；不是生产 alpha，不启用版本。", f"- winner：`{selection['selected_variant']}`；validation：`{validation['status']}`。", "- 12 条 R674 no-stop manifest + 12 条 R673 equal control 非证据 replay；无新正式 run。", "## 限制", *[f"- {item}" for item in result.known_limits]]) + "\n"
    published = publish_research_artifacts(root / "data", preregistration_path=paths["prereg"], result=result, markdown=markdown, operation="r674a_k7_no_stop_recovery_published", attachments=attachments)
    return {**result.model_dump(mode="json"), "published": {"result_path": str(published.result_path.relative_to(root)), "result_sha256": published.result_sha256, "markdown_path": str(published.markdown_path.relative_to(root)), "markdown_sha256": published.markdown_sha256, "ledger_record_id": published.ledger_record_id}}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        print(json.dumps({"research_id": RESEARCH_ID, "research_type": RESEARCH_TYPE, "status": "recovery_design_only_no_portfolio_returns", "candidate_manifest_count": len(candidate_records()), "control_manifest_count": len(base.control_records()), "new_formal_run_count": 0, "replay_count": 24, "output_policy": base.output_policy()}, ensure_ascii=False, indent=2))
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(preflight(), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(_publish(), ensure_ascii=False, indent=2))
        except BaseException as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                _write_immutable(ATTEMPT_PATH, (json.dumps({"research_id": RESEARCH_ID, "status": "attempt_1_failed_before_result_publication", "error": f"{type(exc).__name__}: {exc}", "impact": {"result_published": False}, "created_at": datetime.now().astimezone().isoformat(timespec="seconds")}, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode())
            raise
    else:
        parser.error("choose --design-check, --freeze-preregistration, --preflight or --run")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
