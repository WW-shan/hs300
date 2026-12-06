#!/usr/bin/env python3
"""R600 fetch margin maintenance-ratio cache from AkShare (research cache only)."""
from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPAIR = DATA / "research" / "r600_repair"
OUT_DIR = REPAIR / "r178_margin_account"
OUT = OUT_DIR / "margin_account.parquet"
STATUS = REPAIR / "fetch_margin_status.json"


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    import akshare as ak

    raw = ak.stock_margin_account_info()
    rename = {
        "日期": "date",
        "融资余额": "margin_balance",
        "融券余额": "short_balance",
        "融资买入额": "margin_buy",
        "融券卖出额": "short_sell",
        "参与交易的投资者数量": "active_participants",
        "有融资融券负债的投资者数量": "leveraged_investors",
        "担保物总价值": "collateral_value",
        "平均维持担保比例": "maintenance_ratio",
    }
    renamed = pl.from_pandas(raw).rename(rename)
    frame = (
        renamed.select([c for c in rename.values() if c in renamed.columns])
        .with_columns(pl.col("date").cast(pl.Date))
        .sort("date")
    )
    frame.write_parquet(OUT)
    ratios = frame.filter(pl.col("maintenance_ratio").is_not_null()) if "maintenance_ratio" in frame.columns else pl.DataFrame()
    anchor = frame.filter(pl.col("date") == date(2026, 8, 31))
    anchor_value = float(anchor["maintenance_ratio"][0]) if anchor.height and "maintenance_ratio" in anchor.columns else None
    tail = frame.filter(pl.col("date").is_in([date(2026, 9, 30), date(2026, 10, 30), date(2026, 12, 2)]))
    status = {
        "status": "ok",
        "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "source": "akshare.stock_margin_account_info",
        "rows": frame.height,
        "start": str(frame["date"].min()) if frame.height else None,
        "end": str(frame["date"].max()) if frame.height else None,
        "maintenance_ratio_non_null": ratios.height,
        "anchor_2026_08_31": anchor_value,
        "anchor_expected": 282.218,
        "anchor_pass": anchor_value is not None and abs(anchor_value - 282.218) <= 1e-9,
        "tail": [dict(r) for r in tail.iter_rows(named=True)],
    }
    STATUS.write_text(json.dumps(status, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print(json.dumps(status, ensure_ascii=False, indent=2, default=str))
    return 0 if status["anchor_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
