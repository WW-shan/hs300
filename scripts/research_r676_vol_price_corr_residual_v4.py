#!/usr/bin/env python3
"""R676V4: recover R676V3 after its publish preregistration suffix failure.

Frozen R676V3 already repairs the R676 ``_formal_run`` recursion and the R673
runtime ``_cost_view`` adapter. R676V4 keeps both fixes, uses a contract-valid
``_preregistration.json`` filename, and leaves every experiment parameter,
window, weight, selection rule, replay set and candidate lineage unchanged.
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

import research_r676_vol_price_corr_residual_v3 as v3  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R676V4"
RUNNER = "scripts/research_r676_vol_price_corr_residual_v4.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r676_vol_price_corr_residual_v4_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v4_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v4_attempt.json"
TEST_PATH = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v4.py"

FAILED_R676_RUNNER = ROOT / "scripts/research_r676_vol_price_corr_residual.py"
FAILED_R676_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_preregistration.json"
)
FAILED_R676_ATTEMPT = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_attempt.json"
)
FAILED_R676V2_RUNNER = ROOT / "scripts/research_r676_vol_price_corr_residual_v2.py"
FAILED_R676V2_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v2.json"
)
FAILED_R676V2_ATTEMPT = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v2_attempt.json"
)
FAILED_R676V2_TEST = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v2.py"
FAILED_R676V3_RUNNER = ROOT / "scripts/research_r676_vol_price_corr_residual_v3.py"
FAILED_R676V3_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v3.json"
)
FAILED_R676V3_ATTEMPT = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v3_attempt.json"
)
FAILED_R676V3_TEST = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v3.py"
FROZEN_R676_TEST = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual.py"

_V3_PREREGISTRATION_PAYLOAD = v3._preregistration_payload
_V3_KNOWN_LIMITS = v3.known_limits
V3_BASE = v3.v2.base
v3.base = V3_BASE

V4_RECOVERY_FALSIFICATION = (
    "R676V4 only repairs the three runtime/contract adapters: the R676 "
    "_formal_run recursion, the missing R673 runtime _cost_view adapter, and "
    "the R676V3 preregistration filename suffix contract; it does not reselect "
    "or change factor, direction, residual mode, weight, windows, cost axes, "
    "execution, selection, validation, recent policy or candidate lineage"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return v3.verify_sidecar(path)


def _relative(path: Path, root: Path) -> str:
    return str(Path(path).relative_to(root))


def recovery_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    failed_r676_runner = root / FAILED_R676_RUNNER.relative_to(ROOT)
    failed_r676_prereg = root / FAILED_R676_PREREGISTRATION.relative_to(ROOT)
    failed_r676_attempt = root / FAILED_R676_ATTEMPT.relative_to(ROOT)
    failed_v2_runner = root / FAILED_R676V2_RUNNER.relative_to(ROOT)
    failed_v2_prereg = root / FAILED_R676V2_PREREGISTRATION.relative_to(ROOT)
    failed_v2_attempt = root / FAILED_R676V2_ATTEMPT.relative_to(ROOT)
    failed_v2_test = root / FAILED_R676V2_TEST.relative_to(ROOT)
    failed_v3_runner = root / FAILED_R676V3_RUNNER.relative_to(ROOT)
    failed_v3_prereg = root / FAILED_R676V3_PREREGISTRATION.relative_to(ROOT)
    failed_v3_attempt = root / FAILED_R676V3_ATTEMPT.relative_to(ROOT)
    failed_v3_test = root / FAILED_R676V3_TEST.relative_to(ROOT)
    v4_runner = Path(__file__).resolve()
    v4_test = root / TEST_PATH.relative_to(ROOT)
    return {
        "scope": ("runtime_recursion_cost_view_and_prereg_filename_only_no_experiment_change"),
        "runtime_contract_patches": [
            "_formal_run recursion already repaired by frozen R676V2",
            "R673 runtime _cost_view delegated to existing R664 shared _cost_view",
            "v4 preregistration path uses the required _preregistration.json suffix",
        ],
        "failed_r676_recursion_runner_path": _relative(failed_r676_runner, root),
        "failed_r676_recursion_runner_sha256": sha256(failed_r676_runner),
        "failed_r676_recursion_preregistration_path": _relative(failed_r676_prereg, root),
        "failed_r676_recursion_preregistration_sha256": verify_sidecar(failed_r676_prereg),
        "failed_r676_recursion_attempt_path": _relative(failed_r676_attempt, root),
        "failed_r676_recursion_attempt_sha256": verify_sidecar(failed_r676_attempt),
        "failed_r676v2_cost_view_attempt_path": _relative(failed_v2_attempt, root),
        "failed_r676v2_cost_view_attempt_sha256": verify_sidecar(failed_v2_attempt),
        "failed_r676v3_prereg_filename_attempt_path": _relative(failed_v3_attempt, root),
        "failed_r676v3_prereg_filename_attempt_sha256": verify_sidecar(failed_v3_attempt),
        "r676v2_preregistration_path": _relative(failed_v2_prereg, root),
        "r676v2_preregistration_sha256": verify_sidecar(failed_v2_prereg),
        "r676v2_runner_path": _relative(failed_v2_runner, root),
        "r676v2_runner_sha256": sha256(failed_v2_runner),
        "r676v2_test_path": _relative(failed_v2_test, root),
        "r676v2_test_sha256": sha256(failed_v2_test),
        "r676v3_preregistration_path": _relative(failed_v3_prereg, root),
        "r676v3_preregistration_sha256": verify_sidecar(failed_v3_prereg),
        "r676v3_runner_path": _relative(failed_v3_runner, root),
        "r676v3_runner_sha256": sha256(failed_v3_runner),
        "r676v3_test_path": _relative(failed_v3_test, root),
        "r676v3_test_sha256": sha256(failed_v3_test),
        "v3_runner_sha256": sha256(failed_v3_runner),
        "v3_test_sha256": sha256(failed_v3_test),
        "v4_runner_path": RUNNER,
        "v4_runner_sha256": sha256(v4_runner),
        "v4_test_path": _relative(v4_test, root),
        "v4_test_sha256": sha256(v4_test),
        "parameters_windows_weights_unchanged": True,
        "experiment_rerun_scope": "same 12 candidate formal runs + 12 R673 control replays",
    }


def known_limits() -> list[str]:
    return [
        *_V3_KNOWN_LIMITS(),
        (
            "R676V4 only repairs the R676 recursion contract, R673 runtime "
            "_cost_view adapter, and R676V3 preregistration filename contract. "
            "No factor, direction, residual mode, weight, window, cost, execution, "
            "selection, validation, recent policy or lineage choice is reopened."
        ),
    ]


def _formal_run(
    binding: dict[str, Any] | Any,
    row: dict[str, Any] | Any,
    prepared_binding: dict[str, Any] | Any,
) -> dict[str, Any]:
    run = V3_BASE.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r676_v4_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = (
        "R676V4 recovered candidate formal vol_price_corr_20d low "
        "rank-core-residual 0.05 run; recursion, cost-view and prereg-filename "
        "contract recovery"
    )
    return run


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    recovery = recovery_binding(root)
    payload = _V3_PREREGISTRATION_PAYLOAD(root)
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **(payload.get("input_hashes") or {}),
        "r676_runner_sha256": sha256(Path(__file__).resolve()),
        "r676_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
        "r676_v4_runner_sha256": recovery["v4_runner_sha256"],
        "r676_v4_test_sha256": recovery["v4_test_sha256"],
        "r676_v4_recovery_binding_sha256": canonical_sha256(recovery),
        "r676_v3_preregistration_sha256": recovery["r676v3_preregistration_sha256"],
        "r676_v3_runner_sha256": recovery["r676v3_runner_sha256"],
        "r676_v3_test_sha256": recovery["r676v3_test_sha256"],
        "r676_v3_prereg_filename_attempt_sha256": recovery[
            "failed_r676v3_prereg_filename_attempt_sha256"
        ],
        "r676_v2_preregistration_sha256": recovery["r676v2_preregistration_sha256"],
        "r676_v2_runner_sha256": recovery["r676v2_runner_sha256"],
        "r676_v2_test_sha256": recovery["r676v2_test_sha256"],
        "r676_v2_cost_view_attempt_sha256": recovery["failed_r676v2_cost_view_attempt_sha256"],
        "r676_recursion_runner_sha256": recovery["failed_r676_recursion_runner_sha256"],
        "r676_recursion_preregistration_sha256": recovery[
            "failed_r676_recursion_preregistration_sha256"
        ],
        "r676_recursion_attempt_sha256": recovery["failed_r676_recursion_attempt_sha256"],
    }
    parameters = payload.setdefault("parameters", {})
    parameters["research_id"] = RESEARCH_ID
    parameters["recovery_binding"] = recovery
    parameters["recovery_binding_sha256"] = canonical_sha256(recovery)
    helpers = {
        **(parameters.get("bound_research_helpers") or {}),
        _relative(root / FAILED_R676V2_RUNNER.relative_to(ROOT), root): {
            "owner_research_id": "R676V2",
            "role": "frozen recursion recovery runner",
            "sha256": recovery["r676v2_runner_sha256"],
        },
        _relative(root / FAILED_R676V2_TEST.relative_to(ROOT), root): {
            "owner_research_id": "R676V2",
            "role": "frozen recursion recovery tests",
            "sha256": recovery["r676v2_test_sha256"],
        },
        _relative(root / FAILED_R676V3_RUNNER.relative_to(ROOT), root): {
            "owner_research_id": "R676V3",
            "role": "frozen recursion and cost-view recovery runner",
            "sha256": recovery["r676v3_runner_sha256"],
        },
        _relative(root / FAILED_R676V3_TEST.relative_to(ROOT), root): {
            "owner_research_id": "R676V3",
            "role": "frozen recursion and cost-view recovery tests",
            "sha256": recovery["r676v3_test_sha256"],
        },
        RUNNER: {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V4 recursion, cost-view and prereg-filename recovery runner",
            "sha256": recovery["v4_runner_sha256"],
        },
        _relative(root / TEST_PATH.relative_to(ROOT), root): {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V4 focused recovery tests",
            "sha256": recovery["v4_test_sha256"],
        },
    }
    frozen_test_key = _relative(root / FROZEN_R676_TEST.relative_to(ROOT), root)
    if frozen_test_key in helpers:
        helpers[frozen_test_key]["sha256"] = sha256(root / FROZEN_R676_TEST.relative_to(ROOT))
    parameters["bound_research_helpers"] = helpers
    gates = payload.setdefault("gates", {})
    gates["recovery_binding"] = recovery
    gates["recovery_binding_sha256"] = canonical_sha256(recovery)
    gates["recovery_scope"] = (
        "runtime_recursion_cost_view_and_prereg_filename_only_no_experiment_change"
    )
    checks = list(payload.get("falsification_checks") or [])
    if V4_RECOVERY_FALSIFICATION not in checks:
        checks.append(V4_RECOVERY_FALSIFICATION)
    payload["falsification_checks"] = checks
    return V3_BASE.runner.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (
        json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode()
    V3_BASE.runner._write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R676V4 must run against repository root")
    frozen = V3_BASE.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R676V4 runner changed after preregistration")
    expected = V3_BASE.runner.ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R676V4 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R676V4 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R676V3 ", "# R676V4 ", 1)
    markdown = markdown.replace("# R676 ", "# R676V4 ", 1)
    return V3_BASE.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r676_vol_price_corr_residual_v4_published",
        attachments=attachments,
    )


def _activate() -> None:
    V3_BASE.runtime_base._cost_view = V3_BASE.shared._cost_view
    v3.__file__ = str(Path(__file__).resolve())
    v3.RESEARCH_ID = RESEARCH_ID
    v3.RUNNER = RUNNER
    v3.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    v3.PREREG_PATH = PREREG_PATH
    v3.RESULT_PATH = RESULT_PATH
    v3.MARKDOWN_PATH = MARKDOWN_PATH
    v3.ATTEMPT_PATH = ATTEMPT_PATH
    v3.TEST_PATH = TEST_PATH
    v3.recovery_binding = recovery_binding
    v3.known_limits = known_limits
    v3._formal_run = _formal_run
    v3._preregistration_payload = _preregistration_payload
    v3._verify_binding = _verify_binding
    v3._publish_artifacts = _publish_artifacts
    V3_BASE.RESEARCH_ID = RESEARCH_ID
    V3_BASE.RUNNER = RUNNER
    V3_BASE.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    V3_BASE.PREREG_PATH = PREREG_PATH
    V3_BASE.RESULT_PATH = RESULT_PATH
    V3_BASE.MARKDOWN_PATH = MARKDOWN_PATH
    V3_BASE.ATTEMPT_PATH = ATTEMPT_PATH
    V3_BASE.TEST_PATH = TEST_PATH
    V3_BASE.known_limits = known_limits
    V3_BASE._formal_run = _formal_run
    V3_BASE._preregistration_payload = _preregistration_payload
    V3_BASE._verify_binding = _verify_binding
    V3_BASE._publish_artifacts = _publish_artifacts


_activate()


def main(argv: list[str] | None = None) -> int:
    return v3.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
