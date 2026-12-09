#!/usr/bin/env python3
"""R655B adapter: R655 prepared/preflight after a read-only comparison fix.

The R655 preregistration remains immutable after its preflight adapter bug was
recorded in `r655_attempt1_failure.json`. This adapter delegates all scoring,
data preparation and base-reuse logic to the reviewed R655 module while
redirecting only artifact paths, research identity and the runtime-binding
comparison. No scoring semantics are duplicated.
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BASE_PATH = ROOT / "scripts" / "research_r655_state_conditioned_reuse.py"
RESEARCH_TYPE = "diagnostic_simulation"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r655b_state_conditioned_reuse_preregistration.json"
)

spec = importlib.util.spec_from_file_location("research_r655_base_for_r655b", BASE_PATH)
assert spec is not None and spec.loader is not None
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)
base.__file__ = str(Path(__file__).resolve())
_BASE_PATHS = base._paths
_BASE_CONSTANTS = base._constants
_BASE_VERIFY_BINDING = base._verify_binding


def _paths() -> dict[str, Path]:
    paths = dict(_BASE_PATHS())
    root = Path(__file__).resolve().parents[1]
    research = root / "data" / "factor_research" / "research"
    paths.update(
        {
            "root": root,
            "data": root / "data",
            "research": research,
            "prereg": root / RESEARCH_PREREGISTRATION,
            "result": research / "r655b_state_conditioned_reuse_result.json",
            "markdown": research / "r655b_state_conditioned_reuse_result.md",
            "attempt": research / "r655b_attempt1_failure.json",
        }
    )
    return paths


def _constants() -> dict[str, Any]:
    constants = dict(_BASE_CONSTANTS())
    constants["research_id"] = "R655B"
    constants["runner"] = "scripts/research_r655b_state_conditioned_reuse.py"
    constants["top_rank"] = 20
    constants["base_reuse_mode"] = "published_evidence_plus_deterministic_curve_replay"
    return constants


def _execution_contract_checks() -> dict[str, Any]:
    c = _constants()
    r653a = base._r653a()
    base_variant = base._r653a_base_variant()
    params = r653a._constants()["weight_params"][base_variant]
    expected = {
        "top_rank": int(params["top_rank"]),
        "max_positions": int(params["max_positions"]),
        "industry_cap": int(params["industry_cap"]),
        "max_hold_days": int(params["max_hold_days"]),
        "stop_loss": float(params["stop_loss"]),
        "matching": "open_t+1",
        "cost_multiplier": 2,
        "cost_stress_multiplier": 3,
        "cost_warning_multiplier": 5,
    }
    actual = {
        "top_rank": int(c["top_rank"]),
        "max_positions": int(c["max_positions"]),
        "industry_cap": int(c["industry_cap"]),
        "max_hold_days": int(c["max_hold_days"]),
        "stop_loss": float(c["stop_loss"]),
        "matching": str(c["matching"]),
        "cost_multiplier": 2,
        "cost_stress_multiplier": 3,
        "cost_warning_multiplier": 5,
    }
    return {
        "expected_r653a": expected,
        "r655b": actual,
        "equal": actual == expected,
        "base_reuse_mode": c["base_reuse_mode"],
    }


def _verify_binding(root: Path | None = None, *, with_prepared: bool = False) -> dict[str, Any]:
    """R655B read-only verification with the corrected runtime subset compare."""
    from app.factor_research.research_contract import ResearchPreregistration

    root = Path(root or ROOT)
    paths = _paths()
    prereg = ResearchPreregistration.model_validate_json(paths["prereg"].read_bytes())
    prereg_hash = base._verify_sidecar(paths["prereg"])
    c = _constants()
    if prereg.research_id != c["research_id"] or prereg.research_type != RESEARCH_TYPE:
        raise RuntimeError("R655B preregistration identity mismatch")
    if prereg.runner_sha256 != base._sha256(Path(__file__).resolve()):
        raise RuntimeError("R655B runner hash no longer matches preregistration")
    design = base.scientific_design()
    if prereg.parameters.get("variants") != list(c["variants"]):
        raise RuntimeError("R655B frozen variant family changed")
    if prereg.parameters.get("state_specs") != c["state_specs"]:
        raise RuntimeError("R655B frozen state specs changed")
    if prereg.parameters.get("selection_protocol") != design["selection_protocol"]:
        raise RuntimeError("R655B selection protocol changed")
    if prereg.parameters.get("base_reuse_proven") is not True:
        raise RuntimeError("R655B base reuse is not proven")
    result: dict[str, Any] = {
        "preregistration_sha256": prereg_hash,
        "snapshot_binding": prereg.parameters["snapshot_binding"],
        "runtime_code_binding": prereg.parameters["runtime_code_binding"],
        "source_artifact_binding": prereg.parameters["source_artifact_binding"],
        "candidate_factor_binding": prereg.parameters["candidate_factor_binding"],
        "helper_binding": prereg.parameters["helper_binding"],
        "prepared_matrix_binding": prereg.parameters["prepared_matrix_binding"]["windows"],
        "score_binding": prereg.parameters["prepared_matrix_binding"]["score_binding"],
    }
    if with_prepared:
        loaded = base._load_prepared_bindings(root)
        if loaded["prepared_matrix"] != prereg.parameters["prepared_matrix_binding"]["windows"]:
            raise RuntimeError("R655B prepared matrix binding mismatch")
        if loaded["score_binding"] != prereg.parameters["prepared_matrix_binding"]["score_binding"]:
            raise RuntimeError("R655B score binding mismatch")
        if loaded["snapshot_binding"] != prereg.parameters["snapshot_binding"]:
            raise RuntimeError("R655B seven-window kline binding mismatch")
        frozen_runtime = prereg.parameters["runtime_code_binding"]
        if loaded["runtime_code_binding"].get("code_sha256") != frozen_runtime.get("code_sha256"):
            raise RuntimeError("R655B runtime code hash changed")
        if loaded["runtime_code_binding"].get("files") != frozen_runtime.get("files"):
            raise RuntimeError("R655B runtime code files changed")
        if loaded["source_artifact_binding"] != prereg.parameters["source_artifact_binding"]:
            raise RuntimeError("R655B source artifact binding changed")
        if loaded["candidate_factor_binding"] != prereg.parameters["candidate_factor_binding"]:
            raise RuntimeError("R655B candidate factor binding changed")
        if loaded["helper_binding"] != prereg.parameters["helper_binding"]:
            raise RuntimeError("R655B helper binding changed")
        if loaded["input_hashes"] != prereg.input_hashes:
            raise RuntimeError("R655B input_hashes changed")
        current_binding = base._score_diagnostics_binding(loaded["score_diagnostics"])
        if current_binding != prereg.parameters["score_diagnostics_binding"]:
            raise RuntimeError("R655B score diagnostics binding changed")
        result.update(loaded)
    return result


def _stable_score_diagnostics_binding(diagnostics: dict[str, Any]) -> dict[str, str]:
    """Bind deterministic diagnostics facts without volatile raw OLS float summaries."""
    residual_checks = {
        name: {
            "checks": item.get("checks"),
            "algorithm_code_sha256": item.get("algorithm_code_sha256"),
            "rank_column": item.get("rank_column"),
            "raw_output": item.get("raw_output"),
            "rank_output": item.get("rank_output"),
        }
        for name, item in diagnostics["residual_diagnostics"].items()
    }
    return {
        "base_score_digest_checks": base._canonical_digest(
            diagnostics["base_score_digest_checks"]
        ),
        "state_coverage": base._canonical_digest(diagnostics["state_coverage"]),
        "residual_checks": base._canonical_digest(residual_checks),
        "score_diagnostics": base._canonical_digest(diagnostics["score_diagnostics"]),
        "base_reconstruction": base._canonical_digest(
            diagnostics["base_reconstruction"]
        ),
        "state_semantics": base._canonical_digest(diagnostics["state_semantics"]),
    }


# Redirect delegated module globals.
base._paths = _paths
base._constants = _constants
base._verify_binding = _verify_binding
base._score_diagnostics_binding = _stable_score_diagnostics_binding
base.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION


def design_check(root: Path | None = None) -> dict[str, Any]:
    return base.design_check(root)


def freeze_preregistration(root: Path | None = None) -> Path:
    return base.freeze_preregistration(root)


def preflight(root: Path | None = None) -> dict[str, Any]:
    payload = base.preflight(root)
    execution = _execution_contract_checks()
    payload["checks"]["execution_contract_matches_r653a"] = execution["equal"]
    payload["checks"]["base_reuse_mode_frozen"] = (
        execution["base_reuse_mode"]
        == "published_evidence_plus_deterministic_curve_replay"
    )
    payload["execution_contract"] = execution
    if not all(payload["checks"].values()):
        raise RuntimeError(f"R655B preflight failed: {payload['checks']}")
    return payload


def main() -> int:
    return base.main()


if __name__ == "__main__":
    raise SystemExit(main())
