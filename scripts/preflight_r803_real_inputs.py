#!/usr/bin/env python3
"""Real-input, no-return preflight for the past-only macro gate.

This script rebuilds the existing R802 pure scoring leaves twice: with the
frozen full-training macro thresholds and with R707's trailing 252 finite
observations. It never calls a high-level loader, future-return label,
matcher, account, provider, publication, or ResearchLedger.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import polars as pl
import preflight_r802_signal_equivalence as r802

START = r802.START
TRAIN_END = date(2024, 12, 31)
END = r802.END


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_inputs(root: Path, runtime: dict[str, Any]) -> tuple[dict, pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame, pl.DataFrame]:
    data = root / "data"
    cap = runtime["coverage"]
    fixed = data / "factor_research/research/r630_fixed_current_universe_evaluation_result.json"
    symbols = json.loads(fixed.read_text())["metrics"]["universe"]["selected_symbols"]
    if len(symbols) != 283 or sorted(set(symbols)) != symbols:
        raise ValueError("expected sorted 283-symbol axis")
    from app.data_quality.kline_partitions import NON_TRADING_DAY_PARTITIONS

    paths = sorted(
        p for p in (data / "kline_daily_enriched").glob("date=*/part.parquet")
        if date(2019, 1, 1) <= date.fromisoformat(p.parent.name[5:]) <= END
    )
    prices = cap._scan(paths, (*cap.PRICE_FIELDS, *cap.DEPENDENCIES), symbols).filter(
        (pl.col("date") >= date(2019, 1, 1))
        & ~pl.col("date").is_in([x.date for x in NON_TRADING_DAY_PARTITIONS])
    ).with_columns(pl.coalesce("raw_close", "close").alias("raw_close"))
    factors = runtime["r578"]._load_factor_frame(root).filter(
        pl.col("symbol").is_in(symbols) & (pl.col("date") <= END)
    )
    snapshot = runtime["financial"].load_fundamental_snapshot(data)
    if snapshot is None:
        raise ValueError("missing local financial snapshot")
    holders = cap._holder_source(data / "research/r87_sina_holder_full", symbols)
    if holders.is_empty():
        raise ValueError("missing R711 holder source")
    macro = runtime["r578"]._load_macro_frame(root).filter(pl.col("date") <= END)
    pairs = runtime["r578"].load_confirmed_pairs(root)
    return ({"symbols": symbols, "paths": paths, "fixed": fixed, "pairs": pairs}, prices, factors, snapshot, holders, macro, data)


def _gate_frames(macro: pl.DataFrame, pairs: list[dict], runtime: dict) -> tuple[pl.DataFrame, pl.DataFrame, dict]:
    factors = sorted(runtime["r578"].FACTOR_DIRECTIONS)
    dates = macro.select("date")
    old_states = dates
    new_states = dates
    changes: dict[str, dict[str, int]] = {}
    for field in sorted({p["macro_id"] for p in pairs}):
        old = runtime["r576"].state_frame(macro, field, start=START, train_end=TRAIN_END)
        new = runtime["r707"].trailing_t1_states(macro, field)
        if not old["date"].equals(new["date"]) or not old["_state_value"].equals(new["_state_value"]):
            raise ValueError(f"macro state observation drift for {field}")
        old_states = old_states.join(old.select("date", pl.col("_high").alias(f"_state_{field}")), on="date", validate="1:1")
        new_states = new_states.join(new.select("date", pl.col("_high").alias(f"_state_{field}")), on="date", validate="1:1")
        changes[field] = {
            "threshold_changes": int((old["_threshold"] != new["_threshold"]).fill_null(False).sum()),
            "old_finite_thresholds": int(old["_threshold"].is_finite().fill_null(False).sum()),
            "new_finite_thresholds": int(new["_threshold"].is_finite().fill_null(False).sum()),
            "new_missing_states": int(new["_state_value"].null_count()),
        }
    return (runtime["r707"].build_gate_frame(old_states, pairs, factors),
            runtime["r707"].build_gate_frame(new_states, pairs, factors), changes)


def _score_diff(old: pl.DataFrame, new: pl.DataFrame, field: str) -> dict[str, Any]:
    left, right = old[field].to_numpy(), new[field].to_numpy()
    finite = np.isfinite(left) & np.isfinite(right)
    return {
        "shape_equal": left.shape == right.shape,
        "finite_mask_changes": int(np.count_nonzero(np.isfinite(left) != np.isfinite(right))),
        "changed_finite_values": int(np.count_nonzero(left[finite] != right[finite])),
        "max_abs_difference": float(np.max(np.abs(left[finite] - right[finite]))) if finite.any() else 0.0,
    }


def build_report(root: Path) -> dict[str, Any]:
    root = root.resolve()
    runtime = r802._runtime(root)
    meta, prices, factors, snapshot, holders, macro, data = _load_inputs(root, runtime)
    gate_old, gate_new, gate_changes = _gate_frames(macro, meta["pairs"], runtime)
    raw = r802._raw_inputs(prices, factors, snapshot, holders, root, runtime)
    old_scores = r802.materialize_scores(raw, gate_old, runtime)
    new_scores = r802.materialize_scores(raw, gate_new, runtime)
    # R794 needs a separate asset-turnover input binding; this preflight only
    # checks the R802 R714/R768/R769/R775 score family.
    fields = [r802.CONTROL, r802.CANDIDATE, runtime["r768"].CANDIDATE, runtime["r769"].CANDIDATE]
    prefixes = {}
    for day in r802.PREFIXES:
        raw_prefix = raw.filter(pl.col("date") <= day)
        new_prefix = r802.materialize_scores(raw_prefix, gate_new.filter(pl.col("date") <= day), runtime)
        prefixes[str(day)] = {field: _score_diff(new_prefix, new_scores.filter(pl.col("date") <= day), field) for field in fields}
    source_files = [meta["fixed"], *meta["paths"], data / "factor_research/research/r577a_macro_pairing_result.json"]
    source_files = [p for p in source_files if p.exists()]
    return {
        "research_type": "feasibility_probe",
        "scope": "real_input_macro_gate_pure_leaf_no_returns",
        "cutoff": str(END),
        "sample": {"symbols": len(meta["symbols"]), "raw_rows": raw.height, "macro_dates": macro.height, "survivorship_bias": True, "historical_pit_claim": False, "available_at_status": "reconstruction_proxy"},
        "macro_coverage": {"date_min": str(macro["date"].min()), "date_max": str(macro["date"].max()), "pairs": len(meta["pairs"]), "fields": gate_changes},
        "gate_changes": gate_changes,
        "score_differences": {field: _score_diff(old_scores, new_scores, field) for field in fields},
        "r714_control_unchanged": old_scores.select(r802.CONTROL).equals(new_scores.select(r802.CONTROL)),
        "prefixes": prefixes,
        "real_input_preflight_run": True,
        "historical_pit_pass": False,
        "paper_migration_complete": False,
        "limitations": [
            "Macro inputs have no available_at/vintage chain and are reconstruction_proxy only.",
            "R577A macro pairs used validation; rolling calibration does not create independent OOS.",
            "No IC, returns, matcher, account, order, publication, or activation was run.",
            "Financial, holder, member, industry and execution limitations remain.",
        ],
        "input_sha256": {str(p.relative_to(root)): _sha(p) for p in source_files},
        "source_sha256": {str(Path(module.__file__).resolve().relative_to(root)): _sha(Path(module.__file__)) for module in runtime.values()} | {str(Path(__file__).resolve().relative_to(root)): _sha(Path(__file__))},
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.output and (args.output.parent.resolve() != Path("/tmp").resolve() or args.output.exists() or args.output.is_symlink()):
        raise ValueError("output must be a new direct /tmp file")
    report = build_report(Path(__file__).resolve().parents[1])
    if args.output:
        with args.output.open("x", encoding="utf-8") as handle:
            handle.write(json.dumps(report, ensure_ascii=False, indent=2, default=str) + "\n")
    print(json.dumps({k: report[k] for k in ("scope", "real_input_preflight_run", "historical_pit_pass", "r714_control_unchanged")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
