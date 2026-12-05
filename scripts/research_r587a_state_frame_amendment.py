#!/usr/bin/env python3
"""R587A_STATE_FRAME_AMENDMENT: invalidate R587A finalists after symbol-panel state shift."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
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
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_ID = "R587A_STATE_FRAME_AMENDMENT"
RESEARCH_TYPE = "attribution"
RUNNER = "scripts/research_r587a_state_frame_amendment.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r587a_state_frame_amendment_preregistration.json"
)
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r587a_state_frame_amendment_result.json"
MARKDOWN = RESEARCH / "r587a_state_frame_amendment_result.md"

R587A_PREREG = RESEARCH / "r587a_untested_market_conditioners_preregistration.json"
R587A_RESULT = RESEARCH / "r587a_untested_market_conditioners_result.json"
R587A_MARKDOWN = RESEARCH / "r587a_untested_market_conditioners_result.md"
R587A_RUNNER = ROOT / "scripts" / "research_r587a_untested_market_conditioners.py"
R587B_RESULT = RESEARCH / "r587b_market_conditioner_block_confirmation_result.json"
R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
LEDGER = DATA / "factor_research/ledger/records.jsonl"

ORIGINAL_RECORD_ID = "lr_20cd4f3b197fa71639a4eb79"
EXPECTED_RESULT = "ca389d1812d00043b2119092d4b2b87628860f54a0a41804a778d5ed69b93938"
EXPECTED_PREREG = "b2ba3417c0846e57cab984a66f237cc181689fa7c89675b66894f6ae82142be5"
EXPECTED_MARKDOWN = "00b7a97db6436a38bfba3abc9063c2b4060f43b681b401a9db73153a6c78eb09"
EXPECTED_RUNNER = "9e837c9ce642a5ac28c0d928e4a9b21349603867fffc6d649ce40984cf07d45f"
EXPECTED_FINALISTS = 137
EXPECTED_PAIRS = 169
EXPECTED_MACROS = 13
EXPECTED_CANDIDATES = 13


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256(path: Path) -> str:
    return digest(path.read_bytes())


def relative(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(relative(path))
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {relative(sidecar)}")
    return parts[0]


def write_immutable(path: Path, raw: bytes) -> None:
    sidecar = path.with_name(path.name + ".sha256")
    if path.exists() or sidecar.exists():
        raise FileExistsError(relative(path))
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    temporary.unlink(missing_ok=True)
    with temporary.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
    sidecar.write_text(f"{digest(raw)}  {path.name}\n", encoding="ascii")


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _original_record() -> dict[str, Any]:
    for line in LEDGER.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        fp = row.get("input_fingerprints") or {}
        if (
            fp.get("research_id") == "R587A"
            and fp.get("result_sha256") == EXPECTED_RESULT
        ):
            return row
    raise RuntimeError("original R587A ledger record not found")


def _r587b_status() -> tuple[bool, str | None]:
    if not R587B_RESULT.exists():
        return False, None
    return True, verify_sidecar(R587B_RESULT)


def _n_dates_summary(original: dict[str, Any]) -> dict[str, Any]:
    metrics = original.get("metrics") or {}
    candidates = metrics.get("candidates") or {}
    pair_n_dates: list[int] = []
    ic_dates: list[int] = []
    for candidate in candidates.values():
        ic_value = candidate.get("ic_series_dates")
        if isinstance(ic_value, int):
            ic_dates.append(ic_value)
        for pair in (candidate.get("pairs") or {}).values():
            value = pair.get("n_dates")
            if isinstance(value, int):
                pair_n_dates.append(value)
    if not pair_n_dates or not ic_dates:
        raise RuntimeError("R587A result has no n_dates / ic_series_dates evidence")
    max_pair = max(pair_n_dates)
    max_ic = max(ic_dates)
    return {
        "pair_n_dates_values": sorted(set(pair_n_dates)),
        "pair_n_dates_min": min(pair_n_dates),
        "pair_n_dates_max": max_pair,
        "pair_n_dates_median": statistics.median(pair_n_dates),
        "ic_series_dates_values": sorted(set(ic_dates)),
        "ic_series_dates_min": min(ic_dates),
        "ic_series_dates_max": max_ic,
        "ic_series_dates_median": statistics.median(ic_dates),
        "max_duplication_factor": round(max_pair / max_ic, 6),
        "symbol_row_duplication_confirmed": max_pair > 100_000 and max_pair > 100 * max_ic,
    }


def measure() -> dict[str, Any]:
    row = _original_record()
    hashes = {
        "preregistration": verify_sidecar(R587A_PREREG),
        "result": verify_sidecar(R587A_RESULT),
        "markdown": verify_sidecar(R587A_MARKDOWN),
        "runner": sha256(R587A_RUNNER),
    }
    original = _load_json(R587A_RESULT)
    metrics = original.get("metrics") or {}
    finalists = metrics.get("finalists") or []
    candidates = metrics.get("candidates") or {}
    pair_count = sum(len((candidate.get("pairs") or {})) for candidate in candidates.values())
    macro_count = len(metrics.get("macro_summary") or {})
    nd = _n_dates_summary(original)
    runner_text = R587A_RUNNER.read_text(encoding="utf-8")
    state_frame_text = R576_RUNNER.read_text(encoding="utf-8")
    r587b_published, r587b_hash = _r587b_status()
    fp = row.get("input_fingerprints") or {}
    checks = {
        "original_record_id": row.get("record_id") == ORIGINAL_RECORD_ID,
        "original_research_id": fp.get("research_id") == "R587A",
        "original_prereg_bound": fp.get("preregistration_sha256") == hashes["preregistration"],
        "original_result_bound": fp.get("result_sha256") == hashes["result"],
        "original_markdown_bound": fp.get("markdown_sha256") == "sha256:" + hashes["markdown"],
        "original_runner_bound": fp.get("runner_sha256") == hashes["runner"],
        "original_prereg_pinned": hashes["preregistration"] == EXPECTED_PREREG,
        "original_result_pinned": hashes["result"] == EXPECTED_RESULT,
        "original_markdown_pinned": hashes["markdown"] == EXPECTED_MARKDOWN,
        "original_runner_pinned": hashes["runner"] == EXPECTED_RUNNER,
        "original_conclusion_admitted": original.get("conclusion") == "admitted_for_research",
        "finalist_count_137": len(finalists) == EXPECTED_FINALISTS,
        "pair_count_169": pair_count == EXPECTED_PAIRS,
        "macro_count_13": macro_count == EXPECTED_MACROS,
        "candidate_count_13": len(candidates) == EXPECTED_CANDIDATES,
        "n_dates_symbol_row_duplicated": nd["symbol_row_duplication_confirmed"],
        "ic_dates_approx_825": 823 <= nd["ic_series_dates_min"] <= nd["ic_series_dates_max"] <= 825,
        "root_cause_panel_passed_to_state_frame": (
            "states = R576.state_frame(panel, macro_id" in runner_text
            and "macro_daily" in runner_text
            and "panel = panel.join(macro_daily" in runner_text
        ),
        "state_frame_defense_present": (
            "state_frame expects one row per trading date, not a symbol-level panel"
            in state_frame_text
            and "state_frame input has duplicate dates; expected one row per trading date"
            in state_frame_text
        ),
        "r587b_not_published_or_recorded": (not r587b_published) or bool(r587b_hash),
    }
    if not all(checks.values()):
        failed = [name for name, passed in checks.items() if not passed]
        raise RuntimeError(f"R587A amendment binding failed: {failed}")
    return {
        "hashes": hashes,
        "original": original,
        "original_record": row,
        "finalist_count": len(finalists),
        "pair_count": pair_count,
        "macro_count": macro_count,
        "candidate_count": len(candidates),
        "n_dates": nd,
        "r587b_published": r587b_published,
        "r587b_result_sha256": r587b_hash,
        "checks": checks,
    }


def build_prereg(measured: dict[str, Any]) -> ResearchPreregistration:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(relative(PREREG))
    nd = measured["n_dates"]
    input_hashes = {
        "r587a_preregistration": measured["hashes"]["preregistration"],
        "r587a_result": measured["hashes"]["result"],
        "r587a_markdown": measured["hashes"]["markdown"],
        "r587a_runner": measured["hashes"]["runner"],
        "r587a_ledger_record": ORIGINAL_RECORD_ID,
        "r576_runner": sha256(R576_RUNNER),
    }
    if measured["r587b_result_sha256"] is not None:
        input_hashes["r587b_result"] = measured["r587b_result_sha256"]
    payload = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "Are the 137 R587A finalists valid after discovering that a symbol-level "
            "panel, rather than date-level macro_daily, was passed to R576.state_frame?"
        ),
        hypothesis=(
            "R587A state construction is invalid: shift(1) moved across symbol rows, "
            "duplicating each IC date by the daily cross-section and making every R587A "
            "finalist non-evidence. R587B, if published, inherits the defect and is also "
            "invalid; R587C must rebuild states from date-level macro_daily."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_frozen_r587a_result_and_ledger_record",
        input_hashes=input_hashes,
        parameters={
            "standard_validation": {
                "schema_version": 1,
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "status": "not_applicable",
                    "reason": "read-only state-frame invalidation attribution",
                },
                "parameter_mc": {
                    "required": False,
                    "status": "not_applicable",
                    "reason": "no parameter search or rerun",
                },
            },
            "amendment_verdict": "invalid",
            "original_finalist_count": EXPECTED_FINALISTS,
            "original_result_sha256": measured["hashes"]["result"],
            "original_ledger_record_id": ORIGINAL_RECORD_ID,
            "root_cause": (
                "R587A._build_panel returns a symbol x date panel containing macro "
                "columns; R587A.run_study passes that panel to R576.state_frame "
                "instead of the date-level macro_daily frame."
            ),
            "n_dates_observed": nd,
            "n_dates_interpretation": (
                "n_dates~196k is the IC-date count multiplied by the daily symbol-row "
                "cross-section; it is not an independent IC sample."
            ),
            "r587b_policy": (
                "If R587B is published, it inherits the same state_frame defect and is "
                "invalid until rerun with date-level macro_daily."
            ),
            "r587c_required": True,
            "r587c_design_requirement": (
                "R587C must call state_frame on a one-row-per-trading-date macro_daily "
                "frame, then join states back by date before conditional_test."
            ),
        },
        sample={
            "original_research_id": "R587A",
            "original_record_id": ORIGINAL_RECORD_ID,
            "r587b_published_at_amendment": measured["r587b_published"],
        },
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_original_hashes": True,
            "require_original_ledger_record": True,
            "require_finalist_count_137": True,
            "require_symbol_row_duplication": True,
            "require_r587c_rerun": True,
            "r587b_invalid_if_published": True,
        },
        falsification_checks=[
            "R587A result bytes and sidecar must match the pinned result hash.",
            "The original R587A ledger record must match its pinned record id and fingerprints.",
            "R587A must contain exactly 137 finalists and 169 pairs before invalidation.",
            "At least one R587A pair n_dates must be ~196k while IC series dates are ~823-825.",
            "R587A source must show state_frame(panel, ...) rather than state_frame(macro_daily, ...).",
            "The R576 state_frame defense must reject symbol-level and duplicate-date input.",
            "No R587A original result byte may be changed by this amendment.",
            "R587C must rerun with date-level macro_daily; R587A finalists are not carried forward.",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )
    raw = (
        json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode()
    ResearchPreregistration.model_validate_json(raw)
    write_immutable(PREREG, raw)
    return payload


def load_prereg() -> ResearchPreregistration:
    verify_sidecar(PREREG)
    payload = ResearchPreregistration.model_validate_json(PREREG.read_bytes())
    if payload.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("amendment runner hash mismatch")
    return payload


def build_result(registration: ResearchPreregistration, measured: dict[str, Any]) -> ResearchResultEnvelope:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "read-only state-frame invalidation attribution",
        },
        {
            "status": "not_applicable",
            "reason": "no parameter search or rerun",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    nd = measured["n_dates"]
    metrics = {
        "amendment_verdict": "invalid",
        "original_research_id": "R587A",
        "original_record_id": ORIGINAL_RECORD_ID,
        "original_preregistration_sha256": measured["hashes"]["preregistration"],
        "original_result_sha256": measured["hashes"]["result"],
        "original_markdown_sha256": measured["hashes"]["markdown"],
        "original_runner_sha256": measured["hashes"]["runner"],
        "original_finalist_count": measured["finalist_count"],
        "original_pair_count": measured["pair_count"],
        "original_macro_count": measured["macro_count"],
        "original_candidate_count": measured["candidate_count"],
        "root_cause": (
            "panel (symbol x date) was passed to R576.state_frame instead of "
            "date-level macro_daily; shift(1) moved across symbol rows"
        ),
        "n_dates_observed": nd,
        "n_dates_interpretation": (
            "~196k is symbol-row duplication of ~823-825 IC dates, not independent "
            "IC evidence"
        ),
        "r587b_published_at_amendment": measured["r587b_published"],
        "r587b_result_sha256": measured["r587b_result_sha256"],
        "r587b_invalid_if_published": True,
        "r587b_status": (
            "published_invalid_by_inheritance"
            if measured["r587b_published"]
            else "not_published_at_amendment_time"
        ),
        "r587c_required": True,
        "r587c_design_requirement": (
            "Use a one-row-per-trading-date macro_daily frame for state_frame, "
            "then date-join states before conditional_test."
        ),
        "standard_validation": receipt,
        "audit_research_classification": "attribution_state_frame_invalidation",
    }
    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=registration.runner_sha256,
        preregistration_sha256=sha256(PREREG),
        generated_at=datetime.now().astimezone(),
        conclusion="rejected",
        gate_results={
            "status": "invalid",
            "checks": measured["checks"],
            "original_finalists_invalid": measured["finalist_count"],
            "r587b_published": measured["r587b_published"],
            "r587b_invalidated": bool(measured["r587b_published"]),
            "r587c_required": True,
        },
        metrics=metrics,
        source_result_hashes=[
            measured["hashes"]["result"],
            measured["hashes"]["markdown"],
            measured["hashes"]["preregistration"],
            measured["hashes"]["runner"],
            sha256(R576_RUNNER),
        ],
        formal_evidence=None,
        known_limits=[
            "This is a read-only attribution; it does not rerun R587A or R587C.",
            "The original R587A result, preregistration, Markdown, runner, and ledger record remain immutable.",
            "The n_dates values in R587A are symbol-row duplicates, not independent IC observations.",
            "R587B is invalid only if it was published; R587C must rerun with date-level macro_daily.",
            "No active version, orders, paper target, or production enablement is produced.",
        ],
        negative_knowledge=[
            "All 137 R587A finalists are invalid because state_frame received a symbol-level panel.",
            "R587A pair n_dates ~196k are duplicated symbol-row IC dates, not ~823-825 independent dates.",
            "R587A original conclusion admitted_for_research is invalidated by this amendment.",
            "If R587B was published before this amendment, it inherits the same invalidity and must be rerun.",
            "R587C must rebuild state frames from date-level macro_daily before any retest.",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    if validate_result_for_preregistration(
        registration, result, preregistration_sha256=sha256(PREREG)
    ):
        raise RuntimeError("result/preregistration mismatch")
    return result


def render_markdown(measured: dict[str, Any], result: ResearchResultEnvelope) -> str:
    nd = measured["n_dates"]
    lines = [
        "# R587A state_frame 失效修订",
        "",
        "> research_type=`attribution`；只读修订，不重跑 R587A/R587C，不修改原结果字节。",
        "",
        "## 结论",
        "",
        "- 修订结论：`invalid` / `rejected`（负知识）",
        f"- R587A finalists：{measured['finalist_count']}，全部 invalid",
        f"- R587A pair count：{measured['pair_count']}；macro count：{measured['macro_count']}；candidate count：{measured['candidate_count']}",
        "",
        "## 根因",
        "",
        "- R587A `_build_panel` 返回的是 `symbol × date` panel，并在 panel 上挂了 macro 列。",
        "- `run_study` 把 `panel` 直接传给 `R576.state_frame`，而不是 date-level `macro_daily`。",
        "- 旧 `state_frame` 的 `shift(1)` 因此在 symbol 行之间移动，产生重复状态行。",
        "- `conditional_test` 再把每个 IC date 与重复状态 date 做 inner join，导致 `n_dates` 被放大为 symbol-row 重复。",
        "",
        "## n_dates 证据",
        "",
        f"- pair n_dates: min={nd['pair_n_dates_min']}, max={nd['pair_n_dates_max']}, median={nd['pair_n_dates_median']}",
        f"- IC series dates: min={nd['ic_series_dates_min']}, max={nd['ic_series_dates_max']}, median={nd['ic_series_dates_median']}",
        f"- max duplication factor: {nd['max_duplication_factor']}×",
        "- 结论：~196k 不是独立 IC 样本，而是每个 IC date 被日横截面重复。",
        "",
        "## R587B / R587C",
        "",
        f"- R587B published at amendment time：{measured['r587b_published']}",
        "- 若 R587B 已发布，它继承同一 state_frame 缺陷，同样 invalid。",
        "- R587C 必须使用 one-row-per-trading-date `macro_daily` 重建 state_frame，再按 date join 后执行 conditional_test。",
        "- R587A 的 137 finalists 不得带入 R587C。",
        "",
        "## 绑定",
        "",
        f"- R587A ledger record：`{ORIGINAL_RECORD_ID}`",
        f"- R587A preregistration SHA-256：`{measured['hashes']['preregistration']}`",
        f"- R587A result SHA-256：`{measured['hashes']['result']}`",
        f"- R587A Markdown SHA-256：`{measured['hashes']['markdown']}`",
        f"- R587A runner SHA-256：`{measured['hashes']['runner']}`",
        f"- amendment result conclusion：`{result.conclusion}`",
        "",
        "原始 R587A 文件与 ledger record 保持不可变；本修订只追加 negative knowledge。",
        "",
    ]
    return "\n".join(lines)


def publish(measured: dict[str, Any], registration: ResearchPreregistration) -> dict[str, Any]:
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError(relative(RESULT))
    result = build_result(registration, measured)
    markdown = render_markdown(measured, result)
    result_raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode()
    markdown_raw = markdown.encode()
    write_immutable(RESULT, result_raw)
    write_immutable(MARKDOWN, markdown_raw)
    from app.factor_research.ledger import ResearchLedger

    record = ResearchLedger(DATA).append(
        "r587a_state_frame_amendment_published",
        payload={
            "verdict": result.conclusion,
            "reason": "R587A finalists invalid: symbol-level panel passed to state_frame produced duplicated IC dates.",
            "negative_knowledge": "All 137 R587A finalists invalid; R587B if published invalid by inheritance; R587C must rerun with date-level macro_daily.",
            "supersedes_record_id": ORIGINAL_RECORD_ID,
            "evidence_refs": [
                {"kind": "research_evidence", "path": relative(RESULT).replace("data/", "", 1)},
                {"kind": "research_evidence", "path": relative(MARKDOWN).replace("data/", "", 1)},
            ],
            "input_fingerprints": {
                "research_type": RESEARCH_TYPE,
                "research_id": RESEARCH_ID,
                "preregistration_sha256": sha256(PREREG),
                "runner_sha256": sha256(Path(__file__).resolve()),
                "result_sha256": digest(result_raw),
                "markdown_sha256": digest(markdown_raw),
                "original_research_id": "R587A",
                "original_record_id": ORIGINAL_RECORD_ID,
                "original_result_sha256": measured["hashes"]["result"],
                "original_preregistration_sha256": measured["hashes"]["preregistration"],
                "original_runner_sha256": measured["hashes"]["runner"],
                "r587b_published": measured["r587b_published"],
                "r587b_result_sha256": measured["r587b_result_sha256"],
            },
            "metrics": result.metrics,
        },
    )
    return {
        "research_id": RESEARCH_ID,
        "result": relative(RESULT),
        "result_sha256": digest(result_raw),
        "markdown": relative(MARKDOWN),
        "markdown_sha256": digest(markdown_raw),
        "preregistration_sha256": sha256(PREREG),
        "ledger_record_id": record.record_id,
        "supersedes_record_id": ORIGINAL_RECORD_ID,
        "verdict": result.conclusion,
        "amendment_verdict": "invalid",
        "original_finalists_invalid": measured["finalist_count"],
        "r587b_published": measured["r587b_published"],
        "r587c_required": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    measured = measure()
    if args.freeze_preregistration:
        build_prereg(measured)
        print(json.dumps({"preregistration": relative(PREREG)}, ensure_ascii=False))
        return 0
    registration = load_prereg()
    if args.preflight:
        print(
            json.dumps(
                {
                    "checks": measured["checks"],
                    "original_finalists": measured["finalist_count"],
                    "pair_count": measured["pair_count"],
                    "macro_count": measured["macro_count"],
                    "n_dates": measured["n_dates"],
                    "r587b_published": measured["r587b_published"],
                    "r587b_result_sha256": measured["r587b_result_sha256"],
                    "amendment_verdict": "invalid",
                    "r587c_required": True,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    published = publish(measured, registration)
    print(json.dumps(published, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
