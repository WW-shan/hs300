#!/usr/bin/env python3
"""Synthetic-only macro calibration adapter and existing scoring-leaf preflight.

No historical loader, labels, IC, returns, matcher, account or provider runs.
The adapter corrects only the threshold calibration, not R577A selection or
historical data availability. Optional JSON is a new direct /tmp file.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
END = date(2026, 11, 5)
METHOD = "trailing_252_finite_t1"
LIMITATIONS = [
    "Only macro threshold calibration is corrected; this synthetic check reads no historical data.",
    "R577A pairs were selected using validation; rolling thresholds do not create an independent holdout.",
    "Financial, macro, holder, industry and member reconstruction/vintage limitations remain.",
    "R714 macro-off scores are unaffected by this threshold axis, not exempt from other limitations.",
    "The R654 high-level loader still compares against frozen old scores; real-input rebuilds must explicitly bind old/new gates to R802 scoring leaves.",
    "No IC, returns, matcher, paper migration, accounts, orders or activation is evaluated.",
]


def _runtime(root: Path) -> dict[str, Any]:
    for directory in (root / "backend", root / "scripts"):
        if str(directory) not in sys.path:
            sys.path.insert(0, str(directory))
    scoring = importlib.import_module("preflight_r802_signal_equivalence")
    runtime = scoring._runtime(root)
    runtime.update({"scoring_preflight": scoring,
                    "r654": importlib.import_module("research_r654_high_return_residual_composition"),
                    "r794": importlib.import_module("research_r794_r775_asset_turnover_blend")})
    return runtime


@contextmanager
def patched_macro_calibration(runtime: dict) -> Iterator[dict]:
    """Patch the exact cached module used by R654, only inside this process.

    This is an offline, single-threaded adapter. It does not patch a same-named
    import and assume identity, and always restores the original callable.
    """
    target = runtime["r654"]._r644()._r576()
    original = target.state_frame
    audit = {"method": METHOD, "calls": 0, "macro_ids": [],
             "target_module": target.__name__,
             "target_source": str(Path(target.__file__).resolve().name)}

    def adapted(macro: pl.DataFrame, macro_id: str, *, start: date, train_end: date,
                minimum_dates: int = 100) -> pl.DataFrame:
        # Signature compatibility only: neither fixed train boundary nor the
        # old per-state sample threshold determines a rolling calibration.
        del start, train_end, minimum_dates
        if macro.height and macro["date"].max() > END:
            raise ValueError("macro input exceeds the fixed historical cutoff")
        result = runtime["r707"].trailing_t1_states(macro, macro_id)
        audit["calls"] += 1
        audit["macro_ids"] = sorted(set([*audit["macro_ids"], macro_id]))
        return result

    target.state_frame = adapted
    try:
        yield audit
    finally:
        target.state_frame = original


def _synthetic_inputs(runtime: dict) -> tuple[pl.DataFrame, pl.DataFrame, list[dict]]:
    days = [date(2022, 1, 1) + timedelta(days=i) for i in range(320)]
    values = [float(i) for i in range(270)] + [-float(i) for i in range(50)]
    macro = pl.DataFrame({"date": days, "m": values})
    factors = sorted(runtime["r578"].FACTOR_DIRECTIONS)
    pairs = [{"factor_id": factor, "macro_id": "m",
              "direction": "high_state_better" if j < 7 else "low_state_better"}
             for j, factor in enumerate(factors)]
    rows = []
    for day in (days[i] for i in (250, 251, 252, 270, 280, 319)):
        for i in range(40):
            rows.append({"date": day, "symbol": f"{i:06}.SZ",
                **{factor: float((i * (j + 1)) % 43) if i else None
                   for j, factor in enumerate(factors)},
                "uf_cash_quality": float((i * 7) % 43) if i else None,
                "uf_ep_roe_pb": float((i * 3) % 41) if i else None,
                "raw": float((i * 11) % 43) if i else None,
                "asset_turnover_ttm": float((i * 5) % 43) if i else None})
    return pl.DataFrame(rows), macro, pairs


def _materialize(raw: pl.DataFrame, states: pl.DataFrame, pairs: list[dict],
                 runtime: dict) -> pl.DataFrame:
    gate = runtime["r707"].build_gate_frame(
        states.select("date", pl.col("_high").alias("_state_m")), pairs,
        sorted(runtime["r578"].FACTOR_DIRECTIONS))
    frame = runtime["scoring_preflight"].materialize_scores(raw, gate, runtime)
    r794 = runtime["r794"]
    # Reuse R794 leaf expressions; its high-level loader creates other labels.
    asset_rank = r794.r715.r652._directional_percentile_expr("asset_turnover_ttm", "high")
    return (frame.with_columns(asset_rank.cast(pl.Float64).alias(r794.RAW_RANK_FIELD))
            .with_columns(r794.asset_blend_score(pl.col(r794.CONTROL),
                         pl.col(r794.RAW_RANK_FIELD)).alias(r794.CANDIDATE)))


def _changes(left: np.ndarray, right: np.ndarray, runtime: dict) -> dict:
    comparison = runtime["scoring_preflight"]._difference(left, right)
    finite = np.isfinite(left) & np.isfinite(right)
    comparison["changed_finite_values"] = int(np.count_nonzero(left[finite] != right[finite]))
    return comparison


def build_synthetic_report(runtime: dict) -> dict:
    raw, macro, pairs = _synthetic_inputs(runtime)
    target = runtime["r654"]._r644()._r576()
    original = target.state_frame
    old_states = original(macro, "m", start=START, train_end=TRAIN_END)
    old_scores = _materialize(raw, old_states, pairs, runtime)
    prefix_day = macro["date"][280]
    with patched_macro_calibration(runtime) as audit:
        new_states = target.state_frame(macro, "m", start=START, train_end=TRAIN_END)
        prefix_states = target.state_frame(macro.filter(pl.col("date") <= prefix_day),
                                           "m", start=START, train_end=TRAIN_END)
        new_scores = _materialize(raw, new_states, pairs, runtime)
        prefix_scores = _materialize(raw.filter(pl.col("date") <= prefix_day),
                                     prefix_states, pairs, runtime)
    fields = [runtime[k].CANDIDATE for k in ("r768", "r769", "r775", "r794")]
    old_arrays = {name: old_scores[name].to_numpy() for name in fields}
    score_changes = {name: _changes(old_arrays[name], new_scores[name].to_numpy(), runtime)
                     for name in fields}
    score_change_exercised = all(item["changed_finite_values"] > 0
                                 for item in score_changes.values())
    control = runtime["scoring_preflight"].CONTROL
    r714_unchanged = old_scores[control].equals(new_scores[control])
    calibration_prefix_pass = prefix_states.equals(new_states.filter(pl.col("date") <= prefix_day))
    expected = new_scores.filter(pl.col("date") <= prefix_day)
    score_prefix_pass = expected.select("date", "symbol", control, *fields).equals(
        prefix_scores.select("date", "symbol", control, *fields))
    restored = target.state_frame is original
    return {"scope": "synthetic_only_macro_adapter_and_scoring_leaves",
        "cutoff": str(END), "method": METHOD, "passed": bool(
            r714_unchanged and calibration_prefix_pass and score_prefix_pass
            and restored and score_change_exercised),
        "adapter": {**audit, "restored": restored},
        "r714_unchanged": r714_unchanged, "calibration_prefix_pass": calibration_prefix_pass,
        "score_prefix_pass": score_prefix_pass, "score_changes": score_changes,
        "score_change_exercised": score_change_exercised,
        "synthetic_stock_days": raw.height, "synthetic_macro_dates": macro.height,
        "real_input_preflight_run": False, "historical_pit_pass": False,
        "paper_migration_complete": False, "limitations": LIMITATIONS,
        "source_sha256": {str(Path(module.__file__).resolve().relative_to(Path(__file__).resolve().parents[1])):
                          hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
                          for module in (runtime["r707"], runtime["r654"], target,
                                         runtime["scoring_preflight"], runtime["r794"])} | {
            str(Path(__file__).resolve().relative_to(Path(__file__).resolve().parents[1])):
            hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output and (args.output.parent.resolve() != Path("/tmp").resolve()
                        or args.output.exists() or args.output.is_symlink()):
        raise ValueError("output must be a new direct /tmp file")
    report = build_synthetic_report(_runtime(Path(__file__).resolve().parents[1]))
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
    print(json.dumps({key: report[key] for key in ("scope", "passed", "historical_pit_pass",
                                                 "real_input_preflight_run", "paper_migration_complete")}))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
