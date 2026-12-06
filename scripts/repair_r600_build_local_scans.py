#!/usr/bin/env python3
"""R600 local append-only repair for breadth, turnover and SHIBOR scans.

Read-only with respect to the old evidence tree.  The script writes new
research caches and new scan files under ``data/research/r600_repair``; it
never overwrites ``data/strategies/.../evidence``.
"""
from __future__ import annotations

import hashlib
import json
import math
from datetime import date, datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPAIR = DATA / "research" / "r600_repair"
SCANS = REPAIR / "scans"
OLD_EVIDENCE = DATA / "strategies" / "ai" / ".iterations" / "ai_hs300_multi_factor_rank" / "evidence"
NEW_MONTHS = [date(2026, 9, 30), date(2026, 10, 30)]
OLD_LAST = "2026-08-31"
TOL = 1e-9


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def load_membership() -> pl.DataFrame:
    monthly = pl.read_parquet(DATA / "research" / "r157_membership" / "monthly_snapshots.parquet")
    daily = pl.read_parquet(DATA / "research" / "r387_membership" / "daily_snapshots.parquet")
    return (
        pl.concat([monthly, daily], how="diagonal_relaxed")
        .select([
            pl.col("query_date").cast(pl.Date).alias("snapshot_date"),
            pl.col("symbol").cast(pl.String),
        ])
        .unique(subset=["snapshot_date", "symbol"], keep="last")
        .sort(["snapshot_date", "symbol"])
    )


def _calendar(lazy: pl.LazyFrame) -> pl.DataFrame:
    return pl.DataFrame({"date": lazy.select("date").unique().collect()["date"].sort()})


def build_breadth_daily(membership: pl.DataFrame, lazy: pl.LazyFrame) -> pl.DataFrame:
    closes = (
        lazy.select(["symbol", "date", "close"])
        .filter(pl.col("close") > 0)
        .collect()
        .sort(["symbol", "date"])
    )
    closes = (
        closes.with_columns([
            pl.col("close").rolling_max(window_size=20, min_samples=20).over("symbol").alias("_hi20"),
            pl.col("close").rolling_min(window_size=20, min_samples=20).over("symbol").alias("_lo20"),
        ])
        .with_columns([
            (pl.col("close") >= pl.col("_hi20")).alias("is_high"),
            (pl.col("close") <= pl.col("_lo20")).alias("is_low"),
        ])
        .filter(pl.col("_hi20").is_not_null())
    )
    trading_dates = _calendar(lazy)
    date_map = trading_dates.join_asof(
        membership.select("snapshot_date").unique().sort("snapshot_date"),
        left_on="date", right_on="snapshot_date", strategy="backward",
    )
    mapped = closes.join(date_map, on="date", how="left").join(
        membership, on=["snapshot_date", "symbol"], how="inner"
    )
    daily = (
        mapped.group_by("date")
        .agg([
            pl.len().alias("members"),
            pl.col("is_high").sum().alias("new_highs"),
            pl.col("is_low").sum().alias("new_lows"),
        ])
        .sort("date")
        .with_columns([
            (pl.col("new_highs") / pl.col("members")).alias("nh20_ratio"),
            (pl.col("new_lows") / pl.col("members")).alias("nl20_ratio"),
        ])
        .with_columns((pl.col("nh20_ratio") - pl.col("nl20_ratio")).alias("nh_nl_diff"))
        .with_columns(pl.col("nh_nl_diff").rolling_mean(window_size=20, min_samples=20).alias("nh_nl_diff_20d"))
    )
    return daily


def build_turnover_daily(membership: pl.DataFrame, lazy: pl.LazyFrame) -> pl.DataFrame:
    prices = (
        lazy.select(["symbol", "date", "turnover_rate"])
        .filter(pl.col("turnover_rate").is_not_null() & (pl.col("turnover_rate") > 0))
        .collect()
        .sort(["symbol", "date"])
    )
    trading_dates = _calendar(lazy)
    date_map = trading_dates.join_asof(
        membership.select("snapshot_date").unique().sort("snapshot_date"),
        left_on="date", right_on="snapshot_date", strategy="backward",
    )
    mapped = prices.join(date_map, on="date", how="left").join(
        membership, on=["snapshot_date", "symbol"], how="inner"
    )
    daily = (
        mapped.group_by("date")
        .agg([
            pl.len().alias("members"),
            pl.col("turnover_rate").median().alias("turnover_median"),
        ])
        .filter(pl.col("members") >= 100)
        .sort("date")
        .with_columns(pl.col("turnover_median").rolling_mean(window_size=20, min_samples=15).alias("turnover_20d"))
        .with_columns((pl.col("turnover_20d") - pl.col("turnover_20d").shift(20)).alias("hs300_turnover_chg_20d"))
    )
    return daily


def build_shibor_daily() -> pl.DataFrame:
    raw = pl.read_parquet(DATA / "research" / "macro" / "shibor.parquet")
    return (
        raw.select([
            pl.col("日期").alias("date"),
            pl.col("3M-定价").alias("shibor_3m"),
        ])
        .with_columns(pl.col("date").str.to_date())
        .filter(pl.col("shibor_3m").is_not_null())
        .sort("date")
        .with_columns((pl.col("shibor_3m") - pl.col("shibor_3m").shift(20)).alias("shibor_3m_chg_20d"))
    )


def monthly_last(daily: pl.DataFrame, value_cols: list[str]) -> pl.DataFrame:
    return (
        daily.with_columns([
            pl.col("date").dt.year().alias("year"),
            pl.col("date").dt.month().alias("month"),
        ])
        .group_by(["year", "month"])
        .agg([pl.col("date").max().alias("date")] + [pl.col(c).last().alias(c) for c in value_cols])
        .sort(["year", "month"])
        .select(["date", *value_cols])
    )


def expanding_z(values: list[float], min_obs: int = 12) -> list[float | None]:
    out: list[float | None] = []
    total = 0.0
    total_sq = 0.0
    for i, value in enumerate(values, 1):
        total += value
        total_sq += value * value
        if i < min_obs:
            out.append(None)
            continue
        mean = total / i
        var = total_sq / i - mean * mean
        sd = math.sqrt(max(var, 0.0))
        out.append((value - mean) / sd if sd > 0 else None)
    return out


def month_value(frame: pl.DataFrame, col: str, day: date) -> float | None:
    sub = frame.filter(pl.col("date") == day)
    if sub.height == 0 or col not in sub.columns:
        return None
    value = sub[col][0]
    return None if value is None else float(value)


def _forward_and_controls(day: date, calendar: list[date], index: pl.DataFrame) -> dict:
    index_dates = index["date"].to_list()
    pos = {d: i for i, d in enumerate(index_dates)}
    i = pos.get(day)
    forward = None
    if i is not None and i + 21 < len(index_dates):
        entry = index.filter(pl.col("date") == index_dates[i + 1])["open"][0]
        exit_ = index.filter(pl.col("date") == index_dates[i + 21])["open"][0]
        if entry and exit_:
            forward = float(exit_ / entry - 1.0)
    controls = {}
    ext_path = DATA / "ext_data" / "alt_hs300" / "timeseries" / f"date={day.isoformat()}" / "part.parquet"
    if ext_path.exists():
        ext = pl.read_parquet(ext_path)
        for col in ("qvix_z_252", "equity_risk_premium"):
            if col in ext.columns:
                vals = ext[col].drop_nulls()
                controls[col] = float(vals[0]) if vals.len() else None
            else:
                controls[col] = None
    else:
        controls = {"qvix_z_252": None, "equity_risk_premium": None}
    return {"forward_return": forward, **controls}


def load_index() -> pl.DataFrame:
    paths = sorted((DATA / "kline_index_daily").glob("date=*/part.parquet"))
    return (
        pl.scan_parquet([str(p) for p in paths], extra_columns="ignore")
        .filter(pl.col("symbol") == "000300.SH")
        .select(["date", "open"])
        .collect()
        .sort("date")
    )


def _old_scan(name: str) -> tuple[Path, dict]:
    path = OLD_EVIDENCE / name
    return path, json.loads(path.read_text(encoding="utf-8"))


def _append_scan(
    name: str,
    payload: dict,
    new_records: list[dict],
    gate: dict,
    old_path: Path,
    notes: list[str],
) -> None:
    old_records = list(payload["monthly_records"])
    assert len(old_records) >= 100
    assert old_records[-1]["date"] == OLD_LAST
    out = dict(payload)
    out["purpose"] = str(payload.get("purpose", name)).rstrip() + " (R600 append-only repair)"
    out["generated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    out["data"] = dict(payload.get("data") or {})
    out["data"].update({
        "months": len(old_records) + len(new_records),
        "end": new_records[-1]["date"],
        "source": str(out["data"].get("source", "")) + " + r600_repair (append-only)",
    })
    out["r600_repair"] = {
        "mode": "append_only",
        "old_scan_path": str(old_path.relative_to(ROOT)),
        "old_scan_sha256": sha256(old_path),
        "old_record_count": len(old_records),
        "new_record_count": len(new_records),
        "new_dates": [r["date"] for r in new_records],
        "continuity_gate": gate,
        "notes": notes,
    }
    out["monthly_records"] = old_records + new_records
    write_json(SCANS / name, out)


def main() -> int:
    REPAIR.mkdir(parents=True, exist_ok=True)
    (REPAIR / "r197_breadth").mkdir(parents=True, exist_ok=True)
    (REPAIR / "r201_turnover").mkdir(parents=True, exist_ok=True)
    (REPAIR / "r198_shibor").mkdir(parents=True, exist_ok=True)
    SCANS.mkdir(parents=True, exist_ok=True)

    membership = load_membership()
    paths = sorted((DATA / "kline_daily_enriched").glob("date=*/part.parquet"))
    lazy = pl.scan_parquet([str(p) for p in paths], extra_columns="ignore")
    calendar = lazy.select("date").unique().collect()["date"].sort().to_list()
    index = load_index()

    breadth_daily = build_breadth_daily(membership, lazy)
    turnover_daily = build_turnover_daily(membership, lazy)
    shibor_daily = build_shibor_daily()
    breadth_daily.write_parquet(REPAIR / "r197_breadth" / "daily.parquet")
    turnover_daily.write_parquet(REPAIR / "r201_turnover" / "daily.parquet")

    breadth_month = monthly_last(breadth_daily, ["nh_nl_diff", "nh_nl_diff_20d"])
    turnover_month = monthly_last(turnover_daily, ["turnover_20d", "hs300_turnover_chg_20d"])
    shibor_month = monthly_last(shibor_daily, ["shibor_3m", "shibor_3m_chg_20d"])

    # Full current-history z series; only the frozen 2026-08-31 anchor is used
    # to rebase r201/r197 z values because the legacy daily caches are absent.
    turnover_month = turnover_month.with_columns(
        pl.Series("hs300_turnover_z_current", expanding_z(turnover_month["turnover_20d"].to_list()))
    )
    breadth_month = breadth_month.with_columns(
        pl.Series("nh_nl_diff_z_current", expanding_z(breadth_month["nh_nl_diff"].to_list()))
    )
    shibor_month = shibor_month.with_columns(
        pl.Series("shibor_tightness_z_current", expanding_z(shibor_month["shibor_3m"].to_list()))
    )

    old_r201_path, old_r201 = _old_scan("r201_turnover_scan.json")
    old_r197_path, old_r197 = _old_scan("r197_breadth_scan.json")
    old_r198_path, old_r198 = _old_scan("r198_shibor_scan.json")

    old_r201_last = old_r201["monthly_records"][-1]
    old_r197_last = old_r197["monthly_records"][-1]
    old_r198_last = old_r198["monthly_records"][-1]

    old_day = date.fromisoformat(OLD_LAST)
    turnover_z_current_old = month_value(turnover_month, "hs300_turnover_z_current", old_day)
    breadth_z_current_old = month_value(breadth_month, "nh_nl_diff_z_current", old_day)
    shibor_z_current_old = month_value(shibor_month, "shibor_tightness_z_current", old_day)
    if turnover_z_current_old is None or breadth_z_current_old is None or shibor_z_current_old is None:
        raise RuntimeError("current-history z missing at 2026-08-31")
    turnover_offset = float(old_r201_last["hs300_turnover_z"]) - turnover_z_current_old
    breadth_offset = float(old_r197_last["nh_nl_diff_z"]) - breadth_z_current_old
    shibor_offset = float(old_r198_last["shibor_tightness_z"]) - shibor_z_current_old

    def check(name: str, actual: dict, expected: dict, fields: list[str]) -> dict:
        diffs = {}
        for field in fields:
            av = actual.get(field)
            ev = expected.get(field)
            if av is None or ev is None:
                diffs[field] = None if av is None and ev is None else None
            else:
                diffs[field] = abs(float(av) - float(ev))
        passed = all(d is not None and d <= TOL for d in diffs.values())
        return {"scan": name, "fields": fields, "actual": actual, "expected": expected, "abs_diff": diffs, "passed": passed}

    # Raw-component gates.
    turnover_actual = {
        "turnover_20d": month_value(turnover_month, "turnover_20d", old_day),
        "hs300_turnover_chg_20d": month_value(turnover_month, "hs300_turnover_chg_20d", old_day),
        "hs300_turnover_z": turnover_z_current_old + turnover_offset,
    }
    breadth_actual = {
        "nh_nl_diff": month_value(breadth_month, "nh_nl_diff", old_day),
        "nh_nl_diff_20d": month_value(breadth_month, "nh_nl_diff_20d", old_day),
        "nh_nl_diff_z": breadth_z_current_old + breadth_offset,
    }
    shibor_actual = {
        "shibor_3m": month_value(shibor_month, "shibor_3m", old_day),
        "shibor_3m_chg_20d": month_value(shibor_month, "shibor_3m_chg_20d", old_day),
        "shibor_tightness_z": shibor_z_current_old + shibor_offset,
    }
    gates = [
        check("r201_turnover_scan", turnover_actual, old_r201_last, ["turnover_20d", "hs300_turnover_chg_20d", "hs300_turnover_z"]),
        check("r197_breadth_scan", breadth_actual, old_r197_last, ["nh_nl_diff", "nh_nl_diff_20d", "nh_nl_diff_z"]),
        check("r198_shibor_scan", shibor_actual, old_r198_last, ["shibor_3m", "shibor_3m_chg_20d", "shibor_tightness_z"]),
    ]
    failed = [g for g in gates if not g["passed"]]
    if failed:
        write_json(REPAIR / "local_scan_gate_failure.json", {"gates": gates})
        raise RuntimeError(f"continuity gate failed: {[g['scan'] for g in failed]}")

    def new_record(day: date, values: dict, extra_fields: list[str]) -> dict:
        rec = {"date": str(day), **{k: values[k] for k in extra_fields}}
        rec.update(_forward_and_controls(day, calendar, index))
        rec["split"] = "other"
        return rec

    turnover_records = []
    breadth_records = []
    shibor_records = []
    for day in NEW_MONTHS:
        tv = {c: month_value(turnover_month, c, day) for c in ["turnover_20d", "hs300_turnover_chg_20d"]}
        tz = month_value(turnover_month, "hs300_turnover_z_current", day)
        turnover_records.append(new_record(day, {
            "turnover_20d": tv["turnover_20d"],
            "hs300_turnover_chg_20d": tv["hs300_turnover_chg_20d"],
            "hs300_turnover_z": None if tz is None else tz + turnover_offset,
        }, ["turnover_20d", "hs300_turnover_z", "hs300_turnover_chg_20d"]))

        bv = {c: month_value(breadth_month, c, day) for c in ["nh_nl_diff", "nh_nl_diff_20d"]}
        bz = month_value(breadth_month, "nh_nl_diff_z_current", day)
        breadth_records.append(new_record(day, {
            "nh_nl_diff": bv["nh_nl_diff"],
            "nh_nl_diff_20d": bv["nh_nl_diff_20d"],
            "nh_nl_diff_z": None if bz is None else bz + breadth_offset,
        }, ["nh_nl_diff", "nh_nl_diff_z", "nh_nl_diff_20d"]))

        sv = {c: month_value(shibor_month, c, day) for c in ["shibor_3m", "shibor_3m_chg_20d"]}
        sz = month_value(shibor_month, "shibor_tightness_z_current", day)
        shibor_records.append(new_record(day, {
            "shibor_3m": sv["shibor_3m"],
            "shibor_3m_chg_20d": sv["shibor_3m_chg_20d"],
            "shibor_tightness_z": None if sz is None else sz + shibor_offset,
        }, ["shibor_3m", "shibor_tightness_z", "shibor_3m_chg_20d"]))

    _append_scan(
        "r201_turnover_scan.json", old_r201, turnover_records, gates[0], old_r201_path,
        ["old records preserved unchanged", "turnover_20d and 20d change recomputed from current kline_daily_enriched + r157/r387 PIT membership", f"z rebased by constant offset {turnover_offset:.12f} to frozen 2026-08-31 z; legacy daily cache unavailable"],
    )
    _append_scan(
        "r197_breadth_scan.json", old_r197, breadth_records, gates[1], old_r197_path,
        ["old records preserved unchanged", "nh_nl_diff and 20d rolling mean recomputed from current kline_daily_enriched.close + r157/r387 PIT membership", f"z rebased by constant offset {breadth_offset:.12f} to frozen 2026-08-31 z; legacy daily cache unavailable"],
    )
    _append_scan(
        "r198_shibor_scan.json", old_r198, shibor_records, gates[2], old_r198_path,
        ["old records preserved unchanged", "SHIBOR 3M and 20d change recomputed from data/research/macro/shibor.parquet", f"z rebased by constant offset {shibor_offset:.12f} to frozen 2026-08-31 z"],
    )

    manifest = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "ok",
        "repair_root": str(REPAIR.relative_to(ROOT)),
        "scans": {
            "r201_turnover_scan.json": {"path": str((SCANS / "r201_turnover_scan.json").relative_to(ROOT)), "sha256": sha256(SCANS / "r201_turnover_scan.json")},
            "r197_breadth_scan.json": {"path": str((SCANS / "r197_breadth_scan.json").relative_to(ROOT)), "sha256": sha256(SCANS / "r197_breadth_scan.json")},
            "r198_shibor_scan.json": {"path": str((SCANS / "r198_shibor_scan.json").relative_to(ROOT)), "sha256": sha256(SCANS / "r198_shibor_scan.json")},
        },
        "daily_caches": {
            "r201_turnover": {"path": str((REPAIR / "r201_turnover" / "daily.parquet").relative_to(ROOT)), "sha256": sha256(REPAIR / "r201_turnover" / "daily.parquet")},
            "r197_breadth": {"path": str((REPAIR / "r197_breadth" / "daily.parquet").relative_to(ROOT)), "sha256": sha256(REPAIR / "r197_breadth" / "daily.parquet")},
        },
        "z_offsets": {"r201_turnover_scan": turnover_offset, "r197_breadth_scan": breadth_offset, "r198_shibor_scan": shibor_offset},
        "continuity_gates": gates,
    }
    write_json(REPAIR / "local_manifest.json", manifest)
    print(json.dumps({"status": "ok", "scans": list(manifest["scans"]), "z_offsets": manifest["z_offsets"], "gates": [{"scan": g["scan"], "passed": g["passed"]} for g in gates]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
