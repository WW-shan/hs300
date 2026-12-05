#!/usr/bin/env python3
"""R582: freeze the R576 monthly-difference look-ahead amendment evidence.

The evidence chain is read-only from the perspective of R576 and R581-LA.  The
runner verifies every referenced result sidecar, imports R581-LA's reconstruction
routine, checks the defective and repaired conditioner summaries against their
frozen values, and then publishes a new R582 attribution result through the
research-contract publisher.  No existing result, ext-data partition, builder,
ledger JSON, or R576/R578 conclusion is rewritten by this runner.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import math
import os
import sys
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

RESEARCH_ID = "R582"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r582_r576_lookahead_amendment.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r582_r576_lookahead_amendment_2026-12-05_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r582_r576_lookahead_amendment_2026-12-05_result.json"
MARKDOWN = RESEARCH / "r582_r576_lookahead_amendment_2026-12-05_result.md"

R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R581_LARS = RESEARCH / "r581_lookahead_impact_amendment_2026-12-04_result.json"
R581_LA_RUNNER = ROOT / "scripts/research_r581_lookahead_impact_amendment.py"
BUILDER = ROOT / "scripts/build_alt_factor_data.py"
MONEY_SUPPLY = DATA / "research" / "macro" / "money_supply.parquet"

FIELD = "m1_m2_scissors_chg_1m"
R581_LA_ID = "R581-LA"
R578_EXPECTED_SHA256 = (
    "d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb"
)
EXPECTED_R576_CONCLUSION = "admitted_for_research"
EXPECTED_R576_MACRO_P = 0.68831165
EXPECTED_R576_MACRO_Q = 0.84474612
EXPECTED_R576_THRESHOLD = 0.2
EXPECTED_REPAIRED_MACRO_P = 0.01298700
EXPECTED_REPAIRED_MACRO_Q = 0.02191556
EXPECTED_REPAIRED_THRESHOLD = -0.3
EXPECTED_PASSING_PAIRS = (
    "ext_alt_hs300_cs_spread_60d",
    "ext_alt_hs300_holder_top10_share_chg_qoq",
    "ext_alt_hs300_idio_vol_20d_low",
    "ext_alt_hs300_idio_vol_40d_low",
    "ext_alt_hs300_idio_vol_60d_low",
    "ext_alt_hs300_lhb_inst_net_buy_ratio_20d",
)
EXPECTED_R578_PAIRS = 73
CONCLUSION_IMPACT = (
    "R576 顶层 conclusion 的 admitted_for_research 状态由本 amendment 记录， conditioner "
    "级通过集合发生变化；是否升级 R576 版本由用户决策"
)


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return sha256_bytes(Path(path).read_bytes())


def relative(path: Path) -> str:
    return Path(path).relative_to(ROOT).as_posix()


def verified_sidecar_hash(
    path: Path, *, expected_sha256: str | None = None
) -> str:
    """Read and verify a sidecar, returning the observed artifact digest."""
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
    if expected_sha256 is not None and observed != expected_sha256:
        raise RuntimeError(
            f"unexpected research artifact digest for {relative(path)}: {observed}"
        )
    return observed


def write_immutable(path: Path, raw: bytes) -> None:
    """Create the artifact exactly once using an atomic hard link."""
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


def collect_source_hashes() -> dict[str, str]:
    """Measure all frozen inputs/results and enforce upstream sidecars."""
    r578_sha = verified_sidecar_hash(
        R578_RESULT, expected_sha256=R578_EXPECTED_SHA256
    )
    return {
        relative(R576_RESULT): verified_sidecar_hash(R576_RESULT),
        relative(R577A_RESULT): verified_sidecar_hash(R577A_RESULT),
        relative(R578_RESULT): r578_sha,
        relative(R581_LARS): verified_sidecar_hash(R581_LARS),
        relative(R581_LA_RUNNER): sha256(R581_LA_RUNNER),
        relative(BUILDER): sha256(BUILDER),
        relative(MONEY_SUPPLY): sha256(MONEY_SUPPLY),
    }


def result_source_hashes(input_hashes: dict[str, str]) -> list[str]:
    """Return the frozen source-result hashes in stable role order."""
    return [
        input_hashes[relative(R576_RESULT)],
        input_hashes[relative(R581_LARS)],
        input_hashes[relative(R577A_RESULT)],
        input_hashes[relative(R578_RESULT)],
    ]


def build_preregistration(input_hashes: dict[str, str]) -> ResearchPreregistration:
    return ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "Does repairing the build_alt_factor_data.py monthly-difference "
            "look-ahead defect change R576's "
            f"{FIELD} conditioner from zero passing pairs to six while leaving "
            "R578's 73 frozen confirmed pairs untouched?"
        ),
        hypothesis=(
            "After sorting effective_date before shift(1), the repaired "
            f"{FIELD} conditioner reproduces threshold=-0.3, macro_p=0.01298700, "
            "macro_q=0.02191556 and the exact six known passing pairs. R578 "
            "remains admitted_for_research because that conditioner occurs in "
            "none of its 73 frozen confirmed pairs."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source=(
            "project_frozen_r576_r577a_r578_r581_la_results_and_money_supply_source"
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
            "field": FIELD,
            "repair": "sort by effective_date before applying shift(1)",
            "recomputation_delegate": relative(R581_LA_RUNNER),
            "read_only": True,
            "rewrites_builder": False,
            "rewrites_ext_data": False,
            "rewrites_existing_results": False,
            "r576_version_upgrade": "deferred_to_user",
        },
        sample={
            "r576_window": {"start": "2022-05-05", "end": "2026-11-05"},
            "r578_confirmed_pairs": EXPECTED_R578_PAIRS,
            "r578_target_conditioner_count": 0,
        },
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_verified_upstream_sidecars": True,
            "require_defective_reconstruction_exact": True,
            "require_repaired_macro_p": EXPECTED_REPAIRED_MACRO_P,
            "require_repaired_macro_q": EXPECTED_REPAIRED_MACRO_Q,
            "require_passing_pairs_before": 0,
            "require_passing_pairs_after": 6,
            "require_r578_expected_sha256": R578_EXPECTED_SHA256,
            "require_r578_target_pair_count": 0,
            "require_source_bytes_unchanged": True,
        },
        falsification_checks=[
            "R576 result sidecar must match its exact on-disk bytes",
            "R581-LA result sidecar must match its exact on-disk bytes",
            "R581-LA defective reconstruction must reproduce macro_p=0.68831165",
            "R581-LA repaired reconstruction must reproduce threshold=-0.3, macro_p=0.01298700 and macro_q=0.02191556",
            "the repaired passing-pair set must equal the six preregistered names",
            "R578 must equal the preregistered SHA-256 and contain zero target-conditioner rows among 73 confirmed pairs",
            "all source bytes must remain unchanged after reconstruction",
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
        raise RuntimeError("R582 preregistration publication is incomplete")
    verified_sidecar_hash(PREREG)
    preregistration = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    if preregistration.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R582 preregistration no longer matches runner bytes")
    if preregistration.input_hashes != input_hashes:
        raise RuntimeError("R582 source hashes changed after preregistration")
    return preregistration


def _load_json(path: Path) -> dict[str, Any]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise RuntimeError(f"research artifact is not an object: {relative(path)}")
    return payload


def _assert_close(observed: Any, expected: float, *, tolerance: float, label: str) -> None:
    if observed is None or not math.isclose(
        float(observed), expected, rel_tol=tolerance, abs_tol=tolerance
    ):
        raise RuntimeError(f"{label} drifted: {observed!r} != {expected}")


def summarize_r576_original(payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("research_id") != "R576":
        raise RuntimeError("R576 research_id drifted")
    if payload.get("conclusion") != EXPECTED_R576_CONCLUSION:
        raise RuntimeError("R576 conclusion drifted")
    macros = payload.get("metrics", {}).get("macro_summary")
    if not isinstance(macros, dict) or not isinstance(macros.get(FIELD), dict):
        raise RuntimeError("R576 target macro summary is missing")
    summary = macros[FIELD]
    if summary.get("passing_pairs") != []:
        raise RuntimeError("R576 original passing_pairs must be empty")
    _assert_close(
        summary.get("macro_p"), EXPECTED_R576_MACRO_P, tolerance=1e-12, label="R576 macro_p"
    )
    _assert_close(
        summary.get("macro_q"), EXPECTED_R576_MACRO_Q, tolerance=1e-8, label="R576 macro_q"
    )
    _assert_close(
        summary.get("threshold"),
        EXPECTED_R576_THRESHOLD,
        tolerance=1e-12,
        label="R576 threshold",
    )
    return {
        "threshold": summary.get("threshold"),
        "macro_p": summary.get("macro_p"),
        "macro_q": summary.get("macro_q"),
        "passing_pairs": list(summary.get("passing_pairs") or []),
        "best_candidate": summary.get("best_candidate"),
        "best_pair_p": summary.get("best_pair_p"),
    }


def summarize_repair(repaired: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    passing = sorted(str(item) for item in (repaired.get("passing_pairs") or []))
    if tuple(passing) != EXPECTED_PASSING_PAIRS:
        raise RuntimeError(f"repaired passing-pair set drifted: {passing}")
    _assert_close(
        repaired.get("macro_p"),
        EXPECTED_REPAIRED_MACRO_P,
        tolerance=1e-8,
        label="repaired macro_p",
    )
    _assert_close(
        repaired.get("macro_q"),
        EXPECTED_REPAIRED_MACRO_Q,
        tolerance=1e-8,
        label="repaired macro_q",
    )
    _assert_close(
        repaired.get("threshold"),
        EXPECTED_REPAIRED_THRESHOLD,
        tolerance=1e-12,
        label="repaired threshold",
    )
    ranked = sorted(
        rows,
        key=lambda row: (
            float("inf")
            if row.get("repaired_perm_p", row.get("perm_p")) is None
            else float(row.get("repaired_perm_p", row.get("perm_p"))),
            str(row.get("factor_id")),
        ),
    )
    best = ranked[0] if ranked else {}
    best_p = best.get("repaired_perm_p", best.get("perm_p"))
    return {
        "threshold": round(float(repaired["threshold"]), 6),
        "macro_p": round(float(repaired["macro_p"]), 8),
        "macro_q": round(float(repaired["macro_q"]), 8),
        "passing_pairs": passing,
        "best_candidate": best.get("factor_id"),
        "best_pair_p": (
            round(float(best_p), 8) if best_p is not None else None
        ),
        "n_low": int(repaired["n_low"]),
        "n_high": int(repaired["n_high"]),
    }


def measure(
    *,
    before_hashes: dict[str, str],
    preregistration: ResearchPreregistration | None,
) -> dict[str, Any]:
    reference = load_module("research_r581_lookahead_impact_amendment_r582", R581_LA_RUNNER)
    r576_payload = _load_json(R576_RESULT)
    r581_payload = _load_json(R581_LARS)
    r577a_payload = _load_json(R577A_RESULT)
    r578_payload = _load_json(R578_RESULT)

    if r581_payload.get("research_id") != R581_LA_ID:
        raise RuntimeError("R581-LA research_id drifted")
    if r581_payload.get("research_type") != RESEARCH_TYPE:
        raise RuntimeError("R581-LA research_type drifted")

    measured = reference.measure()
    after_hashes = collect_source_hashes()
    if after_hashes != before_hashes:
        raise RuntimeError("source bytes changed during R582 reconstruction")
    if preregistration is not None and preregistration.input_hashes != after_hashes:
        raise RuntimeError("preregistered source hashes do not match current source bytes")

    stord_summary = summarize_r576_original(r576_payload)
    measured_r576 = measured.get("r576")
    if not isinstance(measured_r576, dict):
        raise RuntimeError("R581-LA reconstruction omitted r576 metrics")
    if measured_r576.get("passing_pairs_before") != 0:
        raise RuntimeError("defective reconstruction did not reproduce zero passing pairs")
    if measured_r576.get("passing_pairs_after") != len(EXPECTED_PASSING_PAIRS):
        raise RuntimeError("repaired reconstruction did not produce six passing pairs")
    _assert_close(
        measured_r576.get("stored", {}).get("macro_p"),
        EXPECTED_R576_MACRO_P,
        tolerance=1e-12,
        label="defective reconstructed macro_p",
    )

    repaired_summary = summarize_repair(
        measured_r576["repaired"], measured_r576.get("per_factor_pairs") or []
    )
    published_r581_r576 = r581_payload.get("metrics", {}).get("r576", {})
    for key in ("threshold", "macro_p", "macro_q", "passing_pairs"):
        left = repaired_summary[key]
        right = published_r581_r576.get("repaired", {}).get(key)
        if key == "passing_pairs":
            if sorted(right or []) != sorted(left):
                raise RuntimeError("R582 recomputation does not match published R581-LA pairs")
        else:
            _assert_close(left, float(right), tolerance=1e-8, label=f"R581-LA {key}")

    measured_regime = measured.get("regime")
    published_regime = r581_payload.get("metrics", {}).get("regime")
    if not isinstance(measured_regime, dict) or not isinstance(published_regime, dict):
        raise RuntimeError("R581-LA regime metrics are missing")
    rb = measured_regime.get("reconstructed_before") or {}
    ra = measured_regime.get("reconstructed_after") or {}
    regime_note = {
        "source": R581_LA_ID,
        "target_key": measured_regime.get("target_key"),
        "rank_before": rb.get("rank"),
        "rank_after": ra.get("rank"),
        "tier_before": rb.get("tier"),
        "tier_after": ra.get("tier"),
        "n_same_before_after": measured_regime.get("n_same_before_after"),
        "note": (
            "R581-LA 记录该 conditioner 的 regime tier 由 inverse_direction "
            "翻转为 watch_conditioner，rank 32→27；修复前后样本数一致。"
        ),
    }
    if (
        regime_note["rank_before"] != 32
        or regime_note["rank_after"] != 27
        or regime_note["tier_before"] != "inverse_direction"
        or regime_note["tier_after"] != "watch_conditioner"
        or regime_note["n_same_before_after"] is not True
    ):
        raise RuntimeError(f"R581-LA regime conclusion drifted: {regime_note}")
    if (
        published_regime.get("reconstructed_before", {}).get("rank") != 32
        or published_regime.get("reconstructed_after", {}).get("rank") != 27
        or published_regime.get("reconstructed_after", {}).get("tier")
        != "watch_conditioner"
    ):
        raise RuntimeError("published R581-LA regime note no longer matches the recomputation")

    confirmed = r577a_payload.get("metrics", {}).get("confirmed_finalists")
    if not isinstance(confirmed, list):
        raise RuntimeError("R577A confirmed_finalists is missing")
    confirmed_count = len(confirmed)
    if confirmed_count != EXPECTED_R578_PAIRS:
        raise RuntimeError(f"R577A confirmed pair count drifted: {confirmed_count}")
    target_rows = sum(1 for row in confirmed if row.get("macro_id") == FIELD)
    if target_rows != 0:
        raise RuntimeError(f"R578 confirmed pairs contain {target_rows} target rows")
    design_pairs = r578_payload.get("metrics", {}).get("design", {}).get(
        "confirmed_pair_count"
    )
    if design_pairs != EXPECTED_R578_PAIRS:
        raise RuntimeError(f"R578 design confirmed_pair_count drifted: {design_pairs}")
    if r578_payload.get("conclusion") != EXPECTED_R576_CONCLUSION:
        raise RuntimeError("R578 conclusion drifted")

    r578_check = {
        "result_path": relative(R578_RESULT),
        "observed_sha256": before_hashes[relative(R578_RESULT)],
        "expected_sha256": R578_EXPECTED_SHA256,
        "sha256_matches": before_hashes[relative(R578_RESULT)]
        == R578_EXPECTED_SHA256,
        "confirmed_pair_count": confirmed_count,
        "r578_design_confirmed_pair_count": design_pairs,
        "target_conditioner": FIELD,
        "target_conditioner_rows_in_confirmed_pairs": target_rows,
        "conclusion": r578_payload.get("conclusion"),
        "disposition": (
            "R578 remains admitted_for_research; this amendment neither overturns "
            "nor invalidates R578."
        ),
    }
    if not r578_check["sha256_matches"]:
        raise RuntimeError("R578 SHA-256 does not match the preregistered value")

    checks = {
        "r576_source_sidecar_verified": True,
        "r581_la_source_sidecar_verified": True,
        "r577a_source_sidecar_verified": True,
        "r578_source_sidecar_and_expected_sha256_verified": True,
        "defective_series_reproduced_exactly": (
            int(measured.get("fidelity", {}).get("mismatches", -1)) == 0
            and int(measured.get("fidelity", {}).get("null_pattern_mismatches", -1)) == 0
        ),
        "defective_macro_p_reproduced": True,
        "repaired_summary_reproduced": True,
        "passing_pairs_before_zero": measured_r576.get("passing_pairs_before") == 0,
        "passing_pairs_after_six": measured_r576.get("passing_pairs_after") == 6,
        "regime_flip_reproduced": True,
        "r578_sha256_matches_expected": r578_check["sha256_matches"],
        "r578_confirmed_pair_count_73": confirmed_count == EXPECTED_R578_PAIRS,
        "r578_target_conditioner_rows_zero": target_rows == 0,
        "source_bytes_unchanged": after_hashes == before_hashes,
    }
    metrics = {
        "field": FIELD,
        "stord_summary": stord_summary,
        "repaired_summary": repaired_summary,
        "passing_pairs_before": measured_r576.get("passing_pairs_before"),
        "passing_pairs_after": measured_r576.get("passing_pairs_after"),
        "passing_pairs": repaired_summary["passing_pairs"],
        "conclusion_impact": CONCLUSION_IMPACT,
        "regime_note": regime_note,
        "r578_check": r578_check,
        "source_result_hashes_by_role": {
            "r576_result": before_hashes[relative(R576_RESULT)],
            "r581_la_result": before_hashes[relative(R581_LARS)],
            "r577a_result": before_hashes[relative(R577A_RESULT)],
            "r578_result": before_hashes[relative(R578_RESULT)],
        },
        "source_bytes_unchanged": True,
    }
    return {
        "metrics": metrics,
        "checks": checks,
        "source_result_hashes": result_source_hashes(before_hashes),
    }


def render_markdown(metrics: dict[str, Any], checks: dict[str, bool]) -> str:
    before = metrics["stord_summary"]
    after = metrics["repaired_summary"]
    r578 = metrics["r578_check"]
    regime = metrics["regime_note"]
    lines = [
        "# R582 — R576 月度差分前视缺陷正式修订证据",
        "",
        "> 归因研究（attribution），只固化冻结结果的缺陷事实和修复后复算结果；",
        "> 不重写 R576/R578，不升级版本，不产生组合收益、订单或生产结论。",
        "",
        "## conditioner 对照",
        "",
        "| 项目 | R576 原始（缺陷口径） | R582 修复后复算 |",
        "| --- | ---: | ---: |",
        f"| threshold | {before['threshold']} | {after['threshold']} |",
        f"| macro_p | {before['macro_p']} | {after['macro_p']} |",
        f"| macro_q | {before['macro_q']} | {after['macro_q']} |",
        f"| passing pairs | {len(before['passing_pairs'])} | {len(after['passing_pairs'])} |",
        f"| best candidate | `{before['best_candidate']}` | `{after['best_candidate']}` |",
        f"| best pair p | {before['best_pair_p']} | {after['best_pair_p']} |",
        "",
        "- 原始值直接读取冻结的 R576 result JSON，并把该 JSON 的实测 SHA-256 "
        "写入本研究的 `source_result_hashes`。",
        "- 修复后值来自导入 R581-LA runner 的 `measure()` 重建；缺陷口径 macro_p "
        "先自校验为 `0.68831165`，再切换到正确序列。",
        "",
        "## 修复后 6 个通过 pair",
        "",
    ]
    lines.extend(f"- `{item}`" for item in after["passing_pairs"])
    lines += [
        "",
        f"- `passing_pairs_before={metrics['passing_pairs_before']}`",
        f"- `passing_pairs_after={metrics['passing_pairs_after']}`",
        "",
        "## 结论边界",
        "",
        metrics["conclusion_impact"],
        "",
        "R576 的顶层 `admitted_for_research` 原文仍按其冻结字节存在；R582 只记录 "
        "conditioner 级通过集合发生变化。是否升级 R576 版本由用户决策，本 runner "
        "不作升级、降级或替代决定。",
        "",
        "## Regtime 参考",
        "",
        f"- 来源：`{regime['source']}`",
        f"- rank：{regime['rank_before']} → {regime['rank_after']}",
        f"- tier：`{regime['tier_before']}` → `{regime['tier_after']}`",
        f"- 修复前后样本数一致：`{regime['n_same_before_after']}`",
        "",
        "## R578 核对",
        "",
        f"- R578 result SHA-256：`{r578['observed_sha256']}`",
        f"- 与任务指定值一致：`{r578['sha256_matches']}`",
        f"- confirmed pairs：{r578['confirmed_pair_count']}",
        f"- 含 `{r578['target_conditioner']}` 的 pair："
        f"{r578['target_conditioner_rows_in_confirmed_pairs']}",
        "- R578 保持 `admitted_for_research`；本修订不宣称 R578 被推翻、失效或不可用。",
        "",
        "## 门禁",
        "",
    ]
    lines.extend(f"- `{name}`：`{value}`" for name, value in checks.items())
    lines += [
        "",
        "## 已知边界",
        "",
        "- 本 runner 不重建 ext_data v4，不重跑并覆盖 R576，不修改任何既有产物字节。",
        "- 修复后数值是对 conditioner 输入的只读重建与 R576 统计函数复算，不是新的组合回测。",
        "- 只审计 `m1_m2_scissors_chg_1m`；其他 ext 字段不在本次修订范围。",
        "- R578 的核对只证明 73 个冻结 confirmed pair 中该 conditioner 计数为零，"
        "不扩展为新的组合结论。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--preflight", action="store_true", help="reconstruct and print without publishing"
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="reconstruct and print without publishing"
    )
    args = parser.parse_args()

    before_hashes = collect_source_hashes()
    preregistration: ResearchPreregistration | None = None
    if not (args.preflight or args.dry_run):
        preregistration = ensure_preregistration(before_hashes)

    measured = measure(before_hashes=before_hashes, preregistration=preregistration)
    metrics = measured["metrics"]
    checks = measured["checks"]

    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only attribution; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(
        receipt, research_type=RESEARCH_TYPE
    )
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt
    pass_gate = all(checks.values())

    if args.preflight or args.dry_run:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "research_type": RESEARCH_TYPE,
                    "source_result_hashes": measured["source_result_hashes"],
                    "metrics": metrics,
                    "gate": {"pass": pass_gate, "checks": checks},
                    "publication": "skipped",
                },
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0
    if not pass_gate:
        raise RuntimeError(f"R582 gate failed: {checks}")
    if preregistration is None:
        raise RuntimeError("preregistration missing")

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="watch_only",
        gate_results={"pass": pass_gate, "checks": checks},
        metrics=metrics,
        source_result_hashes=measured["source_result_hashes"],
        formal_evidence=None,
        known_limits=[
            "the repaired figures are an in-memory recomputation through R581-LA, not a rebuilt ext dataset or an overwritten R576 result",
            "R576 top-level conclusion bytes and version remain unchanged; upgrading R576 remains a user decision",
            "R578 remains admitted_for_research and is not invalidated by this amendment",
            "the six passing pairs are conditioner-level statistical evidence, not a portfolio return or trading conclusion",
            "only m1_m2_scissors_chg_1m is audited; the other ext fields are outside this amendment",
            "no active version, orders, paper target, leverage, or production enablement is produced",
        ],
        negative_knowledge=[
            "the frozen m1_m2_scissors_chg_1m column was shifted before sorting effective_date and therefore encoded the negated forward difference",
            "repairing that ordering changes this R576 conditioner from zero passing pairs to the six preregistered passing pairs",
            "the defect does not occur in any of R578's 73 frozen confirmed pairs; R578 remains admitted_for_research",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        preregistration,
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")
    if result.source_result_hashes[:2] != [
        before_hashes[relative(R576_RESULT)],
        before_hashes[relative(R581_LARS)],
    ]:
        raise RuntimeError("R576 and R581-LA result hashes are not present in source_result_hashes")

    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(metrics, checks),
        operation="r582_r576_lookahead_amendment_published",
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
                "stord_summary": metrics["stord_summary"],
                "repaired_summary": metrics["repaired_summary"],
                "passing_pairs_before": metrics["passing_pairs_before"],
                "passing_pairs_after": metrics["passing_pairs_after"],
                "passing_pairs": metrics["passing_pairs"],
                "conclusion_impact": metrics["conclusion_impact"],
                "regime_note": metrics["regime_note"],
                "r578_check": metrics["r578_check"],
                "gate": {"pass": pass_gate, "checks": checks},
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
