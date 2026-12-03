#!/usr/bin/env python3
"""R577: Block-permutation confirmation of R576 macro conditional IC.

R576 admitted 116/351 macro x factor conditional IC interactions using an
independent-label permutation test. Macro states are persistent and the
5-day forward-return IC series is autocorrelated, so independent label
shuffling is anti-conservative. R577 re-tests every R576 finalist with a
contiguous block permutation at block size 5 (the label horizon), with
block sizes 20 and 60 as diagnostic sensitivity checks.

This is a statistical confirmation screen, not a portfolio backtest.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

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
from app.factor_research.trial_registry import TrialRegistry  # noqa: E402

RESEARCH_TYPE = "statistical_screen"
RESEARCH_ID = "R577"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r577_macro_conditional_confirmation_preregistration.json"
)
RUNNER = "scripts/research_r577_macro_conditional_confirmation.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = RESEARCH / "r577_macro_conditional_confirmation_preregistration.json"
RESULT = RESEARCH / "r577_macro_conditional_confirmation_result.json"
MARKDOWN = RESEARCH / "r577_macro_conditional_confirmation_result.md"

R576_RUNNER = ROOT / "scripts" / "research_r576_macro_conditional_ic.py"
R576_RESULT = RESEARCH / "r576_macro_conditional_ic_result.json"
R576_PREREG = RESEARCH / "r576_macro_conditional_ic_preregistration.json"

PRIMARY_BLOCK_SIZE = 5
SENSITIVITY_BLOCK_SIZES = (20, 60)
PERMUTATIONS = 1000
SEED = 577001
MAX_FDR_Q = 0.20
MIN_ABS_IC_DIFF = 0.005
MIN_DATES_PER_STATE = 100
TRIAL_FAMILY = "r577_macro_conditional_confirmation_v1"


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


def _tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        with path.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        digest.update(b"\0")
    return digest.hexdigest()


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def load_r576_finalists(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    finalists = (payload.get("metrics") or {}).get("finalists") or []
    if not isinstance(finalists, list) or not finalists:
        raise RuntimeError(f"R576 has no finalists to confirm: {path}")
    return finalists


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Which R576 macro x factor conditional IC interactions survive a "
            "contiguous block-permutation test that preserves serial correlation?"
        ),
        "hypothesis": (
            "A subset of R576 finalists reflects genuine regime-dependent IC; "
            "the rest are inflated by independent-label permutation under "
            "persistent macro states and overlapping 5-day forward returns."
        ),
        "source_research_id": "R576",
        "source_result": R576_RESULT.relative_to(ROOT).as_posix(),
        "source_runner": R576_RUNNER.relative_to(ROOT).as_posix(),
        "blindness_status": (
            "source finalists already observed; R577 is a stricter "
            "confirmation test on the same frozen data, not a new discovery "
            "sample"
        ),
        "pre_freeze_exposure_disclosure": (
            "R576's independent-permutation finalists and their p-values were "
            "observed before the R577 protocol freeze. The R577 null "
            "distribution differs by construction (contiguous block shuffle), "
            "but the candidate set is inherited rather than re-selected."
        ),
        "primary_test": (
            "contiguous block permutation of the high/low macro state labels; "
            "block size 5 (label horizon); 1000 permutations; deterministic "
            "pair seeds"
        ),
        "sensitivity_tests": (
            "the same block permutation at block sizes 20 and 60; diagnostic "
            "only, not used for selection"
        ),
        "selection_uses_recent": False,
        "block_sizes": {
            "primary": PRIMARY_BLOCK_SIZE,
            "sensitivity": list(SENSITIVITY_BLOCK_SIZES),
        },
        "gates": {
            "min_abs_ic_diff": MIN_ABS_IC_DIFF,
            "pair_fdr_q_max": MAX_FDR_Q,
            "macro_fdr_q_max": MAX_FDR_Q,
            "min_dates_per_state": MIN_DATES_PER_STATE,
            "permutations": PERMUTATIONS,
            "seed": SEED,
            "direction_must_match_r576": True,
            "recent_policy": "disclosure_only_not_used_for_selection",
        },
        "execution": {
            "matching": "signal_close_to_horizon_close_return",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Conditional IC confirmation produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Block size and permutations are frozen before evaluation",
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
        "r576_runner": root / R576_RUNNER.relative_to(ROOT),
        "r576_preregistration": root / R576_PREREG.relative_to(ROOT),
        "r576_result": root / R576_RESULT.relative_to(ROOT),
    }


def _make_blocks(mask: np.ndarray, block_size: int) -> list[np.ndarray]:
    if block_size < 1:
        raise ValueError("block_size must be >= 1")
    return [mask[i : i + block_size].copy() for i in range(0, len(mask), block_size)]


def block_permutation_test(
    ic: pl.DataFrame,
    states: pl.DataFrame,
    *,
    block_size: int,
    permutations: int,
    seed: int,
) -> dict[str, Any]:
    """Compare mean IC across high/low states with a contiguous block permutation."""
    merged = (
        ic.select("date", "ic")
        .join(states.select("date", "_high"), on="date", how="inner")
        .drop_nulls(["ic", "_high"])
        .sort("date")
    )
    n_low = int((merged["_high"] == 0).sum())
    n_high = int((merged["_high"] == 1).sum())
    base = {
        "n_dates": merged.height,
        "n_low": n_low,
        "n_high": n_high,
        "pass_sample": False,
        "mean_ic_low": None,
        "mean_ic_high": None,
        "ic_diff": None,
        "block_perm_p": None,
        "block_size": block_size,
    }
    if (
        merged.height < 2 * MIN_DATES_PER_STATE
        or n_low < MIN_DATES_PER_STATE
        or n_high < MIN_DATES_PER_STATE
    ):
        return base
    values = merged["ic"].to_numpy().astype(float)
    mask = merged["_high"].to_numpy().astype(bool)
    mean_low = float(values[~mask].mean())
    mean_high = float(values[mask].mean())
    diff = mean_high - mean_low
    blocks = _make_blocks(mask, block_size)
    rng = np.random.default_rng(seed)
    abs_diff = abs(diff)
    count = 0
    for _ in range(permutations):
        order = rng.permutation(len(blocks))
        shuffled = np.concatenate([blocks[index] for index in order])
        perm_diff = float(values[shuffled].mean() - values[~shuffled].mean())
        if abs(perm_diff) >= abs_diff - 1e-15:
            count += 1
    p_value = (count + 1) / (permutations + 1)
    return {
        "n_dates": merged.height,
        "n_low": n_low,
        "n_high": n_high,
        "pass_sample": True,
        "mean_ic_low": round(mean_low, 6),
        "mean_ic_high": round(mean_high, 6),
        "ic_diff": round(diff, 6),
        "block_perm_p": round(p_value, 8),
        "block_size": block_size,
    }


def _pair_seed(macro_id: str, factor_id: str, block_size: int) -> int:
    raw = f"{RESEARCH_ID}|{macro_id}|{factor_id}|{block_size}".encode()
    return SEED + int(hashlib.sha256(raw).hexdigest()[:8], 16)


def confirmation_gate(
    *,
    r576_direction: str,
    r577_ic_diff: float | None,
    block_pair_q: float | None,
    block_macro_q: float | None,
    coverage_ok: bool,
    valid_dates_ok: bool,
) -> bool:
    if not coverage_ok or not valid_dates_ok:
        return False
    if r577_ic_diff is None or block_pair_q is None or block_macro_q is None:
        return False
    if r576_direction == "high_state_better":
        direction_ok = float(r577_ic_diff) >= MIN_ABS_IC_DIFF
    elif r576_direction == "low_state_better":
        direction_ok = float(r577_ic_diff) <= -MIN_ABS_IC_DIFF
    else:
        return False
    return (
        direction_ok
        and float(block_pair_q) <= MAX_FDR_Q
        and float(block_macro_q) <= MAX_FDR_Q
    )


def run_study(root: Path) -> dict[str, Any]:
    root = Path(root)
    r576 = _load_module("research_r576_macro_conditional_ic")
    finalists = load_r576_finalists(root / R576_RESULT.relative_to(ROOT))

    panel = r576._load_panel(root)
    candidates = r576._load_candidate_frame(root)
    panel = panel.join(candidates, on=["symbol", "date"], how="left")
    macros = r576._load_macro_frame(root)

    candidate_coverage = {
        factor_id: r576._candidate_coverage(panel, factor_id)
        for factor_id in r576.CANDIDATES
    }
    ic_series = {
        factor_id: r576._ic_series(panel, factor_id) for factor_id in r576.CANDIDATES
    }
    macro_states: dict[str, pl.DataFrame] = {}
    macro_gaps: list[dict[str, Any]] = []
    for macro_id in r576.MACROS:
        states = r576.state_frame(
            macros, macro_id, start=r576.START, train_end=r576.TRAIN_END
        )
        if states.is_empty():
            macro_gaps.append(
                {
                    "macro": macro_id,
                    "reason": "training window has insufficient non-null T-1 values",
                }
            )
            continue
        macro_states[macro_id] = states

    # Test every inherited R576 pair under the primary block size and
    # sensitivity block sizes.
    pair_rows: list[dict[str, Any]] = []
    missing_sources: list[dict[str, str]] = []
    for source in finalists:
        macro_id = str(source["macro_id"])
        factor_id = str(source["factor_id"])
        if macro_id not in macro_states or factor_id not in ic_series:
            missing_sources.append(
                {"macro_id": macro_id, "factor_id": factor_id, "reason": "missing source frame"}
            )
            continue
        primary = block_permutation_test(
            ic_series[factor_id],
            macro_states[macro_id],
            block_size=PRIMARY_BLOCK_SIZE,
            permutations=PERMUTATIONS,
            seed=_pair_seed(macro_id, factor_id, PRIMARY_BLOCK_SIZE),
        )
        sensitivity: dict[str, Any] = {}
        for block_size in SENSITIVITY_BLOCK_SIZES:
            sensitivity[str(block_size)] = block_permutation_test(
                ic_series[factor_id],
                macro_states[macro_id],
                block_size=block_size,
                permutations=PERMUTATIONS,
                seed=_pair_seed(macro_id, factor_id, block_size),
            )
        coverage = candidate_coverage[factor_id]
        coverage_ok = (
            int(coverage["valid_dates_ge_30"]) >= r576.MINIMUM_VALID_DATES
            and float(coverage["median_cross_section"]) >= r576.MINIMUM_CROSS_SECTION
        )
        pair_rows.append(
            {
                "macro_id": macro_id,
                "factor_id": factor_id,
                "r576_direction": str(source["direction"]),
                "r576_ic_diff": float(source["ic_diff"]),
                "r576_perm_p": float(source["perm_p"]),
                "r576_pair_q": float(source["pair_q"]),
                "r576_macro_q": float(source["macro_q"]),
                **primary,
                "sensitivity": sensitivity,
                "coverage_gate": bool(coverage_ok),
                "valid_dates_gate": bool(coverage_ok),
            }
        )

    primary_pvalues = [row["block_perm_p"] for row in pair_rows]
    primary_q = stats_v2.bh_fdr_qvalues(primary_pvalues)
    for row, q in zip(pair_rows, primary_q, strict=True):
        row["block_pair_q"] = q

    # Macro-level BH over the 27 macro trials, Bonferroni-combined within
    # each macro over its inherited pairs.
    macro_p: dict[str, float] = {}
    for macro_id in macro_states:
        ps = [
            row["block_perm_p"]
            for row in pair_rows
            if row["macro_id"] == macro_id and row["block_perm_p"] is not None
        ]
        n_pairs = max(len(ps), 1)
        macro_p[macro_id] = min(1.0, n_pairs * min(ps)) if ps else 1.0
    macro_ids = list(macro_states)
    macro_q_values = stats_v2.bh_fdr_qvalues(
        [macro_p[macro_id] for macro_id in macro_ids]
    )
    macro_q = {
        macro_id: q for macro_id, q in zip(macro_ids, macro_q_values, strict=True)
    }
    for row in pair_rows:
        row["block_macro_q"] = macro_q.get(row["macro_id"])

    for row in pair_rows:
        row["pass_gate"] = confirmation_gate(
            r576_direction=row["r576_direction"],
            r577_ic_diff=row.get("ic_diff"),
            block_pair_q=row.get("block_pair_q"),
            block_macro_q=row.get("block_macro_q"),
            coverage_ok=row["coverage_gate"],
            valid_dates_ok=row["valid_dates_gate"],
        )

    confirmed = [
        {
            "macro_id": row["macro_id"],
            "factor_id": row["factor_id"],
            "direction": row["r576_direction"],
            "r576_ic_diff": row["r576_ic_diff"],
            "r577_ic_diff": row["ic_diff"],
            "r576_perm_p": row["r576_perm_p"],
            "block_perm_p": row["block_perm_p"],
            "block_pair_q": row["block_pair_q"],
            "block_macro_q": row["block_macro_q"],
        }
        for row in pair_rows
        if row["pass_gate"]
    ]
    dropped = [
        {
            "macro_id": row["macro_id"],
            "factor_id": row["factor_id"],
            "r576_direction": row["r576_direction"],
            "r576_ic_diff": row["r576_ic_diff"],
            "r576_perm_p": row["r576_perm_p"],
            "r577_ic_diff": row["ic_diff"],
            "block_perm_p": row["block_perm_p"],
            "block_pair_q": row["block_pair_q"],
            "block_macro_q": row["block_macro_q"],
        }
        for row in pair_rows
        if not row["pass_gate"]
    ]

    sensitivity_summary: dict[str, Any] = {}
    for block_size in SENSITIVITY_BLOCK_SIZES:
        count = 0
        for row in pair_rows:
            block = row["sensitivity"][str(block_size)]
            ic_diff = block.get("ic_diff")
            p_value = block.get("block_perm_p")
            if ic_diff is None or p_value is None:
                continue
            if row["r576_direction"] == "high_state_better" and ic_diff >= MIN_ABS_IC_DIFF:
                count += 1
            elif row["r576_direction"] == "low_state_better" and ic_diff <= -MIN_ABS_IC_DIFF:
                count += 1
        sensitivity_summary[str(block_size)] = {
            "direction_consistent_count": count,
            "note": "diagnostic only; not FDR-gated",
        }

    macro_summary: dict[str, Any] = {}
    for macro_id in macro_ids:
        macro_pairs = [row for row in pair_rows if row["macro_id"] == macro_id]
        passing = [row for row in macro_pairs if row["pass_gate"]]
        macro_summary[macro_id] = {
            "macro_p": round(macro_p[macro_id], 8),
            "macro_q": round(macro_q[macro_id], 8) if macro_q.get(macro_id) is not None else None,
            "inherited_pairs": len(macro_pairs),
            "confirmed_pairs": [row["factor_id"] for row in passing],
        }

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Conditional IC confirmation produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Block size and permutations are frozen before evaluation",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R577 standard validation failed: {checked['errors']}")

    confirmed_count = len(confirmed)
    if confirmed_count >= 30:
        recommendation = "proceed_to_portfolio_construction"
    elif confirmed_count >= 10:
        recommendation = "narrow_review_before_portfolio"
    else:
        recommendation = "stop_treat_r576_as_overfitting"

    negative_knowledge = [
        f"{row['macro_id']} x {row['factor_id']} dropped: "
        f"r576_p={row['r576_perm_p']}, r577_block_p={row['block_perm_p']}"
        for row in pair_rows
        if not row["pass_gate"]
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "source_r576_finalists": finalists,
        "confirmed_finalists": confirmed,
        "dropped": dropped,
        "sensitivity": sensitivity_summary,
        "macro_summary": macro_summary,
        "data_gaps": macro_gaps,
        "missing_source_pairs": missing_sources,
        "confirmed_count": confirmed_count,
        "source_count": len(finalists),
        "conclusion": "admitted_for_research" if confirmed_count else "rejected",
        "recommendation": recommendation,
        "standard_validation": receipt,
        "known_limits": [
            "This is a confirmation screen on the R576 candidate set, not a new discovery sample.",
            "Block permutation with block size 5 addresses 5-day forward-return overlap; macro states persist longer and block sizes 20/60 are disclosed as sensitivity checks.",
            "Recent diagnostics are disclosure-only and were not used for selection.",
            "The candidate set was selected by R576's weaker independent-permutation test; selection bias is inherited.",
            "No active version, orders, leverage or production enablement is produced.",
        ],
        "negative_knowledge": negative_knowledge,
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R577 宏观条件 IC 区块置换确认",
        "",
        "> 对 R576 的 116 个最终交互做区块置换确认；近期仅披露，不参与选择。",
        f"> 主检验：区块大小 {PRIMARY_BLOCK_SIZE}，{PERMUTATIONS} 次置换。",
        "",
        "## 结论",
        "",
        f"- R576 来源交互：{payload['source_count']}",
        f"- 区块置换确认：{payload['confirmed_count']}",
        f"- 建议：`{payload['recommendation']}`",
        "",
        "## 敏感区块大小（诊断）",
        "",
        "| 区块大小 | 方向一致数 |",
        "| --- | ---: |",
    ]
    for block_size, row in sorted(payload["sensitivity"].items(), key=lambda x: int(x[0])):
        lines.append(f"| {block_size} | {row['direction_consistent_count']} |")
    lines += [
        "",
        "## 确认保留的交互",
        "",
    ]
    if payload["confirmed_finalists"]:
        lines += [
            "| 宏观因子 | 候选因子 | R576 IC 差 | R577 IC 差 | R576 p | 区块 p | pair q | macro q |",
            "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for item in payload["confirmed_finalists"]:
            lines.append(
                f"| `{item['macro_id']}` | `{item['factor_id']}` | "
                f"{item['r576_ic_diff']:+.6f} | {item['r577_ic_diff']:+.6f} | "
                f"{item['r576_perm_p']:.6f} | {item['block_perm_p']:.6f} | "
                f"{item['block_pair_q']:.6f} | {item['block_macro_q']:.6f} |"
            )
    else:
        lines.append("没有交互通过区块置换确认。")
    lines += [
        "",
        "## 被拒绝的交互（前 40 条）",
        "",
        "| 宏观因子 | 候选因子 | R576 IC 差 | R577 IC 差 | R576 p | 区块 p |",
        "| --- | --- | ---: | ---: | ---: | ---: |",
    ]
    for item in payload["dropped"][:40]:
        lines.append(
            f"| `{item['macro_id']}` | `{item['factor_id']}` | "
            f"{item['r576_ic_diff']:+.6f} | {item['r577_ic_diff'] or 0:+.6f} | "
            f"{item['r576_perm_p']:.6f} | "
            f"{item['block_perm_p'] if item['block_perm_p'] is not None else 'NA'} |"
        )
    if len(payload["dropped"]) > 40:
        lines.append(f"| _其余 {len(payload['dropped']) - 40} 条见 JSON_ | | | | | |")
    lines += [
        "",
        "## 宏观摘要",
        "",
        "| 宏观因子 | macro p | macro q | 继承交互 | 确认交互 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for macro_id, row in sorted(payload["macro_summary"].items()):
        lines.append(
            f"| `{macro_id}` | {row['macro_p']} | {row['macro_q']} | "
            f"{row['inherited_pairs']} | {len(row['confirmed_pairs'])} |"
        )
    lines += [
        "",
        "## 数据缺口",
        "",
        *[f"- {item}" for item in payload["data_gaps"]],
        *[f"- {item}" for item in payload["missing_source_pairs"]],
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
        raise RuntimeError("R577 runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R577 input changed: {name}")
    if _tree_hash(root / "data" / "kline_daily_enriched") != prereg["input_hashes"].get(
        "kline_daily_enriched"
    ):
        raise RuntimeError("R577 enriched price panel changed")
    if _tree_hash(root / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries") != prereg[
        "input_hashes"
    ].get("alt_hs300_v3_timeseries"):
        raise RuntimeError("R577 extension panel changed")
    return prereg_hash


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R577 preregistration already exists: {PREREG}")
    design = scientific_design()
    input_hashes = {name: sha256(path) for name, path in _input_paths(root).items()}
    input_hashes["kline_daily_enriched"] = _tree_hash(root / "data" / "kline_daily_enriched")
    input_hashes["alt_hs300_v3_timeseries"] = _tree_hash(
        root / "data" / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
    )
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "r576_frozen_finalists_with_project_r526_pit_and_alt_hs300_v3",
        "input_hashes": input_hashes,
        "parameters": {
            **design,
            "source_count": len(load_r576_finalists(root / R576_RESULT.relative_to(ROOT))),
        },
        "sample": {
            "start": "2022-05-05",
            "train_end": "2024-12-31",
            "validation_start": "2025-01-01",
            "validation_end": "2025-10-13",
            "recent_start": "2025-10-14",
            "end": "2026-11-05",
            "label_horizon": 5,
        },
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "source_finalists_are_inherited_from_r576_not_reselected",
            "block_permutation_preserves_contiguous_state_runs",
            "primary_block_size_is_label_horizon",
            "sensitivity_block_sizes_are_diagnostic_only",
            "direction_must_match_r576",
            "pair_and_macro_fdr_both_required",
            "recent_not_used_for_selection",
            "no_portfolio_return_claim",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _register_trials(prereg_hash: str) -> dict[str, str]:
    registry = TrialRegistry(DATA)
    trial_ids: dict[str, str] = {}
    window = {
        "start": "2022-05-05",
        "train_end": "2024-12-31",
        "validation_start": "2025-01-01",
        "validation_end": "2025-10-13",
        "recent_start": "2025-10-14",
        "end": "2026-11-05",
        "label_horizon": 5,
    }
    for macro_id in _load_module("research_r576_macro_conditional_ic").MACROS:
        trial = registry.register(
            trial_family=TRIAL_FAMILY,
            candidate=macro_id,
            horizon=5,
            window=window,
            seed=SEED,
            preregistration_sha256=prereg_hash,
        )
        trial_ids[macro_id] = trial.trial_id
    return trial_ids


def _record_trial_results(
    published: dict[str, Any],
    trial_ids: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, Any]:
    registry = TrialRegistry(DATA)
    result_hash = str(published["result_sha256"])
    entries = []
    for macro_id, trial_id in trial_ids.items():
        row = payload["macro_summary"].get(macro_id)
        macro_p = float(row["macro_p"]) if row and row.get("macro_p") is not None else 1.0
        entries.append(
            {
                "trial_id": trial_id,
                "p_value": macro_p,
                "result_sha256": result_hash,
            }
        )
    recorded = registry.record_results(entries, trial_family=TRIAL_FAMILY)
    closure = registry.close_family(TRIAL_FAMILY)
    return {"registry": recorded, "closure": closure}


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
                "selection_uses_recent": False,
            },
            "metrics": {
                "design": payload["design"],
                "source_r576_finalists": payload["source_r576_finalists"],
                "confirmed_finalists": payload["confirmed_finalists"],
                "dropped": payload["dropped"],
                "sensitivity": payload["sensitivity"],
                "macro_summary": payload["macro_summary"],
                "data_gaps": payload["data_gaps"],
                "missing_source_pairs": payload["missing_source_pairs"],
                "known_limits": payload["known_limits"],
                "standard_validation": payload["standard_validation"],
                "output_policy": payload["output_policy"],
            },
            "source_result_hashes": [sha256(R576_RESULT)],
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
        operation="r577_macro_conditional_confirmation_published",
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
        raise FileExistsError("R577 result already exists; immutable publication")
    prereg_hash = _verify_binding(ROOT)
    payload = run_study(ROOT)
    published = publish_result(payload, prereg_hash)
    trial_ids = _register_trials(prereg_hash)
    registry = _record_trial_results(published, trial_ids, payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "source_count": payload["source_count"],
                "confirmed_count": payload["confirmed_count"],
                "recommendation": payload["recommendation"],
                "sensitivity": payload["sensitivity"],
                "published_result": published["result_path"].relative_to(ROOT).as_posix(),
                "ledger_record_id": published["ledger_record_id"],
                "trial_registry": {
                    "scope_size": registry["registry"]["scope_size"],
                    "fdr_scope_sha256": registry["registry"]["fdr_scope_sha256"],
                },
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
