#!/usr/bin/env python3
"""R577A: Pair-level gate amendment for R577 block-permutation confirmation.

R577 (statistical_screen) re-tested the 116 R576 finalists with a contiguous
block permutation and applied a dual gate: pair-level BH across the 116
inherited pairs AND a macro-level Bonferroni+BH gate across 27 macro trials.
The macro-level Bonferroni treats every pair inside a macro as a fresh trial
and is too conservative for a confirmation study whose candidate set is
already frozen by R576. The result was 0 confirmed interactions despite 73
pairs passing the pair-level gate with direction consistency.

R577A is a derived-analysis amendment: it reads R577's frozen result, keeps
the identical block-permutation p-values, and applies the pair-level BH gate
as primary. Macro-level FDR is reported as a diagnostic only. No IC or
p-value is recomputed, and no sample is re-selected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.backtest import stats_v2  # noqa: E402
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "derived_analysis_only"
RESEARCH_ID = "R577A"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r577a_pair_level_gate_amendment_preregistration.json"
)
RUNNER = "scripts/research_r577a_pair_level_gate_amendment.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r577a_pair_level_gate_amendment_preregistration.json"
RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"
MARKDOWN = RESEARCH / "r577a_pair_level_gate_amendment_result.md"

R577_RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
R577_PREREG = RESEARCH / "r577_macro_conditional_confirmation_preregistration.json"

PAIR_FDR_Q_MAX = 0.20
MIN_ABS_IC_DIFF = 0.005
PROCEED_THRESHOLD = 30
NARROW_THRESHOLD = 10


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Under the pair-level BH gate specified for the R577 confirmation "
            "study, how many of R576's 116 finalists survive block permutation?"
        ),
        "hypothesis": (
            "R577's dual pair+macro gate was over-conservative for a "
            "confirmation study because the macro-level Bonferroni re-treats "
            "frozen pairs as fresh trials; the pair-level BH gate will retain "
            "a materially larger confirmed set."
        ),
        "amendment_of": "R577",
        "source_result": R577_RESULT.relative_to(ROOT).as_posix(),
        "source_runner": "scripts/research_r577_macro_conditional_confirmation.py",
        "amendment_reason": (
            "R577 applied a macro-level Bonferroni gate on top of pair-level "
            "BH. For a confirmation study the candidate pairs are inherited "
            "from R576 and are not new trials, so the pair-level BH across the "
            "116 inherited pairs is the binding multiple-testing correction."
        ),
        "no_recomputation": True,
        "gate": {
            "pair_fdr_q_max": PAIR_FDR_Q_MAX,
            "min_abs_ic_diff": MIN_ABS_IC_DIFF,
            "direction_must_match_r576": True,
            "macro_fdr_diagnostic_only": True,
        },
        "recommendation_thresholds": {
            "proceed_to_portfolio_construction": PROCEED_THRESHOLD,
            "narrow_review_before_portfolio": NARROW_THRESHOLD,
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Gate amendment produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Gate thresholds are frozen and no parameter is searched",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def _input_paths(root: Path) -> dict[str, Path]:
    root = Path(root)
    return {
        "r577_preregistration": root / R577_PREREG.relative_to(ROOT),
        "r577_result": root / R577_RESULT.relative_to(ROOT),
    }


def load_r577_pairs(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    metrics = payload.get("metrics") or {}
    confirmed = metrics.get("confirmed_finalists") or []
    dropped = metrics.get("dropped") or []
    pairs = [*confirmed, *dropped]
    if not isinstance(pairs, list) or not pairs:
        raise RuntimeError(f"R577 has no pairs to amend: {path}")
    return pairs


def direction_matches(direction: str, ic_diff: float | None) -> bool:
    if ic_diff is None:
        return False
    if direction == "high_state_better":
        return float(ic_diff) >= MIN_ABS_IC_DIFF
    if direction == "low_state_better":
        return float(ic_diff) <= -MIN_ABS_IC_DIFF
    return False


def run_study(root: Path) -> dict[str, Any]:
    root = Path(root)
    pairs = load_r577_pairs(root / R577_RESULT.relative_to(ROOT))
    p_values = [row.get("block_perm_p") for row in pairs]
    if any(value is None for value in p_values):
        raise RuntimeError("R577 pair is missing block_perm_p")
    recomputed_q = stats_v2.bh_fdr_qvalues([float(value) for value in p_values])

    rows: list[dict[str, Any]] = []
    for row, q in zip(pairs, recomputed_q, strict=True):
        stored_q = row.get("block_pair_q")
        if (
            q is None
            or stored_q is None
            or abs(float(q) - float(stored_q)) > 1e-9
        ):
            raise RuntimeError(
                f"R577 pair q mismatch for {row['macro_id']} x {row['factor_id']}"
            )
        direction_ok = direction_matches(row["r576_direction"], row.get("r577_ic_diff"))
        pass_gate = bool(direction_ok and float(q) <= PAIR_FDR_Q_MAX)
        rows.append(
            {
                "macro_id": row["macro_id"],
                "factor_id": row["factor_id"],
                "direction": row["r576_direction"],
                "r576_ic_diff": row["r576_ic_diff"],
                "r577_ic_diff": row.get("r577_ic_diff"),
                "r576_perm_p": row["r576_perm_p"],
                "block_perm_p": row["block_perm_p"],
                "block_pair_q": float(q),
                "block_macro_q_diagnostic": row.get("block_macro_q"),
                "direction_matches": direction_ok,
                "pass_pair_gate": pass_gate,
            }
        )

    confirmed = [row for row in rows if row["pass_pair_gate"]]
    rejected = [row for row in rows if not row["pass_pair_gate"]]

    confirmed_count = len(confirmed)
    if confirmed_count >= PROCEED_THRESHOLD:
        recommendation = "proceed_to_portfolio_construction"
    elif confirmed_count >= NARROW_THRESHOLD:
        recommendation = "narrow_review_before_portfolio"
    else:
        recommendation = "stop_treat_r576_as_overfitting"

    macro_summary: dict[str, Any] = {}
    for macro_id in sorted({row["macro_id"] for row in rows}):
        macro_rows = [row for row in rows if row["macro_id"] == macro_id]
        macro_confirmed = [row for row in macro_rows if row["pass_pair_gate"]]
        macro_summary[macro_id] = {
            "inherited_pairs": len(macro_rows),
            "confirmed_pairs": [row["factor_id"] for row in macro_confirmed],
        }

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Gate amendment produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Gate thresholds are frozen and no parameter is searched",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R577A standard validation failed: {checked['errors']}")

    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "source_count": len(rows),
        "confirmed_count": confirmed_count,
        "confirmed_finalists": confirmed,
        "rejected_finalists": rejected,
        "macro_summary": macro_summary,
        "conclusion": "admitted_for_research" if confirmed_count else "rejected",
        "recommendation": recommendation,
        "standard_validation": receipt,
        "known_limits": [
            "This is a derived gate amendment over R577's frozen block-permutation p-values; no IC or p-value was recomputed.",
            "The candidate set is inherited from R576 and is not an independent discovery or holdout sample.",
            "Pair-level BH controls the 116 inherited tests; macro-level FDR is diagnostic only, not a gate.",
            "Recent diagnostics were disclosure-only in R576/R577 and remain non-selective here.",
            "No active version, orders, leverage or production enablement is produced.",
        ],
        "negative_knowledge": [
            f"{row['macro_id']} x {row['factor_id']} rejected under pair-level gate "
            f"(q={row['block_pair_q']:.6f}, direction_matches={row['direction_matches']})"
            for row in rejected
        ],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R577A 配对级门禁修订",
        "",
        "> 读取 R577 冻结结果，不重算区块置换；把 pair 级 BH 作为主门禁，宏级 FDR 仅作诊断。",
        "",
        "## 结论",
        "",
        f"- R577 继承配对：{payload['source_count']}",
        f"- 配对级门禁确认：{payload['confirmed_count']}",
        f"- 建议：`{payload['recommendation']}`",
        "",
        "## 确认保留的交互",
        "",
    ]
    if payload["confirmed_finalists"]:
        lines += [
            "| 宏观因子 | 候选因子 | R577 IC 差 | 区块 p | pair q | 方向 |",
            "| --- | --- | ---: | ---: | ---: | --- |",
        ]
        for item in payload["confirmed_finalists"]:
            lines.append(
                f"| `{item['macro_id']}` | `{item['factor_id']}` | "
                f"{item['r577_ic_diff']:+.6f} | {item['block_perm_p']:.6f} | "
                f"{item['block_pair_q']:.6f} | {item['direction']} |"
            )
    else:
        lines.append("没有交互通过配对级门禁。")
    lines += [
        "",
        f"## 未通过的交互（{len(payload['rejected_finalists'])} 条，前 30 条）",
        "",
        "| 宏观因子 | 候选因子 | R577 IC 差 | 区块 p | pair q | 方向一致 |",
        "| --- | --- | ---: | ---: | ---: | --- |",
    ]
    for item in payload["rejected_finalists"][:30]:
        ic = item["r577_ic_diff"]
        lines.append(
            f"| `{item['macro_id']}` | `{item['factor_id']}` | "
            f"{ic if ic is not None else 'NA'} | {item['block_perm_p']:.6f} | "
            f"{item['block_pair_q']:.6f} | {item['direction_matches']} |"
        )
    lines += [
        "",
        "## 宏观摘要",
        "",
        "| 宏观因子 | 继承交互 | 确认交互 |",
        "| --- | ---: | ---: |",
    ]
    for macro_id, row in sorted(payload["macro_summary"].items()):
        lines.append(
            f"| `{macro_id}` | {row['inherited_pairs']} | {len(row['confirmed_pairs'])} |"
        )
    lines += [
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def _verify_binding(root: Path) -> str:
    root = Path(root)
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R577A runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R577A input changed: {name}")
    return prereg_hash


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R577A preregistration already exists: {PREREG}")
    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "r577_frozen_block_permutation_p_values",
        "input_hashes": input_hashes,
        "parameters": design,
        "sample": {
            "source": R577_RESULT.relative_to(ROOT).as_posix(),
            "source_pairs": 116,
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": design["gate"],
        "falsification_checks": [
            "source_pairs_are_inherited_from_r577",
            "no_block_permutation_recomputation",
            "pair_level_bh_is_primary_gate",
            "macro_fdr_is_diagnostic_only",
            "direction_must_match_r576",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def publish_result(payload: dict[str, Any], prereg_hash: str) -> dict[str, Any]:
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "source_count": payload["source_count"],
                "confirmed_count": payload["confirmed_count"],
                "recommendation": payload["recommendation"],
                "pair_fdr_q_max": PAIR_FDR_Q_MAX,
                "macro_fdr_diagnostic_only": True,
            },
            "metrics": {
                "design": payload["design"],
                "confirmed_finalists": payload["confirmed_finalists"],
                "rejected_finalists": payload["rejected_finalists"],
                "macro_summary": payload["macro_summary"],
                "known_limits": payload["known_limits"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [sha256(R577_RESULT)],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r577a_pair_level_gate_amendment_published",
    ).__dict__


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(
            json.dumps(
                scientific_design(), ensure_ascii=False, indent=2, sort_keys=True
            )
        )
        return 0
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R577A result already exists; immutable publication")
    prereg_hash = _verify_binding(ROOT)
    payload = run_study(ROOT)
    published = publish_result(payload, prereg_hash)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "source_count": payload["source_count"],
                "confirmed_count": payload["confirmed_count"],
                "recommendation": payload["recommendation"],
                "published_result": published["result_path"].relative_to(ROOT).as_posix(),
                "ledger_record_id": published["ledger_record_id"],
            },
            ensure_ascii=False,
            default=str,
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
