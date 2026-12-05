#!/usr/bin/env python3
"""R584A: read-only packaging and reproducibility amendment for R584."""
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

RESEARCH_ID = "R584A"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r584a_packaging_amendment.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r584a_packaging_amendment_preregistration.json"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research/research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r584a_packaging_amendment_result.json"
MARKDOWN = RESEARCH / "r584a_packaging_amendment_result.md"
R584_PREREG = RESEARCH / "r584_financial_turnover_portfolio_preregistration.json"
R584_RESULT = RESEARCH / "r584_financial_turnover_portfolio_result.json"
R584_MARKDOWN = RESEARCH / "r584_financial_turnover_portfolio_result.md"
R584_CURVES = RESEARCH / "r584_financial_turnover_portfolio_curves.csv"
R584_RUNNER = ROOT / "scripts/research_r584_financial_turnover_portfolio.py"
LEDGER = DATA / "factor_research/ledger/records.jsonl"
ORIGINAL_RECORD_ID = "lr_42fef7179d6e99e8af1f9dd9"
EXPECTED_RESULT = "5e2a479a1c82c2d8de7938fdd62cf8b9d27075abad743973a834507d9e3bc32a"
EXPECTED_CURVES = "7723ea32b383462419aa18dab56fafb7b492c20cd71786c976cfec635683e42e"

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
    raise RuntimeError("original R584 record not found")

def measure() -> dict[str, Any]:
    row = record()
    fp = row["input_fingerprints"]
    hashes = {
        "preregistration": verify_sidecar(R584_PREREG),
        "result": verify_sidecar(R584_RESULT),
        "markdown": verify_sidecar(R584_MARKDOWN),
        "curves": verify_sidecar(R584_CURVES),
        "runner": sha256(R584_RUNNER),
    }
    checks = {
        "record_id": row["record_id"] == ORIGINAL_RECORD_ID,
        "research_id": fp["research_id"] == "R584",
        "result_bound": fp["result_sha256"] == hashes["result"],
        "markdown_bound": fp["markdown_sha256"] == "sha256:" + hashes["markdown"],
        "curves_bound": fp["attachments"][R584_CURVES.name] == hashes["curves"],
        "result_pinned": hashes["result"] == EXPECTED_RESULT,
        "curves_pinned": hashes["curves"] == EXPECTED_CURVES,
        "original_rejected": row["verdict"] == "rejected",
        "no_passing_variants": json.loads(R584_RESULT.read_text())["metrics"]["passing_variants"] == [],
    }
    return {"hashes": hashes, "checks": checks}

def prereg(hashes: dict[str, str]) -> ResearchPreregistration:
    if not PREREG.exists():
        payload = ResearchPreregistration(
            research_id=RESEARCH_ID, research_type=RESEARCH_TYPE,
            question="Can the R584 packaging correction be verified without changing its scientific result?",
            hypothesis="Original artifact hashes, CSV bytes, gates, and metrics remain unchanged; only the unused loop binding is cleaned.",
            study_scope="research_only", runner=RUNNER,
            runner_sha256=sha256(Path(__file__).resolve()),
            data_source="project_frozen_r584_result_and_ledger_record",
            input_hashes={
                "r584_preregistration": hashes["preregistration"],
                "r584_result": hashes["result"], "r584_markdown": hashes["markdown"],
                "r584_curves": hashes["curves"], "r584_original_runner": json.loads(R584_PREREG.read_text())["runner_sha256"],
                "r584_ledger_record": ORIGINAL_RECORD_ID,
            },
            parameters={
                "standard_validation": {
                    "suite_version": "v1",
                    "gbm": {"required": False, "status": "not_applicable", "reason": "read-only attribution"},
                    "parameter_mc": {"required": False, "status": "not_applicable", "reason": "no parameter search"},
                },
                "portfolio_rerun": False, "original_result_unchanged": True,
                "original_curves_unchanged": True, "amended_runner_sha256": hashes["runner"],
            },
            sample={"original_research_id": "R584", "original_record_id": ORIGINAL_RECORD_ID},
            execution=ResearchExecutionContext(matching="not_applicable", cost_multiplier=1.0, leverage="none", max_exposure_pct=1.0),
            gates={"require_original_hashes": True, "require_csv_reproduction": True, "require_no_metric_change": True},
            falsification_checks=["Original result and attachment bytes must match their sidecars and ledger record.", "The amended runner must reproduce the original CSV bytes exactly.", "No original result or ledger record may be overwritten."],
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
    spec = importlib.util.spec_from_file_location("r584_amended_runner", R584_RUNNER)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load R584 runner")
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
    csv_bytes = module._summary_csv(original["metrics"]["baseline_windows"], original["metrics"]["variants"])
    checks = dict(measured["checks"])
    checks.update({
        "csv_reproduced_exactly": csv_bytes == R584_CURVES.read_bytes(),
        "original_curves_sha256": digest(csv_bytes) == EXPECTED_CURVES,
        "original_result_bytes_unchanged": sha256(R584_RESULT) == EXPECTED_RESULT,
        "original_conclusion_rejected": original["conclusion"] == "rejected",
        "amended_runner_differs_from_original": sha256(R584_RUNNER) != json.loads(R584_PREREG.read_text())["runner_sha256"],
    })
    if not all(checks.values()):
        raise RuntimeError(f"R584A checks failed: {checks}")
    if args.preflight:
        print(json.dumps({"checks": checks, "curves_sha256": digest(csv_bytes)}, indent=2))
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R584A result exists")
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
            "original_curves_sha256": measured["hashes"]["curves"],
            "amended_runner_sha256": measured["hashes"]["runner"],
            "csv_bytes_reproduced": True,
            "original_result_conclusion": original["conclusion"],
            "original_passing_variants": original["metrics"]["passing_variants"],
            "original_increment_tests": original["metrics"]["increment_tests"],
            "supersedes_record_id": ORIGINAL_RECORD_ID,
            "standard_validation": receipt,
            "audit_research_classification": "attribution_packaging",
        },
        source_result_hashes=[measured["hashes"]["result"], measured["hashes"]["markdown"], measured["hashes"]["curves"]],
        formal_evidence=None,
        known_limits=["This is packaging-only attribution; no portfolio rerun or new factor test is performed.", "The original R584 result, curves attachment, and original ledger record remain immutable; the rejected conclusion is unchanged.", "The amended R584 runner is bound by this amendment, not retroactively to R584.", "No active version, orders, paper target, or production enablement is produced."],
        negative_knowledge=["No scientific conclusion changed; R584 passing_variants remains empty.", "The original two-newline CSV attachment remains authoritative; the amended renderer reproduces it exactly."],
        output_policy=ResearchOutputPolicy(),
    )
    if validate_result_for_preregistration(registration, result, preregistration_sha256=sha256(PREREG)):
        raise RuntimeError("result/preregistration mismatch")
    markdown = "\n".join([
        "# R584A — R584 打包修订", "",
        "仅记录未使用循环变量清理与确定性复现；不重跑组合，不改变 R584 的 rejected 结论。", "",
        "## 核验", "", *[f"- {k}: {v}" for k, v in checks.items()], "",
        f"- 原 R584 记录：`{ORIGINAL_RECORD_ID}`",
        f"- 原 result SHA-256：`{measured['hashes']['result']}`",
        f"- 原 curves SHA-256：`{measured['hashes']['curves']}`",
        f"- 修订后 runner SHA-256：`{measured['hashes']['runner']}`", "",
        "原文件和原始台账记录保持不可变；本记录以 supersedes_record_id 关联原记录。", "",
    ])
    # Draft R584A bindings published before the final runner correction remain
    # in the append-only ledger. Bind the current record to supersede them.
    result_raw = (json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    markdown_raw = markdown.encode()
    write_immutable(RESULT, result_raw)
    write_immutable(MARKDOWN, markdown_raw)
    # This binding intentionally carries the supersedes relation, which the
    # generic publisher cannot represent; append directly to the ledger.
    from app.factor_research.ledger import ResearchLedger
    record = ResearchLedger(DATA).append(
        "r584a_packaging_amendment_supersedes_record_v2",
        payload={
            "verdict": result.conclusion,
            "reason": "R584A binds the final packaging amendment to the original R584 record without changing its immutable result.",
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
