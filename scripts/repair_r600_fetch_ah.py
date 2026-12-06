#!/usr/bin/env python3
"""R600 AH premium external fetch, fail-closed when the pair endpoint is unavailable.

This script intentionally does not substitute a name-matched or hand-built pair
universe.  Without the official ``stock_zh_ah_spot_em`` pair list, the old AH
scan is retained unchanged in v5 and the repair is reported as blocked.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPAIR = DATA / "research" / "r600_repair"
OUT_DIR = REPAIR / "r194_ah"
STATUS = REPAIR / "fetch_ah_status.json"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    import akshare as ak

    try:
        spot = ak.stock_zh_ah_spot_em()
    except Exception as exc:  # noqa: BLE001
        status = {
            "status": "blocked",
            "stage": "stock_zh_ah_spot_em",
            "error": f"{type(exc).__name__}: {exc}",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "fallback_used": False,
        }
        STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    required = {"A股代码", "H股代码", "名称"}
    if not required <= set(spot.columns):
        status = {
            "status": "blocked",
            "stage": "stock_zh_ah_spot_em_schema",
            "columns": list(spot.columns),
            "error": f"missing columns: {sorted(required - set(spot.columns))}",
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "fallback_used": False,
        }
        STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return 0

    membership = (
        pl.concat([
            pl.read_parquet(DATA / "research" / "r157_membership" / "monthly_snapshots.parquet"),
            pl.read_parquet(DATA / "research" / "r387_membership" / "daily_snapshots.parquet"),
        ], how="diagonal_relaxed")
        .select(["symbol"])
        .unique()
        .to_series()
        .to_list()
    )
    ever = set(membership)

    def _to_symbol(code: str) -> str:
        code = str(code).zfill(6)
        return code + (".SH" if code.startswith(("6", "9")) else ".SZ")

    pairs = []
    for row in spot.iter_rows(named=True):
        symbol = _to_symbol(row["A股代码"])
        if symbol in ever:
            pairs.append({
                "a_symbol": symbol,
                "a_code": str(row["A股代码"]).zfill(6),
                "h_code": str(row["H股代码"]).zfill(5),
                "name": row["名称"],
            })
    (OUT_DIR / "pairs.json").write_text(json.dumps(pairs, ensure_ascii=False, indent=2), encoding="utf-8")

    # Small-sample interface check before the full per-pair loop.
    sample_errors = []
    for pair in pairs[:3]:
        try:
            raw = ak.stock_zh_ah_daily(symbol=pair["h_code"], start_year="2026", end_year="2027")
            frame = pl.from_pandas(raw)
            if frame.is_empty() or "日期" not in frame.columns:
                raise RuntimeError(f"unexpected sample columns={frame.columns}")
            sample_errors.append({"h_code": pair["h_code"], "rows": frame.height, "last": str(frame["日期"].max())})
        except Exception as exc:  # noqa: BLE001
            sample_errors.append({"h_code": pair["h_code"], "error": f"{type(exc).__name__}: {exc}"})
    status = {
        "status": "sample_ok" if all("error" not in item for item in sample_errors) else "blocked",
        "stage": "stock_zh_ah_daily_sample",
        "spot_rows": spot.height,
        "pair_count": len(pairs),
        "sample_errors": sample_errors,
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "fallback_used": False,
    }
    STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if status["status"] == "sample_ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
