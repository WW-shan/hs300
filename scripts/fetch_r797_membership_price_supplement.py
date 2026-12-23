"""R797: fetch missing pre-2026 daily Kline for R381 HS300 historical members.

Per docs/research-standard.md §1.7 (user-approved historical-data
supplementation, 2026-12-18): fetch historical daily bars for HS300 members that
appear in the R381 membership snapshot but are absent from
data/kline_daily_enriched before 2026. This is a historical snapshot supplement
only — no forward/real-time collection, no scheduled task, no order generation.

Source: akshare 1.19.1 ``stock_zh_a_hist_tx`` (Tencent finance). Tencent's
per-year ``qfq`` request is rebased year by year (it can even return negative
prices), so prices are taken from ``hfq`` (后复权, consistent across years) and
re-anchored to the last unadjusted close to give a qfq-equivalent series
(``close`` equals ``raw_close`` on the last date). ``raw_close`` is the
unadjusted close. Volume is normalised to 手 (lots) using implied VWAP
against the unadjusted close. Rows whose unit cannot be inferred from the price and amount are
quarantined and recorded in the manifest.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOTS = ROOT / "data/research/r381_membership/daily_snapshots.parquet"
KLINE_DIR = ROOT / "data/kline_daily_enriched"
OUT_DIR = ROOT / "data/research/r797_membership_price_supplement"
PART = OUT_DIR / "part.parquet"
MANIFEST = OUT_DIR / "manifest.json"
START_DATE = "20201231"
END_DATE = "20261105"
PRE_2026 = date(2026, 1, 1)
REQUIRED_COLUMNS = ("symbol", "date", "open", "high", "low", "close", "volume", "amount", "raw_close")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(f"{_sha(path)}  {path.name}\n", encoding="ascii")


def _tx_symbol(symbol: str) -> str:
    code, exchange = symbol.split(".")
    if exchange not in {"SH", "SZ"}:
        raise ValueError(f"unsupported exchange suffix: {symbol}")
    return ("sh" if exchange == "SH" else "sz") + code


def missing_symbols(snapshots: Path = SNAPSHOTS, kline_dir: Path = KLINE_DIR) -> list[str]:
    """R381 snapshot symbols with no kline_daily_enriched rows before 2026."""
    if not snapshots.is_file():
        raise FileNotFoundError(f"missing R381 membership snapshots: {snapshots}")
    snap = pl.read_parquet(snapshots).select("symbol").unique()
    snapshot_symbols = set(snap["symbol"].cast(pl.Utf8).to_list())
    if not snapshot_symbols:
        raise ValueError("R381 membership snapshots contain no symbols")
    kline = (
        pl.scan_parquet(str(kline_dir / "date=*/part.parquet"))
        .select("symbol", "date")
        .with_columns(pl.col("date").cast(pl.Date))
        .filter(pl.col("date") < PRE_2026)
        .select("symbol")
        .unique()
        .collect()
    )
    pre_2026 = set(kline["symbol"].cast(pl.Utf8).to_list())
    return sorted(snapshot_symbols - pre_2026)


def _normalise(
    frame: pl.DataFrame, symbol: str, *, keep_quarantined: bool = False,
) -> pl.DataFrame:
    """Normalise a Tencent frame to the project's kline column contract (手, 元)."""
    out = frame.select("date", "open", "close", "high", "low", "volume", "amount").with_columns(
        pl.col("date").cast(pl.Date),
        pl.col("open").cast(pl.Float64),
        pl.col("close").cast(pl.Float64),
        pl.col("high").cast(pl.Float64),
        pl.col("low").cast(pl.Float64),
        pl.col("volume").cast(pl.Float64),
        pl.col("amount").cast(pl.Float64),
    )
    # amount/volume is near the nominal price for shares, or 100 times it for lots.
    # Use raw prices even on HFQ input. Do not infer a unit from the exchange suffix.
    if "raw_close" in frame.columns:
        out = out.with_columns(frame["raw_close"].cast(pl.Float64))
    nominal = pl.col("raw_close" if "raw_close" in frame.columns else "close")
    ratio = pl.col("amount") / pl.col("volume") / nominal
    shares = ratio.is_finite().fill_null(False) & ratio.is_between(0.5, 2.0).fill_null(False)
    lots = ratio.is_finite().fill_null(False) & ratio.is_between(50.0, 200.0).fill_null(False)
    zero_trade = (
        (pl.col("volume") == 0).fill_null(False)
        & (pl.col("amount") == 0).fill_null(False)
        & nominal.is_finite().fill_null(False)
        & (nominal > 0).fill_null(False)
    )
    ambiguous = ~(shares | lots | zero_trade)
    out = out.with_columns(
        pl.when(shares).then(pl.col("volume") / 100.0)
        .when(lots | zero_trade).then(pl.col("volume"))
        .otherwise(None).cast(pl.Float64).alias("volume"),
        ambiguous.alias("_volume_unit_ambiguous"),
    )
    out = out.with_columns(pl.lit(symbol).alias("symbol"))
    columns = ["symbol", "date", "open", "high", "low", "close", "volume", "amount"]
    if keep_quarantined:
        return out.select(*columns, "_volume_unit_ambiguous")
    return out.filter(~pl.col("_volume_unit_ambiguous")).select(*columns)


def _anchor_hfq_to_qfq(hfq: pl.DataFrame, raw: pl.DataFrame) -> pl.DataFrame:
    """Re-anchor an hfq series to a qfq-equivalent series at the last raw close."""
    raw_close = raw.select(
        pl.col("date").cast(pl.Date), pl.col("close").cast(pl.Float64).alias("raw_close")
    ).unique(subset=["date"], keep="last")
    merged = hfq.join(raw_close, on="date", how="left").sort("date")
    valid = merged.filter(pl.col("raw_close").is_not_null())
    if valid.is_empty():
        raise ValueError("no overlapping raw close for hfq anchoring")
    anchor = float(valid["raw_close"][-1]) / float(valid["close"][-1])
    columns = ["symbol", "date", "open", "high", "low", "close", "volume", "amount", "raw_close"]
    if "_volume_unit_ambiguous" in merged.columns:
        columns.append("_volume_unit_ambiguous")
    return merged.with_columns(
        (pl.col("open") * anchor).alias("open"),
        (pl.col("high") * anchor).alias("high"),
        (pl.col("low") * anchor).alias("low"),
        (pl.col("close") * anchor).alias("close"),
    ).select(columns)


def fetch_symbol(symbol: str, attempts: int = 4, sleep_seconds: float = 1.0) -> pl.DataFrame:
    """Fetch hfq bars + unadjusted close for one symbol from Tencent via akshare."""
    import akshare as ak

    tx_symbol = _tx_symbol(symbol)
    last_error: Exception | None = None
    for attempt in range(attempts):
        try:
            hfq = ak.stock_zh_a_hist_tx(
                symbol=tx_symbol, start_date=START_DATE, end_date=END_DATE, adjust="hfq"
            )
            raw = ak.stock_zh_a_hist_tx(
                symbol=tx_symbol, start_date=START_DATE, end_date=END_DATE, adjust=""
            )
            if hfq is None or len(hfq) == 0:
                return pl.DataFrame()
            raw_pl = _normalise(pl.from_pandas(raw), symbol, keep_quarantined=True)
            nominal = raw_pl.select("date", pl.col("close").alias("raw_close")).unique(
                subset=["date"], keep="last"
            )
            hfq_frame = pl.from_pandas(hfq).with_columns(pl.col("date").cast(pl.Date))
            hfq_pl = _normalise(
                hfq_frame.join(nominal, on="date", how="left"), symbol, keep_quarantined=True,
            )
            return _anchor_hfq_to_qfq(hfq_pl, raw_pl).sort("date")
        except Exception as exc:  # noqa: BLE001 - network/proxy errors are transient
            last_error = exc
            time.sleep(sleep_seconds * (2**attempt))
    raise RuntimeError(f"{symbol}: fetch failed after {attempts} attempts: {last_error}") from last_error


def build(limit: int | None = None, sleep_seconds: float = 0.2) -> dict[str, Any]:
    symbols = missing_symbols()
    if limit is not None:
        symbols = symbols[:limit]
    failures: dict[str, str] = {}
    frames: list[pl.DataFrame] = []
    detail: dict[str, dict[str, Any]] = {}
    volume_unit_quarantine: dict[str, dict[str, Any]] = {}
    for index, symbol in enumerate(symbols, start=1):
        try:
            frame = fetch_symbol(symbol)
        except Exception as exc:  # noqa: BLE001 - per-symbol fetch failure is recorded
            failures[symbol] = str(exc)[:300]
            print(f"[{index}/{len(symbols)}] {symbol} FAIL: {exc}", flush=True)
            continue
        if frame.is_empty():
            failures[symbol] = "no rows returned"
            continue
        quarantined_rows = pl.DataFrame()
        if "_volume_unit_ambiguous" in frame.columns:
            quarantined_rows = frame.filter(pl.col("_volume_unit_ambiguous").fill_null(True))
            frame = frame.filter(~pl.col("_volume_unit_ambiguous").fill_null(True)).drop(
                "_volume_unit_ambiguous",
            )
        if not quarantined_rows.is_empty():
            volume_unit_quarantine[symbol] = {
                "rows": quarantined_rows.height,
                "dates": sorted(str(value) for value in quarantined_rows["date"].unique().to_list()),
            }
        if frame.is_empty():
            failures[symbol] = "all rows quarantined because volume unit was ambiguous"
            print(f"[{index}/{len(symbols)}] {symbol} quarantined: ambiguous volume units", flush=True)
            continue
        frames.append(frame)
        detail[symbol] = {
            "rows": frame.height,
            "min_date": str(frame["date"].min()),
            "max_date": str(frame["date"].max()),
            "quarantined_volume_rows": quarantined_rows.height,
        }
        print(
            f"[{index}/{len(symbols)}] {symbol} {frame.height} rows, "
            f"{quarantined_rows.height} ambiguous volume rows quarantined",
            flush=True,
        )
        time.sleep(sleep_seconds)
    if not frames:
        if not volume_unit_quarantine:
            raise RuntimeError("no symbol data fetched")
        combined = pl.DataFrame(schema={
            "symbol": pl.String,
            "date": pl.Date,
            "open": pl.Float64,
            "high": pl.Float64,
            "low": pl.Float64,
            "close": pl.Float64,
            "volume": pl.Float64,
            "amount": pl.Float64,
            "raw_close": pl.Float64,
        })
    else:
        combined = pl.concat(frames).sort(["symbol", "date"]).unique(
            subset=["symbol", "date"], keep="last",
        )
    return {
        "rows": combined,
        "symbols_requested": len(symbols),
        "symbols_fetched": len(detail),
        "failures": failures,
        "per_symbol": detail,
        "volume_unit_quarantine": volume_unit_quarantine,
    }


def write_snapshot(result: dict[str, Any], force: bool = False) -> None:
    if OUT_DIR.exists() and not force:
        raise SystemExit(f"output exists: {OUT_DIR} (use --force to overwrite)")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    combined: pl.DataFrame = result["rows"].sort(["symbol", "date"])
    combined.write_parquet(PART)
    _write_sidecar(PART)
    manifest = {
        "schema_version": 1,
        "dataset": "r797_membership_price_supplement",
        "source": "akshare stock_zh_a_hist_tx (Tencent finance)",
        "api": "ak.stock_zh_a_hist_tx",
        "params": {"start_date": START_DATE, "end_date": END_DATE, "adjust": "qfq", "raw_close_adjust": ""},
        "fetched_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "symbols_requested": result["symbols_requested"],
        "symbols_fetched": result["symbols_fetched"],
        "rows": combined.height,
        "date_min": str(combined["date"].min()) if not combined.is_empty() else None,
        "date_max": str(combined["date"].max()) if not combined.is_empty() else None,
        "failures": result["failures"],
        "per_symbol": result["per_symbol"],
        "volume_unit_quarantine": result.get("volume_unit_quarantine", {}),
        "quarantined_volume_rows": sum(
            int(item.get("rows", 0)) for item in result.get("volume_unit_quarantine", {}).values()
        ),
        "sha256": _sha(PART),
        "notes": [
            "Historical-only snapshot supplement approved by user 2026-12-18 (research-standard §1.7); no forward collection.",
            "Open/high/low/close derived from Tencent hfq re-anchored to the last raw close (qfq-equivalent, anchored 2026-11-05); raw_close is unadjusted close.",
            "Tencent per-year qfq requests are rebased year by year and unreliable (can be negative); hfq is cross-year consistent.",
            "Volume normalised to 手 using amount/volume versus raw_close; ambiguous unit rows are excluded and listed in volume_unit_quarantine.",
            "R381 daily_snapshots are a reconstruction proxy, not strict historical vintage.",
        ],
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    _write_sidecar(MANIFEST)
    print(json.dumps({k: manifest[k] for k in ("symbols_requested", "symbols_fetched", "rows", "date_min", "date_max", "sha256")}, ensure_ascii=False))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--sleep", type=float, default=0.2)
    args = parser.parse_args(argv)
    result = build(limit=args.limit, sleep_seconds=args.sleep)
    write_snapshot(result, force=args.force)


if __name__ == "__main__":
    main()
