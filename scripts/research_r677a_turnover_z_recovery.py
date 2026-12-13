#!/usr/bin/env python3
"""R677A recovery for the R677 preflight prepare_candidate_bindings adapter bug.

R677's experiment, data bindings, candidate, selection and publisher remain
unchanged. R677A only routes prepare_candidate_bindings to the private R675
runner and records the failed R677 preflight attempt as non-result evidence.
"""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r677_turnover_z_rank_residual as base  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R677A"
RUNNER = "scripts/research_r677a_turnover_z_recovery.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r677a_turnover_z_preregistration.json"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r677a_turnover_z_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r677a_turnover_z_attempt.json"
TEST_PATH = ROOT / "backend/tests/test_research_r677a_turnover_z_recovery.py"

FAILED_R677_RUNNER = ROOT / "scripts/research_r677_turnover_z_rank_residual.py"
FAILED_R677_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r677_turnover_z_preregistration.json"
)
FAILED_R677_PREFLIGHT_ATTEMPT = (
    ROOT / "data/factor_research/research/r677_turnover_z_preflight_attempt1.json"
)
FAILED_R677_TEST = ROOT / "backend/tests/test_research_r677_turnover_z_rank_residual.py"
FAILED_R677_SPEC = ROOT / "docs/superpowers/specs/2026-12-13-r677-turnover-z-rank-residual.md"
FAILED_R677_PLAN = ROOT / "docs/superpowers/plans/2026-12-13-r677-turnover-z-rank-residual.md"

V4_BASE = base.V4_BASE
_R677_PREREGISTRATION_PAYLOAD = base._preregistration_payload
_R677_FORMAL_RUN = base._formal_run
_R677_KNOWN_LIMITS = base.known_limits
_R677_PRIOR_NEGATIVE_BINDING = base.prior_negative_binding
_R677_PUBLISH = base._publish
_R677_BINDING_SUMMARY = base.binding_summary

R677A_RECOVERY_FALSIFICATION = (
    "R677A only repairs the R677 preflight prepare_candidate_bindings adapter by "
    "routing it to the private R675 runner; the R677 preflight attempt is failed "
    "pre-result evidence, not a formal result, and no factor, direction, residual "
    "mode, weight, window, cost, execution, selection, validation, recent policy "
    "or candidate lineage is reopened"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return base.verify_sidecar(path)


def _relative(path: Path, root: Path) -> str:
    return str(Path(path).relative_to(root))


def recovery_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    failed_runner = root / FAILED_R677_RUNNER.relative_to(ROOT)
    failed_prereg = root / FAILED_R677_PREREGISTRATION.relative_to(ROOT)
    failed_attempt = root / FAILED_R677_PREFLIGHT_ATTEMPT.relative_to(ROOT)
    failed_test = root / FAILED_R677_TEST.relative_to(ROOT)
    attempt_payload = json.loads(failed_attempt.read_text(encoding="utf-8"))
    prior = _R677_PRIOR_NEGATIVE_BINDING(root)
    return {
        "scope": "preflight_prepare_candidate_bindings_adapter_only_no_experiment_change",
        "runtime_adapter_patch": (
            "V4_BASE.prepare_candidate_bindings = V4_BASE.runner.prepare_candidate_bindings"
        ),
        "failed_r677_preflight_attempt_path": _relative(failed_attempt, root),
        "failed_r677_preflight_attempt_sha256": verify_sidecar(failed_attempt),
        "failed_r677_preflight_attempt_status": attempt_payload.get("status"),
        "failed_r677_preflight_attempt_error": attempt_payload.get("error"),
        "failed_r677_preflight_formal_runs_created": (
            (attempt_payload.get("impact") or {}).get("formal_runs_created")
        ),
        "failed_r677_preflight_result_published": (
            (attempt_payload.get("impact") or {}).get("result_published")
        ),
        "attempt_is_formal_result": False,
        "r677_preregistration_path": _relative(failed_prereg, root),
        "r677_preregistration_sha256": verify_sidecar(failed_prereg),
        "r677_runner_path": _relative(failed_runner, root),
        "r677_runner_sha256": sha256(failed_runner),
        "r677_test_path": _relative(failed_test, root),
        "r677_test_sha256": sha256(failed_test),
        "r677a_runner_path": RUNNER,
        "r677a_runner_sha256": sha256(Path(__file__).resolve()),
        "r677a_test_path": _relative(root / TEST_PATH.relative_to(ROOT), root),
        "r677a_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
        "r676v5_prior_negative_binding": prior,
        "r676v5_prior_negative_binding_sha256": canonical_sha256(prior),
        "parameters_windows_weights_unchanged": True,
        "experiment_rerun_scope": "same 12 candidate formal runs + 12 R673 control replays",
    }


def known_limits() -> list[str]:
    return [
        *_R677_KNOWN_LIMITS(),
        (
            "R677A only repairs the R677 preflight prepare_candidate_bindings adapter. "
            "The R677 preflight attempt created zero formal runs and is not a result."
        ),
    ]


def _formal_run(
    binding: dict[str, Any] | Any,
    row: dict[str, Any] | Any,
    prepared_binding: dict[str, Any] | Any,
) -> dict[str, Any]:
    run = _R677_FORMAL_RUN(binding, row, prepared_binding)
    run["label"] = f"r677a_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = (
        "R677A recovered candidate formal turnover_z_60d low rank-core-residual "
        "0.05 run; preflight adapter-only recovery"
    )
    return run


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    recovery = recovery_binding(root)
    payload = _R677_PREREGISTRATION_PAYLOAD(root)
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    inputs = dict(payload.get("input_hashes") or {})
    inputs.update(
        {
            "r677_runner_sha256": sha256(Path(__file__).resolve()),
            "r677_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
            "r677_spec_sha256": sha256(root / FAILED_R677_SPEC.relative_to(ROOT)),
            "r677_plan_sha256": sha256(root / FAILED_R677_PLAN.relative_to(ROOT)),
            "r677a_runner_sha256": recovery["r677a_runner_sha256"],
            "r677a_test_sha256": recovery["r677a_test_sha256"],
            "r677a_spec_sha256": sha256(root / FAILED_R677_SPEC.relative_to(ROOT)),
            "r677a_plan_sha256": sha256(root / FAILED_R677_PLAN.relative_to(ROOT)),
            "r677a_recovery_binding_sha256": canonical_sha256(recovery),
            "r677a_prior_negative_binding_sha256": recovery["r676v5_prior_negative_binding_sha256"],
        }
    )
    payload["input_hashes"] = inputs
    parameters = payload.setdefault("parameters", {})
    parameters["research_id"] = RESEARCH_ID
    parameters["recovery_binding"] = recovery
    parameters["recovery_binding_sha256"] = canonical_sha256(recovery)
    helpers = {
        **(parameters.get("bound_research_helpers") or {}),
        _relative(root / FAILED_R677_RUNNER.relative_to(ROOT), root): {
            "owner_research_id": "R677",
            "role": "frozen R677 experiment runner",
            "sha256": recovery["r677_runner_sha256"],
        },
        _relative(root / FAILED_R677_TEST.relative_to(ROOT), root): {
            "owner_research_id": "R677",
            "role": "frozen R677 focused contract tests",
            "sha256": recovery["r677_test_sha256"],
        },
        RUNNER: {
            "owner_research_id": RESEARCH_ID,
            "role": "R677A preflight adapter recovery runner",
            "sha256": recovery["r677a_runner_sha256"],
        },
        _relative(root / TEST_PATH.relative_to(ROOT), root): {
            "owner_research_id": RESEARCH_ID,
            "role": "R677A focused recovery tests",
            "sha256": recovery["r677a_test_sha256"],
        },
    }
    parameters["bound_research_helpers"] = helpers
    gates = payload.setdefault("gates", {})
    gates["recovery_binding"] = recovery
    gates["recovery_binding_sha256"] = canonical_sha256(recovery)
    gates["recovery_scope"] = (
        "preflight_prepare_candidate_bindings_adapter_only_no_experiment_change"
    )
    gates["r677_preflight_attempt_is_formal_result"] = False
    checks = list(payload.get("falsification_checks") or [])
    if R677A_RECOVERY_FALSIFICATION not in checks:
        checks.append(R677A_RECOVERY_FALSIFICATION)
    payload["falsification_checks"] = checks
    return V4_BASE.runner.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (
        json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode()
    V4_BASE.runner._write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R677A must run against repository root")
    frozen = V4_BASE.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R677A runner changed after preregistration")
    expected = V4_BASE.runner.ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R677A frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def binding_summary(root: Path | None = None) -> dict[str, Any]:
    summary = _R677_BINDING_SUMMARY(root or ROOT)
    summary["research_id"] = RESEARCH_ID
    summary["recovery_binding"] = recovery_binding(root or ROOT)
    return summary


def preflight(root: Path | None = None) -> dict[str, Any]:
    return base.preflight(root or ROOT)


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R677A publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R677 ", "# R677A ", 1)
    return V4_BASE.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r677a_turnover_z_published",
        attachments=attachments,
    )


def _publish(root: Path | None = None) -> dict[str, Any]:
    return _R677_PUBLISH(root or ROOT)


def _activate() -> None:
    V4_BASE.prepare_candidate_bindings = V4_BASE.runner.prepare_candidate_bindings
    base.__file__ = str(Path(__file__).resolve())
    base.RESEARCH_ID = RESEARCH_ID
    base.RUNNER = RUNNER
    base.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    base.PREREG_PATH = PREREG_PATH
    base.RESULT_PATH = RESULT_PATH
    base.MARKDOWN_PATH = MARKDOWN_PATH
    base.ATTEMPT_PATH = ATTEMPT_PATH
    base.TEST_PATH = TEST_PATH
    base.recovery_binding = recovery_binding
    base.known_limits = known_limits
    base._formal_run = _formal_run
    base._preregistration_payload = _preregistration_payload
    base._verify_binding = _verify_binding
    base._publish_artifacts = _publish_artifacts
    base.binding_summary = binding_summary
    base._publish = _publish
    V4_BASE.RESEARCH_ID = RESEARCH_ID
    V4_BASE.RUNNER = RUNNER
    V4_BASE.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    V4_BASE.PREREG_PATH = PREREG_PATH
    V4_BASE.RESULT_PATH = RESULT_PATH
    V4_BASE.MARKDOWN_PATH = MARKDOWN_PATH
    V4_BASE.ATTEMPT_PATH = ATTEMPT_PATH
    V4_BASE.TEST_PATH = TEST_PATH
    V4_BASE.prepare_candidate_bindings = V4_BASE.runner.prepare_candidate_bindings
    V4_BASE.known_limits = known_limits
    V4_BASE._formal_run = _formal_run
    V4_BASE._preregistration_payload = _preregistration_payload
    V4_BASE._verify_binding = _verify_binding
    V4_BASE._publish_artifacts = _publish_artifacts
    V4_BASE._publish = _publish


_activate()


def main(argv: list[str] | None = None) -> int:
    return base.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
