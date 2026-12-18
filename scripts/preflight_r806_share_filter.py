#!/usr/bin/env python3
"""Read-only R806 check of historical share coverage and R802 cap filters.

Reuses R802's frozen dynamic matrix preparation (under scoped_matrix_cache so
data/ is never modified) and the shared basic-filter / signal pipeline. It
never calls a matcher, simulator, portfolio return, or IC calculation.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R806"
RESEARCH_TYPE = "diagnostic_preflight"
START = date(2022, 5, 5)
END = date(2026, 11, 5)
WINDOWS = ("f1", "f2", "f3", "train", "validation", "recent", "full")
SHARE_PATH = "data/research/r613_share_history/share_events.parquet"
SHARE_QA_PATH = "data/research/r613_share_history/qa_report.json"
R802_PREREG_PATH = "data/factor_research/research/r802_dynamic_membership_preregistration.json"
R802_RESULT_PATH = "data/factor_research/research/r802_dynamic_membership_result.json"
SHARE_COLUMNS = (
    "symbol",
    "change_date",
    "notice_date",
    "listing_date",
    "total_shares",
    "float_shares",
)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _array_sha256(values: np.ndarray) -> str:
    array = np.ascontiguousarray(values)
    digest = hashlib.sha256(str(array.dtype).encode() + str(array.shape).encode())
    digest.update(array.tobytes())
    return digest.hexdigest()


def _validate_keys(frame: pl.DataFrame, label: str) -> None:
    keys = ("symbol", "date")
    if not set(keys).issubset(frame.columns):
        raise ValueError(f"{label} missing keys")
    if frame.select(pl.any_horizontal(pl.col(keys).is_null()).any()).item():
        raise ValueError(f"{label} has null symbol/date")
    if frame.select(pl.struct(keys).is_duplicated().any()).item():
        raise ValueError(f"{label} has duplicate symbol/date keys")


def build_total_share_pit(events: pl.DataFrame) -> pl.DataFrame:
    """Build visible total-share states without requiring float-share fields.

    R613's factor builder requires both total and float shares. R802's market-cap
    filter only needs total shares, so we keep R613's PIT date contract
    ``pit_date = max(change_date, notice_date, listing_date)`` while allowing
    audited null-float rows. Late notices of older change dates cannot roll back
    a newer change date already visible; conflicting total_shares on identical
    (symbol, pit_date, change_date, notice_date) keys fail closed.
    """
    missing = set(SHARE_COLUMNS) - set(events.columns)
    if missing:
        raise ValueError(f"R613 share history missing columns: {sorted(missing)}")
    typed = events.select(
        pl.col("symbol").cast(pl.String),
        pl.col("change_date").cast(pl.Date),
        pl.col("notice_date").cast(pl.Date),
        pl.col("listing_date").cast(pl.Date),
        pl.col("total_shares").cast(pl.Float64),
        pl.col("float_shares").cast(pl.Float64),
    )
    valid = typed.filter(
        pl.col("symbol").is_not_null()
        & pl.col("change_date").is_not_null()
        & pl.col("notice_date").is_not_null()
        & pl.col("total_shares").is_finite().fill_null(False)
        & (pl.col("total_shares") > 0)
    ).with_columns(
        pl.max_horizontal(
            "change_date",
            "notice_date",
            pl.col("listing_date").fill_null(pl.col("change_date")),
        ).alias("pit_date")
    )
    if valid.is_empty():
        return pl.DataFrame(
            schema={
                "symbol": pl.String,
                "change_date": pl.Date,
                "notice_date": pl.Date,
                "listing_date": pl.Date,
                "total_shares": pl.Float64,
                "float_shares": pl.Float64,
                "pit_date": pl.Date,
            }
        )

    conflicts = (
        valid.group_by(["symbol", "pit_date", "change_date", "notice_date"])
        .agg(pl.col("total_shares").n_unique().alias("_n"))
        .filter(pl.col("_n") > 1)
    )
    if conflicts.height:
        raise ValueError(f"conflicting total_shares for identical PIT keys: {conflicts.height}")

    return (
        valid.sort(["symbol", "pit_date", "change_date", "notice_date"])
        .unique(subset=["symbol", "pit_date"], keep="last", maintain_order=True)
        .with_columns(pl.col("change_date").cum_max().over("symbol").alias("_latest_change"))
        .filter(pl.col("change_date") == pl.col("_latest_change"))
        .drop("_latest_change")
        .sort(["symbol", "pit_date"])
    )


def attach_total_shares(
    membership: pl.DataFrame,
    events: pl.DataFrame,
) -> pl.DataFrame:
    """Attach strictly-visible total shares (trade_date > pit_date) to member days."""
    _validate_keys(membership, "membership")
    pit = build_total_share_pit(events)
    members = membership.select(
        pl.col("symbol").cast(pl.String),
        pl.col("date").cast(pl.Date),
    ).sort(["symbol", "date"])
    if pit.is_empty():
        return members.with_columns(
            pl.lit(None, dtype=pl.Float64).alias("total_shares"),
            pl.lit(None, dtype=pl.Date).alias("share_pit_date"),
            pl.lit(None, dtype=pl.Date).alias("share_change_date"),
            pl.lit(None, dtype=pl.Date).alias("share_notice_date"),
        )
    joined = members.join_asof(
        pit.select(
            "symbol",
            "pit_date",
            "total_shares",
            pl.col("pit_date").alias("share_pit_date"),
            pl.col("change_date").alias("share_change_date"),
            pl.col("notice_date").alias("share_notice_date"),
        ).sort(["symbol", "pit_date"]),
        left_on="date",
        right_on="pit_date",
        by="symbol",
        strategy="backward",
        allow_exact_matches=False,
        check_sortedness=False,
    ).drop("pit_date")
    return joined.sort(["date", "symbol"])


def with_total_shares(market: Any, total_shares: np.ndarray) -> Any:
    """Return a shallow MarketDataMatrix copy with read-only total_shares injected."""
    values = np.array(total_shares, dtype=np.float64, copy=True)
    if values.shape != market.shape:
        raise ValueError(f"total_shares shape {values.shape} does not match {market.shape}")
    values.flags.writeable = False
    fields = dict(market.fields)
    fields["total_shares"] = values
    return replace(market, fields=MappingProxyType(fields))


def compare_filters(
    base_market: Any,
    share_market: Any,
    membership_mask: np.ndarray,
    basic_filter: dict[str, Any],
    *,
    build_basic_filter_mask: Any | None = None,
) -> dict[str, Any]:
    if build_basic_filter_mask is None:
        from app.backtest.matrix import build_basic_filter_mask as _default_filter

        build_basic_filter_mask = _default_filter
    """Compare shared basic filter and independent raw_close * total_shares cap."""
    mask = np.asarray(membership_mask, dtype=bool)
    if mask.shape != base_market.shape or share_market.shape != base_market.shape:
        raise ValueError("membership mask or market shape mismatch")
    base_filter = np.asarray(build_basic_filter_mask(base_market, basic_filter), dtype=bool)
    share_filter = np.asarray(build_basic_filter_mask(share_market, basic_filter), dtype=bool)
    total_shares = np.asarray(share_market.fields["total_shares"], dtype=np.float64)
    valid_shares = np.isfinite(total_shares) & (total_shares > 0)
    cap_exclusions = base_filter & ~share_filter & mask

    cap_min = basic_filter.get("market_cap_min")
    raw_close = np.asarray(
        share_market.fields.get("raw_close", share_market.close), dtype=np.float64
    )
    shared_close = np.asarray(
        share_market.fields.get("raw_close", share_market.close), dtype=np.float64
    )
    raw_cap = raw_close * total_shares
    shared_cap = shared_close * total_shares
    raw_valid = mask & np.isfinite(raw_close) & valid_shares
    shared_valid = mask & np.isfinite(shared_close) & valid_shares
    raw_below = (
        raw_valid & (raw_cap < float(cap_min))
        if cap_min is not None
        else np.zeros_like(mask, dtype=bool)
    )
    shared_below = (
        shared_valid & (shared_cap < float(cap_min))
        if cap_min is not None
        else np.zeros_like(mask, dtype=bool)
    )
    # Independently derive cap eligibility, then compare it with the actual
    # shared filter. Comparing two copies of raw_close would be tautological.
    no_cap = dict(basic_filter, market_cap_min=None, market_cap_max=None)
    independent_filter = np.asarray(
        build_basic_filter_mask(share_market, no_cap), dtype=bool
    ).copy()
    cap_max = basic_filter.get("market_cap_max")
    if cap_min is not None or cap_max is not None:
        independent_filter &= np.isfinite(raw_close) & (raw_close > 0)
        independent_filter &= valid_shares & np.isfinite(raw_cap)
        if cap_min is not None:
            independent_filter &= raw_cap >= float(cap_min)
        if cap_max is not None:
            independent_filter &= raw_cap <= float(cap_max)
    raw_cap_vals = raw_cap[raw_valid]
    shared_cap_vals = shared_cap[shared_valid]
    return {
        "member_days": int(mask.sum()),
        "total_shares_valid_member_days": int((mask & valid_shares).sum()),
        "total_shares_missing_member_days": int((mask & ~valid_shares).sum()),
        "raw_close_missing_member_days": int((mask & ~np.isfinite(raw_close)).sum()),
        "shared_close_basis": "raw_close" if "raw_close" in share_market.fields else "close",
        "market_cap_min": float(cap_min) if cap_min is not None else None,
        "raw_cap_min_cny": float(raw_cap_vals.min()) if raw_cap_vals.size else None,
        "shared_cap_min_cny": float(shared_cap_vals.min()) if shared_cap_vals.size else None,
        "raw_cap_below_min_member_days": int(raw_below.sum()),
        "shared_cap_below_min_member_days": int(shared_below.sum()),
        "raw_vs_shared_cap_disagreements": int(((independent_filter != share_filter) & mask).sum()),
        "base_eligible_member_days": int((base_filter & mask).sum()),
        "share_eligible_member_days": int((share_filter & mask).sum()),
        "excluded_by_share_filter_member_days": int(cap_exclusions.sum()),
        "eligibility_widened_member_days": int((share_filter & ~base_filter & mask).sum()),
        "base_filter_sha256": _array_sha256(base_filter & mask),
        "share_filter_sha256": _array_sha256(share_filter & mask),
        "excluded_member_days_sha256": _array_sha256(cap_exclusions),
    }


def validate_window_reports(reports: dict[str, Any]) -> None:
    if set(reports) != set(WINDOWS):
        raise ValueError("expected all seven R802 windows")


def _member_total_matrix(market: Any, share_panel: pl.DataFrame) -> np.ndarray:
    """Align share_panel onto (timestamp_labels, symbols) in original matrix order."""
    dates = [date.fromisoformat(label[:10]) for label in market.timestamp_labels]
    symbols = list(market.symbols)
    grid = pl.DataFrame({"date": dates}).join(pl.DataFrame({"symbol": symbols}), how="cross")
    aligned = grid.join(
        share_panel.select("date", "symbol", "total_shares"),
        on=["date", "symbol"],
        how="left",
        maintain_order="left",
    )
    return aligned["total_shares"].to_numpy().astype(np.float64).reshape(len(dates), len(symbols))


def _compare_signal_pair(base_sig: Any, share_sig: Any) -> dict[str, Any]:
    entry_diff = int((base_sig.entry != share_sig.entry).sum())
    exit_diff = int((base_sig.exit != share_sig.exit).sum())
    score_same = bool(np.array_equal(base_sig.score, share_sig.score, equal_nan=True))
    entry_code_same = bool(
        np.array_equal(base_sig.entry_signal_code, share_sig.entry_signal_code)
        and tuple(base_sig.entry_signal_ids) == tuple(share_sig.entry_signal_ids)
    )
    exit_code_same = bool(
        np.array_equal(base_sig.exit_signal_code, share_sig.exit_signal_code)
        and tuple(base_sig.exit_signal_ids) == tuple(share_sig.exit_signal_ids)
    )
    identical = (
        entry_diff == 0
        and exit_diff == 0
        and score_same
        and entry_code_same
        and exit_code_same
    )
    return {
        "identical": identical,
        "entry_diff_cells": entry_diff,
        "exit_diff_cells": exit_diff,
        "score_equal": score_same,
        "entry_signal_code_equal": entry_code_same,
        "exit_signal_code_equal": exit_code_same,
        "base_entries": int(base_sig.entry.sum()),
        "share_entries": int(share_sig.entry.sum()),
        "base_exits": int(base_sig.exit.sum()),
        "share_exits": int(share_sig.exit.sum()),
        "base_entry_sha256": _array_sha256(base_sig.entry),
        "share_entry_sha256": _array_sha256(share_sig.entry),
        "base_exit_sha256": _array_sha256(base_sig.exit),
        "share_exit_sha256": _array_sha256(share_sig.exit),
        "base_score_sha256": _array_sha256(base_sig.score),
        "share_score_sha256": _array_sha256(share_sig.score),
    }


def build_report(root: Path | None = None) -> dict[str, Any]:
    root = (root or ROOT).resolve()
    if root != ROOT:
        raise ValueError("expected current repository")
    for directory in (str(root / "scripts"), str(root / "backend")):
        if directory not in sys.path:
            sys.path.insert(0, directory)

    import research_r802_dynamic_membership as members
    from preflight_r805_member_prefix import prepare_scoped

    from app.backtest.matrix import build_basic_filter_mask
    from app.factor_research.research_contract import ResearchPreregistration

    events_path = root / SHARE_PATH
    qa_path = root / SHARE_QA_PATH
    result_path = root / R802_RESULT_PATH
    qa = json.loads(qa_path.read_bytes())
    if qa.get("status") != "passed":
        raise ValueError("R613-D QA is not passed")
    events_sha = _sha256(events_path)
    expected_sha = qa.get("inputs", {}).get("share_events", {}).get("sha256")
    if expected_sha and events_sha != expected_sha:
        raise ValueError("R613-D share_events.parquet SHA mismatch against qa_report.json")

    events_raw = pl.read_parquet(events_path)
    events = events_raw.select(list(SHARE_COLUMNS))
    pit = build_total_share_pit(events)
    finite_shares = events.filter(
        pl.col("total_shares").is_finite().fill_null(False) & (pl.col("total_shares") > 0)
    )

    result_sha = members.VERIFY(result_path)
    result_doc = json.loads(result_path.read_bytes())
    prereg_doc = ResearchPreregistration.model_validate_json(members.PREREG.read_bytes())

    with prepare_scoped(members) as (prepared, prereg_sha):
        if result_doc["preregistration_sha256"] != prereg_sha:
            raise ValueError("R802 result preregistration SHA mismatch")
        _, service, inputs, matrices, masks, configs, rows = prepared
        if inputs.membership.height != 327_900 or inputs.membership["symbol"].n_unique() != 422:
            raise ValueError("R802 membership axis changed")
        if set(matrices) != set(WINDOWS) or set(masks) != set(WINDOWS):
            raise ValueError("R802 preparation does not contain all seven windows")

        full_share_panel = attach_total_shares(inputs.membership.select("symbol", "date"), events)
        runtime = members.c.axis._runtime(root)
        windows: dict[str, Any] = {}
        for window in WINDOWS:
            market = matrices[window].market_data
            mask = masks[window]
            w_dates = [date.fromisoformat(label[:10]) for label in market.timestamp_labels]
            w_panel = full_share_panel.filter(
                pl.col("date").is_in(w_dates) & pl.col("symbol").is_in(list(market.symbols))
            )
            total_matrix = _member_total_matrix(market, w_panel)
            share_market = with_total_shares(market, total_matrix)

            field_reports: dict[str, Any] = {}
            basic_filter_ref: dict[str, Any] | None = None
            for field in members.FIELDS:
                run_id = next(
                    r["run_id"]
                    for r in rows
                    if r["window"] == window and r["variant"] == field and r["cost"] == "2x"
                )
                cfg = configs[run_id]
                strategy = service.strategy_engine.get(cfg.strategy_id)
                basic_filter = service._effective_basic_filter(strategy, cfg.overrides)
                if float(basic_filter.get("market_cap_min") or 0.0) != 1e9:
                    raise ValueError(f"unexpected market_cap_min for {window}/{field}")
                if basic_filter_ref is None:
                    basic_filter_ref = basic_filter
                elif basic_filter != basic_filter_ref:
                    raise ValueError(f"basic_filter mismatch across variants in {window}")

                with members.member_strategy(strategy, market, inputs.membership, mask):
                    base_sig = members.c.axis.signal_matrix(
                        market,
                        field,
                        cfg.params,
                        runtime,
                        strategy=strategy,
                        overrides=cfg.overrides,
                    )
                with members.member_strategy(strategy, share_market, inputs.membership, mask):
                    share_sig = members.c.axis.signal_matrix(
                        share_market,
                        field,
                        cfg.params,
                        runtime,
                        strategy=strategy,
                        overrides=cfg.overrides,
                    )
                field_reports[field] = _compare_signal_pair(base_sig, share_sig)

            assert basic_filter_ref is not None
            filter_report = compare_filters(
                market,
                share_market,
                mask,
                basic_filter_ref,
                build_basic_filter_mask=build_basic_filter_mask,
            )
            windows[window] = {
                "dates": len(market.timestamp_labels),
                "symbols": len(market.symbols),
                "share_coverage": filter_report,
                "signal_differences": field_reports,
            }

    validate_window_reports(windows)
    all_signals_identical = all(
        sig["identical"]
        for w in windows.values()
        for sig in w["signal_differences"].values()
    )
    all_raw_cap_above_min = all(
        w["share_coverage"]["raw_cap_below_min_member_days"] == 0 for w in windows.values()
    )
    all_shares_covered = all(
        w["share_coverage"]["total_shares_missing_member_days"] == 0 for w in windows.values()
    )
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "status": "passed",
        "scope": "read_only_share_coverage_and_shared_market_cap_filter_preflight",
        "all_signals_identical": all_signals_identical,
        "all_raw_cap_above_min": all_raw_cap_above_min,
        "all_shares_covered": all_shares_covered,
        "r802_preregistration_sha256": prereg_sha,
        "r802_runner_sha256": prereg_doc.runner_sha256,
        "r802_result_sha256": result_sha,
        "r802_input_membership_sha256": _sha256(
            root / "data/research/r381_membership/daily_snapshots.parquet"
        ),
        "r806_script_sha256": _sha256(Path(__file__)),
        "share_history": {
            "path": SHARE_PATH,
            "sha256": events_sha,
            "qa_path": SHARE_QA_PATH,
            "qa_sha256": _sha256(qa_path),
            "raw_rows": events.height,
            "symbols": events["symbol"].n_unique(),
            "positive_total_share_rows": finite_shares.height,
            "valid_total_pit_events": pit.height,
            "change_date_min": str(events["change_date"].min()),
            "change_date_max": str(events["change_date"].max()),
            "notice_date_min": str(events["notice_date"].min()),
            "notice_date_max": str(events["notice_date"].max()),
            "fetched_at_min": (
                str(events_raw["fetched_at"].min())
                if "fetched_at" in events_raw.columns
                else None
            ),
            "fetched_at_max": (
                str(events_raw["fetched_at"].max())
                if "fetched_at" in events_raw.columns
                else None
            ),
            "pit_rule": "max(change_date, notice_date, listing_date); strictly trade_date > pit_date",
            "out_of_order_rule": "among currently visible records, the greatest change_date wins; later notices of older changes cannot roll state back",
            "share_unit": "actual shares; raw_close * total_shares compared independently alongside shared basic_filter_mask",
        },
        "r802_window_order": list(WINDOWS),
        "windows": windows,
        "boundaries": {
            "cutoff": END.isoformat(),
            "start": START.isoformat(),
            "membership_source": "R381 reconstruction_proxy",
            "r802_result_rewritten": False,
            "r802_preregistration_rewritten": False,
            "matcher_or_simulator_called": False,
            "returns_or_ic_computed": False,
            "orders_or_paper_targets_created": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="optional new direct /tmp JSON only")
    args = parser.parse_args(argv)
    output = args.output.resolve() if args.output else None
    if output is not None and (
        output.parent != Path("/tmp").resolve() or output.exists() or args.output.is_symlink()
    ):
        raise ValueError("output must be a new direct /tmp file")
    report = build_report()
    encoded = (
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    if output is None:
        print(encoded, end="")
    else:
        with output.open("x", encoding="utf-8") as handle:
            handle.write(encoded)
        print(
            json.dumps(
                {
                    "output": str(output),
                    "status": report["status"],
                    "all_shares_covered": report["all_shares_covered"],
                    "all_raw_cap_above_min": report["all_raw_cap_above_min"],
                    "all_signals_identical": report["all_signals_identical"],
                }
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
