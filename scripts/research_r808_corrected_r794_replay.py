#!/usr/bin/env python3
"""R808 corrected-code replay of the frozen R794 portfolio experiment.

This thin adapter reuses R794's existing score, execution, validation, and
publication path while assigning a new research identity and immutable output
namespace. It never edits or replaces R794 artifacts.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r794_r775_asset_turnover_blend as r794  # noqa: E402

_ORIGINAL_PAYLOAD = r794.preregistration_payload
_ORIGINAL_REPORT = r794._report

RESEARCH_ID = "R808"
PREFIX = "r808_corrected_r794_replay"
RUNNER = "scripts/research_r808_corrected_r794_replay.py"
TEST_FILE = "backend/tests/test_research_r808_corrected_r794_replay.py"
PLAN = "docs/research-audits/2026-12-19-r808-corrected-r794-replay-plan.md"
PREREG = ROOT / "data/factor_research/research/r808_corrected_r794_replay_preregistration.json"
RESEARCH_PREREGISTRATION = str(PREREG.relative_to(ROOT))
R794_PREREG = ROOT / "data/factor_research/research/r794_r775_asset_turnover_blend_preregistration.json"
R794_RESULT = ROOT / "data/factor_research/research/r794_r775_asset_turnover_blend_result.json"
R630_PREREG = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_preregistration.json"
R630_RESULT = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_sha256(value: Any) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(path)
    parts = sidecar.read_text(encoding="ascii").strip().split()
    digest = sha256(path)
    if len(parts) < 1 or parts[0] != digest:
        raise ValueError(f"sidecar mismatch: {path}")
    return digest


def verify_r794_parent_binding() -> tuple[str, str]:
    """Verify both R794 artifacts and their preregistration linkage."""
    prereg_sha = verify_sidecar(R794_PREREG)
    result_sha = verify_sidecar(R794_RESULT)
    prereg = json.loads(R794_PREREG.read_bytes())
    result = json.loads(R794_RESULT.read_bytes())
    if prereg.get("research_id") != "R794":
        raise ValueError("R794 parent preregistration identity mismatch")
    if result.get("research_id") != "R794":
        raise ValueError("R794 parent result identity mismatch")
    if result.get("preregistration_sha256") != prereg_sha:
        raise ValueError("R794 parent result does not bind the verified preregistration")
    return prereg_sha, result_sha


def reconstruct_r630_members(preregistration: dict[str, Any], result: dict[str, Any]) -> dict[str, Any]:
    """Rebuild the frozen 300-member input without consulting mutable cache."""
    if preregistration.get("research_id") != "R630" or result.get("research_id") != "R630":
        raise ValueError("R630 artifact identity mismatch")
    if result.get("preregistration_sha256") != preregistration.get("_verified_sha256"):
        raise ValueError("R630 result does not bind preregistration")
    universe = result.get("metrics", {}).get("universe", {})
    table = universe.get("coverage_table")
    if not isinstance(table, list) or len(table) != 300:
        raise ValueError("R630 frozen coverage table must contain 300 rows")
    symbols = [str(row.get("symbol") or "") for row in table]
    if any(not symbol for symbol in symbols) or len(set(symbols)) != 300:
        raise ValueError("R630 frozen member symbols are invalid")
    selected = sorted(str(symbol) for symbol in universe.get("selected_symbols", []))
    selected_from_table = sorted(str(row["symbol"]) for row in table if row.get("selected") is True)
    digest = hashlib.sha256(b"".join(item.encode("utf-8") + b"\0" for item in selected)).hexdigest()
    excluded = universe.get("excluded")
    excluded_from_table = [row for row in table if row.get("selected") is not True]
    expected = preregistration.get("input_hashes", {})
    if (
        len(selected) != 283
        or selected != selected_from_table
        or selected != sorted(set(selected))
        or digest != expected.get("fixed_pool_symbols")
        or digest != universe.get("selected_symbols_sha256")
        or canonical_sha256(table) != expected.get("fixed_pool_coverage_table")
        or canonical_sha256(table) != universe.get("coverage_table_sha256")
        or not isinstance(excluded, list)
        or excluded != excluded_from_table
        or canonical_sha256(excluded) != expected.get("fixed_pool_exclusion_table")
        or canonical_sha256(excluded) != universe.get("exclusion_table_sha256")
    ):
        raise ValueError("R630 frozen universe table/hash binding mismatch")
    current = universe.get("current_members")
    if not isinstance(current, dict) or current.get("count") != 300:
        raise ValueError("R630 current-member metadata missing")
    names = {str(row["symbol"]): str(row.get("name") or "") for row in table}
    return {**current, "symbols": sorted(names), "names": names}


def load_frozen_r630_members() -> tuple[dict[str, Any], str, str]:
    prereg_sha = verify_sidecar(R630_PREREG)
    result_sha = verify_sidecar(R630_RESULT)
    prereg = json.loads(R630_PREREG.read_bytes())
    result = json.loads(R630_RESULT.read_bytes())
    prereg["_verified_sha256"] = prereg_sha
    return reconstruct_r630_members(prereg, result), prereg_sha, result_sha


def configure(module: Any = r794) -> Any:
    """Set the reused R794 pipeline to a disjoint R808 artifact namespace."""
    module.RESEARCH_ID = RESEARCH_ID
    module.PREFIX = PREFIX
    module.RUNNER = RUNNER
    module.TEST_FILE = TEST_FILE
    module.PLAN = PLAN
    module.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    module.PREREG = PREREG
    frozen_members, r630_prereg_sha, r630_result_sha = load_frozen_r630_members()
    module.baseline.r630.load_current_members = lambda root=ROOT: copy.deepcopy(frozen_members)
    original_payload = _ORIGINAL_PAYLOAD
    original_report = _ORIGINAL_REPORT

    def bound_payload(base_module, loaded, diagnostics, _unused):
        payload = original_payload(base_module, loaded, diagnostics, None)
        parent_sha, parent_result_sha = verify_r794_parent_binding()
        # The fixed experiment uses R630's frozen universe, not the mutable
        # six-hour current-members cache as a historical input.
        payload["input_hashes"].pop("current_members_sha256", None)
        for old_key, new_key in (
            ("r794_runner_sha256", "r808_runner_sha256"),
            ("r794_test_sha256", "r808_test_sha256"),
            ("r794_plan_sha256", "r808_plan_sha256"),
        ):
            payload["input_hashes"][new_key] = payload["input_hashes"].pop(old_key)
        payload["input_hashes"]["source_r794_preregistration_sha256"] = parent_sha
        payload["parameters"]["source_r794_preregistration_sha256"] = parent_sha
        payload["input_hashes"]["source_r794_result_sha256"] = parent_result_sha
        payload["input_hashes"]["r630_preregistration_sha256"] = r630_prereg_sha
        payload["input_hashes"]["r630_result_sha256"] = r630_result_sha
        payload["parameters"]["r630_preregistration_sha256"] = r630_prereg_sha
        from app.factor_research.research_contract import ResearchPreregistration

        return ResearchPreregistration.model_validate(payload).model_dump(mode="json")

    def report(metrics):
        return original_report(metrics).replace("# R794 ", "# R808 ")

    module.preregistration_payload = bound_payload
    module._report = report
    return module


def ensure_new_output(prereg_path: Path = PREREG) -> None:
    """Refuse to reuse any formal R808 output path."""
    for suffix in ("_result.json", "_attempt.json"):
        target = prereg_path.with_name(PREFIX + suffix)
        if target.exists() or target.is_symlink():
            raise FileExistsError(f"R808 output already exists: {target}")


def validated_payload(module: Any = r794) -> dict[str, Any]:
    """Build and schema-validate the exact payload the freeze/run path uses."""
    module.r675.CONTROL_VARIANT = module.CONTROL
    module.r675.CANDIDATE_VARIANT = module.CANDIDATE
    module.r675.VARIANTS = (module.CONTROL, module.CANDIDATE)
    module.r675.FACTOR_ID = module.FACTOR_ID
    module.r675.FACTOR_DIRECTION = module.DIRECTION
    module.r675.CANDIDATE_WEIGHT = module.WEIGHT
    module.r675.FACTOR_MODE = "raw"
    base_module = module._base_module()
    base_module._module = module._module
    arm = base_module._module()
    for name in dir(arm.engine):
        fn = getattr(arm.engine, name)
        globals_ = getattr(fn, "__globals__", None)
        if globals_ and "CONTROL_VARIANT" in globals_:
            globals_["CONTROL_VARIANT"] = module.CONTROL
            globals_["CANDIDATE_VARIANT"] = module.CANDIDATE
            globals_["VARIANTS"] = (module.CONTROL, module.CANDIDATE)
            globals_["FACTOR_ID"] = module.FACTOR_ID
            globals_["FACTOR_DIRECTION"] = module.DIRECTION
            globals_["CANDIDATE_WEIGHT"] = module.WEIGHT
            globals_["FACTOR_MODE"] = "raw"
    loaded, diagnostics = module.build_scores()
    payload = module.preregistration_payload(
        base_module, loaded, diagnostics, base_module.preregistration_payload
    )
    from app.factor_research.research_contract import ResearchPreregistration

    return ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--design-check", action="store_true")
    group.add_argument("--schema-preflight", action="store_true")
    group.add_argument("--freeze-preregistration", action="store_true")
    group.add_argument("--preflight", action="store_true")
    group.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    module = configure()
    if args.run:
        ensure_new_output()
    if args.schema_preflight:
        payload = validated_payload(module)
        print(json.dumps({
            "research_id": RESEARCH_ID,
            "schema_valid": True,
            "runner_sha256_matches": payload["runner_sha256"] == sha256(ROOT / RUNNER),
            "planned_runs": payload["gates"]["new_formal_run_count"],
            "current_members_cache_bound": "current_members_sha256" in payload["input_hashes"],
        }, ensure_ascii=False, sort_keys=True))
        return
    module.main(argv)


if __name__ == "__main__":
    main()
