"""R804A input-only bindings shared by the terminal and macro entries.

The helper deliberately stops at R803's pure-leaf input preflight.  It never
loads returns, runs a matcher, creates a portfolio, or publishes evidence.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
R803_RUNNER = ROOT / "scripts/preflight_r803_real_inputs.py"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(raw).hexdigest()


def _load_r803(root: Path) -> Any:
    scripts = root / "scripts"
    backend = root / "backend"
    for path in (scripts, backend):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    import preflight_r803_real_inputs as r803

    return r803


def _required_bindings(report: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    bindings = report.get("input_bindings")
    fingerprints = report.get("fingerprints")
    if not isinstance(bindings, dict) or not isinstance(fingerprints, dict):
        raise ValueError("R803 report is missing input_bindings or fingerprints")
    required_bindings = (
        "extended_factor_and_macro_dataset",
        "formula_definitions",
    )
    for key in required_bindings:
        if not isinstance(bindings.get(key), dict) or not bindings[key]:
            raise ValueError(f"R803 binding is missing {key}")
    macro = fingerprints.get("macro_source_value_sha256")
    if not isinstance(macro, dict) or not macro:
        raise ValueError("R803 fingerprints.macro_source_value_sha256 is missing")
    return bindings, fingerprints


def artifact_from_report(report: dict[str, Any], *, root: Path = ROOT) -> dict[str, Any]:
    bindings, fingerprints = _required_bindings(report)
    body: dict[str, Any] = {
        "schema_version": 1,
        "research_type": "feasibility_probe",
        "scope": "r803_real_input_macro_gate_pure_leaf_bindings_only",
        "r803_runner": R803_RUNNER.relative_to(root).as_posix(),
        "r803_runner_sha256": sha256_file(R803_RUNNER),
        "input_bindings": {
            "extended_factor_and_macro_dataset": bindings["extended_factor_and_macro_dataset"],
            "formula_definitions": bindings["formula_definitions"],
        },
        "fingerprints": {
            "macro_source_value_sha256": fingerprints["macro_source_value_sha256"],
            "old_gate_sha256": fingerprints.get("old_gate_sha256"),
            "new_gate_sha256": fingerprints.get("new_gate_sha256"),
        },
        "real_input_preflight_run": bool(report.get("real_input_preflight_run")),
        "historical_pit_pass": False,
        "paper_migration_complete": False,
        "returns_computed": False,
        "limitations": [
            "R803 input bindings only; no IC, returns, matcher, account, order, publication, or activation.",
            "Macro inputs remain reconstruction_proxy and do not establish historical PIT or independent OOS evidence.",
        ],
    }
    body["content_sha256"] = canonical_sha256(body)
    return body


def build_r803_artifact(root: Path = ROOT) -> dict[str, Any]:
    report = _load_r803(root).build_report(root)
    return artifact_from_report(report, root=root)


def validate_r803_artifact(artifact: dict[str, Any], *, root: Path = ROOT) -> dict[str, Any]:
    if artifact.get("schema_version") != 1 or artifact.get("research_type") != "feasibility_probe":
        raise ValueError("unsupported R803 artifact schema")
    expected = artifact.get("content_sha256")
    body = {key: value for key, value in artifact.items() if key != "content_sha256"}
    if expected != canonical_sha256(body):
        raise ValueError("R803 artifact content SHA-256 mismatch")
    runner_path = root / "scripts/preflight_r803_real_inputs.py"
    if artifact.get("r803_runner_sha256") != sha256_file(runner_path):
        raise ValueError("R803 runner SHA-256 mismatch")
    _required_bindings(artifact)
    if artifact.get("returns_computed") is not False:
        raise ValueError("R803 artifact must declare returns_computed=false")
    return artifact


def write_artifact(path: Path, artifact: dict[str, Any]) -> str:
    if path.exists() or path.is_symlink() or path.parent.resolve() != Path("/tmp").resolve():
        raise ValueError("artifact output must be a new direct /tmp file")
    path.write_text(json.dumps(artifact, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return sha256_file(path)


def preregistration_payload(*, research_id: str, runner: str, runner_sha256: str, axis: str, artifact: dict[str, Any] | None, artifact_sha256: str | None) -> dict[str, Any]:
    macro_binding: dict[str, Any]
    if axis == "macro":
        if artifact is None or artifact_sha256 is None:
            raise ValueError("macro preregistration requires an R803 artifact")
        validate_r803_artifact(artifact)
        macro_binding = {
            "status": "required",
            "artifact_sha256": artifact_sha256,
            "artifact_content_sha256": artifact["content_sha256"],
            "extended_factor_and_macro_dataset": artifact["input_bindings"]["extended_factor_and_macro_dataset"],
            "formula_definitions": artifact["input_bindings"]["formula_definitions"],
            "macro_source_value_sha256": artifact["fingerprints"]["macro_source_value_sha256"],
        }
    else:
        macro_binding = {"status": "not_applicable", "reason": "T-R714A terminal axis fixes macro input and does not compare macro calibration"}
    now = datetime.now(UTC).isoformat(timespec="seconds")
    return {
        "research_id": research_id,
        "research_type": "diagnostic_simulation",
        "study_scope": "research_only",
        "runner": runner,
        "runner_sha256": runner_sha256,
        "data_source": "project_historical_snapshot",
        "input_hashes": {
            "r803_macro_binding_sha256": canonical_sha256(macro_binding),
            **({"r803_artifact_sha256": artifact_sha256} if artifact_sha256 else {}),
        },
        "question": "R804A input binding preflight for a single frozen comparison axis.",
        "hypothesis": "Input bindings are complete and fail closed before any return run.",
        "parameters": {
            "axis": axis,
            "macro_binding": macro_binding,
            "run_status": "blocked_pending_research_review_and_verified_push",
            "freeze_only_pending": True,
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {"required": False, "status": "not_applicable", "reason": "No portfolio path"},
                "parameter_mc": {"required": False, "status": "not_applicable", "reason": "No search path"},
            },
        },
        "sample": {"fixed_symbols": 283, "cutoff": "2026-11-05", "historical_pit_claim": False, "survivorship_bias": True},
        "execution": {"matching": "open_t+1", "cost_multiplier": 2.0, "leverage": "none", "max_exposure_pct": 1.0},
        "gates": {"known_limits": ["Input-only preflight; no returns, IC, matcher, account, order, publication, or activation."], "execution_enabled": False, "run_status": "blocked_pending_research_review_and_verified_push", "macro_applicability": macro_binding["status"]},
        "falsification_checks": ["Fail closed when the R803 artifact, artifact SHA, macro source fingerprint, formula definitions, or extended factor and macro dataset binding is missing or changed."],
        "output_policy": {"active_version": None, "orders_generated": False, "paper_target_generated": False, "production_enabled": False},
        "created_at": now,
    }

