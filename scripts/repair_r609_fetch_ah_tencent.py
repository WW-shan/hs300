#!/usr/bin/env python3
"""R609: refetch A/H pair H-share history from Tencent (unadjusted).

The legacy R194 cache ``data/research/r194_ah`` is gone.  This runner rebuilds
the H-share side from the same Tencent endpoint that ``ak.stock_zh_ah_daily``
used with ``adjust=""``:

    http://web.ifzq.gtimg.cn/appstock/app/kline/kline
    ?_var=kline_day{year}&param=hk{code},day,{year}-01-01,{year}-12-31,640,

It also fetches the BOC HKD/CNY central parity used by the legacy scan and
writes a fetch status with every failed pair.  The build step applies the
2026-08-31 continuity gate; this runner never modifies published evidence.
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime
from pathlib import Path

import akshare as ak
import polars as pl
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
REPAIR = DATA / "research" / "r600_repair"
OUT_DIR = REPAIR / "r194_ah"
START_YEAR = 2018
END_YEAR = 2026
REQUEST_SLEEP = 0.2
MAX_ATTEMPTS = 5
KLINE_URL = "http://web.ifzq.gtimg.cn/appstock/app/kline/kline"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Referer": "http://gu.qq.com/hk01033/gp",
}


def _http_json(url: str, params: dict, attempts: int = MAX_ATTEMPTS) -> dict:
    last: Exception | None = None
    for attempt in range(attempts):
        try:
            response = requests.get(url, params=params, headers=HEADERS, timeout=30)
            response.raise_for_status()
            text = response.text
            return json.loads(text[text.find("{") : text.rfind("}") + 1])
        except Exception as exc:  # noqa: BLE001
            last = exc
            time.sleep(min(1.0 * (attempt + 1), 5.0))
    raise RuntimeError(f"request failed after {attempts} attempts: {type(last).__name__}: {last}")


def _membership_pairs() -> tuple[list[dict], dict]:
    """Build exact-name A/H pairs from HS300 ever-member snapshots.

    The legacy probe matched the Tencent A/H list against HS300 ever members by
    name.  We use r387 (2020-12-31..) plus r78 as the primary universe, and
    record the r157 (2018-2020) supplement plus the Eastmoney A-code mapping as
    diagnostics.  The build step gates whichever universe is supplied.
    """
    ah = ak.stock_zh_ah_name()
    ah = pl.from_pandas(ah).with_columns(pl.col("代码").cast(pl.String).str.zfill(5))
    name_to_h: dict[str, list[str]] = {}
    for row in ah.iter_rows(named=True):
        name_to_h.setdefault(str(row["名称"]), []).append(str(row["代码"]))

    def load_members(path: Path) -> pl.DataFrame:
        return pl.read_parquet(path).select([
            pl.col("query_date").cast(pl.Date).alias("snapshot_date"),
            pl.col("symbol").cast(pl.String),
            pl.col("name").cast(pl.String),
        ])

    r387 = load_members(DATA / "research" / "r387_membership" / "daily_snapshots.parquet")
    r78 = load_members(DATA / "research" / "r78_daily_membership" / "daily_snapshots.parquet")
    r157 = load_members(DATA / "research" / "r157_membership" / "monthly_snapshots.parquet")

    def exact_pairs(members: pl.DataFrame) -> list[dict]:
        pairs: dict[tuple[str, str], dict] = {}
        for row in members.select(["symbol", "name"]).unique().iter_rows(named=True):
            for h_code in name_to_h.get(str(row["name"]), []):
                pairs[(str(row["symbol"]), h_code)] = {
                    "a_symbol": str(row["symbol"]),
                    "h_code": h_code,
                    "name": str(row["name"]),
                }
        return sorted(pairs.values(), key=lambda p: (p["a_symbol"], p["h_code"]))

    primary = exact_pairs(pl.concat([r387, r78], how="diagonal_relaxed"))
    supplemented = exact_pairs(pl.concat([r387, r78, r157], how="diagonal_relaxed"))

    # Eastmoney A-code mapping is the broadest diagnostic universe.  The
    # endpoint is only reachable when the system proxy cooperates, so failures
    # are recorded and do not abort the primary Tencent-name universe.
    eastmoney: list[dict] = []
    eastmoney_error = None
    try:
        url = "https://push2.eastmoney.com/api/qt/clist/get"
        base = {
            "np": "1", "fltt": "1", "invt": "2", "fs": "b:DLMK0101",
            "fields": "f193,f191,f192,f12,f13,f14,f1,f2,f4,f3,f152,f186,f190,f187,f189,f188",
            "fid": "f12", "pz": "100", "po": "1", "dect": "1", "wbp2u": "|0|0|0|web",
        }
        ever = set(r387["symbol"].to_list()) | set(r78["symbol"].to_list())
        seen: dict[str, dict] = {}
        for page in range(1, 5):
            params = dict(base, pn=str(page))
            payload = _http_json(url, params)
            diff = (payload.get("data") or {}).get("diff") or []
            for row in diff:
                a_code = str(int(row["f191"])).zfill(6)
                a_symbol = a_code + (".SH" if a_code.startswith(("6", "9")) else ".SZ")
                h_code = str(row["f12"]).zfill(5)
                if a_symbol in ever:
                    seen[h_code] = {
                        "a_symbol": a_symbol,
                        "h_code": h_code,
                        "name": str(row["f193"]),
                    }
            if len(diff) < 100:
                break
        eastmoney = sorted(seen.values(), key=lambda p: (p["a_symbol"], p["h_code"]))
    except Exception as exc:  # noqa: BLE001
        eastmoney_error = f"{type(exc).__name__}: {exc}"

    diagnostics = {
        "tencent_ah_rows": ah.height,
        "r387_ever_symbols": r387["symbol"].n_unique(),
        "r78_ever_symbols": r78["symbol"].n_unique(),
        "r157_ever_symbols": r157["symbol"].n_unique(),
        "primary_pair_count": len(primary),
        "supplemented_pair_count": len(supplemented),
        "eastmoney_pair_count": len(eastmoney),
        "eastmoney_error": eastmoney_error,
        "primary": primary,
        "supplemented": supplemented,
        "eastmoney": eastmoney,
    }
    return primary, diagnostics


def _fetch_h_year(h_code: str, year: int) -> list[dict]:
    payload = _http_json(
        KLINE_URL,
        {
            "_var": f"kline_day{year}",
            "param": f"hk{h_code},day,{year}-01-01,{year}-12-31,640,",
            "r": "0.1",
        },
    )
    data = payload.get("data") or {}
    node = data.get(f"hk{h_code}") if isinstance(data, dict) else None
    rows = (node.get("day") if isinstance(node, dict) else None) or []
    return [
        {"date": row[0], "close": float(row[2])}
        for row in rows
        if len(row) >= 3 and row[2] not in (None, "")
    ]


def _fetch_hkd_cny() -> pl.DataFrame:
    raw = ak.currency_boc_safe()
    frame = (
        pl.from_pandas(raw[["日期", "港元"]])
        .rename({"日期": "date", "港元": "hkd_cny_100"})
        .with_columns(pl.col("date").cast(pl.Date))
        .filter(pl.col("hkd_cny_100").is_not_null())
        .with_columns((pl.col("hkd_cny_100") / 100.0).alias("hkd_cny"))
        .select(["date", "hkd_cny_100", "hkd_cny"])
        .sort("date")
    )
    return frame


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    generated_at = datetime.now().astimezone().isoformat(timespec="seconds")
    pairs, diagnostics = _membership_pairs()
    (OUT_DIR / "pairs.json").write_text(
        json.dumps(pairs, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT_DIR / "pairs_variants.json").write_text(
        json.dumps(diagnostics, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    # Fetch the union of all three diagnostic universes so the gate can test
    # each one against the same H history.
    union: dict[str, dict] = {}
    for p in diagnostics["supplemented"] + diagnostics["eastmoney"]:
        union.setdefault(p["h_code"], p)
    # Ensure every primary pair is present even if the Eastmoney call failed.
    for p in pairs:
        union.setdefault(p["h_code"], p)

    rows: list[dict] = []
    failures: list[dict] = []
    for index, h_code in enumerate(sorted(union), 1):
        got_any = False
        for year in range(START_YEAR, END_YEAR + 1):
            try:
                year_rows = _fetch_h_year(h_code, year)
            except Exception as exc:  # noqa: BLE001
                failures.append({
                    "h_code": h_code,
                    "year": year,
                    "error": f"{type(exc).__name__}: {exc}",
                })
                time.sleep(REQUEST_SLEEP)
                continue
            if year_rows:
                got_any = True
                a_symbol = union[h_code]["a_symbol"]
                rows.extend(
                    {"a_symbol": a_symbol, "h_code": h_code, "date": r["date"], "close": r["close"]}
                    for r in year_rows
                )
            time.sleep(REQUEST_SLEEP)
        if not got_any:
            failures.append({"h_code": h_code, "year": None, "error": "no rows in 2018-2026"})
        if index % 10 == 0:
            print(f"[{index}/{len(union)}] h_codes fetched, failures={len(failures)}", flush=True)

    if rows:
        history = (
            pl.DataFrame(rows)
            .with_columns(pl.col("date").str.to_date())
            .unique(subset=["h_code", "date"], keep="last")
            .sort(["h_code", "date"])
        )
    else:
        history = pl.DataFrame(schema={
            "a_symbol": pl.String, "h_code": pl.String, "date": pl.Date, "close": pl.Float64
        })
    history.write_parquet(OUT_DIR / "h_history.parquet")

    fx = _fetch_hkd_cny()
    fx.write_parquet(OUT_DIR / "hkd_cny.parquet")

    status = {
        "status": "ok" if not failures else "partial",
        "generated_at": generated_at,
        "source": {
            "h_kline": "Tencent kline/kline, adjust='' (unadjusted)",
            "h_kline_params": "hk{code},day,{year}-01-01,{year}-12-31,640,",
            "fx": "ak.currency_boc_safe() HKD column / 100",
        },
        "pair_counts": {
            "primary": len(pairs),
            "supplemented": len(diagnostics["supplemented"]),
            "eastmoney": len(diagnostics["eastmoney"]),
            "fetched_union": len(union),
        },
        "history": {
            "rows": history.height,
            "h_codes": history["h_code"].n_unique() if history.height else 0,
            "first_date": str(history["date"].min()) if history.height else None,
            "last_date": str(history["date"].max()) if history.height else None,
        },
        "fx": {
            "rows": fx.height,
            "first_date": str(fx["date"].min()) if fx.height else None,
            "last_date": str(fx["date"].max()) if fx.height else None,
        },
        "failures": failures,
        "diagnostics": {
            k: v for k, v in diagnostics.items() if k not in {"primary", "supplemented", "eastmoney"}
        },
    }
    (OUT_DIR / "fetch_status.json").write_text(
        json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(status, ensure_ascii=False, indent=2))
    return 0 if failures == [] else 1


if __name__ == "__main__":
    raise SystemExit(main())
