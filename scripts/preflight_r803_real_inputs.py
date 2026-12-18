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


def _tree_binding(root: Path, paths: list[Path]) -> dict[str, Any]:
    digest = hashlib.sha256()
    normalized = sorted(path.resolve() for path in paths)
    for path in normalized:
        digest.update(path.relative_to(root).as_posix().encode() + b"\0")
        digest.update(bytes.fromhex(_sha(path)))
    return {"files": len(normalized), "sha256": digest.hexdigest()}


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
    from app.factor_research.extended_parameter_data import versioned_ext_factor_dataset_root

    ext_root = versioned_ext_factor_dataset_root(data)
    if ext_root is None:
        raise FileNotFoundError("versioned extended-factor input dataset is unavailable")
    ext_paths = sorted(ext_root.glob("date=*/part.parquet"))
    financial_paths = sorted((data / "financials").glob("*/part.parquet"))
    holder_paths = sorted(
        data / f"research/r87_sina_holder_full/{symbol}.parquet"
        for symbol in meta["symbols"]
        if (data / f"research/r87_sina_holder_full/{symbol}.parquet").is_file()
    )
    evidence_paths = [
        data / "factor_research/research/r577a_pair_level_gate_amendment_result.json",
        data / "factor_research/research/r577a_pair_level_gate_amendment_preregistration.json",
        data / "factor_research/research/r714_financial_correction_replay_result.json",
        data / "factor_research/research/r714_financial_correction_replay_preregistration.json",
        data / "factor_research/research/r775_r769_r768_blend_result.json",
        data / "factor_research/research/r775_r769_r768_blend_preregistration.json",
        data / "factor_research/research/r768_k6_r711_risk_complement_result.json",
        data / "factor_research/research/r768_k6_r711_risk_complement_preregistration.json",
        data / "factor_research/research/r769_k7_r711_risk_complement_result.json",
        data / "factor_research/research/r769_k7_r711_risk_complement_preregistration.json",
    ]
    formula_paths = [
        root / f"data/user_data/custom_factors/{name}.json"
        for name in r802.FORMULAS
    ]
    for path in evidence_paths:
        if path.is_file():
            sidecar = path.with_name(path.name + ".sha256")
            if sidecar.is_file():
                evidence_paths.append(sidecar)
    input_bindings = {
        "fixed_universe_file_sha256": _sha(meta["fixed"]),
        "price_partition_tree": _tree_binding(root, meta["paths"]),
        "extended_factor_and_macro_dataset": {
            "dataset_id": ext_root.parents[1].name,
            **_tree_binding(root, ext_paths),
        },
        "financial_snapshot_tree": _tree_binding(root, financial_paths),
        "holder_snapshot_tree": _tree_binding(root, holder_paths),
        "holder_symbols_missing_files": sorted(set(meta["symbols"]) - {p.stem for p in holder_paths}),
        "formula_definitions": {str(p.relative_to(root)): _sha(p) for p in formula_paths},
        "source_evidence": {str(p.relative_to(root)): _sha(p) for p in evidence_paths if p.is_file()},
    }
    gate_columns = ["date", "_n_active", "_fallback", "_ep_on", *[
        f"_active_{factor}" for factor in sorted(runtime["r578"].FACTOR_DIRECTIONS)
    ]]
    macro_fields = sorted({pair["macro_id"] for pair in meta["pairs"]})
    gate_columns_old = gate_old.select(gate_columns).with_columns(
        pl.col("date").cast(pl.String)
    ).to_dict(as_series=False)
    gate_columns_new = gate_new.select(gate_columns).with_columns(
        pl.col("date").cast(pl.String)
    ).to_dict(as_series=False)
    gate_fingerprints = {
        "old_gate_sha256": hashlib.sha256(json.dumps(gate_columns_old, sort_keys=True, default=str).encode()).hexdigest(),
        "new_gate_sha256": hashlib.sha256(json.dumps(gate_columns_new, sort_keys=True, default=str).encode()).hexdigest(),
        "macro_source_value_sha256": {
            field: r802.array_digest(macro.get_column(field).to_numpy())
            for field in macro_fields
        },
        "score_sha256": {
            field: r802.array_digest(frame.get_column(field).to_numpy())
            for field, frame in ((field, old_scores) for field in fields)
        } | {
            field + "_past252": r802.array_digest(new_scores.get_column(field).to_numpy())
            for field in fields
        },
    }
    return {
        "research_type": "feasibility_probe",
        "scope": "real_input_macro_gate_pure_leaf_no_returns",
        "cutoff": str(END),
        "sample": {"symbols": len(meta["symbols"]), "raw_rows": raw.height, "macro_dates": macro.height, "survivorship_bias": True, "historical_pit_claim": False, "available_at_status": "reconstruction_proxy"},
        "macro_coverage": {"date_min": str(macro["date"].min()), "date_max": str(macro["date"].max()), "pairs": len(meta["pairs"]), "fields": gate_changes},
        "gate_changes": gate_changes,
        "input_bindings": input_bindings,
        "fingerprints": gate_fingerprints,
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
