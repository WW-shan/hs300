#!/usr/bin/env python3
"""R676V5: recover R676V4 after parameter-artifact prefix collision.

Frozen R676V4 keeps the recursion, ``_cost_view`` and preregistration suffix
fixes. R676V5 additionally installs a v5-namespaced parameter-artifact builder
so standard analysis no longer emits colliding ``r673_*`` images.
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

import research_r676_vol_price_corr_residual_v4 as v4  # noqa: E402

from app.factor_research.standard_parameter_mc import (  # noqa: E402
    build_standard_parameter_artifacts,
)

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R676V5"
RUNNER = "scripts/research_r676_vol_price_corr_residual_v5.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r676_vol_price_corr_residual_v5_preregistration.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v5_attempt.json"
TEST_PATH = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v5.py"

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
FAILED_R676V4_RUNNER = ROOT / "scripts/research_r676_vol_price_corr_residual_v4.py"
FAILED_R676V4_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v4_preregistration.json"
)
FAILED_R676V4_ATTEMPT = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v4_attempt.json"
)
FAILED_R676V4_TEST = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v4.py"
FROZEN_R676_TEST = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual.py"

_V4_PREREGISTRATION_PAYLOAD = v4._preregistration_payload
_V4_KNOWN_LIMITS = v4.known_limits
V4_BASE = v4.V3_BASE
v4.base = V4_BASE
V4_V3 = v4.v3

V5_RECOVERY_FALSIFICATION = (
    "R676V5 only repairs the four runtime/contract adapters: the R676 "
    "_formal_run recursion, the missing R673 runtime _cost_view adapter, the "
    "R676V3 preregistration filename suffix contract, and the R673 parameter-"
    "artifact prefix collision; it does not reselect or change factor, "
    "direction, residual mode, weight, windows, cost axes, execution, selection, "
    "validation, recent policy or candidate lineage"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return v4.verify_sidecar(path)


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
    failed_v4_runner = root / FAILED_R676V4_RUNNER.relative_to(ROOT)
    failed_v4_prereg = root / FAILED_R676V4_PREREGISTRATION.relative_to(ROOT)
    failed_v4_attempt = root / FAILED_R676V4_ATTEMPT.relative_to(ROOT)
    failed_v4_test = root / FAILED_R676V4_TEST.relative_to(ROOT)
    v5_runner = Path(__file__).resolve()
    v5_test = root / TEST_PATH.relative_to(ROOT)
    return {
        "scope": (
            "runtime_recursion_cost_view_prereg_filename_and_artifact_prefix_"
            "only_no_experiment_change"
        ),
        "runtime_contract_patches": [
            "_formal_run recursion already repaired by frozen R676V2",
            "R673 runtime _cost_view delegated to existing R664 shared _cost_view",
            "v4 preregistration path uses the required _preregistration.json suffix",
            "parameter artifacts use the r676_vol_price_corr_residual_v5 prefix",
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
        "failed_r676v4_artifact_collision_attempt_path": _relative(failed_v4_attempt, root),
        "failed_r676v4_artifact_collision_attempt_sha256": verify_sidecar(failed_v4_attempt),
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
        "r676v4_preregistration_path": _relative(failed_v4_prereg, root),
        "r676v4_preregistration_sha256": verify_sidecar(failed_v4_prereg),
        "r676v4_runner_path": _relative(failed_v4_runner, root),
        "r676v4_runner_sha256": sha256(failed_v4_runner),
        "r676v4_test_path": _relative(failed_v4_test, root),
        "r676v4_test_sha256": sha256(failed_v4_test),
        "v3_runner_sha256": sha256(failed_v3_runner),
        "v3_test_sha256": sha256(failed_v3_test),
        "v4_runner_sha256": sha256(failed_v4_runner),
        "v4_test_sha256": sha256(failed_v4_test),
        "v5_runner_path": RUNNER,
        "v5_runner_sha256": sha256(v5_runner),
        "v5_test_path": _relative(v5_test, root),
        "v5_test_sha256": sha256(v5_test),
        "parameters_windows_weights_unchanged": True,
        "experiment_rerun_scope": "same 12 candidate formal runs + 12 R673 control replays",
    }


def known_limits() -> list[str]:
    return [
        *_V4_KNOWN_LIMITS(),
        (
            "R676V5 only repairs the R676 recursion, R673 runtime _cost_view, "
            "R676V3 preregistration filename, and R673 parameter-artifact prefix "
            "contracts. No factor, direction, residual mode, weight, window, cost, "
            "execution, selection, validation, recent policy or lineage choice is reopened."
        ),
    ]


def _formal_run(
    binding: dict[str, Any] | Any,
    row: dict[str, Any] | Any,
    prepared_binding: dict[str, Any] | Any,
) -> dict[str, Any]:
    run = V4_BASE.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r676_v5_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = (
        "R676V5 recovered candidate formal vol_price_corr_20d low "
        "rank-core-residual 0.05 run; recursion, cost-view, prereg-filename and "
        "artifact-prefix contract recovery"
    )
    return run


def _parameter_artifacts(
    parameter_mc: dict[str, Any], output_directory: Path
) -> tuple[list[dict[str, str]], list[tuple[str, bytes]]]:
    points = parameter_mc.get("grid") or []
    if not points:
        raise RuntimeError("R676V5 parameter artifacts require non-empty grid")
    display, _risk_unknown = V4_BASE.runtime_base._parameter_display_points(points)
    plot_points = [
        {
            "parameter": row.get("parameter"),
            "train_return": ((row.get("train") or {}).get("stats") or {}).get("annual_return")
            or 0.0,
            "validation_return": ((row.get("validation") or {}).get("stats") or {}).get(
                "annual_return"
            )
            or 0.0,
            "mdd": ((row.get("train") or {}).get("stats") or {}).get("max_drawdown") or 0.0,
        }
        for row in display
    ]
    output = Path(output_directory)
    built = build_standard_parameter_artifacts(
        {"points": plot_points, "bootstrap": parameter_mc.get("bootstrap") or {}},
        output,
        prefix="r676_vol_price_corr_residual_v5",
    )
    if len(built) != 3:
        raise RuntimeError("R676V5 requires exactly three parameter PNGs")
    paths = [output / str(item["path"]) for item in built]
    if any(not path.is_file() or path.stat().st_size == 0 for path in paths):
        raise RuntimeError("R676V5 parameter artifact missing or empty")
    manifest = [
        {"kind": str(item["kind"]), "path": path.name, "sha256": sha256(path)}
        for item, path in zip(built, paths, strict=True)
    ]
    attachments = [
        (str(item["path"]), path.read_bytes()) for item, path in zip(manifest, paths, strict=True)
    ]
    return manifest, attachments


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    recovery = recovery_binding(root)
    payload = _V4_PREREGISTRATION_PAYLOAD(root)
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **(payload.get("input_hashes") or {}),
        "r676_runner_sha256": sha256(Path(__file__).resolve()),
        "r676_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
        "r676_v5_runner_sha256": recovery["v5_runner_sha256"],
        "r676_v5_test_sha256": recovery["v5_test_sha256"],
        "r676_v5_recovery_binding_sha256": canonical_sha256(recovery),
        "r676_v4_preregistration_sha256": recovery["r676v4_preregistration_sha256"],
        "r676_v4_runner_sha256": recovery["r676v4_runner_sha256"],
        "r676_v4_test_sha256": recovery["r676v4_test_sha256"],
        "r676_v4_artifact_collision_attempt_sha256": recovery[
            "failed_r676v4_artifact_collision_attempt_sha256"
        ],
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
        _relative(root / FAILED_R676V4_RUNNER.relative_to(ROOT), root): {
            "owner_research_id": "R676V4",
            "role": "frozen prereg filename recovery runner",
            "sha256": recovery["r676v4_runner_sha256"],
        },
        _relative(root / FAILED_R676V4_TEST.relative_to(ROOT), root): {
            "owner_research_id": "R676V4",
            "role": "frozen prereg filename recovery tests",
            "sha256": recovery["r676v4_test_sha256"],
        },
        RUNNER: {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V5 recursion, cost-view, prereg-filename and artifact-prefix recovery runner",
            "sha256": recovery["v5_runner_sha256"],
        },
        _relative(root / TEST_PATH.relative_to(ROOT), root): {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V5 focused recovery tests",
            "sha256": recovery["v5_test_sha256"],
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
        "runtime_recursion_cost_view_prereg_filename_and_artifact_prefix_only_no_experiment_change"
    )
    checks = list(payload.get("falsification_checks") or [])
    if V5_RECOVERY_FALSIFICATION not in checks:
        checks.append(V5_RECOVERY_FALSIFICATION)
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
        raise ValueError("R676V5 must run against repository root")
    frozen = V4_BASE.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R676V5 runner changed after preregistration")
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
            raise RuntimeError(f"R676V5 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R676V5 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R676V4 ", "# R676V5 ", 1)
    markdown = markdown.replace("# R676 ", "# R676V5 ", 1)
    return V4_BASE.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r676_vol_price_corr_residual_v5_published",
        attachments=attachments,
    )


def _activate() -> None:
    V4_BASE.runtime_base._cost_view = V4_BASE.shared._cost_view
    V4_BASE.runtime_base._build_parameter_validation_artifacts = _parameter_artifacts
    v4.__file__ = str(Path(__file__).resolve())
    V4_V3.__file__ = str(Path(__file__).resolve())
    v4.RESEARCH_ID = RESEARCH_ID
    v4.RUNNER = RUNNER
    v4.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    v4.PREREG_PATH = PREREG_PATH
    v4.RESULT_PATH = RESULT_PATH
    v4.MARKDOWN_PATH = MARKDOWN_PATH
    v4.ATTEMPT_PATH = ATTEMPT_PATH
    v4.TEST_PATH = TEST_PATH
    v4.recovery_binding = recovery_binding
    v4.known_limits = known_limits
    v4._formal_run = _formal_run
    v4._preregistration_payload = _preregistration_payload
    v4._verify_binding = _verify_binding
    v4._publish_artifacts = _publish_artifacts
    V4_V3.RESEARCH_ID = RESEARCH_ID
    V4_V3.RUNNER = RUNNER
    V4_V3.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    V4_V3.PREREG_PATH = PREREG_PATH
    V4_V3.RESULT_PATH = RESULT_PATH
    V4_V3.MARKDOWN_PATH = MARKDOWN_PATH
    V4_V3.ATTEMPT_PATH = ATTEMPT_PATH
    V4_V3.TEST_PATH = TEST_PATH
    V4_V3.recovery_binding = recovery_binding
    V4_V3.known_limits = known_limits
    V4_V3._formal_run = _formal_run
    V4_V3._preregistration_payload = _preregistration_payload
    V4_V3._verify_binding = _verify_binding
    V4_V3._publish_artifacts = _publish_artifacts
    V4_BASE.RESEARCH_ID = RESEARCH_ID
    V4_BASE.RUNNER = RUNNER
    V4_BASE.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    V4_BASE.PREREG_PATH = PREREG_PATH
    V4_BASE.RESULT_PATH = RESULT_PATH
    V4_BASE.MARKDOWN_PATH = MARKDOWN_PATH
    V4_BASE.ATTEMPT_PATH = ATTEMPT_PATH
    V4_BASE.TEST_PATH = TEST_PATH
    V4_BASE.known_limits = known_limits
    V4_BASE._formal_run = _formal_run
    V4_BASE._preregistration_payload = _preregistration_payload
    V4_BASE._verify_binding = _verify_binding
    V4_BASE._publish_artifacts = _publish_artifacts


_activate()


def main(argv: list[str] | None = None) -> int:
    return v4.main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
