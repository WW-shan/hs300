#!/usr/bin/env python3
"""R676V3: recover R676V2 after its missing runtime ``_cost_view`` adapter.

R676V2 already repairs the frozen R676 ``_formal_run`` recursion. R676V3 keeps
that recovery, points R673's runtime cost-view call at the existing R664
``_cost_view`` helper, and leaves every experiment parameter, window, weight,
selection rule, replay set and candidate lineage unchanged.
"""

from __future__ import annotations

import argparse
import copy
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

import research_r676_vol_price_corr_residual_v2 as v2  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R676V3"
RUNNER = "scripts/research_r676_vol_price_corr_residual_v3.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v3.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v3_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v3_attempt.json"
TEST_PATH = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v3.py"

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
FROZEN_R676_TEST = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual.py"

_BASE_PREREGISTRATION_PAYLOAD = v2._BASE_PREREGISTRATION_PAYLOAD
_V2_KNOWN_LIMITS = v2.known_limits

V3_RECOVERY_FALSIFICATION = (
    "R676V3 only repairs the two runtime adapters: R676's _formal_run recursion "
    "via frozen R676V2, and the missing R673 runtime _cost_view adapter via the "
    "existing R664 shared helper; it does not reselect or change factor, "
    "direction, residual mode, weight, windows, cost axes, execution, selection, "
    "validation, recent policy or candidate lineage"
)


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    return v2.verify_sidecar(path)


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
    v3_runner = Path(__file__).resolve()
    v3_test = root / TEST_PATH.relative_to(ROOT)
    return {
        "scope": "runtime_recursion_and_cost_view_only_no_experiment_change",
        "runtime_patches": [
            "_formal_run recursion already repaired by frozen R676V2",
            "R673 runtime _cost_view delegated to existing R664 shared _cost_view",
        ],
        "failed_r676_recursion_runner_path": _relative(failed_r676_runner, root),
        "failed_r676_recursion_runner_sha256": sha256(failed_r676_runner),
        "failed_r676_recursion_preregistration_path": _relative(failed_r676_prereg, root),
        "failed_r676_recursion_preregistration_sha256": verify_sidecar(failed_r676_prereg),
        "failed_r676_recursion_attempt_path": _relative(failed_r676_attempt, root),
        "failed_r676_recursion_attempt_sha256": verify_sidecar(failed_r676_attempt),
        "failed_r676v2_cost_view_attempt_path": _relative(failed_v2_attempt, root),
        "failed_r676v2_cost_view_attempt_sha256": verify_sidecar(failed_v2_attempt),
        "r676v2_preregistration_path": _relative(failed_v2_prereg, root),
        "r676v2_preregistration_sha256": verify_sidecar(failed_v2_prereg),
        "r676v2_runner_path": _relative(failed_v2_runner, root),
        "r676v2_runner_sha256": sha256(failed_v2_runner),
        "r676v2_test_path": _relative(failed_v2_test, root),
        "r676v2_test_sha256": sha256(failed_v2_test),
        "v3_runner_path": RUNNER,
        "v3_runner_sha256": sha256(v3_runner),
        "v3_test_path": _relative(v3_test, root),
        "v3_test_sha256": sha256(v3_test),
        "parameters_windows_weights_unchanged": True,
        "experiment_rerun_scope": "same 12 candidate formal runs + 12 R673 control replays",
    }


def known_limits() -> list[str]:
    return [
        *_V2_KNOWN_LIMITS(),
        (
            "R676V3 only repairs the R676 recursion and R673 runtime _cost_view "
            "adapter. No factor, direction, residual mode, weight, window, cost, "
            "execution, selection, validation, recent policy or lineage choice is reopened."
        ),
    ]


def _formal_run(
    binding: dict[str, Any] | Any,
    row: dict[str, Any] | Any,
    prepared_binding: dict[str, Any] | Any,
) -> dict[str, Any]:
    run = v2.base.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r676_v3_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = (
        "R676V3 recovered candidate formal vol_price_corr_20d low "
        "rank-core-residual 0.05 run; recursion and cost-view adapter recovery"
    )
    return run


def _preregistration_payload(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    recovery = recovery_binding(root)
    payload = _BASE_PREREGISTRATION_PAYLOAD(root)
    payload["research_id"] = RESEARCH_ID
    payload["research_type"] = RESEARCH_TYPE
    payload["runner"] = RUNNER
    payload["runner_sha256"] = sha256(Path(__file__).resolve())
    payload["created_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    payload["input_hashes"] = {
        **(payload.get("input_hashes") or {}),
        "r676_runner_sha256": sha256(Path(__file__).resolve()),
        "r676_test_sha256": sha256(root / TEST_PATH.relative_to(ROOT)),
        "r676_v3_runner_sha256": recovery["v3_runner_sha256"],
        "r676_v3_test_sha256": recovery["v3_test_sha256"],
        "r676_v3_recovery_binding_sha256": canonical_sha256(recovery),
        "r676_v2_runner_sha256": recovery["r676v2_runner_sha256"],
        "r676_v2_test_sha256": recovery["r676v2_test_sha256"],
        "r676_v2_preregistration_sha256": recovery["r676v2_preregistration_sha256"],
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
        RUNNER: {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V3 recursion and cost-view recovery runner",
            "sha256": recovery["v3_runner_sha256"],
        },
        _relative(root / TEST_PATH.relative_to(ROOT), root): {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V3 focused recovery tests",
            "sha256": recovery["v3_test_sha256"],
        },
    }
    frozen_test_key = _relative(root / FROZEN_R676_TEST.relative_to(ROOT), root)
    if frozen_test_key in helpers:
        helpers[frozen_test_key]["sha256"] = sha256(root / FROZEN_R676_TEST.relative_to(ROOT))
    parameters["bound_research_helpers"] = helpers
    gates = payload.setdefault("gates", {})
    gates["recovery_binding"] = recovery
    gates["recovery_binding_sha256"] = canonical_sha256(recovery)
    gates["recovery_scope"] = "runtime_recursion_and_cost_view_only_no_experiment_change"
    checks = list(payload.get("falsification_checks") or [])
    if V3_RECOVERY_FALSIFICATION not in checks:
        checks.append(V3_RECOVERY_FALSIFICATION)
    payload["falsification_checks"] = checks
    return v2.base.runner.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (
        json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode()
    v2.base.runner._write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R676V3 must run against repository root")
    frozen = v2.base.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R676V3 runner changed after preregistration")
    expected = v2.base.runner.ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R676V3 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R676V3 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R676 ", "# R676V3 ", 1)
    return v2.base.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r676_vol_price_corr_residual_v3_published",
        attachments=attachments,
    )


def _activate() -> None:
    v2.base.runtime_base._cost_view = v2.base.shared._cost_view
    v2.__file__ = str(Path(__file__).resolve())
    v2.RESEARCH_ID = RESEARCH_ID
    v2.RUNNER = RUNNER
    v2.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    v2.PREREG_PATH = PREREG_PATH
    v2.RESULT_PATH = RESULT_PATH
    v2.MARKDOWN_PATH = MARKDOWN_PATH
    v2.ATTEMPT_PATH = ATTEMPT_PATH
    v2.TEST_PATH = TEST_PATH
    v2.recovery_binding = recovery_binding
    v2.known_limits = known_limits
    v2._formal_run = _formal_run
    v2._preregistration_payload = _preregistration_payload
    v2._verify_binding = _verify_binding
    v2._publish_artifacts = _publish_artifacts
    v2.base.RESEARCH_ID = RESEARCH_ID
    v2.base.RUNNER = RUNNER
    v2.base.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    v2.base.PREREG_PATH = PREREG_PATH
    v2.base.RESULT_PATH = RESULT_PATH
    v2.base.MARKDOWN_PATH = MARKDOWN_PATH
    v2.base.ATTEMPT_PATH = ATTEMPT_PATH
    v2.base.TEST_PATH = TEST_PATH
    v2.base.known_limits = known_limits
    v2.base._formal_run = _formal_run
    v2.base._preregistration_payload = _preregistration_payload
    v2.base._verify_binding = _verify_binding
    v2.base._publish_artifacts = _publish_artifacts


_activate()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--design-check", action="store_true")
    parser.add_argument("--binding-check", action="store_true")
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        factor = v2.base.runner._read_r661a_factor_row(ROOT)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "status": "design_only_no_portfolio_returns",
                    "counts": v2.base.run_plan()["counts"],
                    "candidate": v2.base.candidate_spec(),
                    "candidate_lineage": copy.deepcopy(v2.base.CANDIDATE_LINEAGE),
                    "residual_semantics": v2.base.RESIDUAL_SEMANTICS,
                    "recovery_binding": recovery_binding(ROOT),
                    "runtime_cost_view": v2.base.runtime_base._cost_view.__name__,
                    "factor": {
                        "factor_id": v2.base.FACTOR_ID,
                        "definition_fingerprint": factor.get("definition_fingerprint"),
                        "coverage_full": factor.get("coverage_ratio_full"),
                        "train_partial_nw_t": (factor.get("orientation") or {}).get(
                            "original_train_partial_nw_t"
                        ),
                        "disposition": factor.get("disposition"),
                        "state_alpha_status": factor.get("state_alpha_status"),
                    },
                    "output_policy": v2.base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.binding_check:
        print(
            json.dumps(
                v2.base.binding_summary(ROOT),
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(v2.base.preflight(ROOT), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(v2.base._publish(ROOT), ensure_ascii=False, indent=2))
        except BaseException as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                attempt = {
                    "research_id": RESEARCH_ID,
                    "status": "attempt_1_failed_before_result_publication",
                    "error": f"{type(exc).__name__}: {exc}",
                    "preregistration_sha256": (
                        verify_sidecar(PREREG_PATH) if PREREG_PATH.exists() else None
                    ),
                    "runner_sha256": sha256(Path(__file__).resolve()),
                    "recovery_binding_sha256": canonical_sha256(recovery_binding(ROOT)),
                    "impact": {"result_published": False},
                    "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                }
                v2.base.runner._write_immutable(
                    ATTEMPT_PATH,
                    (
                        json.dumps(attempt, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
                    ).encode(),
                )
            raise
    else:
        parser.error(
            "choose --design-check, --binding-check, --freeze-preregistration, --preflight or --run"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
