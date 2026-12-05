#!/usr/bin/env python3
"""R583-CASCADE: quantify whether the R576 look-ahead repair propagates.

This is a read-only attribution study.  It verifies the frozen R576, R577,
R577A, R578 and R582 result bytes, measures the target macro's presence in the
published downstream pair sets, and probes R578's current 73-pair guard with a
temporary hypothetical 79-pair fixture.  It never reruns R577, R577A or R578,
never rewrites an existing result, and never produces a portfolio return path.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import tempfile
from collections import Counter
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
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R583-CASCADE"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r583_r576_cascade_impact.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r583_cascade_impact_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r583_cascade_impact_result.json"
MARKDOWN = RESEARCH / "r583_cascade_impact_result.md"

R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R582_RESULT = RESEARCH / "r582_r576_lookahead_amendment_2026-12-05_result.json"

R577_RUNNER = ROOT / "scripts" / "research_r577_macro_conditional_confirmation.py"
R577A_RUNNER = ROOT / "scripts" / "research_r577a_pair_level_gate_amendment.py"
R578_RUNNER = ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
R582_RUNNER = ROOT / "scripts" / "research_r582_r576_lookahead_amendment.py"

TARGET_MACRO = "m1_m2_scissors_chg_1m"
EXPECTED_R577_SOURCE_COUNT = 116
EXPECTED_R577_CONFIRMED_COUNT = 0
EXPECTED_R577A_CONFIRMED_COUNT = 73
EXPECTED_R578_PAIR_COUNT = 73
EXPECTED_R578_FACTOR_COUNT = 13
EXPECTED_R582_NEW_PAIRS = (
    "ext_alt_hs300_cs_spread_60d",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
)
EXPECTED_R582_NEW_PAIR_COUNT = 6
EXPECTED_HYPOTHETICAL_R577A_COUNT = 79
EXPECTED_R577_CONCLUSION = "rejected"
EXPECTED_R577A_CONCLUSION = "admitted_for_research"
EXPECTED_R578_CONCLUSION = "admitted_for_research"
EXPECTED_R582_CONCLUSION = "watch_only"

SOURCE_RESULTS = {
    "r576_result": R576_RESULT,
    "r577_result": R577_RESULT,
    "r577a_result": R577A_RESULT,
    "r578_result": R578_RESULT,
    "r582_result": R582_RESULT,
}
CODE_INPUTS = {
    "r577_runner": R577_RUNNER,
    "r577a_runner": R577A_RUNNER,
    "r578_runner": R578_RUNNER,
    "r582_runner": R582_RUNNER,
}


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def relative(path: Path) -> str:
    return Path(path).relative_to(ROOT).as_posix()


def verified_sidecar_hash(path: Path) -> str:
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file():
        raise FileNotFoundError(f"research artifact missing: {relative(path)}")
    if not sidecar.is_file():
        raise FileNotFoundError(f"research sidecar missing: {relative(sidecar)}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed research sidecar: {relative(sidecar)}")
    observed = sha256(path)
    if parts[0] != observed:
        raise RuntimeError(f"research sidecar mismatch: {relative(path)}")
    return observed


def load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"research artifact is not an object: {relative(path)}")
    return payload


def write_immutable(path: Path, raw: bytes) -> None:
    """Create the preregistration exactly once using an atomic hard link."""
    path = Path(path)
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    if temporary.exists():
        temporary.unlink()
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    sidecar.write_text(f"{sha256_bytes(raw)}  {path.name}\n", encoding="ascii")


def load_module(name: str, path: Path) -> Any:
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load module: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def find_line(path: Path, needle: str, *, start_line: int = 1) -> tuple[int, str]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    for index in range(max(start_line - 1, 0), len(lines)):
        if needle in lines[index]:
            return index + 1, lines[index].strip()
    raise RuntimeError(f"source line not found in {relative(path)}: {needle}")


def macro_count(rows: list[dict[str, Any]], macro_id: str) -> int:
    return sum(1 for row in rows if str(row.get("macro_id")) == macro_id)


def macro_distribution(rows: list[dict[str, Any]]) -> dict[str, int]:
    counts = Counter(str(row.get("macro_id")) for row in rows)
    counts.setdefault(TARGET_MACRO, 0)
    return dict(sorted(counts.items()))


def collect_source_hashes(root: Path = ROOT) -> dict[str, str]:
    """Verify frozen result sidecars and hash the code contracts we cite."""
    root = Path(root)
    hashes: dict[str, str] = {}
    for path in SOURCE_RESULTS.values():
        frozen = root / path.relative_to(ROOT)
        hashes[relative(path)] = verified_sidecar_hash(frozen)
    for path in CODE_INPUTS.values():
        hashes[relative(path)] = sha256(root / path.relative_to(ROOT))
    return hashes


def source_result_hashes(input_hashes: dict[str, str]) -> list[str]:
    return [input_hashes[relative(path)] for path in SOURCE_RESULTS.values()]


def r577_source_contract(r577_payload: dict[str, Any]) -> dict[str, Any]:
    finalists_line, finalists_excerpt = find_line(
        R577_RUNNER,
        '(payload.get("metrics") or {}).get("finalists")',
    )
    source_rows = (r577_payload.get("metrics") or {}).get("source_r576_finalists") or []
    if not isinstance(source_rows, list):
        raise RuntimeError("R577 source_r576_finalists is not a list")
    return {
        "path": relative(R577_RUNNER),
        "function": "load_r576_finalists",
        "reads_result": relative(R576_RESULT),
        "reads_metric": "finalists",
        "not_reads_metric": "candidates",
        "line": finalists_line,
        "source_excerpt": finalists_excerpt,
        "observed_source_count": len(source_rows),
        "observed_target_macro_count": macro_count(source_rows, TARGET_MACRO),
    }


def r577a_source_contract(r577_payload: dict[str, Any]) -> dict[str, Any]:
    confirmed_line, confirmed_excerpt = find_line(
        R577A_RUNNER,
        'metrics.get("confirmed_finalists")',
    )
    dropped_line, dropped_excerpt = find_line(
        R577A_RUNNER,
        'metrics.get("dropped")',
    )
    metrics = r577_payload.get("metrics") or {}
    confirmed = metrics.get("confirmed_finalists") or []
    dropped = metrics.get("dropped") or []
    if not isinstance(confirmed, list) or not isinstance(dropped, list):
        raise RuntimeError("R577 confirmed/dropped pair fields are not lists")
    return {
        "path": relative(R577A_RUNNER),
        "function": "load_r577_pairs",
        "reads_result": relative(R577_RESULT),
        "reads_metric": "confirmed_finalists + dropped",
        "confirmed_line": confirmed_line,
        "confirmed_excerpt": confirmed_excerpt,
        "dropped_line": dropped_line,
        "dropped_excerpt": dropped_excerpt,
        "observed_source_count": len(confirmed) + len(dropped),
        "observed_target_macro_count": macro_count([*confirmed, *dropped], TARGET_MACRO),
    }


def probe_r578_pair_count_gate(
    root: Path,
    r578_module: Any,
    *,
    current_pairs: list[dict[str, Any]],
    new_factor_ids: list[str],
) -> dict[str, Any]:
    condition_line, condition_excerpt = find_line(
        R578_RUNNER,
        "if len(pairs) != 73:",
    )
    raise_line, raise_excerpt = find_line(
        R578_RUNNER,
        'raise ValueError(f"R577A confirmed pair count changed: {len(pairs)}")',
        start_line=condition_line,
    )
    expanded = [dict(row) for row in current_pairs]
    expanded.extend(
        {"macro_id": TARGET_MACRO, "factor_id": factor_id}
        for factor_id in new_factor_ids
    )
    raised = False
    exception_type: str | None = None
    exception_message: str | None = None
    with tempfile.TemporaryDirectory(prefix="r583-cascade-gate-") as temporary:
        temp_root = Path(temporary)
        path = temp_root / R577A_RESULT.relative_to(ROOT)
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = (
            json.dumps(
                {"metrics": {"confirmed_finalists": expanded}},
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
        path.write_bytes(raw)
        path.with_name(path.name + ".sha256").write_text(
            f"{sha256_bytes(raw)}  {path.name}\n", encoding="ascii"
        )
        try:
            r578_module.load_confirmed_pairs(temp_root)
        except ValueError as exc:
            raised = True
            exception_type = type(exc).__name__
            exception_message = str(exc)
    return {
        "path": relative(R578_RUNNER),
        "function": "load_confirmed_pairs",
        "condition": "len(pairs) != 73",
        "line": condition_line,
        "condition_excerpt": condition_excerpt,
        "raise_line": raise_line,
        "raise_excerpt": raise_excerpt,
        "guard_kind": "runtime_if_raise",
        "current_pair_count": len(current_pairs),
        "simulated_pair_count": len(expanded),
        "raises": raised,
        "exception_type": exception_type,
        "exception_message": exception_message,
        "expected_exception_message": (
            f"R577A confirmed pair count changed: {len(expanded)}"
        ),
        "scope": "hypothetical_materialized_r577a_expansion_only",
    }


def measure(root: Path = ROOT) -> dict[str, Any]:
    """Measure the frozen cascade without rerunning any downstream study."""
    root = Path(root)
    before_hashes = collect_source_hashes(root)

    r576 = load_json(root / R576_RESULT.relative_to(ROOT))
    r577 = load_json(root / R577_RESULT.relative_to(ROOT))
    r577a = load_json(root / R577A_RESULT.relative_to(ROOT))
    r578 = load_json(root / R578_RESULT.relative_to(ROOT))
    r582 = load_json(root / R582_RESULT.relative_to(ROOT))

    r576_finalists = (r576.get("metrics") or {}).get("finalists") or []
    if not isinstance(r576_finalists, list):
        raise RuntimeError("R576 metrics.finalists is not a list")
    r577_metrics = r577.get("metrics") or {}
    r577_source_rows = r577_metrics.get("source_r576_finalists") or []
    r577_confirmed = r577_metrics.get("confirmed_finalists") or []
    if not isinstance(r577_source_rows, list) or not isinstance(r577_confirmed, list):
        raise RuntimeError("R577 pair fields are not lists")

    r577a_metrics = r577a.get("metrics") or {}
    r577a_confirmed = r577a_metrics.get("confirmed_finalists") or []
    r577a_rejected = r577a_metrics.get("rejected_finalists") or []
    if not isinstance(r577a_confirmed, list) or not isinstance(r577a_rejected, list):
        raise RuntimeError("R577A pair fields are not lists")

    r578_module = load_module(
        "research_r578_macro_gated_portfolio_cascade_probe", R578_RUNNER
    )
    factor_directions = dict(r578_module.FACTOR_DIRECTIONS)
    factor_ids = sorted(factor_directions)
    current_r578_pairs = r578_module.load_confirmed_pairs(root)
    current_r578_macro_distribution = macro_distribution(current_r578_pairs)

    r582_metrics = r582.get("metrics") or {}
    repaired_summary = r582_metrics.get("repaired_summary") or {}
    new_pairs = repaired_summary.get("passing_pairs") or []
    if not isinstance(new_pairs, list):
        raise RuntimeError("R582 repaired passing_pairs is not a list")
    new_pairs = sorted(str(item) for item in new_pairs)

    gate_probe = probe_r578_pair_count_gate(
        root,
        r578_module,
        current_pairs=current_r578_pairs,
        new_factor_ids=new_pairs,
    )

    r577_contract = r577_source_contract(r577)
    r577a_contract = r577a_source_contract(r577)
    after_hashes = collect_source_hashes(root)
    source_bytes_unchanged = before_hashes == after_hashes

    downstream_bytes_unchanged = {}
    for role, path in (
        ("r577", R577_RESULT),
        ("r577a", R577A_RESULT),
        ("r578", R578_RESULT),
    ):
        key = relative(path)
        before = before_hashes[key]
        after = after_hashes[key]
        downstream_bytes_unchanged[role] = {
            "path": key,
            "sha256_before": before,
            "sha256_after": after,
            "unchanged": before == after,
        }
    downstream_bytes_unchanged["all_unchanged"] = all(
        item["unchanged"]
        for item in downstream_bytes_unchanged.values()
        if isinstance(item, dict)
    )

    r577_source_hashes = r577.get("source_result_hashes") or []
    r577a_source_hashes = r577a.get("source_result_hashes") or []
    r578_source_hashes = r578.get("source_result_hashes") or []
    r582_source_hashes = r582.get("source_result_hashes") or []
    r576_hash = before_hashes[relative(R576_RESULT)]
    r577_hash = before_hashes[relative(R577_RESULT)]
    r577a_hash = before_hashes[relative(R577A_RESULT)]
    r578_hash = before_hashes[relative(R578_RESULT)]
    r582_hash = before_hashes[relative(R582_RESULT)]

    new_pairs_in_r578 = all(factor_id in factor_directions for factor_id in new_pairs)
    r578_pair_factor_ids = sorted(
        {str(row["factor_id"]) for row in current_r578_pairs}
    )
    r578_design = r578.get("design") or {}
    r578_metric_design = (r578.get("metrics") or {}).get("design") or {}
    r578_candidates = r578_metric_design.get("candidates") or r578_design.get("candidates") or []
    r582_r578_check = r582_metrics.get("r578_check") or {}

    checks = {
        "source_sidecars_verified": True,
        "r576_finalist_count_116": len(r576_finalists)
        == EXPECTED_R577_SOURCE_COUNT,
        "r577_source_count_116": len(r577_source_rows)
        == EXPECTED_R577_SOURCE_COUNT,
        "r577_target_macro_count_zero": macro_count(r577_source_rows, TARGET_MACRO)
        == 0,
        "r577_confirmed_count_zero": len(r577_confirmed)
        == EXPECTED_R577_CONFIRMED_COUNT,
        "r577a_source_count_116": (
            len(r577a_confirmed) + len(r577a_rejected)
        )
        == EXPECTED_R577_SOURCE_COUNT,
        "r577a_confirmed_count_73": len(r577a_confirmed)
        == EXPECTED_R577A_CONFIRMED_COUNT,
        "r577a_target_macro_count_zero": macro_count(r577a_confirmed, TARGET_MACRO)
        == 0,
        "r578_factor_count_13": len(factor_directions)
        == EXPECTED_R578_FACTOR_COUNT,
        "r578_pair_factor_set_matches": r578_pair_factor_ids == factor_ids,
        "r578_current_pair_count_73": len(current_r578_pairs)
        == EXPECTED_R578_PAIR_COUNT,
        "r578_target_macro_count_zero": current_r578_macro_distribution.get(
            TARGET_MACRO
        )
        == 0,
        "r582_new_pair_count_6": len(new_pairs) == EXPECTED_R582_NEW_PAIR_COUNT,
        "r582_new_pairs_exact": tuple(new_pairs) == EXPECTED_R582_NEW_PAIRS,
        "r582_new_pairs_in_r578": new_pairs_in_r578,
        "r582_passing_pairs_before_zero": r582_metrics.get("passing_pairs_before")
        == 0,
        "r582_passing_pairs_after_six": r582_metrics.get("passing_pairs_after")
        == EXPECTED_R582_NEW_PAIR_COUNT,
        "r578_hypothetical_79_raises": gate_probe["raises"]
        and gate_probe["simulated_pair_count"]
        == EXPECTED_HYPOTHETICAL_R577A_COUNT
        and gate_probe["exception_message"]
        == gate_probe["expected_exception_message"],
        "r577_reads_finalists_not_candidates": r577_contract["reads_metric"]
        == "finalists",
        "r577a_reads_r577_pairs": r577a_contract["reads_result"]
        == relative(R577_RESULT),
        "r577_source_hashes_match_r576": r577_source_hashes == [r576_hash],
        "r577a_source_hashes_match_r577": r577a_source_hashes == [r577_hash],
        "r578_source_hashes_include_upstream": {
            r577a_hash,
            r576_hash,
            r577_hash,
        }.issubset(set(r578_source_hashes)),
        "r582_source_hashes_include_upstream": {
            r576_hash,
            r577a_hash,
            r578_hash,
        }.issubset(set(r582_source_hashes)),
        "r577_conclusion_rejected": r577.get("conclusion")
        == EXPECTED_R577_CONCLUSION,
        "r577a_conclusion_admitted": r577a.get("conclusion")
        == EXPECTED_R577A_CONCLUSION,
        "r578_conclusion_admitted": r578.get("conclusion")
        == EXPECTED_R578_CONCLUSION,
        "r582_conclusion_watch_only": r582.get("conclusion")
        == EXPECTED_R582_CONCLUSION,
        "r578_design_candidates_match": sorted(str(x) for x in r578_candidates)
        == factor_ids,
        "r582_r578_target_count_zero": r582_r578_check.get(
            "target_conditioner_rows_in_confirmed_pairs"
        )
        == 0,
        "source_bytes_unchanged": source_bytes_unchanged,
        "downstream_bytes_unchanged": downstream_bytes_unchanged[
            "all_unchanged"
        ],
    }

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "read-only attribution; no portfolio return path",
        },
        {
            "status": "not_applicable",
            "reason": "no parameter search and no new strategy path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")

    negative_knowledge = (
        "R582's six repaired m1_m2_scissors_chg_1m pairs exist only in the "
        "R582 amendment. R577 still reads R576's frozen metrics.finalists (116 "
        "pairs, target macro 0), R577A still derives from R577's frozen result "
        "(73 confirmed pairs, target macro 0), and R578 still loads those 73 "
        "pairs. A hypothetical materialized 79-pair R577A would raise R578's "
        "runtime ValueError at the hard-coded 73-pair guard, but that expansion "
        "is not present in the published chain."
    )
    cascade_basis = [
        (
            f"{relative(R577_RUNNER)}:{r577_contract['line']} loads "
            "R576 metrics.finalists, not metrics.candidates."
        ),
        (
            f"R577 source_r576_finalists={len(r577_source_rows)} and "
            f"{TARGET_MACRO} count={macro_count(r577_source_rows, TARGET_MACRO)}."
        ),
        (
            f"R577A derives from {relative(R577_RESULT)} and has "
            f"confirmed_finalists={len(r577a_confirmed)} with "
            f"{TARGET_MACRO} count={macro_count(r577a_confirmed, TARGET_MACRO)}."
        ),
        (
            "R582 records passing_pairs_before=0 and passing_pairs_after=6, but "
            "does not rewrite R576 or any R577/R577A/R578 result bytes."
        ),
        (
            f"R578 currently loads {len(current_r578_pairs)} pairs successfully; "
            f"the hypothetical 79-pair fixture raises at {relative(R578_RUNNER)}:"
            f"{gate_probe['line']}."
        ),
        (
            "Therefore the repair does not enter the published downstream "
            "selection chain, and no R577/R577A/R578 rerun is required."
        ),
    ]

    metrics = {
        "target_macro": TARGET_MACRO,
        "r577_source_count": len(r577_source_rows),
        "r577_macro_presence": macro_count(r577_source_rows, TARGET_MACRO),
        "r577_confirmed_count": len(r577_confirmed),
        "r577a_confirmed_count": len(r577a_confirmed),
        "r577a_rejected_count": len(r577a_rejected),
        "r577a_macro_presence": macro_count(r577a_confirmed, TARGET_MACRO),
        "r578_pair_count": len(current_r578_pairs),
        "r578_factor_directions": factor_ids,
        "r578_factor_directions_map": dict(sorted(factor_directions.items())),
        "r578_macro_distribution": current_r578_macro_distribution,
        "r578_pair_count_gate": gate_probe,
        "r582_new_pairs": new_pairs,
        "r582_new_pairs_all_in_r578": new_pairs_in_r578,
        "r577_source_contract": r577_contract,
        "r577a_source_contract": r577a_contract,
        "cascade_required": False,
        "cascade_basis": cascade_basis,
        "downstream_bytes_unchanged": downstream_bytes_unchanged,
        "source_result_hashes_by_role": {
            "r576": r576_hash,
            "r577": r577_hash,
            "r577a": r577a_hash,
            "r578": r578_hash,
            "r582": r582_hash,
        },
        "negative_knowledge": negative_knowledge,
        "standard_validation": receipt,
    }
    return {
        "metrics": metrics,
        "gate": {"pass": all(checks.values()), "checks": checks},
        "source_result_hashes": source_result_hashes(before_hashes),
        "input_hashes": before_hashes,
    }


def build_preregistration(input_hashes: dict[str, str]) -> ResearchPreregistration:
    return ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "Does the R576 look-ahead repair's six newly passing "
            f"{TARGET_MACRO} pairs propagate into the already-published "
            "R577/R577A/R578 selection chain, or are they confined to the "
            "R582 amendment?"
        ),
        hypothesis=(
            "R577 reads R576 metrics.finalists from the frozen R576 result; "
            "that result contains 116 finalists and zero target-macro pairs. "
            "R577A therefore cannot inherit the six R582-only pairs, and R578 "
            "continues to consume the same 73 frozen confirmed pairs. A "
            "hypothetical 79-pair R577A would trip R578's hard-coded count guard, "
            "but no such expansion exists in the published chain."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source=(
            "project_frozen_r576_r577_r577a_r578_r582_results_and_runners"
        ),
        input_hashes=input_hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only attribution; no portfolio return path",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched",
                },
            },
            "target_macro": TARGET_MACRO,
            "read_only": True,
            "reruns_downstream": False,
            "rewrites_existing_results": False,
            "r578_guard_probe": "temporary hypothetical 79-pair fixture",
        },
        sample={
            "r576_finalists": EXPECTED_R577_SOURCE_COUNT,
            "r577_source_finalists": EXPECTED_R577_SOURCE_COUNT,
            "r577a_confirmed_finalists": EXPECTED_R577A_CONFIRMED_COUNT,
            "r578_confirmed_pairs": EXPECTED_R578_PAIR_COUNT,
            "r578_factor_directions": EXPECTED_R578_FACTOR_COUNT,
            "r582_new_pairs": EXPECTED_R582_NEW_PAIR_COUNT,
        },
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_source_sidecars": True,
            "require_r577_source_count": EXPECTED_R577_SOURCE_COUNT,
            "require_r577_target_macro_count": 0,
            "require_r577a_confirmed_count": EXPECTED_R577A_CONFIRMED_COUNT,
            "require_r577a_target_macro_count": 0,
            "require_r578_pair_count": EXPECTED_R578_PAIR_COUNT,
            "require_r578_factor_count": EXPECTED_R578_FACTOR_COUNT,
            "require_r578_target_macro_count": 0,
            "require_r582_new_pair_count": EXPECTED_R582_NEW_PAIR_COUNT,
            "require_hypothetical_79_raises": True,
            "require_source_bytes_unchanged": True,
        },
        falsification_checks=[
            "R577 runner must read R576 metrics.finalists rather than metrics.candidates",
            "R577 source_r576_finalists must contain 116 rows and zero target-macro rows",
            "R577A confirmed_finalists must contain 73 rows and zero target-macro rows",
            "R578 FACTOR_DIRECTIONS must contain exactly 13 factor ids",
            "all six R582 repaired passing pairs must be present in R578 FACTOR_DIRECTIONS",
            "R578 load_confirmed_pairs must accept the current 73-pair result",
            "a temporary 79-pair R577A fixture must raise ValueError at the hard-coded 73-pair guard",
            "R577, R577A and R578 result bytes must remain unchanged",
            "R582 must remain an amendment only and must not rewrite upstream bytes",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )


def ensure_preregistration(input_hashes: dict[str, str]) -> ResearchPreregistration:
    sidecar = PREREG.with_name(PREREG.name + ".sha256")
    if not PREREG.exists() and not sidecar.exists():
        preregistration = build_preregistration(input_hashes)
        raw = (
            json.dumps(
                preregistration.model_dump(mode="json"),
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            )
            + "\n"
        ).encode("utf-8")
        write_immutable(PREREG, raw)
    if not PREREG.is_file() or not sidecar.is_file():
        raise RuntimeError("R583-CASCADE preregistration publication is incomplete")
    verified_sidecar_hash(PREREG)
    preregistration = ResearchPreregistration.model_validate_json(
        PREREG.read_bytes()
    )
    if preregistration.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R583-CASCADE preregistration no longer matches runner bytes")
    if preregistration.input_hashes != input_hashes:
        raise RuntimeError("R583-CASCADE source hashes changed after preregistration")
    return preregistration


def render_markdown(metrics: dict[str, Any], checks: dict[str, bool]) -> str:
    gate = metrics["r578_pair_count_gate"]
    factor_rows = "\n".join(
        f"| `{factor_id}` | `{metrics['r578_factor_directions_map'][factor_id]}` |"
        for factor_id in metrics["r578_factor_directions"]
    )
    macro_rows = "\n".join(
        f"| `{macro_id}` | {count} |"
        for macro_id, count in metrics["r578_macro_distribution"].items()
    )
    hash_rows = "\n".join(
        f"| {role.upper()} | `{digest}` |"
        for role, digest in metrics["source_result_hashes_by_role"].items()
    )
    gate_rows = "\n".join(
        f"- `{name}`：`{value}`" for name, value in checks.items()
    )
    new_pair_rows = [
        f"- `{factor_id}`" for factor_id in metrics["r582_new_pairs"]
    ]
    return "\n".join(
        [
            "# R583-CASCADE — R576 前视修复的下游级联影响",
            "",
            "> 归因研究（attribution），只读取并核对冻结结果；不重跑 R577/R577A/R578，",
            "> 不重写既有产物，不产生收益、订单或生产结论；`active_version=null`。",
            "",
            "## 影响面量化",
            "",
            "| 检查项 | 实测值 |",
            "| --- | ---: |",
            f"| R577 `source_r576_finalists` 总数 | {metrics['r577_source_count']} |",
            f"| R577 中 `{metrics['target_macro']}` 数量 | {metrics['r577_macro_presence']} |",
            f"| R577 `confirmed_finalists` 数量 | {metrics['r577_confirmed_count']} |",
            f"| R577A `confirmed_finalists` 数量 | {metrics['r577a_confirmed_count']} |",
            f"| R577A 中 `{metrics['target_macro']}` 数量 | {metrics['r577a_macro_presence']} |",
            f"| R578 `load_confirmed_pairs()` 当前数量 | {metrics['r578_pair_count']} |",
            f"| R578 中 `{metrics['target_macro']}` 数量 | {metrics['r578_macro_distribution'][metrics['target_macro']]} |",
            f"| R582 修复后新增 pair 数 | {len(metrics['r582_new_pairs'])} |",
            "",
            "## R578 的 13 个 FACTOR_DIRECTIONS",
            "",
            "| factor_id | direction |",
            "| --- | --- |",
            factor_rows,
            "",
            "R582 的 6 个新增 pair 的 factor_id 全部位于上述 13 个方向中：",
            "",
            *new_pair_rows,
            "",
            "## R578 73 对的 macro 分布",
            "",
            "| macro_id | count |",
            "| --- | ---: |",
            macro_rows,
            "",
            "`m1_m2_scissors_chg_1m` 在 R578 的 73 对中为 **0**。",
            "",
            "## 代码依据与 79 对门禁探测",
            "",
            f"- R577 输入读取：`{metrics['r577_source_contract']['path']}:"
            f"{metrics['r577_source_contract']['line']}`，函数 "
            f"`{metrics['r577_source_contract']['function']}` 读取 "
            f"`{metrics['r577_source_contract']['reads_result']}` 的 "
            f"`metrics.{metrics['r577_source_contract']['reads_metric']}`，"
            "不读取 `metrics.candidates`。",
            f"- R577A 输入读取：`{metrics['r577a_source_contract']['path']}:"
            f"{metrics['r577a_source_contract']['confirmed_line']}` 与 "
            f":{metrics['r577a_source_contract']['dropped_line']}，从 "
            f"`{metrics['r577a_source_contract']['reads_result']}` 读取 "
            f"`metrics.{metrics['r577a_source_contract']['reads_metric']}`。",
            f"- R578 当前门禁：`{gate['path']}:{gate['line']}` 的 "
            f"`{gate['condition']}` 在 `:{gate['raise_line']}` 抛出 "
            f"`{gate['exception_type']}`。",
            f"- 实测：当前 `{gate['current_pair_count']}` 对可正常加载；临时构造 "
            f"`{gate['simulated_pair_count']}` 对时 `raises={gate['raises']}`，"
            f"消息为 `{gate['exception_message']}`。",
            "- 这是运行时 `if` + `raise ValueError` 门禁，不是 Python `assert`；"
            "它只影响假设中的 79 对物化结果，当前发布链仍是 73 对。",
            "",
            "## 级联判定",
            "",
            f"`cascade_required = {metrics['cascade_required']}`",
            "",
            *[f"- {item}" for item in metrics["cascade_basis"]],
            "",
            "结论：R576 修复后的 6 对只存在于 R582 amendment，不进入 R577 的 116 对、",
            "R577A 的 73 对或 R578 的 73 对；因此**不需要级联重跑**，也**不需要**修改",
            "R578 的 73 对硬编码门禁。若未来要研究这 6 对，应另立新的下游研究，而不是",
            "把 R582 amendment 当作已发布 R577A 输入。",
            "",
            "## 源结果 SHA-256（实测）",
            "",
            "| 角色 | SHA-256 |",
            "| --- | --- |",
            hash_rows,
            "",
            "## 门禁",
            "",
            gate_rows,
            "",
            "## 已知局限",
            "",
            "- 本 runner 只读取冻结 JSON/代码并做临时门禁探测；没有重跑任何统计或组合路径。",
            "- 79 对探测是假设性 fixture，不表示 R577 重跑会真实产生 79 对。",
            "- R582 是 amendment；是否升级 R576 版本仍由用户决策，本报告不作版本升级。",
            "- 结论仅覆盖已发布的 R577/R577A/R578 选择链，不覆盖未来另立研究。",
            "- 不产生 active version、订单、纸面目标或生产启用。",
            "",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()

    input_hashes = collect_source_hashes(ROOT)
    preregistration = ensure_preregistration(input_hashes)
    if args.freeze_preregistration:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "preregistration": relative(PREREG),
                    "preregistration_sha256": sha256(PREREG),
                    "runner_sha256": preregistration.runner_sha256,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    measured = measure(ROOT)
    if args.preflight:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "source_result_hashes": measured["source_result_hashes"],
                    "metrics": measured["metrics"],
                    "gate": measured["gate"],
                    "publication": "skipped",
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0

    if not measured["gate"]["pass"]:
        raise RuntimeError(f"R583-CASCADE gate failed: {measured['gate']['checks']}")

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="watch_only",
        gate_results={
            "pass": measured["gate"]["pass"],
            "checks": measured["gate"]["checks"],
            "cascade_required": measured["metrics"]["cascade_required"],
        },
        metrics=measured["metrics"],
        source_result_hashes=measured["source_result_hashes"],
        formal_evidence=None,
        known_limits=[
            "read-only attribution over frozen R576/R577/R577A/R578/R582 results",
            "the 79-pair probe is a temporary hypothetical fixture, not a rerun of R577A",
            "R582 remains an amendment; R576 version upgrade remains a user decision",
            "no portfolio return, order, paper target, active version, or production enablement is produced",
        ],
        negative_knowledge=[measured["metrics"]["negative_knowledge"]],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        preregistration,
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")
    if result.source_result_hashes != source_result_hashes(input_hashes):
        raise RuntimeError("source_result_hashes do not match the frozen source set")

    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(measured["metrics"], measured["gate"]["checks"]),
        operation="r583_cascade_impact_published",
    )
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "preregistration": relative(PREREG),
                "preregistration_sha256": sha256(PREREG),
                "result": relative(published.result_path),
                "result_sha256": published.result_sha256,
                "markdown": relative(published.markdown_path),
                "markdown_sha256": published.markdown_sha256,
                "ledger_record_id": published.ledger_record_id,
                "ledger_created": published.created,
                "source_result_hashes": result.source_result_hashes,
                "r577_macro_presence": measured["metrics"]["r577_macro_presence"],
                "r577a_macro_presence": measured["metrics"]["r577a_macro_presence"],
                "cascade_required": measured["metrics"]["cascade_required"],
                "r578_pair_count_gate": measured["metrics"]["r578_pair_count_gate"],
                "gate": measured["gate"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
