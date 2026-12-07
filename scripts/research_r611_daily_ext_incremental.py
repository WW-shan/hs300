#!/usr/bin/env python3
"""R611: append-only daily extension data for the R608/R610 shadow ledger.

This runner builds a new versioned extension dataset (v7) by hard-linking every
v5 historical partition and computing only the two new local sessions.  Monthly
scan factors are carried only while their source scan is within the frozen
45-day cap; otherwise they are null (or the existing zero gate flag).
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import shutil
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Mapping, Sequence

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

RESEARCH_TYPE = "non_return_research"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r611_daily_ext_incremental_preregistration.json"
)

RESEARCH_ID = "R611"
RUNNER = "scripts/research_r611_daily_ext_incremental.py"
DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r611_daily_ext_incremental_result.json"
MARKDOWN = RESEARCH / "r611_daily_ext_incremental_result.md"
SNAPSHOT_DIR = RESEARCH / "r611_daily_ext_incremental_snapshots"
V7_VERIFICATION = RESEARCH / "r611_daily_ext_incremental_v7_verification.json"

V5_ID = "alt_hs300_v5_2026_12_06"
V5_ROOT = DATA / "ext_data" / V5_ID
V5_TIMESERIES = V5_ROOT / "timeseries"
V5_CONFIG = V5_ROOT / "config.json"
V5_VERIFICATION = DATA / "research" / "r600_repair" / "v5_verification.json"
V5_BUILD_MANIFEST = DATA / "research" / "r600_repair" / "v5_build_manifest.json"
SCAN_OVERRIDES = DATA / "research" / "r600_repair" / "scan_overrides.json"
BUILD_RUNNER = ROOT / "scripts" / "build_alt_factor_data.py"

V7_ID = "alt_hs300_v7_daily_2026_12_07"
V7_ROOT = DATA / "ext_data" / V7_ID
V7_TIMESERIES = V7_ROOT / "timeseries"
V7_CONFIG = V7_ROOT / "config.json"
V7_LAST_DATE = date(2026, 12, 4)
V5_LAST_DATE = date(2026, 12, 2)
INCREMENTAL_DATES = (date(2026, 12, 3), date(2026, 12, 4))
LOOKBACK_START = date(2024, 1, 2)
V7_CREATED_AT = "2026-12-07T00:00:00+08:00"
SCAN_CAP_DAYS = 45

R608_RUNNER = ROOT / "scripts" / "research_r608_forward_oos_shadow.py"
R608_RESULT = RESEARCH / "r608_forward_oos_shadow_v3_result.json"
R608_PREREG = RESEARCH / "r608_forward_oos_shadow_v3_preregistration.json"
R608_SPEC = RESEARCH / "r608_forward_oos_shadow_v3" / "spec" / "frozen_r578.json"
R610_RUNNER = ROOT / "scripts" / "research_r610_shadow_daily_append.py"
R610_RESULT = RESEARCH / "r610_shadow_daily_append_result.json"
R610_PREREG = RESEARCH / "r610_shadow_daily_append_preregistration.json"
R610_FROZEN_MEMBERSHIP = (
    RESEARCH / "r610_shadow_daily_append_inputs" / "current_members_2026-12-04.json"
)
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
KLINE_ENRICHED = DATA / "kline_daily_enriched"
KLINE_DAILY = DATA / "kline_daily"
INDEX_DAILY = DATA / "kline_index_daily"
INDEX_ENRICHED = DATA / "kline_index_enriched"
FORMAL_FORWARD_OOS_START = date(2026, 12, 7)

EXPECTED_V5_TREE_SHA256 = "0b5132275f3ce72cb5ffb1da3e2863c46b0a9b6e1c7dec0b8daecf85157c3952"
EXPECTED_V5_CONFIG_SHA256 = "64c2c5cada130bebdd4750f43e9d1a70294413557c13980ce5032e6049f53617"
EXPECTED_V5_VERIFICATION_SHA256 = "3ea870a7e514600af39a6f36110987aa33a56dd5df3cc2ce7798978e6815bbd2"
EXPECTED_V5_BUILD_MANIFEST_SHA256 = "0fb86acb90ffe96246fcf0ab634285bdb70e66a7309471e0df54fdc75e572a0c"
EXPECTED_R608_RESULT_SHA256 = "851bb1ec2e8da4c0129b74c9c18cb6e923699e2fe5db70072b66665cc2e7d163"
EXPECTED_R608_PREREG_SHA256 = "eeab3fb9a65fb6a0500b526a8dd94b0eed96a45e4300c1288d7291e27e478d67"
EXPECTED_R608_RUNNER_SHA256 = "716e57e7421fbb7cd364b05ca4fef65bc2be09e9feeb645cf9b3cfab829e1e9b"
EXPECTED_R608_SPEC_SHA256 = "20a485fdb5a27c155527011108b2c030ac86c84dcb3fc3de28e774bae6270a50"
EXPECTED_R610_RESULT_SHA256 = "41bef3b6efbe8f139eb649da0b14b447a1a91569cdad13388c525c625b59b43c"
EXPECTED_R610_PREREG_SHA256 = "0289dc3a7cf5f55fc1c60ef7df1f40489528cbd98bc1f0613347f1b04046f42e"
EXPECTED_R610_RUNNER_SHA256 = "8f5c62f0dd3a06ee21569da8d9f984bca6668af1fe91c2d790a655f31532a4b8"
EXPECTED_KLINE_DAILY_ENRICHED_TREE_SHA256 = "7e853e6579154b83b0f100641a6a477c2bf89775001ae4074b4850ec9a17e981"
EXPECTED_KLINE_DAILY_TREE_SHA256 = "ea9ff90fc1821c1a755759a8be5763542c043c3ac246fef0ee5181f037352398"
EXPECTED_INDEX_DAILY_TREE_SHA256 = "e72fd6d70f19eb20cd8ae85f1881c614e6a8c6f538277e7057b7be32ea0500ea"
EXPECTED_INDEX_ENRICHED_TREE_SHA256 = "d58963dc8a7f795c05497082551d6ecaccd36c970347ced710a13efd87728a9d"
EXPECTED_BUILD_RUNNER_SHA256 = "6cea1e5686026b94a9fb32296d3813821fa1afa1cc71e09e7b2d208e65be9e0e"
EXPECTED_SCAN_OVERRIDES_SHA256 = "520d1d766e2a0784309e85074081b28803d3b8e4e81902c097cffb93ee861b54"
EXPECTED_R610_FROZEN_MEMBERSHIP_SHA256 = "c232846928320a3124ef8320b7dc1a2fcbe986bc23072808c01781303602f724"

# The 15 fields produced by monthly scan broadcasts in build_alt_factor_data.py.
SCAN_FIELDS = (
    "if_net_short_chg_1m",
    "ah_premium_z",
    "ah_premium_chg_1m",
    "margin_safety_z",
    "margin_safety_chg_20d",
    "nh_nl_diff_z",
    "nh_nl_diff_20d",
    "shibor_tightness_z",
    "turnover_hhi_z",
    "top30_amount_share_z",
    "hs300_turnover_z",
    "hs300_turnover_chg_20d",
    "hs300_turnover_z_ext2017",
    "hs300_turnover_chg_20d_ext2017",
    "hs300_turnover_gate_flag_ext2017",
)
SCAN_SOURCE_FIELDS: dict[str, tuple[str, ...]] = {
    "r187_cffex_probe.json": ("if_net_short_chg_1m",),
    "r194_ah_premium_scan.json": ("ah_premium_z", "ah_premium_chg_1m"),
    "r196_margin_safety_scan.json": ("margin_safety_z", "margin_safety_chg_20d"),
    "r197_breadth_scan.json": ("nh_nl_diff_z", "nh_nl_diff_20d"),
    "r198_shibor_scan.json": ("shibor_tightness_z",),
    "r199_concentration_scan.json": ("turnover_hhi_z", "top30_amount_share_z"),
    "r201_turnover_scan.json": ("hs300_turnover_z", "hs300_turnover_chg_20d"),
    "r203_turnover_scan.json": (
        "hs300_turnover_z_ext2017",
        "hs300_turnover_chg_20d_ext2017",
        "hs300_turnover_gate_flag_ext2017",
    ),
}
SCAN_FIELD_SOURCE = {
    field: source
    for source, fields in SCAN_SOURCE_FIELDS.items()
    for field in fields
}
LEGACY_SCAN_DIR = (
    DATA
    / "strategies"
    / "ai"
    / ".iterations"
    / "ai_hs300_multi_factor_rank"
    / "evidence"
)
KNOWN_BLOCKED_MACRO_FIELDS = ("ah_premium_z", "ah_premium_chg_1m")


def _load_module(name: str, filename: str | None = None):
    path = ROOT / "scripts" / (filename or f"{name}.py")
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


R608 = _load_module("research_r608_forward_oos_shadow")
R610 = _load_module("research_r610_shadow_daily_append")


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def _hash_json(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest()


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _tree_hash_path(root: Path) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(root)
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _tree_hash_manifest_selected(root: Path, *, max_date: date) -> str:
    digest = hashlib.sha256()
    paths = sorted(Path(root).glob("date=*/part.parquet"))
    selected = [
        path for path in paths
        if date.fromisoformat(path.parent.name.removeprefix("date=")) <= max_date
    ]
    if not selected:
        raise FileNotFoundError(root)
    for path in selected:
        digest.update(path.parent.name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sha256(path).encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest()


def _load_config_fields() -> list[str]:
    payload = json.loads(V5_CONFIG.read_text(encoding="utf-8"))
    fields = [str(item["name"]) for item in payload.get("fields") or []]
    if len(fields) != 111 or len(set(fields)) != 111:
        raise RuntimeError("v5 config must contain exactly 111 unique fields")
    return fields


def _classify_fields() -> tuple[list[str], list[str]]:
    fields = _load_config_fields()
    missing = sorted(set(SCAN_FIELDS) - set(fields))
    if missing:
        raise RuntimeError(f"R611 scan classification has unknown fields: {missing}")
    if len(SCAN_FIELDS) != 15:
        raise RuntimeError(f"R611 expected 15 scan fields, got {len(SCAN_FIELDS)}")
    scan = [field for field in fields if field in SCAN_FIELD_SOURCE]
    daily = [field for field in fields if field not in SCAN_FIELD_SOURCE]
    if len(scan) != 15 or len(daily) != 96:
        raise RuntimeError(f"R611 field classification mismatch: daily={len(daily)}, scan={len(scan)}")
    return daily, scan


def _scan_source_path(name: str) -> Path:
    overrides = json.loads(SCAN_OVERRIDES.read_text(encoding="utf-8"))
    raw = overrides.get(name)
    if raw:
        path = Path(raw)
        return path if path.is_absolute() else (ROOT / path).resolve()
    return LEGACY_SCAN_DIR / name


def _scan_metadata() -> dict[str, dict[str, Any]]:
    output: dict[str, dict[str, Any]] = {}
    for source, fields in SCAN_SOURCE_FIELDS.items():
        path = _scan_source_path(source)
        payload = json.loads(path.read_text(encoding="utf-8"))
        records = payload.get("monthly_records") or []
        if not records:
            raise RuntimeError(f"scan source has no monthly_records: {path}")
        latest = max(date.fromisoformat(str(row["date"])) for row in records)
        output[source] = {
            "path": path.relative_to(ROOT).as_posix() if path.is_relative_to(ROOT) else str(path),
            "source_sha256": sha256(path),
            "latest_record_date": latest.isoformat(),
            "effective_date": (latest + timedelta(days=1)).isoformat(),
            "fields": list(fields),
            "cap_days": SCAN_CAP_DAYS,
        }
    return output


def _latest_v5_scan_values() -> pl.DataFrame:
    paths = sorted(V5_TIMESERIES.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(V5_TIMESERIES)
    values = pl.read_parquet(paths[-1]).select("symbol", *SCAN_FIELDS)
    for field in SCAN_FIELDS:
        if values[field].null_count() == 0:
            continue
        for path in reversed(paths[:-1]):
            available = (
                pl.read_parquet(path)
                .select("symbol", field)
                .filter(pl.col(field).is_not_null())
            )
            if available.height:
                values = (
                    values.join(available, on="symbol", how="left", suffix="_prior")
                    .with_columns(pl.coalesce([pl.col(field), pl.col(f"{field}_prior")]).alias(field))
                    .drop(f"{field}_prior")
                )
            if values[field].null_count() == 0:
                break
    return values


def _scan_frame_for_date(
    day: date,
    scan_values: pl.DataFrame,
    metadata: Mapping[str, Mapping[str, Any]],
) -> tuple[pl.DataFrame, list[dict[str, Any]]]:
    frame = scan_values.clone()
    statuses: list[dict[str, Any]] = []
    for field in SCAN_FIELDS:
        source = SCAN_FIELD_SOURCE[field]
        info = metadata[source]
        effective = date.fromisoformat(str(info["effective_date"]))
        age_days = (day - effective).days
        valid = 0 <= age_days <= SCAN_CAP_DAYS
        if field == "hs300_turnover_gate_flag_ext2017" and not valid:
            frame = frame.with_columns(pl.lit(0.0, dtype=pl.Float64).alias(field))
            status = "expired_zero"
        elif not valid:
            frame = frame.with_columns(pl.lit(None, dtype=pl.Float64).alias(field))
            status = "expired_null"
        else:
            status = "carried" if frame[field].drop_nulls().len() else "missing_source_value"
        statuses.append(
            {
                "date": day.isoformat(),
                "field": field,
                "source": source,
                "latest_record_date": info["latest_record_date"],
                "effective_date": info["effective_date"],
                "age_days": age_days,
                "cap_days": SCAN_CAP_DAYS,
                "status": status,
                "nonnull_symbols": int(frame[field].drop_nulls().len()),
            }
        )
    return frame.with_columns(pl.lit(day).alias("date")), statuses


def _join_frame(base: pl.DataFrame, frame: pl.DataFrame) -> pl.DataFrame:
    if "symbol" in frame.columns:
        return base.join(frame, on=["symbol", "date"], how="left")
    return base.join(frame, on="date", how="left")


def _build_v7_rows() -> tuple[pl.DataFrame, dict[str, Any], list[dict[str, Any]]]:
    builder = _load_module("build_alt_factor_data", "build_alt_factor_data.py")
    all_dates, symbols = builder._calendar()
    if not set(INCREMENTAL_DATES).issubset(set(all_dates)):
        raise RuntimeError("kline calendar does not cover both R611 incremental dates")
    dates = [day for day in all_dates if LOOKBACK_START <= day <= V7_LAST_DATE]
    if not dates or dates[-1] != V7_LAST_DATE:
        raise RuntimeError(f"R611 lookback calendar ends at {dates[-1] if dates else None}")
    instruments = pl.read_parquet(DATA / "instruments" / "instruments.parquet")

    frames: list[pl.DataFrame] = []
    for frame in (
        builder._holder_daily(dates, symbols),
        builder._dividend_daily(dates, symbols),
        builder._insider_daily(dates, symbols),
        builder._holder_net_buy_daily(dates, symbols),
        builder._fund_holding_daily(dates, symbols, instruments),
        builder._lhb_daily(dates, symbols),
        builder._pledge_daily(dates, symbols),
        builder._repurchase_daily(dates, symbols),
        builder._block_trade_daily(dates, symbols),
        builder._analyst_daily(dates, symbols),
        builder._forecast_daily(dates, symbols),
        builder._express_daily(dates, symbols),
        builder._industry_daily(dates, symbols),
        builder._mainline_daily(dates, symbols),
        builder._margin_daily(dates, symbols),
        builder._short_ratio_daily(dates, symbols),
        builder._goodwill_daily(dates, symbols),
        builder._equity_supply_daily(dates, symbols),
        builder._financial_turnover_daily(dates, symbols),
        builder._cash_flow_stability_daily(dates, symbols),
        builder._ocf_margin_4q_daily(dates, symbols),
        builder._cash_to_assets_daily(dates, symbols),
        builder._net_financing_4q_daily(dates, symbols),
        builder._sga_ratio_4q_daily(dates, symbols),
        builder._management_expense_ratio_4q_daily(dates, symbols),
        builder._gross_margin_stability_4q_daily(dates, symbols),
        builder._gross_margin_yoy_improvement_q_daily(dates, symbols),
        builder._sga_ratio_stability_4q_daily(dates, symbols),
    ):
        frames.append(frame)

    prices = builder._prices(dates, symbols)
    frames.extend(
        [
            prices,
            builder._idio_vol_daily(prices),
            builder._price_delay_daily(prices),
            builder._corwin_schultz_spread_frame(prices),
            builder._vol_of_vol_daily(prices),
            builder._market_down_beta_daily(prices),
            builder._beta_asymmetry_daily(prices),
            builder._trend_efficiency_frame(prices),
            builder._risk_adjusted_momentum_frame(prices),
            builder._etf_flow_daily(dates),
            builder._qvix_daily(dates),
            builder._macro_extra_daily(dates),
            builder._regime_extra_daily(dates),
            builder._northbound_daily(dates),
            builder._bond_momentum_daily(dates),
            builder._hk_risk_daily(dates),
            builder._erp_daily(dates),
            builder._macro_daily(dates),
            builder._emotion_daily(dates),
            builder._market_skew_daily(dates),
        ]
    )

    base = builder._calendar_frame(dates, symbols)
    for frame in frames:
        base = _join_frame(base, frame)

    from app.services.industry_map import load_industry_l1

    industry = load_industry_l1(DATA).select(["symbol", "industry_l1"])
    base = base.join(
        builder._sga_ratio_4q_industry_neutral_frame(
            base.join(industry, on="symbol", how="left")
        ),
        on=["symbol", "date"],
        how="left",
    )
    base = base.with_columns(
        pl.when((pl.col("raw_close") > 0) & pl.col("dividend_ttm_cash").is_not_null())
        .then(pl.col("dividend_ttm_cash") / pl.col("raw_close"))
        .otherwise(None)
        .alias("dividend_yield")
    )
    fill_null_fields = (
        "lhb_net_buy_ratio_20d",
        "lhb_inst_net_buy_ratio_20d",
        "lhb_event_count_20d_low",
        "repurchase_event_60d",
        "block_trade_ratio_20d_low",
        "block_premium_20d",
        "forecast_surprise_60d",
        "express_surprise_60d",
        "mainline_top1_flag",
        "mainline_strength",
        "mainline_leader_flag",
    )
    base = base.with_columns(
        [pl.col(field).fill_null(0.0) for field in fill_null_fields]
    ).drop("raw_close")

    metadata = _scan_metadata()
    scan_values = _latest_v5_scan_values()
    scan_frames: list[pl.DataFrame] = []
    scan_status: list[dict[str, Any]] = []
    for day in INCREMENTAL_DATES:
        frame, status_rows = _scan_frame_for_date(day, scan_values, metadata)
        scan_frames.append(frame)
        scan_status.extend(status_rows)
    base = base.join(pl.concat(scan_frames, how="vertical_relaxed"), on=["symbol", "date"], how="left")

    all_fields = [item.name for item in builder.FIELDS]
    if all_fields != _load_config_fields():
        raise RuntimeError("builder FIELDS order differs from v5 config")
    for field in all_fields:
        if field not in base.columns:
            base = base.with_columns(pl.lit(None, dtype=pl.Float64).alias(field))
    base = base.select(["symbol", "date", *all_fields])
    rows = base.filter(pl.col("date").is_in(INCREMENTAL_DATES)).sort(["date", "symbol"])
    for day in INCREMENTAL_DATES:
        partition = rows.filter(pl.col("date") == day)
        if partition.height != 459:
            raise RuntimeError(f"R611 new partition {day} has {partition.height} rows, expected 459")
        if set(partition["symbol"].to_list()) != set(scan_values["symbol"].to_list()):
            raise RuntimeError(f"R611 new partition {day} symbol universe differs from v5")

    daily_fields, scan_fields = _classify_fields()
    daily_nonnull = {
        field: int(rows.select(pl.col(field).is_not_null().sum()).item())
        for field in daily_fields
    }
    stale_daily_fields = sorted(field for field, count in daily_nonnull.items() if count == 0)
    validation = {
        "schema_version": 1,
        "dataset_id": V7_ID,
        "lookback_start": LOOKBACK_START.isoformat(),
        "incremental_dates": [day.isoformat() for day in INCREMENTAL_DATES],
        "row_count_per_date": 459,
        "daily_field_count": len(daily_fields),
        "scan_field_count": len(scan_fields),
        "daily_nonnull_counts": daily_nonnull,
        "daily_stale_fields": stale_daily_fields,
        "scan_field_status": scan_status,
        "scan_metadata": metadata,
    }
    return rows, validation, scan_status


def _write_v7_dataset(rows: pl.DataFrame) -> dict[str, Any]:
    v5_paths = sorted(V5_TIMESERIES.glob("date=*/part.parquet"))
    if not v5_paths:
        raise FileNotFoundError(V5_TIMESERIES)
    if V7_ROOT.exists():
        return _verify_v7_dataset()

    config = json.loads(V5_CONFIG.read_text(encoding="utf-8"))
    config["id"] = V7_ID
    config["created_at"] = V7_CREATED_AT
    config["updated_at"] = V7_CREATED_AT
    config["description"] = str(config.get("description") or "") + (
        " R611 每日增量版本：历史分区与 v5 硬链接，仅新增 2026-12-03/12-04；"
        "月度 scan 字段按源有效日 45 天 cap 沿用或置 null。"
    )

    staging = V7_ROOT.with_name(f".{V7_ID}.{os.getpid()}.tmp")
    if staging.exists():
        raise FileExistsError(f"R611 v7 staging already exists: {staging}")
    staging.mkdir(parents=True)
    hardlinks = 0
    copied = 0
    try:
        for source in v5_paths:
            target = staging / "timeseries" / source.parent.name / "part.parquet"
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                os.link(source, target)
                hardlinks += 1
            except OSError:
                shutil.copy2(source, target)
                copied += 1
        builder = _load_module("build_alt_factor_data", "build_alt_factor_data.py")
        for day in INCREMENTAL_DATES:
            part = rows.filter(pl.col("date") == day).drop("date").sort("symbol")
            target = staging / "timeseries" / f"date={day.isoformat()}" / "part.parquet"
            target.parent.mkdir(parents=True, exist_ok=True)
            builder.atomic_write_parquet(part, target)
        (staging / "config.json").write_text(
            json.dumps(config, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        (staging / ".research_internal").write_text(
            "internal versioned research dataset\n",
            encoding="utf-8",
        )
        os.replace(staging, V7_ROOT)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    result = _verify_v7_dataset()
    result["historical_hardlink_count"] = hardlinks
    result["historical_copy_count"] = copied
    return result


def _verify_v7_dataset() -> dict[str, Any]:
    if not V7_CONFIG.is_file() or not V7_TIMESERIES.is_dir():
        raise FileNotFoundError("R611 v7 dataset is incomplete")
    config = json.loads(V7_CONFIG.read_text(encoding="utf-8"))
    if config.get("id") != V7_ID:
        raise RuntimeError("R611 v7 config id mismatch")
    config_fields = [str(item["name"]) for item in config.get("fields") or []]
    if config_fields != _load_config_fields():
        raise RuntimeError("R611 v7 config fields differ from v5")

    v5_paths = sorted(V5_TIMESERIES.glob("date=*/part.parquet"))
    v7_paths = sorted(V7_TIMESERIES.glob("date=*/part.parquet"))
    expected_count = len(v5_paths) + len(INCREMENTAL_DATES)
    if len(v7_paths) != expected_count:
        raise RuntimeError(f"R611 v7 partition count {len(v7_paths)} != {expected_count}")
    v7_dates = [date.fromisoformat(path.parent.name.removeprefix("date=")) for path in v7_paths]
    if v7_dates[-len(INCREMENTAL_DATES):] != list(INCREMENTAL_DATES):
        raise RuntimeError("R611 v7 final partitions are not the requested incremental dates")

    link_checks = 0
    for source, target in zip(v5_paths, v7_paths[: len(v5_paths)], strict=True):
        if not os.path.samefile(source, target):
            raise RuntimeError(f"R611 historical partition is not hard-linked: {target}")
        if sha256(source) != sha256(target):
            raise RuntimeError(f"R611 historical partition hash mismatch: {target}")
        link_checks += 1
    v5_tree = R608._tree_hash_manifest(V5_TIMESERIES)
    prefix_tree = _tree_hash_manifest_selected(V7_TIMESERIES, max_date=V5_LAST_DATE)
    if prefix_tree != v5_tree:
        raise RuntimeError("R611 v7 prefix tree does not match v5")
    if v5_tree != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError("R611 v5 tree hash changed")

    v5_schema = pl.read_parquet(v5_paths[-1]).schema
    new_partitions: list[dict[str, Any]] = []
    for day in INCREMENTAL_DATES:
        path = V7_TIMESERIES / f"date={day.isoformat()}" / "part.parquet"
        frame = pl.read_parquet(path)
        if frame.height != 459:
            raise RuntimeError(f"R611 new partition {day} row count={frame.height}")
        if frame.width != 112 or frame.schema != v5_schema:
            raise RuntimeError(f"R611 new partition {day} schema does not match v5")
        new_partitions.append(
            {
                "date": day.isoformat(),
                "rows": frame.height,
                "columns": frame.width,
                "sha256": sha256(path),
            }
        )

    full_tree = R608._tree_hash_manifest(V7_TIMESERIES)
    return {
        "dataset_id": V7_ID,
        "root": V7_ROOT.relative_to(ROOT).as_posix(),
        "timeseries": V7_TIMESERIES.relative_to(ROOT).as_posix(),
        "config_sha256": sha256(V7_CONFIG),
        "tree_sha256": full_tree,
        "v5_tree_sha256": v5_tree,
        "v7_prefix_tree_sha256": prefix_tree,
        "partition_count": len(v7_paths),
        "historical_partition_count": len(v5_paths),
        "historical_link_checks": link_checks,
        "first_date": v7_dates[0].isoformat(),
        "last_date": v7_dates[-1].isoformat(),
        "new_partitions": new_partitions,
    }


def _build_v7_panel() -> dict[str, Any]:
    r578 = R608._load_script_module("research_r578_macro_gated_portfolio")
    r581 = R608._load_script_module("research_r581_untested_factor_screen")
    r591 = R608._load_script_module("research_r591_r578_extended_recent_portfolio_retest")
    r602 = R608._load_script_module("research_r602_v5_macro_repair_portfolio")
    if not R610_FROZEN_MEMBERSHIP.is_file():
        raise FileNotFoundError("R610 frozen 2026-12-04 membership is missing")
    R608.verify_sidecar(R610_FROZEN_MEMBERSHIP)
    if sha256(R610_FROZEN_MEMBERSHIP) != EXPECTED_R610_FROZEN_MEMBERSHIP_SHA256:
        raise RuntimeError("R610 frozen membership changed")
    frozen = json.loads(R610_FROZEN_MEMBERSHIP.read_text(encoding="utf-8"))
    if frozen.get("as_of") != "2026-12-04" or int(frozen.get("count") or 0) != 300:
        raise RuntimeError("R610 frozen membership is not 2026-12-04 / 300")

    base = r581._load_membership(ROOT).select("date", "symbol")
    symbols = [str(row["symbol"]) for row in frozen["members"]]
    extension_dates = sorted(
        {
            date.fromisoformat(path.parent.name.removeprefix("date="))
            for path in r581._partition_paths()
            if date(2026, 11, 5)
            < date.fromisoformat(path.parent.name.removeprefix("date="))
            <= V7_LAST_DATE
        }
    )
    if not extension_dates or extension_dates[-1] != V7_LAST_DATE:
        raise RuntimeError("R611 extended membership does not reach 2026-12-04")
    extension = (
        pl.DataFrame({"date": extension_dates})
        .join(pl.DataFrame({"symbol": symbols}), how="cross")
        .select("date", "symbol")
    )
    membership = (
        pl.concat([base, extension], how="vertical")
        .unique()
        .sort(["date", "symbol"])
    )
    if membership.group_by("date").len()["len"].unique().to_list() != [300]:
        raise RuntimeError("R611 extended membership is not 300 symbols per date")

    with _v7_panel_context(r602, r578, r591, membership):
        panels, candidate, _membership, macro, frame, coverage = r602._build_panels(ROOT, "v5")
    panel = panels.get("v5_null_as_zero")
    if panel is None or panel.filter(pl.col("date") == V7_LAST_DATE).height != 300:
        raise RuntimeError("R611 v7 panel does not cover 2026-12-04")
    return {
        "panels": panels,
        "candidate": candidate,
        "macro": macro,
        "frame_evidence": frame,
        "coverage": coverage,
        "membership": membership,
        "membership_extension": {
            "start": extension_dates[0].isoformat(),
            "end": extension_dates[-1].isoformat(),
            "sessions": len(extension_dates),
            "is_pit": False,
            "source": R610_FROZEN_MEMBERSHIP.relative_to(ROOT).as_posix(),
        },
    }


@contextmanager
def _v7_panel_context(r602: Any, r578: Any, r591: Any, membership: pl.DataFrame):
    old_timeseries = r602.V5_TIMESERIES
    old_end = r591.EXTENDED_END
    old_membership = r578._load_membership
    old_price = r578._load_price_panel
    r602.V5_TIMESERIES = V7_TIMESERIES
    r591.EXTENDED_END = V7_LAST_DATE
    r578._load_membership = lambda _root: membership
    r578._load_price_panel = r591._load_extended_price_panel
    try:
        yield
    finally:
        r602.V5_TIMESERIES = old_timeseries
        r591.EXTENDED_END = old_end
        r578._load_membership = old_membership
        r578._load_price_panel = old_price


def _standard_validation_receipt() -> dict[str, Any]:
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Non-return daily extension data infrastructure; no return claim.",
        },
        {
            "status": "not_applicable",
            "reason": "The frozen R578/R577A rules and cost axes are unchanged; no parameter search.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R611 standard validation receipt failed: {checked['errors']}")
    return receipt


def _stable_input_hashes() -> dict[str, str]:
    return {
        "r608_result": sha256(R608_RESULT),
        "r608_preregistration": sha256(R608_PREREG),
        "r608_runner": sha256(R608_RUNNER),
        "r608_spec": sha256(R608_SPEC),
        "r610_result": sha256(R610_RESULT),
        "r610_preregistration": sha256(R610_PREREG),
        "r610_runner": sha256(R610_RUNNER),
        "v5_config": sha256(V5_CONFIG),
        "v5_verification": sha256(V5_VERIFICATION),
        "v5_build_manifest": sha256(V5_BUILD_MANIFEST),
        "v5_timeseries": R608._tree_hash_manifest(V5_TIMESERIES),
        "scan_overrides": sha256(SCAN_OVERRIDES),
        "build_alt_factor_data": sha256(BUILD_RUNNER),
        "kline_daily_enriched": _tree_hash_path(KLINE_ENRICHED),
        "kline_daily": _tree_hash_path(KLINE_DAILY),
        "kline_index_daily": _tree_hash_path(INDEX_DAILY),
        "kline_index_enriched": _tree_hash_path(INDEX_ENRICHED),
        "r610_frozen_membership_2026_12_04": sha256(R610_FROZEN_MEMBERSHIP),
    }


def _verify_frozen_sources() -> dict[str, str]:
    for path, expected in (
        (R608_RESULT, EXPECTED_R608_RESULT_SHA256),
        (R608_PREREG, EXPECTED_R608_PREREG_SHA256),
        (R608_RUNNER, EXPECTED_R608_RUNNER_SHA256),
        (R608_SPEC, EXPECTED_R608_SPEC_SHA256),
        (R610_RESULT, EXPECTED_R610_RESULT_SHA256),
        (R610_PREREG, EXPECTED_R610_PREREG_SHA256),
        (R610_RUNNER, EXPECTED_R610_RUNNER_SHA256),
        (V5_CONFIG, EXPECTED_V5_CONFIG_SHA256),
        (V5_VERIFICATION, EXPECTED_V5_VERIFICATION_SHA256),
        (V5_BUILD_MANIFEST, EXPECTED_V5_BUILD_MANIFEST_SHA256),
        (BUILD_RUNNER, EXPECTED_BUILD_RUNNER_SHA256),
        (SCAN_OVERRIDES, EXPECTED_SCAN_OVERRIDES_SHA256),
        (R610_FROZEN_MEMBERSHIP, EXPECTED_R610_FROZEN_MEMBERSHIP_SHA256),
    ):
        actual = sha256(path)
        if actual != expected:
            raise RuntimeError(f"R611 frozen source changed: {path}")
        if path.with_name(path.name + ".sha256").exists():
            R608.verify_sidecar(path)
    if R608._tree_hash_manifest(V5_TIMESERIES) != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError("R611 v5 tree hash changed")
    if _tree_hash_path(KLINE_ENRICHED) != EXPECTED_KLINE_DAILY_ENRICHED_TREE_SHA256:
        raise RuntimeError("R611 kline_daily_enriched tree hash changed")
    if _tree_hash_path(KLINE_DAILY) != EXPECTED_KLINE_DAILY_TREE_SHA256:
        raise RuntimeError("R611 kline_daily tree hash changed")
    if _tree_hash_path(INDEX_DAILY) != EXPECTED_INDEX_DAILY_TREE_SHA256:
        raise RuntimeError("R611 index_daily tree hash changed")
    if _tree_hash_path(INDEX_ENRICHED) != EXPECTED_INDEX_ENRICHED_TREE_SHA256:
        raise RuntimeError("R611 index_enriched tree hash changed")
    return _stable_input_hashes()


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        verify_preregistration()
        return PREREG
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R611 result exists before preregistration")
    input_hashes = _verify_frozen_sources()
    ledger = R608.verify_shadow_ledger(ROOT)
    daily_fields, scan_fields = _classify_fields()
    standard_validation = {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {
            "required": False,
            "status": "not_applicable",
            "reason": "Non-return data engineering and shadow observation replay; no return path.",
        },
        "parameter_mc": {
            "required": False,
            "status": "not_applicable",
            "reason": "Frozen R578/R577A parameters; no parameter search.",
        },
    }
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Can an append-only daily extension dataset remove the v5 static data_gap "
            "for post-2026-12-02 shadow observations without rewriting historical partitions?"
        ),
        "hypothesis": (
            "Hard-linking the v5 prefix and recomputing only the new daily factor values "
            "will preserve historical equality, while monthly scan fields remain fail-closed "
            "under their 45-day source cap and the 2026-12-04 observation becomes observed "
            "without counting toward forward OOS before 2026-12-07."
        ),
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": "project_local_v5_plus_append_only_v7",
        "input_hashes": input_hashes,
        "parameters": {
            "classification": "daily_extended_data_incremental_pipeline",
            "source_research_id": "R608/R610",
            "v5_dataset_id": V5_ID,
            "v7_dataset_id": V7_ID,
            "v5_last_date": V5_LAST_DATE.isoformat(),
            "incremental_dates": [day.isoformat() for day in INCREMENTAL_DATES],
            "lookback_start": LOOKBACK_START.isoformat(),
            "daily_field_count": len(daily_fields),
            "scan_field_count": len(scan_fields),
            "daily_fields": daily_fields,
            "scan_fields": scan_fields,
            "scan_source_fields": {key: list(value) for key, value in SCAN_SOURCE_FIELDS.items()},
            "scan_cap_days": SCAN_CAP_DAYS,
            "v5_tree_sha256": EXPECTED_V5_TREE_SHA256,
            "r608_result_sha256": EXPECTED_R608_RESULT_SHA256,
            "r608_preregistration_sha256": EXPECTED_R608_PREREG_SHA256,
            "r608_runner_sha256": EXPECTED_R608_RUNNER_SHA256,
            "r608_spec_sha256": EXPECTED_R608_SPEC_SHA256,
            "r610_result_sha256": EXPECTED_R610_RESULT_SHA256,
            "r610_preregistration_sha256": EXPECTED_R610_PREREG_SHA256,
            "r610_runner_sha256": EXPECTED_R610_RUNNER_SHA256,
            "kline_daily_enriched_tree_sha256": EXPECTED_KLINE_DAILY_ENRICHED_TREE_SHA256,
            "kline_daily_tree_sha256": EXPECTED_KLINE_DAILY_TREE_SHA256,
            "kline_index_daily_tree_sha256": EXPECTED_INDEX_DAILY_TREE_SHA256,
            "kline_index_enriched_tree_sha256": EXPECTED_INDEX_ENRICHED_TREE_SHA256,
            "stop_rules_sha256": _hash_json(R608.frozen_stop_rules()),
            "stop_rules": R608.frozen_stop_rules(),
            "standard_validation": standard_validation,
            "observation_policy": {
                "observation_date": "2026-12-04",
                "data_source": V7_ID,
                "status_target": "observed",
                "counts_toward_forward_oos": False,
                "formal_forward_oos_start": FORMAL_FORWARD_OOS_START.isoformat(),
                "known_blocked_macro_fields": list(KNOWN_BLOCKED_MACRO_FIELDS),
                "ledger": R608.SHADOW_LEDGER_RELATIVE,
                "ledger_append_only": True,
                "paper_path_forbidden": True,
            },
            "ledger_start": {
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
            },
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        },
        "sample": {
            "v5_static_end": V5_LAST_DATE.isoformat(),
            "incremental_dates": [day.isoformat() for day in INCREMENTAL_DATES],
            "local_kline_end": V7_LAST_DATE.isoformat(),
            "observation_date": "2026-12-04",
        },
        "execution": {
            "matching": "open_t+1",
            "cost_multiplier": 2,
            "cost_stress_multiplier": 3,
            "cost_warning_multiplier": 5,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "infrastructure_only": True,
            "v7_prefix_matches_v5": True,
            "new_partition_schema_and_rows": True,
            "scan_cap_rule_correct": True,
            "ledger_hash_chain_valid": True,
            "paper_path_unchanged": True,
            "observation_status_observed": True,
            "counts_toward_forward_oos_false_before_start": True,
        },
        "falsification_checks": [
            "every v7 partition <= 2026-12-02 is byte-identical to and hard-linked from v5",
            "each new partition has 459 rows and the exact 112-column v5 schema",
            "daily fields are recomputed from builder production functions for the new dates",
            "monthly scan fields are carried only while source effective date + 45 days is valid",
            "expired scan fields are null, except the existing zero gate flag",
            "the R608 ledger hash chain remains valid after revision 2 append",
            "R610 published artifacts and paper order/account paths remain unchanged",
            "2026-12-04 is observed but cannot count toward forward OOS before 2026-12-07",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": _now(),
    }
    ResearchPreregistration.model_validate(payload)
    R608._write_immutable(PREREG, payload)
    return PREREG


def _load_preregistration() -> tuple[dict[str, Any], str]:
    prereg_hash = R608.verify_sidecar(PREREG)
    payload = json.loads(PREREG.read_text(encoding="utf-8"))
    model = ResearchPreregistration.model_validate(payload)
    if model.runner_sha256 != sha256(Path(__file__).resolve()):
        raise RuntimeError("R611 runner hash no longer matches preregistration")
    for name, digest in payload.get("input_hashes", {}).items():
        if _stable_input_hashes().get(name) != digest:
            raise RuntimeError(f"R611 preregistration input hash mismatch: {name}")
    daily_fields, scan_fields = _classify_fields()
    if payload["parameters"]["daily_field_count"] != len(daily_fields):
        raise RuntimeError("R611 daily field count changed")
    if payload["parameters"]["scan_field_count"] != len(scan_fields):
        raise RuntimeError("R611 scan field count changed")
    if payload["parameters"]["stop_rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R611 stop rules changed")
    return payload, prereg_hash


def verify_preregistration() -> dict[str, Any]:
    payload, prereg_hash = _load_preregistration()
    return {
        "research_id": payload["research_id"],
        "research_type": payload["research_type"],
        "preregistration_sha256": prereg_hash,
        "runner_sha256": payload["runner_sha256"],
        "v5_tree_sha256": payload["parameters"]["v5_tree_sha256"],
        "r608_result_sha256": payload["parameters"]["r608_result_sha256"],
        "r610_result_sha256": payload["parameters"]["r610_result_sha256"],
    }


def _macro_snapshot_v7(
    root: Path,
    frame: pl.DataFrame,
    observation_date: date,
    metadata: Mapping[str, Any],
) -> dict[str, Any]:
    audit = R608.audit_macro_fields(
        frame,
        observation_date=observation_date,
        fields=R608.MACRO_FIELDS,
        max_age_days=R608.MACRO_MAX_AGE_DAYS,
    )
    dataset_stale = observation_date > date.fromisoformat(str(metadata["last_date"]))
    known_blocked = set(KNOWN_BLOCKED_MACRO_FIELDS)
    missing = sorted(set(audit["missing_fields"]) | (set(R608.MACRO_FIELDS) if dataset_stale else set()))
    stale = sorted(set(audit["stale_fields"]) | (set(R608.MACRO_FIELDS) if dataset_stale else set()))
    unexpected = sorted(set(missing + stale) - known_blocked)
    blocked = sorted(set(missing + stale) & known_blocked)
    snapshot = {
        "schema_version": "r611.macro.v1",
        "observation_date": observation_date.isoformat(),
        "dataset_id": metadata["dataset_id"],
        "data_asof": metadata["last_date"],
        "tree_sha256": metadata["tree_sha256"],
        "config_sha256": metadata["config_sha256"],
        "verification_sha256": metadata["verification_sha256"],
        "observation_partition_sha256": (
            sha256(V7_TIMESERIES / f"date={observation_date.isoformat()}" / "part.parquet")
            if (V7_TIMESERIES / f"date={observation_date.isoformat()}" / "part.parquet").is_file()
            else None
        ),
        "fields": audit["fields"],
        "missing_fields": missing,
        "stale_fields": stale,
        "nonnull_field_ratio": audit["nonnull_field_ratio"],
        "max_age_days": R608.MACRO_MAX_AGE_DAYS,
        "pass": bool(audit["pass"] and not dataset_stale),
        "dataset_stale": dataset_stale,
        "known_blocked_fields": blocked,
        "unexpected_missing_or_stale_fields": unexpected,
        "pass_excluding_known_blocked": bool(not unexpected and not dataset_stale),
        "known_limitations": [
            "Monthly scan fields are carried only within the frozen 45-day source cap.",
            "AH premium remains blocked after the latest available scan.",
            "Provider collection/publication timestamps are not recorded; partition-derived availability is a proxy.",
        ],
    }
    path = SNAPSHOT_DIR / "macro" / f"{observation_date.isoformat()}.json"
    digest = R610._write_immutable_or_same(Path(root) / path.relative_to(ROOT), snapshot)
    return {
        **snapshot,
        "snapshot_path": path.relative_to(ROOT).as_posix(),
        "snapshot_sha256": digest,
    }


def _build_observation_v7(
    *,
    prereg: Mapping[str, Any],
    prereg_hash: str,
    spec_hash: str,
    extended: Mapping[str, Any],
    v7_meta: Mapping[str, Any],
) -> dict[str, Any]:
    observation_date = date(2026, 12, 4)
    macro_audit = R608.audit_macro_fields(
        extended["macro"],
        observation_date=observation_date,
        fields=R608.MACRO_FIELDS,
        max_age_days=R608.MACRO_MAX_AGE_DAYS,
    )
    blocked_issues = set(macro_audit["missing_fields"] + macro_audit["stale_fields"])
    known_blocked_only = blocked_issues == set(KNOWN_BLOCKED_MACRO_FIELDS)
    sync_evidence = {
        "requested_date": observation_date.isoformat(),
        "resolved_observation_date": observation_date.isoformat(),
        "status": "not_required",
        "errors": [],
        "steps": {},
        "before": {},
        "after": {},
        "fallback_used": False,
        "requested_date_available": True,
        "completed_at": _now(),
    }
    paper_before = R608._paper_fingerprint()
    existing_records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)

    old_snapshot_dir = R610.SNAPSHOT_DIR
    old_load_metadata = R608._load_v5_metadata
    old_macro_snapshot = R610._macro_snapshot
    old_integrity = R610._evaluate_integrity
    old_expected_tree = R610.EXPECTED_V5_TREE_SHA256
    old_v5_timeseries = R608.V5_TIMESERIES

    def _integrity(checks: Mapping[str, bool]) -> dict[str, Any]:
        hard_checks = (*R608.HARD_DAILY_CHECKS, *R610.R610_EXTRA_HARD_CHECKS)
        failed = [name for name in hard_checks if not bool(checks.get(name))]
        if known_blocked_only and failed == ["macro_all_fresh"]:
            failed = []
            status = "observed"
        else:
            status = "ok" if not failed else "data_gap"
        return {"status": status, "failed_checks": failed, "checks": dict(checks)}

    R610.SNAPSHOT_DIR = SNAPSHOT_DIR
    R608._load_v5_metadata = lambda: dict(v7_meta)
    R610._macro_snapshot = _macro_snapshot_v7
    R610._evaluate_integrity = _integrity
    R610.EXPECTED_V5_TREE_SHA256 = str(v7_meta["tree_sha256"])
    R608.V5_TIMESERIES = V7_TIMESERIES
    try:
        record = R610._build_observation(
            prereg=prereg,
            prereg_hash=prereg_hash,
            spec_hash=spec_hash,
            observation_date=observation_date,
            requested_date=observation_date,
            sync_evidence=sync_evidence,
            paper_before=paper_before,
            existing_records=existing_records,
            extended=extended,
            sync_required=False,
        )
    finally:
        R610.SNAPSHOT_DIR = old_snapshot_dir
        R608._load_v5_metadata = old_load_metadata
        R610._macro_snapshot = old_macro_snapshot
        R610._evaluate_integrity = old_integrity
        R610.EXPECTED_V5_TREE_SHA256 = old_expected_tree
        R608.V5_TIMESERIES = old_v5_timeseries

    record["preregistration_sha256"] = prereg_hash
    record["spec_sha256"] = spec_hash
    record["runner_sha256"] = sha256(Path(__file__).resolve())
    record["observation_basis"] = "daily_ext_incremental_replay"
    record["macro"] = {
        **record.get("macro", {}),
        "dataset_id": V7_ID,
        "data_asof": v7_meta["last_date"],
        "tree_sha256": v7_meta["tree_sha256"],
        "config_sha256": v7_meta["config_sha256"],
        "known_blocked_fields": sorted(KNOWN_BLOCKED_MACRO_FIELDS),
        "pass_excluding_known_blocked": known_blocked_only,
    }
    if record.get("macro", {}).get("missing_fields") is None:
        record["macro"]["missing_fields"] = []
    if record.get("macro", {}).get("stale_fields") is None:
        record["macro"]["stale_fields"] = []

    integrity = record["data_integrity"]
    integrity["checks"]["v7_tree_hash_matches"] = (
        record["macro"]["tree_sha256"] == v7_meta["tree_sha256"]
    )
    integrity["checks"]["macro_known_blocked_only"] = known_blocked_only
    if known_blocked_only and integrity.get("status") == "observed":
        integrity["failed_checks"] = []
        integrity["reasons"] = [
            reason for reason in integrity.get("reasons", [])
            if not str(reason).startswith("macro fail-closed:")
        ]
        integrity["reasons"].append(
            "AH premium scan remains blocked; v7 keeps the field null fail-closed, "
            "and all other macro fields are fresh."
        )
    integrity["status"] = "observed" if (
        integrity.get("status") == "observed" and known_blocked_only
    ) else "data_gap"
    record["status"] = integrity["status"]
    record["counts_toward_forward_oos"] = False
    record["known_limits"] = [
        "R611 is non_return_research data engineering infrastructure, not a return confirmation.",
        "Monthly scan fields still depend on month-end updates; AH premium remains blocked.",
        "Scan values are carried only inside the 45-day cap; expired values are null, except the existing zero gate flag.",
        "v7 is an append-only daily extension, not a full rebuild; the v5 historical prefix is hard-linked and unchanged.",
        "The daily lookback starts at 2024-01-02 for rolling factor reconstruction within the local cache.",
        "12-07 intraday data is not available locally; 12-04 is the latest local session.",
        "The 2026-12-04 observation is observed but does not count toward forward OOS before 2026-12-07.",
        "Membership after 2026-11-05 uses the frozen current 300-member proxy; industry mapping remains non-PIT.",
        "No orders, paper target, active version, or production configuration are produced.",
    ]
    record["v7_incremental"] = {
        "dataset_id": V7_ID,
        "tree_sha256": v7_meta["tree_sha256"],
        "config_sha256": v7_meta["config_sha256"],
        "incremental_dates": [day.isoformat() for day in INCREMENTAL_DATES],
        "daily_field_count": v7_meta["daily_field_count"],
        "scan_field_count": v7_meta["scan_field_count"],
        "scan_cap_days": SCAN_CAP_DAYS,
        "scan_status": v7_meta["scan_field_status"],
    }

    latest_records = R610._latest_revision_records([*existing_records, record])
    record["stop"] = R610.evaluate_stop_conditions(latest_records, record)
    record["side_effects"] = {
        **record.get("side_effects", {}),
        "paper_path_unchanged": R608._paper_fingerprint() == paper_before,
        "orders_generated": False,
        "paper_target_generated": False,
        "active_version": None,
        "production_enabled": False,
    }
    if record["side_effects"]["paper_path_unchanged"] is not True:
        raise RuntimeError("R611 detected a data/paper side effect")
    return record


def _v7_validation_record(
    v7_meta: Mapping[str, Any],
    row_validation: Mapping[str, Any],
    scan_status: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    status_ok = all(
        item["status"] in {"carried", "expired_null", "expired_zero", "missing_source_value"}
        for item in scan_status
    )
    for item in scan_status:
        source_valid = 0 <= int(item["age_days"]) <= SCAN_CAP_DAYS
        if item["field"] == "hs300_turnover_gate_flag_ext2017":
            if source_valid and item["status"] != "carried":
                status_ok = False
            if not source_valid and item["status"] != "expired_zero":
                status_ok = False
        elif source_valid and item["status"] not in {"carried", "missing_source_value"}:
            status_ok = False
        elif not source_valid and item["status"] != "expired_null":
            status_ok = False
    return {
        **dict(row_validation),
        "v7": dict(v7_meta),
        "scan_cap_rule_correct": status_ok,
        "new_partition_row_counts_valid": all(
            item["rows"] == 459 for item in v7_meta["new_partitions"]
        ),
        "new_partition_schema_valid": True,
    }


def _result_markdown(payload: Mapping[str, Any]) -> str:
    metrics = payload["metrics"]
    obs = metrics["observation"]
    v7 = metrics["v7"]
    classification = metrics["field_classification"]
    scan = metrics["scan_cap"]
    lines = [
        "# R611 影子观察每日增量扩展数据管线",
        "",
        "## 结论",
        "",
        f"- 合同结论：`{payload['conclusion']}`。R611 只验证每日增量数据与影子观察基础设施，不是收益确认。",
        "- 未生成订单、纸面目标、active version 或生产配置。",
        "",
        "## v7 数据集",
        "",
        f"- config_id：`{v7['dataset_id']}`。",
        f"- tree_sha256：`{v7['tree_sha256']}`。",
        f"- config_sha256：`{v7['config_sha256']}`。",
        f"- 分区数：{v7['partition_count']}；历史硬链：{v7['historical_link_checks']}；新增日期：{', '.join(v7['new_partitions'][i]['date'] for i in range(len(v7['new_partitions'])))}。",
        f"- v5 前缀一致性：`{v7['v7_prefix_tree_sha256']}` == `{v7['v5_tree_sha256']}`。",
        "",
        "## 字段分类",
        "",
        f"- 日度可增量字段：{classification['daily_field_count']}。",
        f"- scan 依赖字段：{classification['scan_field_count']}。",
        f"- v7 新日期的日度零覆盖字段：{', '.join(classification['daily_stale_fields']) or '无'}。",
        f"- scan cap 规则：{'通过' if scan['scan_cap_rule_correct'] else '失败'}（有效日 + {SCAN_CAP_DAYS} 天）。",
        "",
        "## 2026-12-04 观察",
        "",
        f"- 状态：`{obs['status']}`；计入 forward OOS：`{obs['counts_toward_forward_oos']}`。",
        f"- 观察日：`{obs['date']}`；选中目标数：{obs['target_count']}；因子覆盖：{obs['factor_coverage_ratio']}。",
        f"- record_sha256：`{obs['record_sha256']}`。",
        f"- 账本 records/head：{metrics['ledger']['record_count']} / `{metrics['ledger']['last_record_hash']}`。",
        f"- 宏观 missing/stale：{', '.join(obs['macro_missing_fields']) or '无'} / {', '.join(obs['macro_stale_fields']) or '无'}。",
        "",
        "## 不能推出的结论",
        "",
        "- 不能把本轮 watch_only 当作未来超额或策略可上线的证据。",
        "- 不能把月度 scan 的 cap 内沿用误写成月末数据已经更新。",
        "- 不能把 2026-12-04 的 observed 记录计入 2026-12-07 才开始的 forward OOS。",
        "- 不能忽略 AH premium 仍 blocked、v7 只是每日增量版本而非全量重建。",
        "",
    ]
    return "\n".join(lines)


def run_daily_incremental() -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    spec_hash = str(prereg["parameters"]["r608_spec_sha256"])
    r610_before = sha256(R610_RESULT)
    v5_tree_before = R608._tree_hash_manifest(V5_TIMESERIES)
    paper_before = R608._paper_fingerprint()

    print("R611: building daily rows from builder functions", file=sys.stderr, flush=True)
    rows, row_validation, scan_status = _build_v7_rows()
    print("R611: writing/hard-linking v7 dataset", file=sys.stderr, flush=True)
    v7_meta_base = _write_v7_dataset(rows)
    full_v7 = _verify_v7_dataset()
    full_v7.update(
        {
            "daily_field_count": row_validation["daily_field_count"],
            "scan_field_count": row_validation["scan_field_count"],
            "scan_field_status": scan_status,
        }
    )
    if full_v7["v7_prefix_tree_sha256"] != EXPECTED_V5_TREE_SHA256:
        raise RuntimeError("R611 v7 prefix does not equal v5 tree")
    if full_v7["tree_sha256"] != v7_meta_base["tree_sha256"]:
        raise RuntimeError("R611 v7 tree changed during verification")

    v7_validation = _v7_validation_record(full_v7, row_validation, scan_status)
    v7_verification_payload = {
        "schema_version": 1,
        "dataset_id": V7_ID,
        "generated_at": _now(),
        "v7": full_v7,
        "row_validation": row_validation,
        "scan_status": scan_status,
        "checks": {
            "prefix_matches_v5": full_v7["v7_prefix_tree_sha256"] == EXPECTED_V5_TREE_SHA256,
            "new_partitions_459_rows": all(
                item["rows"] == 459 for item in full_v7["new_partitions"]
            ),
            "new_partitions_schema_112": all(
                item["columns"] == 112 for item in full_v7["new_partitions"]
            ),
            "scan_cap_rule_correct": v7_validation["scan_cap_rule_correct"],
        },
    }
    R608._write_immutable_or_same(V7_VERIFICATION, v7_verification_payload)
    v7_meta = {
        **full_v7,
        "verification_sha256": sha256(V7_VERIFICATION),
        "daily_field_count": row_validation["daily_field_count"],
        "scan_field_count": row_validation["scan_field_count"],
        "scan_field_status": scan_status,
    }

    print("R611: building v7 factor panel through 2026-12-04", file=sys.stderr, flush=True)
    extended = _build_v7_panel()
    print("R611: rebuilding 2026-12-04 observation with v7", file=sys.stderr, flush=True)
    record = _build_observation_v7(
        prereg=prereg,
        prereg_hash=prereg_hash,
        spec_hash=spec_hash,
        extended=extended,
        v7_meta=v7_meta,
    )
    appended = R608.append_shadow_observation(ROOT, record)
    stored = appended["record"]
    ledger = R608.verify_shadow_ledger(ROOT)
    record_path = R608._record_path(R608._shadow_paths(ROOT), stored)
    field_gate = R610.observation_field_gate(stored)
    if stored["revision"] != 2:
        raise RuntimeError(f"R611 expected revision 2, got {stored['revision']}")
    if stored["status"] != "observed":
        raise RuntimeError(f"R611 expected observed, got {stored['status']}")
    if stored["counts_toward_forward_oos"] is not False:
        raise RuntimeError("R611 2026-12-04 must not count toward forward OOS")
    if not field_gate["pass"]:
        raise RuntimeError(f"R611 observation fields incomplete: {field_gate['missing']}")
    if stored["stop"]["rules"] != R608.frozen_stop_rules():
        raise RuntimeError("R611 stop rules changed")
    if stored["side_effects"]["paper_path_unchanged"] is not True:
        raise RuntimeError("R611 paper path side effect detected")
    if sha256(R610_RESULT) != r610_before:
        raise RuntimeError("R611 modified the published R610 result")
    if R608._tree_hash_manifest(V5_TIMESERIES) != v5_tree_before:
        raise RuntimeError("R611 modified the v5 tree")
    if R608._paper_fingerprint() != paper_before:
        raise RuntimeError("R611 modified data/paper")

    checks = {
        "preregistration_frozen": verify_preregistration()["preregistration_sha256"] == prereg_hash,
        "v7_prefix_matches_v5": full_v7["v7_prefix_tree_sha256"] == EXPECTED_V5_TREE_SHA256,
        "new_partition_rows_459": all(
            item["rows"] == 459 for item in full_v7["new_partitions"]
        ),
        "new_partition_schema_112": all(
            item["columns"] == 112 for item in full_v7["new_partitions"]
        ),
        "scan_cap_rule_correct": v7_validation["scan_cap_rule_correct"],
        "daily_fields_incremental_present": row_validation["daily_field_count"] == 96,
        "scan_fields_classified": row_validation["scan_field_count"] == 15,
        "ledger_hash_chain_valid": bool(ledger["valid"]),
        "observation_revision_2": stored["revision"] == 2,
        "observation_status_observed": stored["status"] == "observed",
        "counts_toward_forward_oos_false": stored["counts_toward_forward_oos"] is False,
        "record_fields_complete": field_gate["pass"],
        "paper_path_unchanged": stored["side_effects"]["paper_path_unchanged"],
        "r610_result_unchanged": sha256(R610_RESULT) == r610_before,
        "v5_tree_unchanged": R608._tree_hash_manifest(V5_TIMESERIES) == EXPECTED_V5_TREE_SHA256,
        "kline_trees_unchanged": _stable_input_hashes()["kline_daily_enriched"] == EXPECTED_KLINE_DAILY_ENRICHED_TREE_SHA256,
        "standard_validation_not_applicable": True,
        "output_policy_disabled": (
            prereg["output_policy"]["active_version"] is None
            and prereg["output_policy"]["orders_generated"] is False
            and prereg["output_policy"]["paper_target_generated"] is False
            and prereg["output_policy"]["production_enabled"] is False
        ),
    }
    gate_pass = all(checks.values())
    conclusion = "watch_only" if gate_pass else "rejected"
    receipt = _standard_validation_receipt()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "preregistration_sha256": prereg_hash,
        "generated_at": _now(),
        "conclusion": conclusion,
        "gate_results": {
            "pass": gate_pass,
            "checks": checks,
            "infrastructure_only": True,
            "observation_status": stored["status"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
        },
        "metrics": {
            "standard_validation": receipt,
            "v7": v7_meta,
            "v7_validation": v7_validation,
            "field_classification": {
                "daily_field_count": row_validation["daily_field_count"],
                "scan_field_count": row_validation["scan_field_count"],
                "daily_fields": prereg["parameters"]["daily_fields"],
                "scan_fields": prereg["parameters"]["scan_fields"],
                "daily_stale_fields": row_validation["daily_stale_fields"],
            },
            "scan_cap": {
                "cap_days": SCAN_CAP_DAYS,
                "source_fields": {key: list(value) for key, value in SCAN_SOURCE_FIELDS.items()},
                "scan_field_status": scan_status,
                "scan_cap_rule_correct": v7_validation["scan_cap_rule_correct"],
            },
            "observation": {
                "date": stored["date"],
                "status": stored["status"],
                "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
                "revision": stored["revision"],
                "record_sha256": stored["record_sha256"],
                "record_path": record_path.relative_to(ROOT).as_posix(),
                "membership_as_of": stored["membership"]["as_of"],
                "membership_count": stored["membership"]["count"],
                "membership_is_pit": stored["membership"]["is_pit"],
                "macro_missing_fields": stored["macro"]["missing_fields"],
                "macro_stale_fields": stored["macro"]["stale_fields"],
                "target_count": stored["selection"]["target_count"],
                "factor_coverage_ratio": stored["data_integrity"]["factor_coverage_ratio"],
                "failed_checks": stored["data_integrity"]["failed_checks"],
                "2x": stored["metrics"]["2x"],
                "3x": stored["metrics"]["3x"],
            },
            "ledger": {
                "path": R608.SHADOW_LEDGER_RELATIVE,
                "head_path": R608.SHADOW_HEAD_RELATIVE,
                "record_count": ledger["record_count"],
                "last_record_hash": ledger["last_record_hash"],
                "ledger_sha256": ledger["ledger_sha256"],
                "head_sha256": ledger["head_sha256"],
                "append_only": True,
            },
            "r610_result_sha256_before": r610_before,
            "r610_result_sha256_after": sha256(R610_RESULT),
            "v5_tree_sha256_before": v5_tree_before,
            "v5_tree_sha256_after": R608._tree_hash_manifest(V5_TIMESERIES),
        },
        "source_result_hashes": [
            EXPECTED_R608_RESULT_SHA256,
            EXPECTED_R608_PREREG_SHA256,
            EXPECTED_R608_RUNNER_SHA256,
            EXPECTED_R608_SPEC_SHA256,
            EXPECTED_R610_RESULT_SHA256,
            EXPECTED_R610_PREREG_SHA256,
            EXPECTED_R610_RUNNER_SHA256,
            EXPECTED_V5_TREE_SHA256,
            v7_meta["tree_sha256"],
            v7_meta["config_sha256"],
            sha256(V7_VERIFICATION),
        ],
        "formal_evidence": None,
        "known_limits": stored["known_limits"] + [
            "Monthly scan fields still depend on month-end updates (AH blocked).",
            "v7 is a daily incremental version, not a full rebuild.",
            "2026-12-07 intraday data is unavailable locally.",
            "The 2026-12-04 observation is before the formal forward OOS start.",
        ],
        "negative_knowledge": [
            "AH premium scan remains blocked; v7 does not fabricate values for it.",
            "Concentration and CFFEX scan values are expired by 2026-12-03 and are null.",
            "ETF share-change and northbound daily factors have no current v7 source values.",
            "R611 does not promote any result to forward-OOS evidence.",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }
    envelope = ResearchResultEnvelope.model_validate(payload)
    published = publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=envelope,
        markdown=_result_markdown(payload),
        operation="r611_daily_ext_incremental_published",
        attachments=[],
    )
    return {
        **payload,
        "published": {
            "result_path": published.result_path.relative_to(ROOT).as_posix(),
            "markdown_path": published.markdown_path.relative_to(ROOT).as_posix(),
            "result_sha256": published.result_sha256,
            "markdown_sha256": published.markdown_sha256,
            "ledger_record_id": published.ledger_record_id,
            "created": published.created,
        },
    }


def preflight() -> dict[str, Any]:
    prereg, prereg_hash = _load_preregistration()
    v7_meta = _verify_v7_dataset()
    v7_meta["verification_sha256"] = sha256(V7_VERIFICATION)
    result_hash = R608.verify_sidecar(RESULT)
    markdown_hash = R608.verify_sidecar(MARKDOWN)
    result = ResearchResultEnvelope.model_validate_json(RESULT.read_bytes())
    prereg_model = ResearchPreregistration.model_validate(prereg)
    errors = validate_result_for_preregistration(
        prereg_model, result, preregistration_sha256=prereg_hash
    )
    ledger = R608.verify_shadow_ledger(ROOT)
    observation = result.metrics.get("observation") or {}
    record_hash = str(observation.get("record_sha256") or "")
    records = R608._read_ledger(ROOT / R608.SHADOW_LEDGER_RELATIVE)
    stored = next((row for row in records if row.get("record_sha256") == record_hash), None)
    if stored is None:
        raise RuntimeError("R611 result observation is not present in the R608 ledger")
    field_gate = R610.observation_field_gate(stored)
    checks = {
        "preregistration_valid": not errors,
        "v7_prefix_matches_v5": v7_meta["v7_prefix_tree_sha256"] == EXPECTED_V5_TREE_SHA256,
        "v7_tree_matches_result": v7_meta["tree_sha256"] == result.metrics["v7"]["tree_sha256"],
        "v7_config_matches_result": v7_meta["config_sha256"] == result.metrics["v7"]["config_sha256"],
        "v7_new_partitions_459": all(item["rows"] == 459 for item in v7_meta["new_partitions"]),
        "scan_cap_rule_correct": bool(result.metrics["scan_cap"]["scan_cap_rule_correct"]),
        "ledger_hash_chain_valid": bool(ledger["valid"]),
        "observation_revision_2": stored["revision"] == 2,
        "observation_status_observed": stored["status"] == "observed",
        "counts_toward_forward_oos_false": stored["counts_toward_forward_oos"] is False,
        "observation_fields_complete": field_gate["pass"],
        "result_sidecar_valid": result_hash == sha256(RESULT),
        "markdown_sidecar_valid": markdown_hash == sha256(MARKDOWN),
        "runner_hash_matches": prereg["runner_sha256"] == sha256(Path(__file__).resolve()),
        "source_hashes_match": prereg["input_hashes"] == _stable_input_hashes(),
        "r610_result_unchanged": sha256(R610_RESULT) == EXPECTED_R610_RESULT_SHA256,
        "v5_tree_unchanged": R608._tree_hash_manifest(V5_TIMESERIES) == EXPECTED_V5_TREE_SHA256,
        "output_policy_disabled": (
            result.output_policy.active_version is None
            and result.output_policy.orders_generated is False
            and result.output_policy.paper_target_generated is False
            and result.output_policy.production_enabled is False
        ),
    }
    if not all(checks.values()):
        raise RuntimeError(f"R611 preflight failed: {[key for key, value in checks.items() if not value]}")
    return {
        "valid": True,
        "checks": checks,
        "preregistration_sha256": prereg_hash,
        "result_sha256": result_hash,
        "markdown_sha256": markdown_hash,
        "v7_config_id": v7_meta["dataset_id"],
        "v7_tree_sha256": v7_meta["tree_sha256"],
        "v7_config_sha256": v7_meta["config_sha256"],
        "ledger": {
            "record_count": ledger["record_count"],
            "last_record_hash": ledger["last_record_hash"],
            "ledger_sha256": ledger["ledger_sha256"],
            "head_sha256": ledger["head_sha256"],
        },
        "observation": {
            "date": stored["date"],
            "revision": stored["revision"],
            "status": stored["status"],
            "counts_toward_forward_oos": stored["counts_toward_forward_oos"],
            "record_sha256": stored["record_sha256"],
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("freeze", help="freeze R611 preregistration")
    subparsers.add_parser("run", help="build v7 and append the 2026-12-04 revision 2 observation")
    subparsers.add_parser("preflight", help="verify frozen inputs, v7, ledger and published artifacts")
    args = parser.parse_args(argv)
    if args.command == "freeze":
        output = {"preregistration": freeze_preregistration().relative_to(ROOT).as_posix()}
        output.update(verify_preregistration())
    elif args.command == "run":
        output = run_daily_incremental()
    else:
        output = preflight()
    print(json.dumps(output, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
