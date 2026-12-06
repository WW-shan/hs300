#!/usr/bin/env python3
"""R601A: read-only packaging amendment for R601 (standard parameter MC diagnostic call)."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))
from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R601A"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r601a_packaging_amendment.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r601a_packaging_amendment_preregistration.json"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research/research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r601a_packaging_amendment_result.json"
MARKDOWN = RESEARCH / "r601a_packaging_amendment_result.md"
R584_PREREG = RESEARCH / "r601_r578_parameter_grid_preregistration.json"
R584_RESULT = RESEARCH / "r601_r578_parameter_grid_result.json"
R584_MARKDOWN = RESEARCH / "r601_r578_parameter_grid_result.md"
R584_RUNNER = ROOT / "scripts/research_r601_r578_parameter_grid.py"
LEDGER = DATA / "factor_research/ledger/records.jsonl"
ORIGINAL_RECORD_ID = "lr_6a1a9df7382f00f1a47efdb8"
EXPECTED_RESULT = "950b98a1a2f9bfdb3790de955cb0fd8cafdb1f4ea7647bddfb94c5f4813a81ed"

def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def sha256(path: Path) -> str:
    return digest(path.read_bytes())

def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()

def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(relative(path))
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {relative(sidecar)}")
    return parts[0]

def write_immutable(path: Path, raw: bytes) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(relative(path))
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    sidecar.write_text(f"{digest(raw)}  {path.name}\n", encoding="ascii")

def record() -> dict[str, Any]:
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        if row.get("record_id") == ORIGINAL_RECORD_ID:
            return row
    raise RuntimeError("original R601 record not found")

def measure() -> dict[str, Any]:
    row = record()
    fp = row["input_fingerprints"]
    hashes = {
        "preregistration": verify_sidecar(R584_PREREG),
        "result": verify_sidecar(R584_RESULT),
        "markdown": verify_sidecar(R584_MARKDOWN),
        "runner": sha256(R584_RUNNER),
    }
    original = json.loads(R584_RESULT.read_text())
    checks = {
        "record_id": row["record_id"] == ORIGINAL_RECORD_ID,
        "research_id": fp["research_id"] == "R601",
        "result_bound": fp["result_sha256"] == hashes["result"],
        "markdown_bound": fp["markdown_sha256"] == "sha256:" + hashes["markdown"],
        "result_pinned": hashes["result"] == EXPECTED_RESULT,
        "original_rejected": row["verdict"] == "rejected",
        "no_primary_selected": original["gate_results"]["checks"]["primary_selected"] is False,
        "amended_runner_has_standard_call": "select_standard_parameter(" in R584_RUNNER.read_text(),
    }
    return {"hashes": hashes, "checks": checks}

def prereg(hashes: dict[str, str]) -> ResearchPreregistration:
    if not PREREG.exists():
        payload = ResearchPreregistration(
            research_id=RESEARCH_ID, research_type=RESEARCH_TYPE,
            question="Can the R601 standard-parameter-MC diagnostic-call amendment be verified without changing its scientific result?",
            hypothesis="Original artifact hashes, gates, and metrics remain unchanged; the amended runner only adds a diagnostic select_standard_parameter call in the no-primary branch.",
            study_scope="research_only", runner=RUNNER,
            runner_sha256=sha256(Path(__file__).resolve()),
            data_source="project_frozen_r584_result_and_ledger_record",
            input_hashes={
                "r584_preregistration": hashes["preregistration"],
                "r584_result": hashes["result"], "r584_markdown": hashes["markdown"],
                "r584_original_runner": json.loads(R584_PREREG.read_text())["runner_sha256"],
                "r584_ledger_record": ORIGINAL_RECORD_ID,
            },
            parameters={
                "standard_validation": {
                    "suite_version": "v1",
                    "gbm": {"required": False, "status": "not_applicable", "reason": "read-only attribution"},
                    "parameter_mc": {"required": False, "status": "not_applicable", "reason": "no parameter search"},
                },
                "portfolio_rerun": False, "original_result_unchanged": True,
                "amended_runner_sha256": hashes["runner"],
            },
            sample={"original_research_id": "R584", "original_record_id": ORIGINAL_RECORD_ID},
            execution=ResearchExecutionContext(matching="not_applicable", cost_multiplier=1.0, leverage="none", max_exposure_pct=1.0),
            gates={"require_original_hashes": True, "require_standard_call_present": True, "require_no_metric_change": True},
            falsification_checks=["Original result bytes must match their sidecars and ledger record.", "The amended runner must contain a real select_standard_parameter call.", "The diagnostic selection must not change the BH-first gate or the rejected conclusion.", "No original result or ledger record may be overwritten."],
            output_policy=ResearchOutputPolicy(), created_at=datetime.now().astimezone(),
        )
        raw = (json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
        write_immutable(PREREG, raw)
    verify_sidecar(PREREG)
    payload = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    if payload.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("amendment runner hash mismatch")
    return payload

def load_runner() -> Any:
    spec = importlib.util.spec_from_file_location("r601_amended_runner", R584_RUNNER)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load R601 runner")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    measured = measure()
    if not all(measured["checks"].values()):
        raise RuntimeError(f"original binding failed: {measured['checks']}")
    registration = prereg(measured["hashes"])
    if args.freeze_preregistration:
        print(json.dumps({"preregistration": relative(PREREG)}))
        return 0
    module = load_runner()
    original = json.loads(R584_RESULT.read_text(encoding="utf-8"))
    points = original["metrics"]["points"]
    diagnostic = module.standard_parameter_mc_diagnostic(points)
    checks = dict(measured["checks"])
    checks.update({
        "diagnostic_recomputed": diagnostic["status"] == "diagnostic_only",
        "diagnostic_not_used_for_gate": diagnostic["not_used_for_bh_first_gate"] is True,
        "diagnostic_recent_unused": diagnostic["recent_used_for_selection"] is False,
        "original_result_bytes_unchanged": sha256(R584_RESULT) == EXPECTED_RESULT,
        "original_conclusion_rejected": original["conclusion"] == "rejected",
        "amended_runner_differs_from_original": sha256(R584_RUNNER) != json.loads(R584_PREREG.read_text())["runner_sha256"],
    })
    if not all(checks.values()):
        raise RuntimeError(f"R601A checks failed: {checks}")
    if args.preflight:
        print(json.dumps({"checks": checks, "diagnostic_selected": diagnostic["selected"]}, indent=2, default=str))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R601A result exists")
    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable", "reason": "read-only packaging attribution"},
        parameter_mc={"status": "not_applicable", "reason": "no parameter search"}, artifacts=[],
    )
    if not check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)["pass"]:
        raise RuntimeError("standard validation receipt invalid")
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID, research_type=RESEARCH_TYPE, runner=RUNNER,
        runner_sha256=registration.runner_sha256, preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(), conclusion="watch_only",
        gate_results={"pass": True, "checks": checks, "portfolio_metrics_changed": False},
        metrics={
            "original_record_id": ORIGINAL_RECORD_ID,
            "original_result_sha256": measured["hashes"]["result"],
            "amended_runner_sha256": measured["hashes"]["runner"],
            "standard_parameter_mc_diagnostic": diagnostic,
            "original_result_conclusion": original["conclusion"],
            "original_gate_checks": original["gate_results"]["checks"],
            "supersedes_record_id": ORIGINAL_RECORD_ID,
            "standard_validation": receipt,
            "audit_research_classification": "attribution_packaging",
        },
        source_result_hashes=[measured["hashes"]["result"], measured["hashes"]["markdown"]],
        formal_evidence=None,
        known_limits=["This is packaging-only attribution; no portfolio rerun or new factor test is performed.", "The original R601 result and original ledger record remain immutable; the rejected conclusion is unchanged.", "The amended R601 runner is bound by this amendment, not retroactively to R601.", "The diagnostic standard selector does not know the BH-first gate; its output is a comparator only.", "No active version, orders, paper target, or production enablement is produced."],
        negative_knowledge=["No scientific conclusion changed; R601 remains rejected with no primary selected.", "The standard selector picks a train-economic point but it never passes the BH-first gate; the diagnostic does not rescue any candidate."],
        output_policy=ResearchOutputPolicy(),
    )
    if validate_result_for_preregistration(registration, result, preregistration_sha256=sha256(PREREG)):
        raise RuntimeError("result/preregistration mismatch")
    markdown = "\n".join([
        "# R601A — R601 打包修订（标准参数 MC 诊断调用）", "",
        "仅记录 no-primary 分支新增 select_standard_parameter 诊断调用；不重跑网格，不改变 R601 的 rejected 结论。", "",
        "## 核验", "", *[f"- {k}: {v}" for k, v in checks.items()], "",
        f"- 原 R601 记录：`{ORIGINAL_RECORD_ID}`",
        f"- 原 result SHA-256：`{measured['hashes']['result']}`",
        f"- 修订后 runner SHA-256：`{measured['hashes']['runner']}`", "",
        "原文件和原始台账记录保持不可变；本记录以 supersedes_record_id 关联原记录。", "",
    ])
    # Draft R601A bindings published before the final runner correction remain
    # in the append-only ledger. Bind the current record to supersede them.
    result_raw = (json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    markdown_raw = markdown.encode()
    write_immutable(RESULT, result_raw)
    write_immutable(MARKDOWN, markdown_raw)
    # This binding intentionally carries the supersedes relation, which the
    # generic publisher cannot represent; append directly to the ledger.
    from app.factor_research.ledger import ResearchLedger
    record = ResearchLedger(DATA).append(
        "r601a_packaging_amendment_supersedes_record_v1",
        payload={
            "verdict": result.conclusion,
            "reason": "R601A binds the standard-MC diagnostic-call amendment to the original R601 record without changing its immutable result.",
            "supersedes_record_id": ORIGINAL_RECORD_ID,
            "input_fingerprints": {
                "research_type": RESEARCH_TYPE, "research_id": RESEARCH_ID,
                "preregistration_sha256": sha256(PREREG),
                "runner_sha256": sha256(Path(__file__).resolve()),
                "result_sha256": digest(result_raw),
                "markdown_sha256": digest(markdown_raw),
                "original_record_id": ORIGINAL_RECORD_ID,
            },
            "metrics": result.metrics,
        },
    )
    print(json.dumps({"research_id": RESEARCH_ID, "result": relative(RESULT), "ledger_record_id": record.record_id, "checks": checks}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
