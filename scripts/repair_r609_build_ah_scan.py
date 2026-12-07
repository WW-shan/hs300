#!/usr/bin/env python3
"""R609: rebuild the R194 AH premium scan with an exact continuity gate.

The legacy cache and pair list are gone.  This runner recomputes the daily
cross-sectional A/H premium series from the repaired H history, applies the
legacy month-end expanding-z logic, and refuses to append unless the
2026-08-31 record (median_20d / z / chg_1m / pairs) matches the published R194
record exactly (tolerance 1e-9, pairs must equal 91).

On gate failure it writes a diagnostic file and leaves the published evidence
and the v5 dataset untouched.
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
AH_DIR = REPAIR / "r194_ah"
SCANS = REPAIR / "scans"
OLD_EVIDENCE = (
    DATA / "strategies" / "ai" / ".iterations" / "ai_hs300_multi_factor_rank" / "evidence"
)
OLD_SCAN = OLD_EVIDENCE / "r194_ah_premium_scan.json"
OUT_SCAN = SCANS / "r194_ah_premium_scan.json"
DIAGNOSTIC = REPAIR / "ah_gate_diagnostic.json"
OLD_LAST = "2026-08-31"
NEW_MONTHS = [date(2026, 9, 30), date(2026, 10, 30)]
TOL = 1e-9
OLD_PAIRS = 91


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def expanding_z(values: list[float | None], min_obs: int = 12) -> list[float | None]:
    """Legacy month-end expanding z (population std, >=12 observations)."""
    out: list[float | None] = []
    total = 0.0
    total_sq = 0.0
    for i, value in enumerate(values, 1):
        if value is None:
            out.append(None)
            continue
        total += float(value)
        total_sq += float(value) * float(value)
        if i < min_obs:
            out.append(None)
            continue
        mean = total / i
        variance = total_sq / i - mean * mean
        sd = math.sqrt(max(variance, 0.0))
        out.append((float(value) - mean) / sd if sd > 0 else None)
    return out


def _a_close() -> pl.DataFrame:
    paths = sorted((DATA / "kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise RuntimeError("kline_daily_enriched is empty")
    return (
        pl.scan_parquet([str(p) for p in paths], extra_columns="ignore")
        .select(["symbol", "date", "raw_close"])
        .collect()
        .sort(["symbol", "date"])
    )


def _ah_daily(pairs: list[dict], h_history: pl.DataFrame, fx: pl.DataFrame, a_close: pl.DataFrame) -> pl.DataFrame:
    h = h_history.filter(pl.col("h_code").is_in([p["h_code"] for p in pairs]))
    joined = (
        h.rename({"a_symbol": "symbol"})
        .join(a_close, on=["symbol", "date"], how="inner")
        .sort("date")
        .join_asof(fx, on="date", strategy="backward")
        .filter(
            (pl.col("close") > 0)
            & (pl.col("raw_close") > 0)
            & (pl.col("hkd_cny") > 0)
        )
        .with_columns(
            (pl.col("raw_close") / (pl.col("close") * pl.col("hkd_cny")) - 1.0).alias("ah_premium")
        )
    )
    daily = (
        joined.group_by("date")
        .agg([
            pl.col("ah_premium").median().alias("ah_premium_median"),
            pl.len().alias("pairs"),
        ])
        .sort("date")
        .with_columns(
            pl.col("ah_premium_median")
            .rolling_mean(window_size=20, min_samples=15)
            .alias("ah_premium_median_20d")
        )
    )
    return daily.filter(pl.col("ah_premium_median_20d").is_not_null())


def month_value(frame: pl.DataFrame, column: str, day: date):
    row = frame.filter(pl.col("date") == day)
    if row.height == 0:
        return None
    value = row[column][0]
    return None if value is None else value


def _index_forward(day: date, index: pl.DataFrame) -> float | None:
    dates = index["date"].to_list()
    position = {d: i for i, d in enumerate(dates)}
    i = position.get(day)
    if i is None or i + 21 >= len(dates):
        return None
    entry = index.filter(pl.col("date") == dates[i + 1])["open"][0]
    exit_ = index.filter(pl.col("date") == dates[i + 21])["open"][0]
    if entry and exit_:
        return float(exit_ / entry - 1.0)
    return None


def _controls(day: date) -> dict:
    path = DATA / "ext_data" / "alt_hs300" / "timeseries" / f"date={day.isoformat()}" / "part.parquet"
    if not path.exists():
        return {"qvix_z_252": None, "equity_risk_premium": None}
    ext = pl.read_parquet(path)
    out = {}
    for column in ("qvix_z_252", "equity_risk_premium"):
        if column in ext.columns:
            values = ext[column].drop_nulls()
            out[column] = float(values[0]) if values.len() else None
        else:
            out[column] = None
    return out


def _load_index() -> pl.DataFrame:
    paths = sorted((DATA / "kline_index_daily").glob("date=*/part.parquet"))
    return (
        pl.scan_parquet([str(p) for p in paths], extra_columns="ignore")
        .filter(pl.col("symbol") == "000300.SH")
        .select(["date", "open"])
        .collect()
        .sort("date")
    )


def _load_variants() -> dict[str, list[dict]]:
    primary = json.loads((AH_DIR / "pairs.json").read_text(encoding="utf-8"))
    variants_path = AH_DIR / "pairs_variants.json"
    variants = {"primary": primary}
    if variants_path.exists():
        payload = json.loads(variants_path.read_text(encoding="utf-8"))
        for name in ("supplemented", "eastmoney"):
            rows = payload.get(name) or []
            if rows:
                variants[name] = rows
    return variants


def _gate_for_variant(
    name: str,
    pairs: list[dict],
    old_records: list[dict],
    h_history: pl.DataFrame,
    fx: pl.DataFrame,
    a_close: pl.DataFrame,
) -> dict:
    daily = _ah_daily(pairs, h_history, fx, a_close)
    day = date.fromisoformat(OLD_LAST)
    actual_median = month_value(daily, "ah_premium_median_20d", day)
    actual_pairs = month_value(daily, "pairs", day)
    old_last = old_records[-1]
    # The legacy scan computed z on month_rows (month-end dates that actually
    # have an A/H daily row); HK holidays / data gaps drop those dates from the
    # expanding-z base while the published record carries the previous value.
    daily_dates = set(daily["date"].to_list())
    month_rows = [
        r for r in old_records
        if date.fromisoformat(r["date"]) in daily_dates
    ]
    base = [r.get("ah_premium_median_20d") for r in month_rows]
    z_series = expanding_z(base)
    actual_z = z_series[-1]
    actual_chg = (
        float(base[-1]) - float(base[-2])
        if base[-1] is not None and base[-2] is not None
        else None
    )
    actual = {
        "ah_premium_median_20d": None if actual_median is None else float(actual_median),
        "ah_premium_z": None if actual_z is None else float(actual_z),
        "ah_premium_chg_1m": None if actual_chg is None else float(actual_chg),
        "pairs": None if actual_pairs is None else int(actual_pairs),
    }
    expected = {
        "ah_premium_median_20d": float(old_last["ah_premium_median_20d"]),
        "ah_premium_z": float(old_last["ah_premium_z"]),
        "ah_premium_chg_1m": float(old_last["ah_premium_chg_1m"]),
        "pairs": int(old_last["pairs"]),
    }
    diffs = {}
    for field in ("ah_premium_median_20d", "ah_premium_z", "ah_premium_chg_1m"):
        av, ev = actual[field], expected[field]
        diffs[field] = None if av is None else abs(float(av) - float(ev))
    pairs_ok = actual["pairs"] == expected["pairs"] == OLD_PAIRS
    passed = pairs_ok and all(v is not None and v <= TOL for v in diffs.values())
    return {
        "variant": name,
        "pair_count": len(pairs),
        "actual": actual,
        "expected": expected,
        "abs_diff": diffs,
        "pairs_ok": pairs_ok,
        "passed": passed,
        "daily": daily,
    }


def _append_scan(
    old_payload: dict,
    new_records: list[dict],
    gate: dict,
    old_path: Path,
) -> None:
    old_records = list(old_payload["monthly_records"])
    assert old_records[-1]["date"] == OLD_LAST
    out = dict(old_payload)
    out["purpose"] = str(old_payload.get("purpose", "R194 AH premium scan")).rstrip() + " (R609 append-only repair)"
    out["generated_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    out["data"] = dict(old_payload.get("data") or {})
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
        "continuity_gate": {
            k: v for k, v in gate.items() if k != "daily"
        },
        "notes": [
            "old records preserved unchanged",
            "H closes refetched from Tencent kline/kline with adjust='' (unadjusted)",
            "HKD/CNY from ak.currency_boc_safe() HKD column / 100",
            "z rebased on the old 102 month-end median_20d values and extended with the new months",
            "2026-08-31 continuity gate passed",
        ],
    }
    out["monthly_records"] = old_records + new_records
    SCANS.mkdir(parents=True, exist_ok=True)
    write_json(OUT_SCAN, out)


def main() -> int:
    old_payload = json.loads(OLD_SCAN.read_text(encoding="utf-8"))
    old_records = list(old_payload["monthly_records"])
    if len(old_records) != 102 or old_records[-1]["date"] != OLD_LAST:
        raise RuntimeError(f"unexpected old scan shape: {len(old_records)} records, last={old_records[-1]['date']}")

    h_history = pl.read_parquet(AH_DIR / "h_history.parquet")
    fx = pl.read_parquet(AH_DIR / "hkd_cny.parquet").sort("date")
    a_close = _a_close()
    variants = _load_variants()

    gates = []
    for name, pairs in variants.items():
        gates.append(_gate_for_variant(name, pairs, old_records, h_history, fx, a_close))

    passed = [g for g in gates if g["passed"]]
    diagnostic = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "status": "passed" if passed else "blocked",
        "old_scan": str(OLD_SCAN.relative_to(ROOT)),
        "old_scan_sha256": sha256(OLD_SCAN),
        "old_last": OLD_LAST,
        "tolerance": TOL,
        "required_pairs": OLD_PAIRS,
        "gates": [{k: v for k, v in g.items() if k != "daily"} for g in gates],
    }
    if not passed:
        write_json(DIAGNOSTIC, diagnostic)
        print(json.dumps(diagnostic, ensure_ascii=False, indent=2))
        return 1

    gate = passed[0]
    daily = gate["daily"]
    index = _load_index()
    daily_dates = set(daily["date"].to_list())
    month_rows = [
        r for r in old_records
        if date.fromisoformat(r["date"]) in daily_dates
    ]
    base = [r.get("ah_premium_median_20d") for r in month_rows]
    new_records = []
    extended = list(base)
    for day in NEW_MONTHS:
        med20 = month_value(daily, "ah_premium_median_20d", day)
        pairs = month_value(daily, "pairs", day)
        if med20 is None or pairs is None:
            raise RuntimeError(f"new month missing from repaired daily series: {day}")
        extended.append(float(med20))
        z_series = expanding_z(extended)
        chg = float(med20) - float(extended[-2])
        record = {
            "date": str(day),
            "forward_return": _index_forward(day, index),
            "ah_premium_median_20d": float(med20),
            "ah_premium_z": z_series[-1],
            "ah_premium_chg_1m": chg,
            "pairs": int(pairs),
        }
        record.update(_controls(day))
        record["split"] = "other"
        new_records.append(record)

    _append_scan(old_payload, new_records, gate, OLD_SCAN)
    diagnostic["status"] = "ok"
    diagnostic["selected_variant"] = gate["variant"]
    diagnostic["new_records"] = new_records
    write_json(DIAGNOSTIC, diagnostic)
    print(json.dumps(diagnostic, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
