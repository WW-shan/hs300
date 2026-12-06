#!/usr/bin/env python3
"""R600 refresh HSI/HSCEI research caches from AkShare Sina data."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPAIR = DATA / "research" / "r600_repair"
OUT_DIR = REPAIR / "r195_hk"
STATUS = REPAIR / "fetch_hk_status.json"
OLD_DIR = DATA / "research" / "r195_hk"
SYMBOLS = ["HSI", "HSCEI"]


def _overlap_check(old: pl.DataFrame, new: pl.DataFrame) -> dict:
    if old.is_empty() or new.is_empty():
        return {"common_rows": 0, "max_abs_close_diff": None, "passed": False}
    common = (
        old.select(["date", "close"]).join(
            new.select(["date", "close"]), on="date", how="inner", suffix="_new"
        ).sort("date")
    )
    if common.height == 0:
        return {"common_rows": 0, "max_abs_close_diff": None, "passed": False}
    diff = (common["close"] - common["close_new"]).abs()
    return {
        "common_rows": common.height,
        "common_start": str(common["date"].min()),
        "common_end": str(common["date"].max()),
        "max_abs_close_diff": float(diff.max()),
        "mean_abs_close_diff": float(diff.mean()),
        "passed": bool(diff.max() <= 1e-6),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    import akshare as ak

    results = {}
    failed = []
    for symbol in SYMBOLS:
        try:
            raw = ak.stock_hk_index_daily_sina(symbol=symbol)
            frame = (
                pl.from_pandas(raw)
                .select([pl.col("date").cast(pl.Date), pl.col("close").cast(pl.Float64)])
                .filter(pl.col("close").is_not_null())
                .unique(subset=["date"], keep="last")
                .sort("date")
            )
            frame.write_parquet(OUT_DIR / f"{symbol}.parquet")
            old_path = OLD_DIR / f"{symbol}.parquet"
            old = pl.read_parquet(old_path) if old_path.exists() else pl.DataFrame()
            overlap = _overlap_check(old, frame)
            post = frame.filter(pl.col("date") > date(2026, 11, 4)).select("close")
            tail_unique = int(post["close"].n_unique()) if post.height else 0
            result = {
                "status": "ok",
                "rows": frame.height,
                "start": str(frame["date"].min()) if frame.height else None,
                "end": str(frame["date"].max()) if frame.height else None,
                "overlap": overlap,
                "post_2026_11_04_rows": post.height,
                "post_2026_11_04_unique_closes": tail_unique,
                "covers_2026_12_02": bool(frame.height and frame["date"].max() >= date(2026, 12, 2)),
                "pass": bool(overlap["passed"] and frame.height and frame["date"].max() >= date(2026, 12, 2) and tail_unique > 1),
            }
            results[symbol] = result
            if not result["pass"]:
                failed.append(symbol)
        except Exception as exc:  # noqa: BLE001
            results[symbol] = {"status": "error", "error": f"{type(exc).__name__}: {exc}"}
            failed.append(symbol)
    status = {
        "status": "ok" if not failed else "failed",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": "akshare.stock_hk_index_daily_sina",
        "results": results,
        "failed": failed,
    }
    STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
