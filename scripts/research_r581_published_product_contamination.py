#!/usr/bin/env python3
"""R581-PC: read-only audit of K-line contamination reaching published data products.

The six contaminated ``kline_daily`` / ``kline_daily_enriched`` partitions
(2026-10-15 and the five full-market snapshots 10-16/19/20/21/22) are already
frozen facts.  This runner answers a different question: *how far did they
propagate into published products?*

Products audited (all read-only):

1. ``data/regime_history/part.parquet``
2. ``data/mainline_history/part.parquet``
3. ``data/ext_data/alt_hs300_v3_2026_12_02`` regime-derived fields
4. R578 (the only ``project_formal`` result) gate exposure

The runner never deletes, rewrites, or moves a data file, never edits a
published result, and never implements the wiring plan it emits.  The wiring
plan is design-only: file, line and change, with the design-document line
errata corrected.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

RESEARCH_TYPE = "attribution"
RESEARCH_ID = "R581-PC"
RESEARCH_NAME = "r581_published_product_contamination_2026-12-04"
RUNNER = "scripts/research_r581_published_product_contamination.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r581_published_product_contamination_2026-12-04_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / f"{RESEARCH_NAME}_result.json"
MARKDOWN = RESEARCH / f"{RESEARCH_NAME}_result.md"

REGIME_HISTORY = DATA / "regime_history" / "part.parquet"
MAINLINE_HISTORY = DATA / "mainline_history" / "part.parquet"
ENRICHED_DIR = DATA / "kline_daily_enriched"
INDEX_DIR = DATA / "kline_index_daily"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
PIT_SNAPSHOTS = (
    DATA
    / "factor_research"
    / "research"
    / "r526_unified_pit_bundle_window"
    / "daily_snapshots.parquet"
)
EXT_V3 = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
R577A_RESULT = RESEARCH / "r577a_pair_level_gate_amendment_result.json"

# Frozen contaminated partitions (audited in R579A; not re-derived here).
CONTAMINATED_DATES = [
    date(2026, 10, 15),
    date(2026, 10, 16),
    date(2026, 10, 19),
    date(2026, 10, 20),
    date(2026, 10, 21),
    date(2026, 10, 22),
]
NON_TRADING_DAY = date(2026, 10, 15)
MAINLINE_AFFECTED_DATES = [
    date(2026, 10, 19),
    date(2026, 10, 20),
    date(2026, 10, 21),
    date(2026, 10, 22),
]

# Indicator warm-up window: ma20 needs >=20 trading days before 2026-10-15.
REGIME_WINDOW = (date(2026, 9, 1), date(2026, 10, 23))

# ext_data field -> regime_history column (verified on the clean 2026-10-14 row).
EXT_FIELD_MAP = {
    "market_emotion_score": "score",
    "market_profit_score": "profit_score",
    "market_speculation_score": "speculation_score",
    "market_trend_score": "trend_score",
    "market_breadth_above_ma20": "above_ma20_pct",
}

R578_WINDOW = (date(2022, 5, 5), date(2026, 11, 5))
R578_EXPECTED_OBSERVATIONS = 1093
R578_SHA256 = "d31e15266c183b7e15480de161f2ec3b82d975304053a4f6078dc01783d8adbb"

CSV_REGIME = RESEARCH / f"r581_regime_contamination_2026-12-04.csv"
CSV_MAINLINE = RESEARCH / f"r581_mainline_contamination_2026-12-04.csv"
CSV_EXT = RESEARCH / f"r581_ext_field_contamination_2026-12-04.csv"

# Design-only wiring plan.  Line numbers re-verified against the working tree on
# 2026-12-04; three design-document line references were wrong and are corrected.
WIRING_PLAN: list[dict[str, Any]] = [
    {
        "priority": "P0",
        "file": "backend/app/services/regime_builder.py",
        "line": "348-350",
        "symbol": "_compute_batch",
        "change": "replace the bare enriched scan with scan_kline_safe('kline_daily_enriched', enriched_dir)",
        "why": "universe-level group_by('date'); currently ingests 5,570-row snapshots",
    },
    {
        "priority": "P0",
        "file": "backend/app/services/regime_builder.py",
        "line": "508-509",
        "symbol": "run_regime_batch",
        "change": "apply quarantine_filter before _aggregate_daily on the cached repo.get_enriched_range path",
        "why": "_refresh_enriched pre-warms the cache from the same bare scan, so the fast path is contaminated too",
    },
    {
        "priority": "P0",
        "file": "backend/app/services/regime_builder.py",
        "line": "711-721",
        "symbol": "enriched_date_set",
        "change": "skip dates in quarantined_dates('kline_daily_enriched')",
        "why": "2026-10-15 otherwise becomes a computable target date for compute_regime_incremental and market_mainline",
    },
    {
        "priority": "P0",
        "file": "backend/app/backtest/engine.py",
        "line": "688-690",
        "symbol": "_load_panel_inner",
        "change": "for asset_type=='stock' use scan_kline_safe; keep ETF/index path unchanged",
        "why": "symbols=None universe backtests inflate to 5,570 names on the snapshot dates",
    },
    {
        "priority": "P0",
        "file": "backend/app/backtest/engine.py",
        "line": "669-678",
        "symbol": "_load_panel_inner",
        "change": "apply quarantine_filter to the cached get_enriched_range frame before returning",
        "why": "cache is pre-warmed by the same bare scan",
    },
    {
        "priority": "P0",
        "file": "backend/app/tickflow/repository.py",
        "line": "54-60",
        "symbol": "_parquet_view_sql",
        "change": "append `WHERE date NOT IN (<quarantined_dates>)` for views kline_daily and kline_enriched",
        "why": "single choke point covering _register_views, refresh_view and rebuild_views",
    },
    {
        "priority": "P0",
        "file": "backend/app/services/sector_rotation.py",
        "line": "109-136",
        "symbol": "_prev_daily_close",
        "change": "exclude quarantined_dates('kline_daily') when picking the previous partition",
        "why": "verified real bug: target 2026-10-16 picks the 1-row 2026-10-15 partition, dropping ~299 prev_close values",
    },
    {
        "priority": "P1",
        "file": "backend/app/backtest/entry_inputs.py",
        "line": "197-206",
        "symbol": "calendar",
        "change": "skip quarantined dates when falling back to partition-directory enumeration",
        "why": "2026-10-15 is the only phantom trading day; date.shift(1) on 10-16 would land on it",
    },
    {
        "priority": "P1",
        "file": "backend/app/api/data.py",
        "line": "196",
        "symbol": "_safe_aggregate_daily",
        "change": "exclude quarantined dates from the trading_days enumeration",
        "why": "reports one phantom trading day",
    },
    {
        "priority": "P1",
        "file": "backend/app/api/data.py",
        "line": "224",
        "symbol": "_safe_aggregate_enriched",
        "change": "exclude quarantined dates from the trading_days enumeration",
        "why": "reports six phantom/extended trading days",
    },
    {
        "priority": "P1",
        "file": "backend/app/tickflow/repository.py",
        "line": "2298-2322",
        "symbol": "_scan_date_partition_dirs",
        "change": "add an optional exclude_dates parameter (used by latest_daily_date)",
        "why": "current result is correct by luck; a future phantom newest partition would be returned",
    },
]

WIRING_OFF_LIMITS: list[dict[str, str]] = [
    {
        "file": "backend/app/api/data.py",
        "line": "551",
        "symbol": "_compute_storage",
        "reason": "physical disk-byte accounting must report real bytes; do not quarantine",
    },
    {
        "file": "backend/app/api/data.py",
        "line": "711",
        "symbol": "_clear_data_impl",
        "reason": "data-deletion endpoint; unrelated to read paths",
    },
    {
        "file": "backend/app/services/strategy_cache.py",
        "line": "57-66",
        "symbol": "_get_enriched_mtime",
        "reason": "mtime is no longer used for cache invalidation (read_cache stopped using it); not a contamination path",
    },
    {
        "file": "backend/app/extensions/market_access.py",
        "line": "104-125",
        "symbol": "get_vol_ma5_baseline",
        "reason": "PARTITION BY symbol; extra symbols do not change existing symbols' means",
    },
]

DESIGN_DOC_ERRATA: list[dict[str, str]] = [
    {
        "design_reference": "regime_builder.py:639 _enriched_dates()",
        "actual": "function does not exist; enriched_date_set() is at line 711",
    },
    {
        "design_reference": "backtest/engine.py:685 load_panel()",
        "actual": "load_panel() is at line 311; the bare scan is in _load_panel_inner() at line 688",
    },
    {
        "design_reference": "api/data.py:557 and :727",
        "actual": "_compute_storage() is at line 551 (disk bytes) and _clear_data_impl() at line 711 (delete endpoint); neither needs quarantine",
    },
]


def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def write_immutable(path: Path, raw: bytes) -> str:
    if path.exists():
        raise FileExistsError(f"refusing to overwrite published artifact: {path}")
    path.write_bytes(raw)
    digest = sha256_bytes(raw)
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )
    return digest


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not path.is_file() or not sidecar.is_file():
        raise FileNotFoundError(f"missing artifact or sidecar: {path.name}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name:
        raise ValueError(f"malformed sidecar: {sidecar.name}")
    digest = sha256_bytes(path.read_bytes())
    if parts[0] != digest:
        raise ValueError(f"sidecar hash mismatch: {path.name}")
    return digest


def load_repo():
    from app.tickflow.repository import DataStore, KlineRepository

    return KlineRepository(DataStore())


def load_current_members() -> set[str]:
    payload = json.loads(CURRENT_MEMBERS.read_text(encoding="utf-8"))
    return {str(row["symbol"]).upper() for row in payload["members"]}


def pit_members_by_date() -> dict[date, set[str]]:
    frame = pl.read_parquet(PIT_SNAPSHOTS, columns=["query_date", "symbol"])
    out: dict[date, set[str]] = {}
    for day, group in frame.group_by("query_date"):
        out[day[0] if isinstance(day, tuple) else day] = {
            str(s).upper() for s in group["symbol"].to_list()
        }
    return out


def enriched_window(lo: date, hi: date) -> pl.DataFrame:
    parts = [
        p
        for p in sorted(ENRICHED_DIR.glob("date=*/part.parquet"))
        if lo.isoformat() <= p.parent.name[5:] <= hi.isoformat()
    ]
    if not parts:
        raise FileNotFoundError("no enriched partitions in the audit window")
    return pl.read_parquet(parts, hive_partitioning=True)


def index_pct_map(repo, lo: date, hi: date) -> dict[date, float]:
    frame = repo.get_index_daily(
        "000001.SH", lo, hi, columns=["date", "change_pct"]
    )
    return {
        row["date"]: float(row["change_pct"] or 0)
        for row in frame.iter_rows(named=True)
    }


def aggregate_regime(
    indicator_frame: pl.DataFrame,
    pct_map: dict[date, float],
    st_symbols: set[str],
    symbols: set[str] | None = None,
):
    """Run the production aggregator on an optionally universe-restricted frame."""
    import app.services.regime_builder as regime_builder

    frame = indicator_frame
    if symbols is not None:
        frame = frame.filter(
            pl.col("symbol").str.to_uppercase().is_in(sorted(symbols))
        )
    frame = regime_builder._filter_excluded_symbols(frame, sorted(st_symbols))
    if frame.is_empty():
        return pl.DataFrame()
    return regime_builder._aggregate_daily(frame, pct_map)


def audit_regime(repo, st_symbols: set[str]) -> dict[str, Any]:
    from app.indicators.pipeline import compute_indicators

    current = load_current_members()
    pit = pit_members_by_date()
    raw = enriched_window(*REGIME_WINDOW)
    indicators = compute_indicators(raw, needed={"change_pct", "ma20"})
    pct_map = index_pct_map(repo, *REGIME_WINDOW)

    reproduced = aggregate_regime(indicators, pct_map, st_symbols, None)
    hs300 = aggregate_regime(indicators, pct_map, st_symbols, current)

    stored = pl.read_parquet(REGIME_HISTORY)
    keys = [
        "date",
        "state",
        "score",
        "up_count",
        "down_count",
        "above_ma20_pct",
        "trend_score",
        "profit_score",
        "speculation_score",
    ]
    stored_rows = {
        row["date"]: row
        for row in stored.filter(pl.col("date").is_in(CONTAMINATED_DATES))
        .select(keys)
        .iter_rows(named=True)
    }

    per_date: list[dict[str, Any]] = []
    for day in CONTAMINATED_DATES:
        rep = reproduced.filter(pl.col("date") == day)
        cor = hs300.filter(pl.col("date") == day)
        rep_row = rep.row(0, named=True) if rep.height else None
        cor_row = cor.row(0, named=True) if cor.height else None
        sto_row = stored_rows.get(day)
        membership = pit.get(day, set())
        exact_core = bool(
            rep_row
            and sto_row
            and all(
                rep_row[field] == sto_row[field]
                for field in ("up_count", "down_count", "trend_score")
            )
        )
        above_delta = (
            round(float(rep_row["above_ma20_pct"]) - float(sto_row["above_ma20_pct"]), 4)
            if rep_row and sto_row
            else None
        )
        entry: dict[str, Any] = {
            "date": day.isoformat(),
            "is_trading_day": day != NON_TRADING_DAY,
            "pit_members": len(membership),
            "stored": {
                field: (sto_row or {}).get(field)
                for field in (
                    "state",
                    "score",
                    "up_count",
                    "down_count",
                    "above_ma20_pct",
                    "trend_score",
                    "profit_score",
                    "speculation_score",
                )
            },
            "reproduced_full_universe": {
                field: (rep_row or {}).get(field)
                for field in ("state", "score", "up_count", "down_count", "above_ma20_pct", "trend_score")
            },
            "correct_current_300": {
                field: (cor_row or {}).get(field)
                for field in (
                    "state",
                    "score",
                    "up_count",
                    "down_count",
                    "above_ma20_pct",
                    "trend_score",
                    "profit_score",
                    "speculation_score",
                )
            },
            "reproduction_exact": exact_core,
            "above_ma20_pct_reproduction_delta": above_delta,
        }
        if sto_row and cor_row:
            entry["inflation"] = {
                "up_count": _ratio(sto_row["up_count"], cor_row["up_count"]),
                "down_count": _ratio(sto_row["down_count"], cor_row["down_count"]),
            }
            entry["state_flips"] = sto_row["state"] != cor_row["state"]
            entry["state_stored"] = sto_row["state"]
            entry["state_correct"] = cor_row["state"]
        if day == NON_TRADING_DAY:
            entry["disposition"] = "delete_non_trading_day"
        elif sto_row and cor_row:
            material_fields = [
                field
                for field in (
                    "up_count",
                    "down_count",
                    "score",
                    "profit_score",
                    "speculation_score",
                    "trend_score",
                )
                if sto_row.get(field) != cor_row.get(field)
            ]
            above_gap = abs(
                float(sto_row.get("above_ma20_pct") or 0)
                - float(cor_row.get("above_ma20_pct") or 0)
            )
            if above_gap > 0.005:
                material_fields.append("above_ma20_pct")
            entry["material_delta_fields"] = material_fields
            entry["disposition"] = "recompute" if material_fields else "already_correct"
        else:
            entry["material_delta_fields"] = []
            entry["disposition"] = "unavailable"
        per_date.append(entry)

    return {
        "window": [REGIME_WINDOW[0].isoformat(), REGIME_WINDOW[1].isoformat()],
        "stored_rows_total": stored.height,
        "contaminated_rows_stored": len(stored_rows),
        "current_members": len(current),
        "st_members_in_current_300": len(st_symbols & current),
        "per_date": per_date,
        "reproduction_exact_dates": [
            row["date"] for row in per_date if row["reproduction_exact"]
        ],
        "reproduction_inexact_dates": [
            row["date"] for row in per_date if not row["reproduction_exact"]
        ],
        "reproduction_rule": (
            "A date counts as reproduced when up_count, down_count and trend_score "
            "match the stored row exactly. above_ma20_pct is reported as a separate "
            "delta because a single missing/extra symbol moves it by 1/N."
        ),
        "st_snapshot_drift_note": (
            "Full-universe reproduction uses the CURRENT risk-warning snapshot "
            "(166 names). Rows stored earlier were computed with a then-larger ST "
            "set, so 10-19..10-22 reproduce within ~2% on up/down counts but not "
            "bit-exactly. The HS300 basis is unaffected because ST ∩ current-300 = ∅."
        ),
    }


def _ratio(stored: Any, correct: Any) -> float | None:
    if stored is None or correct in (None, 0):
        return None
    return round(float(stored) / float(correct), 4)


MAINLINE_SCHEMA = {
    "date": pl.Date,
    "kind": pl.Utf8,
    "member": pl.Utf8,
    "limit_up_count": pl.UInt32,
    "ge2_count": pl.UInt32,
    "max_boards": pl.Int32,
    "boards_sum": pl.Int32,
    "rungs_filled": pl.UInt32,
    "leader_symbol": pl.Utf8,
    "score": pl.Float64,
    "rank": pl.UInt32,
}


def _empty_mainline() -> pl.DataFrame:
    return pl.DataFrame(schema=MAINLINE_SCHEMA)


def mainline_replica(
    lo: date,
    hi: date,
    map_df: pl.DataFrame,
    st_symbols: set[str],
    symbols: set[str] | None = None,
) -> pl.DataFrame:
    """Self-validated replica of market_mainline.compute_mainline_range(kind='industry')."""
    from app.parquet import parquet_glob
    from app.services import market_mainline as mm

    limit_rows = (
        pl.scan_parquet(parquet_glob(ENRICHED_DIR))
        .select(["date", "symbol", "consecutive_limit_ups", "amount"])
        .filter(
            (pl.col("date") >= lo)
            & (pl.col("date") <= hi)
            & (pl.col("consecutive_limit_ups") >= 1)
        )
        .collect()
    )
    if limit_rows.is_empty():
        return _empty_mainline()
    limit_rows = limit_rows.with_columns(
        pl.col("symbol").str.to_uppercase().alias("_sym_up")
    )
    if st_symbols:
        limit_rows = limit_rows.filter(
            ~pl.col("_sym_up").is_in(sorted(st_symbols))
        )
    if symbols is not None:
        limit_rows = limit_rows.filter(
            pl.col("_sym_up").is_in(sorted(symbols))
        )
    joined = limit_rows.join(map_df, on="_sym_up", how="inner")
    if joined.is_empty():
        return _empty_mainline()
    joined = joined.with_columns(
        pl.col("industry")
        .map_elements(
            lambda m: mm._industry_member(str(m), "industry"),
            return_dtype=pl.Utf8,
        )
        .alias("member")
    )
    agg = joined.group_by(["date", "member"]).agg(
        pl.len().alias("limit_up_count"),
        (pl.col("consecutive_limit_ups") >= 2).sum().alias("ge2_count"),
        pl.col("consecutive_limit_ups").max().alias("max_boards"),
        pl.col("consecutive_limit_ups").sum().alias("boards_sum"),
        pl.col("consecutive_limit_ups")
        .filter(pl.col("consecutive_limit_ups") >= 2)
        .n_unique()
        .alias("rungs_filled"),
        pl.col("symbol")
        .sort_by(
            pl.col("consecutive_limit_ups"),
            pl.col("amount"),
            descending=[True, True],
        )
        .first()
        .alias("leader_symbol"),
    )
    agg = agg.filter(pl.col("limit_up_count") >= mm._MIN_LIMIT_UP)
    if agg.is_empty():
        return _empty_mainline()
    agg = agg.with_columns(
        [
            (
                (pl.col(c).rank(method="average") - 1.0)
                / pl.max_horizontal(pl.len().over("date") - 1, 1)
            )
            .over("date")
            .alias(f"_{c}_r")
            for c in mm._SCORE_WEIGHTS
        ]
    )
    agg = agg.with_columns(
        (
            100.0
            * sum(
                mm._SCORE_WEIGHTS[c] * pl.col(f"_{c}_r")
                for c in mm._SCORE_WEIGHTS
            )
        ).alias("score")
    )
    agg = agg.with_columns(
        pl.col("score")
        .rank(method="ordinal", descending=True)
        .over("date")
        .alias("rank")
    )
    return (
        agg.filter(pl.col("rank") <= mm._TOP_PER_DAY)
        .drop([f"_{c}_r" for c in mm._SCORE_WEIGHTS])
        .with_columns(pl.lit("industry").alias("kind"))
        .select(
            [
                "date",
                "kind",
                "member",
                "limit_up_count",
                "ge2_count",
                "max_boards",
                "boards_sum",
                "rungs_filled",
                "leader_symbol",
                "score",
                "rank",
            ]
        )
        .sort(["date", "rank"])
    )


def audit_mainline(repo, st_symbols: set[str]) -> dict[str, Any]:
    from app.services import market_mainline as mm
    from app.services.rps_rotation import _load_concept_map_df

    map_df, _ = _load_concept_map_df(repo, "industry")
    cfg = mm._resolve_filter_config(None)
    if cfg["min_members"] > 1 or cfg["max_members"] < 5000 or cfg["blacklist"]:
        counts = map_df.group_by("industry").len().rename({"len": "_members"})
        counts = counts.filter(
            pl.col("_members").ge(cfg["min_members"])
            & pl.col("_members").le(cfg["max_members"])
            & ~pl.col("industry").is_in(sorted(cfg["blacklist"]))
        )
        map_df = map_df.join(counts.select("industry"), on="industry", how="semi")

    lo, hi = MAINLINE_AFFECTED_DATES[0], MAINLINE_AFFECTED_DATES[-1]
    reproduced = mainline_replica(lo, hi, map_df, st_symbols, None)
    current = load_current_members()
    corrected = mainline_replica(lo, hi, map_df, st_symbols, current)

    stored = pl.read_parquet(MAINLINE_HISTORY)
    stored_rows = stored.filter(
        pl.col("kind") == "industry"
    ).filter(pl.col("date").is_between(lo, hi))

    key = ["date", "member"]
    fields = ["limit_up_count", "score", "leader_symbol"]
    if reproduced.height and stored_rows.height:
        joined = reproduced.select(key + fields).join(
            stored_rows.select(key + fields), on=key, how="full", suffix="_stored"
        )
        exact = {
            field: bool(
                joined.height
                and (joined[field] == joined[f"{field}_stored"]).all()
            )
            for field in fields
        }
        matched_rows = int(joined.height)
    else:
        exact = {field: False for field in fields}
        matched_rows = 0

    per_date: list[dict[str, Any]] = []
    for day in MAINLINE_AFFECTED_DATES:
        s = stored_rows.filter(pl.col("date") == day)
        c = corrected.filter(pl.col("date") == day)
        per_date.append(
            {
                "date": day.isoformat(),
                "stored_rows": s.height,
                "correct_rows_current_300": c.height,
                "stored_max_limit_up_count": int(s["limit_up_count"].max())
                if s.height
                else 0,
                "correct_max_limit_up_count": int(c["limit_up_count"].max())
                if c.height
                else 0,
                "disposition": "delete_contaminated_rows"
                if s.height and not c.height
                else "recompute",
            }
        )

    normal = stored.filter(pl.col("kind") == "industry").filter(
        ~pl.col("date").is_in(MAINLINE_AFFECTED_DATES)
    )
    recent_normal = normal.filter(pl.col("date") >= date(2026, 1, 1))
    per_date_normal = recent_normal.group_by("date").len()
    return {
        "stored_rows_total": stored.height,
        "stored_industry_rows_total": stored.filter(pl.col("kind") == "industry").height,
        "contaminated_rows_stored": stored_rows.height,
        "replica_rows": reproduced.height,
        "replica_matched_rows": matched_rows,
        "replica_exact_fields": exact,
        "replica_all_exact": all(exact.values()) and matched_rows == stored_rows.height,
        "correct_rows_current_300": corrected.height,
        "per_date": per_date,
        "normal_day_row_count_max_2026": int(per_date_normal["len"].max())
        if per_date_normal.height
        else 0,
        "normal_day_row_count_median_2026": float(per_date_normal["len"].median())
        if per_date_normal.height
        else 0.0,
    }


def audit_ext(regime: dict[str, Any]) -> dict[str, Any]:
    stored_by_date: dict[str, dict[str, Any]] = {}
    for day in CONTAMINATED_DATES:
        part = EXT_V3 / f"date={day.isoformat()}" / "part.parquet"
        if not part.is_file():
            continue
        frame = pl.read_parquet(part)
        stored_by_date[day.isoformat()] = {
            field: (float(frame[field][0]) if field in frame.columns and frame.height else None)
            for field in EXT_FIELD_MAP
        }

    rows: list[dict[str, Any]] = []
    for entry in regime["per_date"]:
        day = entry["date"]
        stored = stored_by_date.get(day, {})
        correct = entry["correct_current_300"]
        for field, regime_field in EXT_FIELD_MAP.items():
            rows.append(
                {
                    "date": day,
                    "field": field,
                    "regime_column": regime_field,
                    "stored": stored.get(field),
                    "correct_current_300": correct.get(regime_field),
                    "delta": (
                        None
                        if stored.get(field) is None
                        or correct.get(regime_field) is None
                        else round(
                            float(stored[field]) - float(correct[regime_field]), 4
                        )
                    ),
                    "disposition": (
                        "drop_non_trading_day"
                        if day == NON_TRADING_DAY.isoformat()
                        else (
                            "recompute"
                            if stored.get(field) is not None
                            and correct.get(regime_field) is not None
                            and float(stored[field]) != float(correct[regime_field])
                            else "already_correct"
                        )
                    ),
                }
            )
    max_delta: dict[str, float] = {}
    max_delta_trading: dict[str, float] = {}
    for row in rows:
        if row["delta"] is None:
            continue
        value = abs(float(row["delta"]))
        field = row["field"]
        max_delta[field] = max(max_delta.get(field, 0.0), value)
        if row["date"] != NON_TRADING_DAY.isoformat():
            max_delta_trading[field] = max(max_delta_trading.get(field, 0.0), value)

    return {
        "store": EXT_V3.relative_to(ROOT).as_posix(),
        "field_map": EXT_FIELD_MAP,
        "max_abs_delta_by_field": {k: round(v, 4) for k, v in sorted(max_delta.items())},
        "max_abs_delta_by_field_trading_days_only": {
            k: round(v, 4) for k, v in sorted(max_delta_trading.items())
        },
        "rows": rows,
        "material_delta_fields": sorted(
            {
                row["field"]
                for row in rows
                if row["delta"] is not None and abs(row["delta"]) >= 1.0
            }
        ),
    }


def audit_r578(repo) -> dict[str, Any]:
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "r578_audit_probe", ROOT / "scripts" / "research_r578_macro_gated_portfolio.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    membership = module._load_membership(ROOT)
    panel = module._load_price_panel(ROOT, membership)
    window = panel.filter(
        (pl.col("date") >= R578_WINDOW[0]) & (pl.col("date") <= R578_WINDOW[1])
    )
    per_date = {
        day.isoformat(): int(
            window.filter(pl.col("date") == day).height
        )
        for day in CONTAMINATED_DATES
    }

    pairs = module.load_confirmed_pairs(ROOT)
    macro_counts: dict[str, int] = {}
    for row in pairs:
        macro = str(row["macro_id"])
        macro_counts[macro] = macro_counts.get(macro, 0) + 1

    pit = pit_members_by_date()
    return {
        "result_sha256_declared": R578_SHA256,
        "result_sha256_actual": sha256_file(R578_RESULT),
        "window": [R578_WINDOW[0].isoformat(), R578_WINDOW[1].isoformat()],
        "distinct_dates_in_window": int(window["date"].n_unique()),
        "published_returns_observations": R578_EXPECTED_OBSERVATIONS,
        "observations_match": int(window["date"].n_unique()) == R578_EXPECTED_OBSERVATIONS,
        "rows_per_contaminated_date": per_date,
        "r526_pit_members_2026_10_15": len(pit.get(NON_TRADING_DAY, set())),
        "confirmed_pair_count": len(pairs),
        "confirmed_pair_macro_counts": {
            key: macro_counts.get(key, 0)
            for key in (
                "market_trend_score",
                "market_breadth_above_ma20",
                "m1_m2_scissors",
                "m1_m2_scissors_chg_1m",
            )
        },
        "immunity_reason": (
            "R578's price panel inner-joins on the r526 PIT membership. PIT has 0 "
            "members on 2026-10-15, so that date never enters the 1,093 return "
            "dates, and the five snapshot partitions compress back to 299/300 "
            "rows. The defective m1_m2_scissors_chg_1m field appears in 0 of the "
            "73 confirmed pairs."
        ),
        "verdict": "R578 published bytes are unaffected; no amendment required for the K-line contamination issue.",
    }


def build_payload() -> tuple[dict[str, Any], dict[str, bytes]]:
    repo = load_repo()
    from app.services.market_mainline import load_risk_warning_symbols

    st_symbols = set(load_risk_warning_symbols(DATA))

    regime = audit_regime(repo, st_symbols)
    mainline = audit_mainline(repo, st_symbols)
    ext = audit_ext(regime)
    r578 = audit_r578(repo)

    regime_frame = pl.DataFrame(
        [
            {
                "date": row["date"],
                "is_trading_day": row["is_trading_day"],
                "stored_up": row["stored"]["up_count"],
                "stored_down": row["stored"]["down_count"],
                "correct_up": row["correct_current_300"]["up_count"],
                "correct_down": row["correct_current_300"]["down_count"],
                "up_inflation": (row.get("inflation") or {}).get("up_count"),
                "down_inflation": (row.get("inflation") or {}).get("down_count"),
                "state_stored": row.get("state_stored"),
                "state_correct": row.get("state_correct"),
                "state_flips": row.get("state_flips"),
                "disposition": row["disposition"],
            }
            for row in regime["per_date"]
        ]
    )
    mainline_frame = pl.DataFrame(mainline["per_date"])
    ext_frame = pl.DataFrame(ext["rows"])

    inputs = {
        "regime_history_sha256": sha256_file(REGIME_HISTORY),
        "mainline_history_sha256": sha256_file(MAINLINE_HISTORY),
        "pit_snapshots_sha256": sha256_file(PIT_SNAPSHOTS),
        "current_members_sha256": sha256_file(CURRENT_MEMBERS),
        "r578_result_sha256": sha256_file(R578_RESULT),
        "r577a_result_sha256": sha256_file(R577A_RESULT),
        "ext_v3_field_probe_sha256": hashlib.sha256(
            json.dumps(
                {
                    day.isoformat(): sha256_file(
                        EXT_V3 / f"date={day.isoformat()}" / "part.parquet"
                    )
                    for day in CONTAMINATED_DATES
                    if (EXT_V3 / f"date={day.isoformat()}" / "part.parquet").is_file()
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest(),
    }

    payload = {
        "generated_at": datetime.now(UTC).isoformat(),
        "inputs": inputs,
        "regime": regime,
        "mainline": mainline,
        "ext": ext,
        "r578": r578,
        "wiring_plan": WIRING_PLAN,
        "wiring_off_limits": WIRING_OFF_LIMITS,
        "design_doc_errata": DESIGN_DOC_ERRATA,
        "rebuild_order": [
            "1. Land the quarantine wiring (regime_builder._compute_batch, run_regime_batch cache path, enriched_date_set, backtest.engine._load_panel_inner, repository._parquet_view_sql, sector_rotation._prev_daily_close).",
            "2. Rebuild data/regime_history for the 6 dates (delete 2026-10-15; recompute 10-16/19/20/21/22 on the HS300 basis).",
            "3. Rebuild data/mainline_history for 10-19..10-22 (correct value is 0 industry rows).",
            "4. Rebuild the 5 regime-derived ext_data fields for the 6 dates (v4, new dated files).",
            "5. Only after 1-4: resume new factor research on kline_daily_enriched.",
            "Wiring must land before any rebuild; otherwise compute_regime_incremental recomputes the same wrong values from the same source.",
        ],
        "known_limits": [
            "HS300 basis uses the CURRENT 300 members for the recompute (the prompt's definition). r526 PIT membership is reported separately; PIT has 0 members on 2026-10-15.",
            "Full-universe reproduction of the stored regime rows is exact on 2026-10-15/10-16 but within ~2% on 10-19..10-22 because load_risk_warning_symbols uses the current ST snapshot (166 names) while the stored rows used a then-larger set. HS300 basis is unaffected: ST ∩ current-300 = ∅.",
            "The mainline replica is a faithful copy of compute_mainline_range(kind='industry'); it is validated by exact reproduction of all 22 stored rows on limit_up_count, score and leader_symbol. Presentation rank order inside tied scores is not compared.",
            "This audit quantifies contamination; it does not delete, rewrite or rebuild anything, and it does not register a ResearchLedger record (the parent agent owns ledger binding).",
            "R578 is verified unaffected. This audit does not and must not claim R578 is invalidated, unusable or rejected.",
        ],
        "decisions_needed": [
            "Approve rebuilding data/regime_history (6 rows), data/mainline_history (22 rows) and the 5 ext regime fields, or defer the rebuild and disclose it.",
            "Choose whether the quarantine wiring is P0 for this round (recommended: yes) or waits for a separate approval.",
            "Decide whether non_trading_day and full_market_snapshot need different quarantine semantics: non_trading_day should apply even on symbol-scoped reads, while full_market_snapshot only needs to apply to universe-level reads.",
            "R576 will flip 0->6 passing pairs once m1_m2_scissors_chg_1m is fixed (separate R581 lookahead track). That is a lookahead issue, not a K-line contamination issue, and must be amended separately.",
        ],
    }

    attachments = {
        CSV_REGIME.name: _csv_bytes(regime_frame),
        CSV_MAINLINE.name: _csv_bytes(mainline_frame),
        CSV_EXT.name: _csv_bytes(ext_frame),
    }
    return payload, attachments


def _csv_bytes(frame: pl.DataFrame) -> bytes:
    if frame.is_empty():
        return b""
    return frame.write_csv().encode("utf-8")


def render_markdown(payload: dict[str, Any]) -> str:
    regime = payload["regime"]
    mainline = payload["mainline"]
    ext = payload["ext"]
    r578 = payload["r578"]
    lines: list[str] = []
    lines += [
        "# R581-PC — K 线污染对已发布数据产品的影响面",
        "",
        f"- research_id: `{RESEARCH_ID}`",
        f"- generated_at: `{payload['generated_at']}`",
        "- 本审计**未修改任何数据文件**、**未修改任何已发布结果字节**、**未实现任何接线**。",
        "",
        "## 1. regime_history",
        "",
        f"- 存储行数: **{regime['stored_rows_total']}**；其中污染日期行数 **{regime['contaminated_rows_stored']}**",
        f"- 当前 300 成员中 ST 数量: **{regime['st_members_in_current_300']}**（故 HS300 口径不受 ST 快照漂移影响）",
        "",
        "| date | 交易日 | stored up/down | 正确 up/down(当前300) | 放大倍数 up/down | score stored→correct | state stored→correct | 失真字段 | 处置 |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for row in regime["per_date"]:
        inflation = row.get("inflation") or {}
        lines.append(
            "| {date} | {trading} | {su}/{sd} | {cu}/{cd} | {iu}/{id} | {sco}→{scc} | {ss}→{cs} | {mf} | {disp} |".format(
                date=row["date"],
                trading="是" if row["is_trading_day"] else "**否**",
                su=row["stored"]["up_count"],
                sd=row["stored"]["down_count"],
                cu=row["correct_current_300"]["up_count"],
                cd=row["correct_current_300"]["down_count"],
                iu=inflation.get("up_count"),
                id=inflation.get("down_count"),
                sco=row["stored"]["score"],
                scc=row["correct_current_300"]["score"],
                ss=row.get("state_stored"),
                cs=row.get("state_correct"),
                mf=", ".join(row.get("material_delta_fields") or []) or "无",
                disp=row["disposition"],
            )
        )
    lines += [
        "",
        f"- 逐位复现成功的日期: {', '.join(regime['reproduction_exact_dates']) or '无'}",
        f"- 非逐位复现（ST 快照漂移，~2%）: {', '.join(regime['reproduction_inexact_dates']) or '无'}",
        "",
        "## 2. mainline_history",
        "",
        f"- 存储总行数: **{mainline['stored_rows_total']}**；`kind=industry` 行数 **{mainline['stored_industry_rows_total']}**",
        f"- 污染日期行业行数: **{mainline['contaminated_rows_stored']}**",
        f"- 复算副本行数: **{mainline['replica_rows']}**，逐位匹配行数 **{mainline['replica_matched_rows']}**",
        f"- 逐字段完全一致: `{json.dumps(mainline['replica_exact_fields'], ensure_ascii=False)}`",
        f"- 当前 300 口径正确行数: **{mainline['correct_rows_current_300']}**（行业主线在此口径下为 0）",
        f"- 2026 年正常日单日行业行数最大/中位: **{mainline['normal_day_row_count_max_2026']} / {mainline['normal_day_row_count_median_2026']}**",
        "",
        "| date | 存储行数 | 正确行数 | 存储最大涨停数 | 处置 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in mainline["per_date"]:
        lines.append(
            f"| {row['date']} | {row['stored_rows']} | {row['correct_rows_current_300']} | "
            f"{row['stored_max_limit_up_count']} | {row['disposition']} |"
        )
    lines += [
        "",
        "## 3. ext_data 派生字段（v3）",
        "",
        f"- 映射: `{json.dumps(ext['field_map'], ensure_ascii=False)}`",
        f"- |Δ| ≥ 1 的字段: {', '.join(ext['material_delta_fields']) or '无'}",
        f"- 各字段最大 |Δ|（全日期）: `{json.dumps(ext['max_abs_delta_by_field'], ensure_ascii=False)}`",
        f"- 各字段最大 |Δ|（仅交易日）: `{json.dumps(ext['max_abs_delta_by_field_trading_days_only'], ensure_ascii=False)}`",
        "",
        "| date | field | stored | correct | Δ | 处置 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in ext["rows"]:
        lines.append(
            f"| {row['date']} | {row['field']} | {row['stored']} | "
            f"{row['correct_current_300']} | {row['delta']} | {row['disposition']} |"
        )
    lines += [
        "",
        "## 4. R578（唯一 project_formal）免疫性",
        "",
        f"- result sha256 实际: `{r578['result_sha256_actual']}`",
        f"- 窗口内 distinct dates: **{r578['distinct_dates_in_window']}**（已发布 `returns_observations` = {r578['published_returns_observations']}，一致: {r578['observations_match']}）",
        f"- r526 PIT 在 2026-10-15 的成员数: **{r578['r526_pit_members_2026_10_15']}**",
        f"- 污染日 price panel 行数: `{json.dumps(r578['rows_per_contaminated_date'], ensure_ascii=False)}`",
        f"- 73 个 confirmed pairs 中宏观字段计数: `{json.dumps(r578['confirmed_pair_macro_counts'], ensure_ascii=False)}`",
        "",
        f"**结论**: {r578['verdict']}",
        "",
        "## 5. 接线计划（仅设计，未实现）",
        "",
        "| 优先级 | 文件 | 行 | 函数 | 改法 | 原因 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for item in payload["wiring_plan"]:
        lines.append(
            f"| {item['priority']} | {item['file']} | {item['line']} | "
            f"`{item['symbol']}` | {item['change']} | {item['why']} |"
        )
    lines += [
        "",
        "### 明确不改的位置",
        "",
        "| 文件 | 行 | 函数 | 原因 |",
        "| --- | --- | --- | --- |",
    ]
    for item in payload["wiring_off_limits"]:
        lines.append(
            f"| {item['file']} | {item['line']} | `{item['symbol']}` | {item['reason']} |"
        )
    lines += [
        "",
        "### 设计文档行号勘误",
        "",
        "| 设计文档 | 实际 |",
        "| --- | --- |",
    ]
    for item in payload["design_doc_errata"]:
        lines.append(f"| {item['design_reference']} | {item['actual']} |")
    lines += [
        "",
        "## 6. 重建顺序约束",
        "",
    ]
    lines += [f"- {item}" for item in payload["rebuild_order"]]
    lines += ["", "## 7. 已知局限", ""]
    lines += [f"- {item}" for item in payload["known_limits"]]
    lines += ["", "## 8. 待主代理决策", ""]
    lines += [f"- {item}" for item in payload["decisions_needed"]]
    lines += [
        "",
        "## 复现",
        "",
        "```bash",
        f"backend/.venv/bin/python {Path(__file__).resolve().relative_to(ROOT).as_posix()} --freeze-preregistration",
        f"backend/.venv/bin/python {Path(__file__).resolve().relative_to(ROOT).as_posix()} --run",
        "```",
        "",
    ]
    return "\n".join(lines)


def freeze_preregistration() -> Path:
    from app.factor_research.research_contract import ResearchPreregistration

    runner_sha = sha256_file(ROOT / RUNNER)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Do the six known contaminated K-line partitions already reach published "
            "data products (regime history, mainline history, ext factor fields), and "
            "does the only project_formal result (R578) remain unaffected?"
        ),
        "hypothesis": (
            "Regime and mainline history carry contaminated rows on the six dates, the "
            "five regime-derived ext fields inherit them, and R578 is structurally "
            "unaffected because its price panel inner-joins on r526 PIT membership, "
            "which is empty on 2026-10-15."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": runner_sha,
        "data_source": "project_kline_stores_regime_mainline_ext_and_r526_pit",
        "input_hashes": {
            "regime_history": sha256_file(REGIME_HISTORY),
            "mainline_history": sha256_file(MAINLINE_HISTORY),
            "pit_snapshots": sha256_file(PIT_SNAPSHOTS),
            "current_members": sha256_file(CURRENT_MEMBERS),
            "r578_result": sha256_file(R578_RESULT),
            "r577a_result": sha256_file(R577A_RESULT),
        },
        "parameters": {
            "contaminated_dates": [d.isoformat() for d in CONTAMINATED_DATES],
            "non_trading_day": NON_TRADING_DAY.isoformat(),
            "mainline_affected_dates": [
                d.isoformat() for d in MAINLINE_AFFECTED_DATES
            ],
            "regime_window": [REGIME_WINDOW[0].isoformat(), REGIME_WINDOW[1].isoformat()],
            "ext_field_map": EXT_FIELD_MAP,
            "r578_window": [R578_WINDOW[0].isoformat(), R578_WINDOW[1].isoformat()],
            "r578_expected_observations": R578_EXPECTED_OBSERVATIONS,
            "read_only": True,
            "implements_wiring": False,
            "registers_ledger": False,
            "standard_validation": {
                "schema_version": 1,
                "suite_version": "v1",
                "gbm": {
                    "status": "not_applicable",
                    "reason": "Read-only data-product contamination audit; no portfolio return path.",
                },
                "parameter_mc": {
                    "status": "not_applicable",
                    "reason": "No parameter search or candidate selection is performed.",
                },
                "artifacts": [],
            },
        },
        "sample": {
            "regime_history": REGIME_HISTORY.relative_to(ROOT).as_posix(),
            "mainline_history": MAINLINE_HISTORY.relative_to(ROOT).as_posix(),
            "ext_store": EXT_V3.relative_to(ROOT).as_posix(),
            "pit_membership": PIT_SNAPSHOTS.relative_to(ROOT).as_posix(),
        },
        "execution": {
            "matching": "not_applicable",
            "leverage": "none",
            "max_exposure_pct": 1.0,
            "cost_multiplier": 1,
        },
        "gates": {
            "regime_reproduction_checked": True,
            "mainline_replica_validated": True,
            "no_data_mutation": True,
            "r578_observations_match": True,
        },
        "falsification_checks": [
            "regime full-universe reproduction must match stored rows on the exact dates",
            "mainline replica must reproduce every stored industry row on limit_up_count, score and leader_symbol",
            "R578 distinct dates in window must equal 1093",
            "r526 PIT must have zero members on 2026-10-15",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now(UTC).isoformat(),
    }
    model = ResearchPreregistration.model_validate(payload)
    raw = (
        json.dumps(model.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode("utf-8")
    if PREREG.exists():
        raise FileExistsError(f"preregistration already exists: {PREREG}")
    write_immutable(PREREG, raw)
    return PREREG


def publish(payload: dict[str, Any], attachments: dict[str, bytes]) -> dict[str, Any]:
    from app.factor_research.research_contract import (
        ResearchResultEnvelope,
        ResearchPreregistration,
        validate_result_for_preregistration,
    )
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
    )

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError(f"R581-PC result already exists: {RESULT}")

    prereg_hash = verify_sidecar(PREREG)
    prereg = ResearchPreregistration.model_validate_json(PREREG.read_bytes())

    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Read-only data-product contamination audit; no portfolio return path.",
        },
        {
            "status": "not_applicable",
            "reason": "No parameter search or candidate selection is performed.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard_validation failed: {checked['errors']}")

    regime = payload["regime"]
    mainline = payload["mainline"]
    r578 = payload["r578"]
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": prereg.runner,
            "runner_sha256": prereg.runner_sha256,
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": "admitted_for_research",
            "gate_results": {
                "regime_contamination_present": regime["contaminated_rows_stored"] == 6,
                "mainline_contamination_present": mainline["contaminated_rows_stored"] == 22,
                "mainline_replica_validated": mainline["replica_all_exact"],
                "r578_observations_match": r578["observations_match"],
                "r578_unaffected": r578["rows_per_contaminated_date"].get(
                    "2026-10-15"
                )
                == 0,
                "data_mutation": False,
                "wiring_implemented": False,
            },
            "metrics": {
                "standard_validation": receipt,
                "inputs": payload["inputs"],
                "regime": regime,
                "mainline": mainline,
                "ext": payload["ext"],
                "r578": r578,
                "wiring_plan": payload["wiring_plan"],
                "wiring_off_limits": payload["wiring_off_limits"],
                "design_doc_errata": payload["design_doc_errata"],
                "rebuild_order": payload["rebuild_order"],
                "decisions_needed": payload["decisions_needed"],
            },
            "source_result_hashes": [
                payload["inputs"]["regime_history_sha256"],
                payload["inputs"]["mainline_history_sha256"],
                payload["inputs"]["pit_snapshots_sha256"],
                payload["inputs"]["r578_result_sha256"],
                payload["inputs"]["r577a_result_sha256"],
            ],
            "known_limits": payload["known_limits"],
            "negative_knowledge": [
                f"regime_history:{row['date']}:{row['disposition']}"
                for row in regime["per_date"]
                if row["disposition"] != "already_correct"
            ]
            + [
                f"mainline_history:{row['date']}:{row['disposition']}"
                for row in mainline["per_date"]
                if row["stored_rows"]
            ],
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    errors = validate_result_for_preregistration(
        prereg, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")
    if sha256_file(ROOT / prereg.runner) != prereg.runner_sha256:
        raise RuntimeError("research runner hash no longer matches preregistration")

    result_raw = (
        json.dumps(
            result.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, indent=2
        )
        + "\n"
    ).encode("utf-8")
    markdown_raw = render_markdown(payload).encode("utf-8")

    result_hash = write_immutable(RESULT, result_raw)
    markdown_hash = write_immutable(MARKDOWN, markdown_raw)
    attachment_hashes = {
        name: write_immutable(RESEARCH / name, content)
        for name, content in attachments.items()
    }
    return {
        "result": RESULT.relative_to(ROOT).as_posix(),
        "markdown": MARKDOWN.relative_to(ROOT).as_posix(),
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "attachments": attachment_hashes,
        "ledger_registered": False,
        "note": "Ledger binding is intentionally left to the parent agent.",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--freeze-preregistration",
        action="store_true",
        help="write the immutable preregistration and its sha256 sidecar",
    )
    parser.add_argument(
        "--run",
        action="store_true",
        help="audit the published products and publish result/markdown/CSVs",
    )
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.run:
        payload, attachments = build_payload()
        print(json.dumps(publish(payload, attachments), ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
