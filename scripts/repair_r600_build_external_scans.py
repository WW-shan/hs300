#!/usr/bin/env python3
"""R600 append-only scans for externally refreshed macro caches.

Currently handles margin maintenance ratio.  AH premium is attempted only when
the r600_repair/r194_ah inputs exist; otherwise it is recorded as blocked.
"""
from __future__ import annotations

import importlib.util
import json
import math
from datetime import date, datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
LOCAL_SCRIPT = ROOT / "scripts" / "repair_r600_build_local_scans.py"


def _load_local():
    spec = importlib.util.spec_from_file_location("r600_local", LOCAL_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


LOCAL = _load_local()


def build_margin_scan() -> dict:
    cache = LOCAL.REPAIR / "r178_margin_account" / "margin_account.parquet"
    if not cache.exists():
        return {"status": "blocked", "reason": f"missing {cache}"}
    frame = (
        pl.read_parquet(cache)
        .sort("date")
        .filter(pl.col("maintenance_ratio").is_not_null())
        .with_columns((pl.col("maintenance_ratio") - pl.col("maintenance_ratio").shift(20)).alias("margin_safety_chg_20d"))
    )
    month = LOCAL.monthly_last(frame, ["maintenance_ratio", "margin_safety_chg_20d"])
    month = month.with_columns(
        pl.Series("margin_safety_z_current", LOCAL.expanding_z(month["maintenance_ratio"].to_list()))
    )
    old_path, old_payload = LOCAL._old_scan("r196_margin_safety_scan.json")
    old_last = old_payload["monthly_records"][-1]
    old_day = date.fromisoformat(LOCAL.OLD_LAST)
    actual = {
        "maintenance_ratio": LOCAL.month_value(month, "maintenance_ratio", old_day),
        "margin_safety_chg_20d": LOCAL.month_value(month, "margin_safety_chg_20d", old_day),
        "margin_safety_z": LOCAL.month_value(month, "margin_safety_z_current", old_day),
    }
    diffs = {k: None if actual[k] is None or old_last.get(k) is None else abs(float(actual[k]) - float(old_last[k])) for k in actual}
    passed = all(v is not None and v <= LOCAL.TOL for v in diffs.values())
    if not passed:
        return {"status": "gate_failed", "actual": actual, "expected": old_last, "abs_diff": diffs}
    z_offset = float(old_last["margin_safety_z"]) - float(actual["margin_safety_z"])
    index = LOCAL.load_index()
    calendar = pl.scan_parquet(
        [str(p) for p in sorted((LOCAL.DATA / "kline_daily_enriched").glob("date=*/part.parquet"))],
        extra_columns="ignore",
    ).select("date").unique().collect()["date"].sort().to_list()
    records = []
    for day in LOCAL.NEW_MONTHS:
        rec = {
            "date": str(day),
            "maintenance_ratio": LOCAL.month_value(month, "maintenance_ratio", day),
            "margin_safety_chg_20d": LOCAL.month_value(month, "margin_safety_chg_20d", day),
            "margin_safety_z": None,
        }
        z = LOCAL.month_value(month, "margin_safety_z_current", day)
        rec["margin_safety_z"] = None if z is None else z + z_offset
        rec.update(LOCAL._forward_and_controls(day, calendar, index))
        rec["split"] = "other"
        records.append(rec)
    gate = {
        "scan": "r196_margin_safety_scan",
        "fields": ["maintenance_ratio", "margin_safety_chg_20d", "margin_safety_z"],
        "actual": actual,
        "expected": old_last,
        "abs_diff": diffs,
        "z_offset": z_offset,
        "passed": passed,
    }
    LOCAL._append_scan(
        "r196_margin_safety_scan.json",
        old_payload,
        records,
        gate,
        old_path,
        [
            "old records preserved unchanged",
            "maintenance_ratio and 20d change fetched from AkShare stock_margin_account_info",
            "2026-08-31 anchor matched exactly",
        ],
    )
    return {
        "status": "ok",
        "cache": str(cache.relative_to(LOCAL.ROOT)),
        "scan": str((LOCAL.SCANS / "r196_margin_safety_scan.json").relative_to(LOCAL.ROOT)),
        "scan_sha256": LOCAL.sha256(LOCAL.SCANS / "r196_margin_safety_scan.json"),
        "gate": gate,
        "new_records": records,
    }


def build_ah_scan() -> dict:
    ah_dir = LOCAL.REPAIR / "r194_ah"
    pairs = ah_dir / "pairs.json"
    h_history = ah_dir / "h_history.parquet"
    fx = ah_dir / "hkd_cny.parquet"
    if not (pairs.exists() and h_history.exists() and fx.exists()):
        return {
            "status": "blocked",
            "reason": "r194_ah inputs missing",
            "missing": [str(p.relative_to(LOCAL.ROOT)) for p in (pairs, h_history, fx) if not p.exists()],
        }
    # AH scan generation is intentionally left to repair_r600_fetch_ah.py until
    # the pair universe and H histories have passed their own gates.
    return {"status": "deferred", "reason": "AH scan builder not invoked by this script"}


def main() -> int:
    LOCAL.REPAIR.mkdir(parents=True, exist_ok=True)
    LOCAL.SCANS.mkdir(parents=True, exist_ok=True)
    margin = build_margin_scan()
    ah = build_ah_scan()
    status = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "margin": margin,
        "ah": ah,
    }
    LOCAL.write_json(LOCAL.REPAIR / "external_manifest.json", status)
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if margin.get("status") == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
