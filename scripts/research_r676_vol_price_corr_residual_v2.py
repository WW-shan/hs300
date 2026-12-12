#!/usr/bin/env python3
"""R676V2: recursion-only recovery of the frozen R676 residual experiment.

The frozen R676 runner replaced its private R675 runner's ``_formal_run`` with
a wrapper that called itself. R676V2 binds the original R675 formal-run code to
the R676 private runner globals, then keeps every experiment parameter, window,
weight, selection rule, replay set and publisher semantics unchanged.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
import types
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r675_vwap_bias_reverse as original_r675  # noqa: E402
import research_r676_vol_price_corr_residual as base  # noqa: E402

RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_ID = "R676V2"
RUNNER = "scripts/research_r676_vol_price_corr_residual_v2.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r676_vol_price_corr_residual_preregistration_v2.json"
)
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESULT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v2_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = ROOT / "data/factor_research/research/r676_vol_price_corr_residual_v2_attempt.json"
TEST_PATH = ROOT / "backend/tests/test_research_r676_vol_price_corr_residual_v2.py"

FAILED_R676_RUNNER = ROOT / "scripts/research_r676_vol_price_corr_residual.py"
FAILED_R676_PREREGISTRATION = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_preregistration.json"
)
FAILED_R676_ATTEMPT = (
    ROOT / "data/factor_research/research/r676_vol_price_corr_residual_attempt.json"
)

_BASE_PREREGISTRATION_PAYLOAD = base._preregistration_payload
_BASE_KNOWN_LIMITS = base.known_limits
_ORIGINAL_R675_FORMAL_RUN = original_r675._formal_run
_NONRECURSIVE_FORMAL_RUN = types.FunctionType(
    _ORIGINAL_R675_FORMAL_RUN.__code__,
    base.runner.__dict__,
    name="_r676v2_nonrecursive_r675_formal_run",
)
base.runner._formal_run = _NONRECURSIVE_FORMAL_RUN

V2_RECOVERY_FALSIFICATION = (
    "R676V2 only repairs the frozen R676 _formal_run recursion; it does not "
    "reselect or change factor, direction, residual mode, weight, windows, cost "
    "axes, execution, selection, validation, recent policy or candidate lineage"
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
    failed_runner = root / FAILED_R676_RUNNER.relative_to(ROOT)
    failed_prereg = root / FAILED_R676_PREREGISTRATION.relative_to(ROOT)
    failed_attempt = root / FAILED_R676_ATTEMPT.relative_to(ROOT)
    v2_runner = Path(__file__).resolve()
    v2_test = root / TEST_PATH.relative_to(ROOT)
    return {
        "scope": "runtime_recursion_only_no_experiment_change",
        "failed_r676_runner_path": _relative(failed_runner, root),
        "failed_r676_runner_sha256": sha256(failed_runner),
        "failed_r676_preregistration_path": _relative(failed_prereg, root),
        "failed_r676_preregistration_sha256": verify_sidecar(failed_prereg),
        "failed_r676_attempt_path": _relative(failed_attempt, root),
        "failed_r676_attempt_sha256": verify_sidecar(failed_attempt),
        "v2_runner_path": RUNNER,
        "v2_runner_sha256": sha256(v2_runner),
        "v2_test_path": _relative(v2_test, root),
        "v2_test_sha256": sha256(v2_test),
        "parameters_windows_weights_unchanged": True,
        "experiment_rerun_scope": "same 12 candidate formal runs + 12 R673 control replays",
    }


def known_limits() -> list[str]:
    return [
        *_BASE_KNOWN_LIMITS(),
        (
            "R676V2 is a recursion-only recovery. The frozen R676 preregistration, "
            "runner and failed attempt remain unchanged; no factor, direction, "
            "residual mode, weight, window, cost, execution, selection or lineage "
            "choice is reopened."
        ),
    ]


def _formal_run(
    binding: dict[str, Any] | Any,
    row: dict[str, Any] | Any,
    prepared_binding: dict[str, Any] | Any,
) -> dict[str, Any]:
    run = base.runner._formal_run(binding, row, prepared_binding)
    run["label"] = f"r676_v2_{row['variant']}_{row['window']}_{row['cost']}"
    run["source"] = (
        "R676V2 recovered candidate formal vol_price_corr_20d low "
        "rank-core-residual 0.05 run; recursion-only runner recovery"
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
        "r676_v2_runner_sha256": recovery["v2_runner_sha256"],
        "r676_v2_test_sha256": recovery["v2_test_sha256"],
        "r676_v2_recovery_binding_sha256": canonical_sha256(recovery),
        "r676_failed_runner_sha256": recovery["failed_r676_runner_sha256"],
        "r676_failed_preregistration_sha256": recovery["failed_r676_preregistration_sha256"],
        "r676_failed_attempt_sha256": recovery["failed_r676_attempt_sha256"],
    }
    parameters = payload.setdefault("parameters", {})
    parameters["research_id"] = RESEARCH_ID
    parameters["recovery_binding"] = recovery
    parameters["recovery_binding_sha256"] = canonical_sha256(recovery)
    parameters["bound_research_helpers"] = {
        **(parameters.get("bound_research_helpers") or {}),
        RUNNER: {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V2 recursion-only recovery runner",
            "sha256": recovery["v2_runner_sha256"],
        },
        _relative(root / TEST_PATH.relative_to(ROOT), root): {
            "owner_research_id": RESEARCH_ID,
            "role": "R676V2 focused recovery tests",
            "sha256": recovery["v2_test_sha256"],
        },
    }
    gates = payload.setdefault("gates", {})
    gates["recovery_binding"] = recovery
    gates["recovery_binding_sha256"] = canonical_sha256(recovery)
    gates["recovery_scope"] = "runtime_recursion_only_no_experiment_change"
    checks = list(payload.get("falsification_checks") or [])
    if V2_RECOVERY_FALSIFICATION not in checks:
        checks.append(V2_RECOVERY_FALSIFICATION)
    payload["falsification_checks"] = checks
    return base.runner.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def freeze_preregistration(root: Path | None = None) -> Path:
    path = PREREG_PATH if root is None else Path(root) / RESEARCH_PREREGISTRATION
    raw = (
        json.dumps(_preregistration_payload(root), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode()
    base.runner._write_immutable(path, raw)
    return path


def _verify_binding(root: Path | None = None) -> dict[str, Any]:
    root = Path(root or ROOT)
    if root != ROOT:
        raise ValueError("R676V2 must run against repository root")
    frozen = base.runner.ResearchPreregistration.model_validate_json(PREREG_PATH.read_bytes())
    if frozen.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R676V2 runner changed after preregistration")
    expected = base.runner.ResearchPreregistration.model_validate(_preregistration_payload(root))
    for field in (
        "input_hashes",
        "parameters",
        "sample",
        "execution",
        "gates",
        "falsification_checks",
    ):
        if frozen.model_dump(mode="json")[field] != expected.model_dump(mode="json")[field]:
            raise RuntimeError(f"R676V2 frozen {field} changed")
    return {"preregistration": frozen, "preregistration_sha256": verify_sidecar(PREREG_PATH)}


def _publish_artifacts(
    *,
    data_dir: Path,
    result: Any,
    markdown: str,
    attachments: list[tuple[str, bytes]],
) -> Any:
    if not attachments:
        raise RuntimeError("R676V2 publication requires non-empty parameter artifacts")
    markdown = markdown.replace("# R676 ", "# R676V2 ", 1)
    return base.runner.publish_research_artifacts(
        data_dir,
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=markdown,
        operation="r676_vol_price_corr_residual_v2_published",
        attachments=attachments,
    )


def _activate() -> None:
    base.RESEARCH_ID = RESEARCH_ID
    base.RUNNER = RUNNER
    base.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    base.PREREG_PATH = PREREG_PATH
    base.RESULT_PATH = RESULT_PATH
    base.MARKDOWN_PATH = MARKDOWN_PATH
    base.ATTEMPT_PATH = ATTEMPT_PATH
    base.known_limits = known_limits
    base._formal_run = _formal_run
    base._preregistration_payload = _preregistration_payload
    base._verify_binding = _verify_binding
    base._publish_artifacts = _publish_artifacts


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
        factor = base.runner._read_r661a_factor_row(ROOT)
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "status": "design_only_no_portfolio_returns",
                    "counts": base.run_plan()["counts"],
                    "candidate": base.candidate_spec(),
                    "candidate_lineage": copy.deepcopy(base.CANDIDATE_LINEAGE),
                    "residual_semantics": base.RESIDUAL_SEMANTICS,
                    "recovery_binding": recovery_binding(ROOT),
                    "factor": {
                        "factor_id": base.FACTOR_ID,
                        "definition_fingerprint": factor.get("definition_fingerprint"),
                        "coverage_full": factor.get("coverage_ratio_full"),
                        "train_partial_nw_t": (factor.get("orientation") or {}).get(
                            "original_train_partial_nw_t"
                        ),
                        "disposition": factor.get("disposition"),
                        "state_alpha_status": factor.get("state_alpha_status"),
                    },
                    "output_policy": base.output_policy(),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    elif args.binding_check:
        print(
            json.dumps(
                base.binding_summary(ROOT),
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
    elif args.freeze_preregistration:
        print(freeze_preregistration())
    elif args.preflight:
        print(json.dumps(base.preflight(ROOT), ensure_ascii=False, indent=2, default=str))
    elif args.run:
        try:
            print(json.dumps(base._publish(ROOT), ensure_ascii=False, indent=2))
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
                base.runner._write_immutable(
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
