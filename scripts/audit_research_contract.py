#!/usr/bin/env python3
"""Audit mandatory research-contract conformance for repository runners."""

from __future__ import annotations

import ast
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    STANDARD_VALIDATION_EFFECTIVE_AT,
    ResearchPreregistration,
    ResearchResultEnvelope,
    validate_result_for_preregistration,
)
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402

RESEARCH = ROOT / "data/factor_research/research"
GRANDFATHER = RESEARCH / "research_contract_grandfather_2026-11-24.json"
DECLARATION_AMENDMENT = RESEARCH / "research_contract_declaration_amendment.json"
OUTPUT = RESEARCH / "research_contract_audit_2026-11-24.json"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{digest(path)}  {path.name}\n", encoding="ascii"
    )


def runner_paths(root: Path) -> list[Path]:
    return sorted((root / "scripts").glob("research_*.py")) + sorted(
        (root / "data/strategies/ai/.iterations").rglob("evidence/run_*.py")
    )


def top_level_assignments(path: Path) -> dict[str, Any]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result: dict[str, Any] = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        try:
            result[target.id] = ast.literal_eval(node.value)
        except (ValueError, SyntaxError):
            continue
    return result


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _load_declaration_amendments(
    root: Path,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Load declaration-only exemptions for immutable published runners."""
    path = root / DECLARATION_AMENDMENT.relative_to(ROOT)
    if not path.exists():
        return {}, []
    relative = _relative(root, path)
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        return {}, [f"declaration_amendment_sidecar_invalid:{relative}"]
    try:
        if side.read_text(encoding="ascii").split()[0] != digest(path):
            return {}, [f"declaration_amendment_sidecar_invalid:{relative}"]
        payload = json.loads(path.read_text(encoding="utf-8"))
        rows = payload["rows"]
        if (
            payload.get("schema_version") != 1
            or payload.get("count") != len(rows)
            or not isinstance(rows, list)
        ):
            return {}, [f"declaration_amendment_invalid:{relative}"]
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, KeyError, TypeError):
        return {}, [f"declaration_amendment_invalid:{relative}"]

    amendments: dict[str, dict[str, Any]] = {}
    errors: list[str] = []
    for row in rows:
        if not isinstance(row, dict):
            errors.append(f"declaration_amendment_invalid:{relative}")
            continue
        runner = row.get("path")
        if not isinstance(runner, str) or runner in amendments:
            errors.append(f"declaration_amendment_invalid:{relative}")
            continue
        required = ("sha256", "research_type", "preregistration", "reason")
        if not all(isinstance(row.get(key), str) and row[key] for key in required):
            errors.append(f"declaration_amendment_invalid:{relative}")
            continue
        amendments[runner] = row
    return amendments, errors


def _load_prereg(root: Path, relative: str, runner_sha: str) -> tuple[ResearchPreregistration | None, str | None]:
    path = root / relative
    if not path.is_file():
        return None, f"preregistration_missing:{relative}"
    side = path.with_name(path.name + ".sha256")
    if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(path):
        return None, f"preregistration_sidecar_invalid:{relative}"
    try:
        payload = ResearchPreregistration.model_validate_json(path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        return None, f"preregistration_invalid:{relative}:{exc}"
    if payload.runner_sha256 != runner_sha:
        return None, f"preregistration_runner_hash_mismatch:{relative}"
    return payload, None


def _failed_attempt_errors(
    root: Path, prereg_relative: str, runner_sha: str
) -> tuple[bool, list[str]]:
    """Recognize a bound failed attempt without weakening live contracts."""
    prereg_path = root / prereg_relative
    stem = prereg_path.name.removesuffix("_preregistration.json")
    round_prefix = stem.split("_", 1)[0]
    candidates = sorted(prereg_path.parent.glob(f"{round_prefix}_attempt*.json"))
    for path in candidates:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if payload.get("attempted_preregistration") != prereg_relative:
            continue
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(path):
            return True, [f"failed_attempt_sidecar_invalid:{_relative(root, path)}"]
        status = str(payload.get("status") or "")
        if not (
            status.startswith("attempt_")
            and status.endswith("_failed_before_result_publication")
        ):
            # Other attempt records (for example a published result with a CLI
            # failure) remain governed by the normal result contract.
            continue
        if payload.get("attempted_preregistration_sha256") != digest(prereg_path):
            return True, [f"failed_attempt_preregistration_hash_mismatch:{_relative(root, path)}"]
        if payload.get("attempted_runner_sha256") != runner_sha:
            return True, [f"failed_attempt_runner_hash_mismatch:{_relative(root, path)}"]
        if (payload.get("impact") or {}).get("result_published") is not False:
            return True, [f"failed_attempt_result_not_false:{_relative(root, path)}"]
        result_path = prereg_path.with_name(stem + "_result.json")
        markdown_path = prereg_path.with_name(stem + "_result.md")
        if result_path.exists() or markdown_path.exists():
            return True, [f"failed_attempt_has_published_result:{_relative(root, path)}"]
        return True, []
    return False, []


def _published_amendment_errors(
    root: Path, prereg_relative: str, runner_sha: str
) -> tuple[bool, list[str]]:
    """Recognize a runner-only amendment whose published result is immutable.

    The event must bind the attempted preregistration and current runner bytes,
    the immutable result path/hash, and the replacement research record.  This
    state does not waive the result contract or allow a result to be rewritten.
    """
    prereg_path = root / prereg_relative
    stem = prereg_path.name.removesuffix("_preregistration.json")
    round_prefix = stem.split("_", 1)[0]
    for path in sorted(prereg_path.parent.glob(f"{round_prefix}_attempt*.json")):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            continue
        if payload.get("attempted_preregistration") != prereg_relative:
            continue
        side = path.with_name(path.name + ".sha256")
        if not side.is_file() or side.read_text(encoding="ascii").split()[0] != digest(path):
            return True, [f"published_amendment_sidecar_invalid:{_relative(root, path)}"]
        status = str(payload.get("status") or "")
        if not (
            status.startswith("attempt_")
            and status.endswith("_failed_after_result_publication")
            and payload.get("attempted_runner_sha256")
            and payload.get("amended_runner_sha256")
            and payload.get("published_result_sha256")
            and payload.get("superseded_by_research_id")
        ):
            continue
        if payload.get("attempted_preregistration_sha256") != digest(prereg_path):
            return True, [f"published_amendment_preregistration_hash_mismatch:{_relative(root, path)}"]
        if payload.get("amended_runner_sha256") != runner_sha:
            return True, [f"published_amendment_runner_hash_mismatch:{_relative(root, path)}"]
        result_path = prereg_path.with_name(stem + "_result.json")
        markdown_path = prereg_path.with_name(stem + "_result.md")
        if not result_path.is_file() or not markdown_path.is_file():
            return True, [f"published_amendment_result_missing:{_relative(root, path)}"]
        expected_result = payload.get("published_result_sha256")
        if expected_result != digest(result_path):
            return True, [f"published_amendment_result_hash_mismatch:{_relative(root, path)}"]
        if payload.get("superseded_by_research_id") is None:
            return True, [f"published_amendment_replacement_missing:{_relative(root, path)}"]
        return True, []
    return False, []


def _result_errors(
    root: Path, prereg: ResearchPreregistration, prereg_path: Path
) -> list[str]:
    stem = prereg_path.name.removesuffix("_preregistration.json")
    result_path = prereg_path.with_name(stem + "_result.json")
    markdown_path = prereg_path.with_name(stem + "_result.md")
    errors: list[str] = []
    for path in (result_path, markdown_path):
        side = path.with_name(path.name + ".sha256")
        if not path.is_file() or not side.is_file():
            errors.append(f"result_artifact_missing:{_relative(root, path)}")
        elif side.read_text(encoding="ascii").split()[0] != digest(path):
            errors.append(f"result_sidecar_invalid:{_relative(root, path)}")
    if errors:
        return errors
    try:
        result = ResearchResultEnvelope.model_validate_json(result_path.read_bytes())
    except Exception as exc:  # noqa: BLE001
        return [f"result_invalid:{_relative(root, result_path)}:{exc}"]
    errors.extend(
        f"result_contract:{message}"
        for message in validate_result_for_preregistration(
            prereg, result, preregistration_sha256=digest(prereg_path)
        )
    )
    return errors


def audit_repository(root: Path) -> dict[str, Any]:
    grandfather_path = root / "data/factor_research/research/research_contract_grandfather_2026-11-24.json"
    grandfather = json.loads(grandfather_path.read_text(encoding="utf-8"))
    frozen = {row["path"]: row["sha256"] for row in grandfather["rows"]}
    amendments, amendment_errors = _load_declaration_amendments(root)
    rows: list[dict[str, Any]] = []
    errors: list[str] = list(amendment_errors)
    for path in runner_paths(root):
        relative = _relative(root, path)
        current = digest(path)
        assigned = top_level_assignments(path)
        declared_type = assigned.get("RESEARCH_TYPE")
        declared_prereg = assigned.get("RESEARCH_PREREGISTRATION")
        amendment = amendments.get(relative)
        if amendment is not None:
            if amendment["sha256"] != current:
                errors.append(f"declaration_amendment_runner_hash_mismatch:{relative}")
            else:
                declared_type = amendment["research_type"]
                declared_prereg = amendment["preregistration"]
        grandfathered = frozen.get(relative) == current
        if grandfathered:
            rows.append({
                "path": relative,
                "sha256": current,
                "status": "legacy_grandfathered",
                "contract_required": False,
            })
            continue
        if relative in frozen:
            errors.append(f"grandfathered_runner_changed:{relative}")
        if not isinstance(declared_type, str) or not isinstance(declared_prereg, str):
            errors.append(f"contract_declarations_missing:{relative}")
            rows.append({
                "path": relative,
                "sha256": current,
                "status": "contract_required",
                "contract_required": True,
            })
            continue
        prereg, prereg_error = _load_prereg(root, declared_prereg, current)
        if prereg_error:
            failed, failed_errors = _failed_attempt_errors(root, declared_prereg, current)
            if failed:
                errors.extend(failed_errors)
                rows.append({
                    "path": relative,
                    "sha256": current,
                    "status": "failed_attempt" if not failed_errors else "contract_invalid",
                    "research_type": declared_type,
                    "preregistration": declared_prereg,
                    "contract_required": True,
                })
                continue
            published_amendment, published_errors = _published_amendment_errors(root, declared_prereg, current)
            if published_amendment:
                errors.extend(published_errors)
                rows.append({
                    "path": relative,
                    "sha256": current,
                    "status": "published_amendment" if not published_errors else "contract_invalid",
                    "research_type": declared_type,
                    "preregistration": declared_prereg,
                    "contract_required": True,
                })
                continue
            errors.append(prereg_error)
        failed, failed_errors = _failed_attempt_errors(root, declared_prereg, current)
        if failed:
            errors.extend(failed_errors)
            rows.append({
                "path": relative,
                "sha256": current,
                "status": "failed_attempt" if not failed_errors else "contract_invalid",
                "research_type": declared_type,
                "preregistration": declared_prereg,
                "contract_required": True,
            })
            continue
        if prereg is not None and prereg.research_type != declared_type:
            errors.append(f"research_type_mismatch:{relative}")
        runner_text = path.read_text(encoding="utf-8")
        if prereg is not None and prereg.created_at >= STANDARD_VALIDATION_EFFECTIVE_AT:
            declaration = prereg.parameters.get("standard_validation") or {}
            gbm_decl = declaration.get("gbm") or {}
            parameter_decl = declaration.get("parameter_mc") or {}
            if gbm_decl.get("required") is True and not any(
                token in runner_text
                for token in (
                    "run_fixed_score_path(",
                    "run_policy_path(",
                    "run_standard_gbm",
                    "run_standard_validation",
                    "gbm.generate_synthetic_market(",
                )
            ):
                errors.append(f"standard_gbm_call_missing:{relative}")
            if parameter_decl.get("required") is True and "select_standard_parameter(" not in runner_text:
                errors.append(f"standard_parameter_mc_call_missing:{relative}")
        result_errors = (
            _result_errors(root, prereg, root / declared_prereg)
            if prereg is not None
            else []
        )
        errors.extend(result_errors)
        rows.append({
            "path": relative,
            "sha256": current,
            "status": "contract_valid" if not prereg_error and not result_errors else "contract_invalid",
            "research_type": declared_type,
            "preregistration": declared_prereg,
            "contract_required": True,
        })
    trial_audit = TrialRegistry(root / "data").audit()
    errors.extend(trial_audit["errors"])
    return {
        "schema_version": 1,
        "generated_at": "2026-11-24",
        "gates": {
            "contract_errors": len(errors),
            "grandfathered": sum(row["status"] == "legacy_grandfathered" for row in rows),
            "contract_valid": sum(row["status"] == "contract_valid" for row in rows),
            "contract_invalid": sum(row["status"] == "contract_invalid" for row in rows),
            "contract_required": sum(row["status"] == "contract_required" for row in rows),
            "failed_attempt": sum(row["status"] == "failed_attempt" for row in rows),
            "trial_registry_errors": len(trial_audit["errors"]),
            "trial_families_closed": sum(
                row["closed"] for row in trial_audit["families"].values()
            ),
        },
        "trial_registry": trial_audit,
        "errors": errors,
        "runners": rows,
    }


def main() -> int:
    payload = audit_repository(ROOT)
    raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    OUTPUT.write_text(raw, encoding="utf-8")
    sidecar(OUTPUT)
    print(json.dumps({"output": OUTPUT.relative_to(ROOT).as_posix(), **payload["gates"]}))
    return 1 if payload["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
