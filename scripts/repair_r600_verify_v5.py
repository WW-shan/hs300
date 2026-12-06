#!/usr/bin/env python3
"""R600 verify v5 dataset against v4 and required coverage."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
V4 = DATA / "ext_data" / "alt_hs300_v4_2026_12_04" / "timeseries"
V5 = DATA / "ext_data" / "alt_hs300_v5_2026_12_06" / "timeseries"
OUT = DATA / "research" / "r600_repair" / "v5_verification.json"
TAIL_FIELDS = [
    "ah_premium_chg_1m",
    "ah_premium_z",
    "hs300_turnover_z",
    "margin_safety_z",
    "nh_nl_diff_20d",
    "nh_nl_diff_z",
    "shibor_tightness_z",
    "hsi_rel_hs300_20d",
    "hs300_turnover_chg_20d",
    "margin_safety_chg_20d",
    "hsi_mom_20d",
    "hsciei_mom_20d",
    "shibor_3m",
    "shibor_3m_chg_20d",
    "hs300_turnover_z_ext2017",
    "hs300_turnover_chg_20d_ext2017",
]


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def tree_hash(root: Path) -> str:
    digest = hashlib.sha256()
    parts = sorted(root.glob("date=*/part.parquet"))
    for path in parts:
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def compare_before_cutoff() -> dict:
    p4 = sorted(p for p in V4.glob("date=*/part.parquet") if p.parent.name <= "date=2026-09-30")
    p5 = sorted(p for p in V5.glob("date=*/part.parquet") if p.parent.name <= "date=2026-09-30")
    if [p.parent.name for p in p4] != [p.parent.name for p in p5]:
        return {"status": "partition_set_mismatch", "v4": len(p4), "v5": len(p5)}
    columns = pl.read_parquet(p4[-1]).columns
    max_diff = {column: 0.0 for column in columns if column != "symbol"}
    null_mismatch = {column: 0 for column in columns if column != "symbol"}
    for a, b in zip(p4, p5):
        left = pl.read_parquet(a)
        right = pl.read_parquet(b)
        if left["symbol"].to_list() != right["symbol"].to_list():
            return {"status": "symbol_order_mismatch", "date": a.parent.name}
        for column in columns:
            if column == "symbol":
                continue
            x, y = left[column], right[column]
            if x.dtype == pl.String or y.dtype == pl.String:
                continue
            null_mismatch[column] += int((x.is_null() != y.is_null()).sum())
            mask = x.is_not_null() & y.is_not_null()
            if mask.any():
                diff = (x.filter(mask) - y.filter(mask)).abs().max()
                if diff is not None and float(diff) > max_diff[column]:
                    max_diff[column] = float(diff)
    failed = {
        "columns": [c for c, v in max_diff.items() if v > 1e-9],
        "null_columns": [c for c, v in null_mismatch.items() if v != 0],
    }
    return {
        "status": "ok" if not failed["columns"] and not failed["null_columns"] else "failed",
        "cutoff": "2026-09-30",
        "partitions": len(p4),
        "max_abs_diff_nonzero": {c: v for c, v in max_diff.items() if v > 1e-9},
        "null_mismatch_nonzero": {c: v for c, v in null_mismatch.items() if v != 0},
    }


def tail_status() -> dict:
    parts = sorted(
        p for p in V5.glob("date=*/part.parquet")
        if "2026-10-19" <= p.parent.name[5:] <= "2026-12-02"
    )
    out = {}
    for field in TAIL_FIELDS:
        values = []
        null_days = 0
        for path in parts:
            series = pl.read_parquet(path, columns=[field])[field].drop_nulls()
            if series.len() == 0:
                null_days += 1
            else:
                values.append(float(series[0]))
        uniq = len({round(v, 12) for v in values})
        last10_unique = len({round(v, 12) for v in values[-10:]})
        if null_days:
            status = "blocked"
        elif uniq <= 1:
            status = "stale_constant"
        else:
            status = "repaired"
        out[field] = {
            "status": status,
            "days": len(parts),
            "nonnull_days": len(values),
            "null_days": null_days,
            "unique_values": uniq,
            "last10_unique_values": last10_unique,
            "first": values[0] if values else None,
            "last": values[-1] if values else None,
        }
    return out


def main() -> int:
    parts = sorted(V5.glob("date=*/part.parquet"))
    rows = [pl.read_parquet(p, columns=["symbol"]).height for p in parts]
    result = {
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "config_id": "alt_hs300_v5_2026_12_06",
        "timeseries": str(V5.relative_to(ROOT)),
        "partition_count": len(parts),
        "first_date": parts[0].parent.name[5:] if parts else None,
        "last_date": parts[-1].parent.name[5:] if parts else None,
        "columns": len(pl.read_parquet(parts[-1]).columns) if parts else None,
        "row_min": min(rows) if rows else None,
        "row_max": max(rows) if rows else None,
        "last_rows": rows[-1] if rows else None,
        "has_2026_10_15": (V5 / "date=2026-10-15").exists(),
        "tree_sha256": tree_hash(V5),
        "overlap_before_cutoff": compare_before_cutoff(),
        "tail_window_2026_10_19_2026_12_02": tail_status(),
    }
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False, indent=2)[:7000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
