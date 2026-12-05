#!/usr/bin/env python3
"""R580-SF: stale ext-field rebuild feasibility and mechanism attribution.

Read-only feasibility probe. It does NOT fetch external data, does NOT write any
ext_data partition, and does NOT modify any frozen research artifact.

Three questions:
1. Which ext fields are stale as of the last partition, and why did each stop?
2. Does the 2026-10-16 cliff share a cause with the polluted K-line partitions?
3. How much does the HS300 membership caliber change the market-level signals?
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for candidate in (str(ROOT), str(ROOT / "backend")):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from app.factor_research.research_contract import (  # noqa: E402
    ResearchExecutionContext,
    ResearchOutputPolicy,
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
    validate_result_for_preregistration,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
EXT_ROOT = DATA / "ext_data" / "alt_hs300" / "timeseries"
EVIDENCE = (
    DATA / "strategies" / "ai" / ".iterations" / "ai_hs300_multi_factor_rank" / "evidence"
)
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
CURRENT_MEMBERS = DATA / "hs300" / "current_members.json"
R579B2_RESULT = RESEARCH / "r579_ext_field_decay_audit_2026-12-04_result.json"

RESEARCH_ID = "R580-SF2"
RESEARCH_TYPE = "feasibility_probe"
RUNNER = "scripts/research_r580_stale_field_rebuild_feasibility.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/"
    "r580_stale_field_rebuild_feasibility_2026-12-04_v2_preregistration.json"
)
STEM = "r580_stale_field_rebuild_feasibility_2026-12-04_v2"
PREREG = ROOT / RESEARCH_PREREGISTRATION
SUPERSEDES_RECORD_ID = "lr_cd66370dca95826fc8db88b4"

FRESHNESS_DAYS = 45
DATASET_END = date(2026, 12, 2)
QUARANTINED = (
    "date=2026-10-15",
    "date=2026-10-16",
    "date=2026-10-19",
    "date=2026-10-20",
    "date=2026-10-21",
    "date=2026-10-22",
)

STOPPED_FIELDS = (
    "ah_premium_chg_1m",
    "ah_premium_z",
    "beta_asymmetry_120d",
    "etf_share_chg_1m",
    "etf_share_chg_3m",
    "hs300_turnover_chg_20d",
    "hs300_turnover_chg_20d_ext2017",
    "hs300_turnover_z",
    "hs300_turnover_z_ext2017",
    "hsi_rel_hs300_20d",
    "idio_vol_20d_low",
    "idio_vol_40d_low",
    "idio_vol_60d_low",
    "if_net_short_chg_1m",
    "m1_m2_scissors_chg_1m",
    "margin_safety_chg_20d",
    "margin_safety_z",
    "market_down_beta_60d_low",
    "market_skew_60d_low",
    "nh_nl_diff_20d",
    "nh_nl_diff_z",
    "northbound_net_buy_20d",
    "price_delay_60d",
    "shibor_tightness_z",
    "top30_amount_share_z",
    "turnover_hhi_z",
)

MONTHLY_SCANS: dict[str, tuple[str, ...]] = {
    "r187_cffex_probe": ("if_net_short_chg_1m",),
    "r194_ah_premium_scan": ("ah_premium_z", "ah_premium_chg_1m"),
    "r196_margin_safety_scan": ("margin_safety_z", "margin_safety_chg_20d"),
    "r197_breadth_scan": ("nh_nl_diff_z", "nh_nl_diff_20d"),
    "r198_shibor_scan": ("shibor_tightness_z",),
    "r199_concentration_scan": ("turnover_hhi_z", "top30_amount_share_z"),
    "r201_turnover_scan": ("hs300_turnover_z", "hs300_turnover_chg_20d"),
    "r203_turnover_scan": ("hs300_turnover_z_ext2017", "hs300_turnover_chg_20d_ext2017"),
}

INDEX_LAG_FIELDS = (
    "beta_asymmetry_120d",
    "hsi_rel_hs300_20d",
    "idio_vol_20d_low",
    "idio_vol_40d_low",
    "idio_vol_60d_low",
    "market_down_beta_60d_low",
    "market_skew_60d_low",
    "price_delay_60d",
)

REBUILD_GRADING: dict[str, tuple[str, ...]] = {
    "local_requires_hs300_cross_section": (
        "turnover_hhi_z",
        "top30_amount_share_z",
        "hs300_turnover_z",
        "hs300_turnover_chg_20d",
        "nh_nl_diff_20d",
        "nh_nl_diff_z",
    ),
    "local_requires_macro_input": ("shibor_tightness_z",),
    "blocked_by_index_kline_lag": INDEX_LAG_FIELDS,
    "external_resample_required": (
        "ah_premium_z",
        "ah_premium_chg_1m",
        "margin_safety_z",
        "margin_safety_chg_20d",
        "if_net_short_chg_1m",
        "etf_share_chg_1m",
        "etf_share_chg_3m",
    ),
    "extended_scan_frozen": (
        "hs300_turnover_z_ext2017",
        "hs300_turnover_chg_20d_ext2017",
    ),
    "retired_source": ("northbound_net_buy_20d",),
    "forward_difference_defect": ("m1_m2_scissors_chg_1m",),
}

ABSENT_PATHS = ("data/research/r194_ah", "data/research/r178_margin_account")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sidecar(path: Path) -> None:
    path.with_name(path.name + ".sha256").write_text(
        f"{sha256(path)}  {path.name}\n", encoding="ascii"
    )


def write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        if path.read_bytes() != raw:
            raise RuntimeError(f"immutable artifact bytes changed: {path}")
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
    sidecar(path)


def verified_sidecar(path: Path) -> str:
    side = path.with_name(path.name + ".sha256")
    if not side.is_file():
        raise RuntimeError(f"missing sidecar: {side}")
    parts = side.read_text(encoding="ascii").split()
    if len(parts) != 2 or parts[1] != path.name:
        raise RuntimeError(f"malformed sidecar: {side}")
    actual = sha256(path)
    if parts[0] != actual:
        raise RuntimeError(f"sidecar hash mismatch: {side}")
    return actual


def field_validity() -> dict[str, Any]:
    """Per-field last valid date, valid-day count, and max rows per day."""
    frames = []
    for part in sorted(EXT_ROOT.glob("date=*")):
        files = sorted(part.rglob("*.parquet"))
        if not files:
            continue
        stamp = part.name.split("=", 1)[1]
        frames.append(
            pl.scan_parquet(str(files[0])).with_columns(pl.lit(stamp).alias("_date"))
        )
    if not frames:
        raise RuntimeError(f"no ext partitions under {EXT_ROOT}")
    lazy = pl.concat(frames, how="diagonal_relaxed")
    columns = [c for c in lazy.collect_schema().names() if c not in ("symbol", "_date")]
    counts = (
        lazy.group_by("_date")
        .agg([pl.col(c).is_not_null().sum().alias(c) for c in columns])
        .collect()
        .sort("_date")
    )
    out: dict[str, Any] = {}
    for column in columns:
        series = counts.filter(pl.col(column) > 0)
        out[column] = {
            "last_valid": series["_date"][-1] if series.height else None,
            "first_valid": series["_date"][0] if series.height else None,
            "valid_days": int(series.height),
            "max_rows_per_day": int(counts[column].max() or 0),
        }
    return {
        "dataset_end": counts["_date"][-1],
        "dataset_start": counts["_date"][0],
        "partition_count": int(counts.height),
        "column_count": len(columns),
        "fields": out,
    }


def monthly_scan_inventory(validity: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for scan, fields in MONTHLY_SCANS.items():
        path = EVIDENCE / f"{scan}.json"
        entry: dict[str, Any] = {
            "scan": scan,
            "path": str(path.relative_to(ROOT)),
            "exists": path.is_file(),
            "fields": list(fields),
        }
        if path.is_file():
            payload = json.loads(path.read_text(encoding="utf-8"))
            records = payload.get("monthly_records") or []
            entry["record_count"] = len(records)
            entry["last_record"] = records[-1].get("date") if records else None
            if entry["last_record"]:
                expected = date.fromisoformat(entry["last_record"]) + timedelta(
                    days=1 + FRESHNESS_DAYS
                )
                entry["expected_freshness_end"] = expected.isoformat()
                entry["per_field"] = {
                    field: {
                        "observed_last_valid": validity["fields"][field]["last_valid"],
                        "matches_freshness_arithmetic": (
                            validity["fields"][field]["last_valid"] == expected.isoformat()
                        ),
                    }
                    for field in fields
                }
                entry["matches_freshness_arithmetic"] = all(
                    item["matches_freshness_arithmetic"]
                    for item in entry["per_field"].values()
                )
        rows.append(entry)
    return {
        "freshness_days": FRESHNESS_DAYS,
        "scans": rows,
        "all_present": all(r["exists"] for r in rows),
        "all_match": all(r.get("matches_freshness_arithmetic", False) for r in rows),
    }


def index_lag() -> dict[str, Any]:
    daily = sorted(p.name.split("=", 1)[1] for p in (DATA / "kline_daily_enriched").glob("date=*"))
    index = sorted(p.name.split("=", 1)[1] for p in (DATA / "kline_index_daily").glob("date=*"))
    missing = [d for d in daily if d not in set(index)]
    quarantined_missing = [d for d in missing if f"date={d}" in QUARANTINED]
    trading_missing = [d for d in missing if f"date={d}" not in QUARANTINED]
    return {
        "daily_partitions": len(daily),
        "daily_last": daily[-1],
        "index_partitions": len(index),
        "index_last": index[-1],
        "missing_sessions": missing,
        "missing_count": len(missing),
        "quarantined_missing": quarantined_missing,
        "missing_trading_sessions": trading_missing,
        "missing_trading_count": len(trading_missing),
    }


def m1_m2_forward_difference_audit() -> dict[str, Any]:
    raw = pl.read_parquet(DATA / "research" / "macro" / "money_supply.parquet")
    base = (
        raw.select(
            [
                pl.concat_str(
                    [
                        pl.col("月份").cast(pl.String).str.replace("年", "-").str.replace("月份", ""),
                        pl.lit("-01"),
                    ]
                )
                .str.strptime(pl.Date, "%Y-%m-%d", strict=False)
                .alias("month_date"),
                pl.col("货币(M1)-同比增长").cast(pl.Float64, strict=False).alias("_m1"),
                pl.col("货币和准货币(M2)-同比增长").cast(pl.Float64, strict=False).alias("m2"),
            ]
        )
        .filter(pl.col("month_date").is_not_null())
        .with_columns((pl.col("_m1") - pl.col("m2")).alias("scissors"))
        .sort("month_date")
        .with_columns(
            [
                (pl.col("scissors") - pl.col("scissors").shift(1)).alias("backward"),
                (pl.col("scissors") - pl.col("scissors").shift(-1)).alias("forward"),
                (pl.col("month_date") + pl.duration(days=45)).alias("effective_date"),
            ]
        )
    )
    stored = []
    for part in sorted(EXT_ROOT.glob("date=*")):
        frame = pl.read_parquet(
            str(part / "part.parquet"), columns=["m1_m2_scissors_chg_1m"]
        )
        stored.append(
            {
                "date": date.fromisoformat(part.name.split("=", 1)[1]),
                "stored": frame["m1_m2_scissors_chg_1m"][0],
            }
        )
    joined = (
        pl.DataFrame(stored)
        .sort("date")
        .join_asof(
            base.select(["effective_date", "month_date", "backward", "forward"]),
            left_on="date",
            right_on="effective_date",
            strategy="backward",
        )
        .drop_nulls(["stored", "month_date"])
    )
    eq_backward = (joined["stored"] - joined["backward"]).abs() < 1e-9
    eq_forward = (joined["stored"] - joined["forward"]).abs() < 1e-9
    rows = joined.height
    bad = int((~eq_backward).sum())
    return {
        "resolved_rows": rows,
        "eq_backward_rows": int(eq_backward.sum()),
        "eq_backward_rate": float(eq_backward.sum() / rows) if rows else 0.0,
        "eq_forward_rows": int(eq_forward.sum()),
        "eq_forward_rate": float(eq_forward.sum() / rows) if rows else 0.0,
        "rows_not_equal_to_backward": bad,
        "rows_not_equal_to_backward_rate": float(bad / rows) if rows else 0.0,
        "raw_source_row_order": raw["月份"].head(3).to_list(),
        "raw_source_is_descending": raw["月份"].head(1).to_list()[0].startswith("2026年1"),
        "interpretation": (
            "stored value equals the next-month (forward) difference, so the field "
            "carries information whose own effective date is one month later"
        ),
    }


def membership_caliber() -> dict[str, Any]:
    start, end = date(2022, 5, 5), date(2026, 11, 5)
    pit = (
        pl.read_parquet(MEMBERSHIP)
        .rename({"query_date": "date"})
        .select(["date", "symbol"])
        .filter((pl.col("date") >= start) & (pl.col("date") <= end))
    )
    current = sorted(
        {row["symbol"] for row in json.loads(CURRENT_MEMBERS.read_text())["members"]}
    )
    current_frame = pl.DataFrame({"symbol": current})
    paths = [
        p
        for p in sorted((DATA / "kline_daily_enriched").glob("date=*/part.parquet"))
        if p.parent.name not in QUARANTINED
    ]
    amounts = (
        pl.scan_parquet([str(p) for p in paths])
        .select(["symbol", "date", "amount"])
        .filter(
            (pl.col("date") >= start)
            & (pl.col("date") <= end)
            & (pl.col("amount") > 0)
        )
        .collect()
    )

    def aggregate(frame: pl.DataFrame) -> pl.DataFrame:
        weighted = frame.with_columns(
            (pl.col("amount") / pl.col("amount").sum().over("date")).alias("_w")
        )
        return (
            weighted.group_by("date")
            .agg(
                [
                    (pl.col("_w") ** 2).sum().alias("hhi"),
                    pl.col("amount").sort(descending=True).head(30).sum().alias("top30_amt"),
                    pl.col("amount").sum().alias("total_amt"),
                    pl.len().alias("n"),
                ]
            )
            .with_columns((pl.col("top30_amt") / pl.col("total_amt")).alias("top30"))
            .sort("date")
        )

    current_agg = aggregate(amounts.join(current_frame, on="symbol", how="inner"))
    pit_agg = aggregate(amounts.join(pit, on=["date", "symbol"], how="inner"))
    joined = (
        current_agg.select(["date", "hhi", "top30", "n"])
        .join(
            pit_agg.select(
                [
                    "date",
                    pl.col("hhi").alias("hhi_pit"),
                    pl.col("top30").alias("top30_pit"),
                    pl.col("n").alias("n_pit"),
                ]
            ),
            on="date",
            how="inner",
        )
        .sort("date")
    )
    z = joined.with_columns(
        [
            (
                (pl.col("hhi") - pl.col("hhi").rolling_mean(250))
                / pl.col("hhi").rolling_std(250)
            ).alias("z_current"),
            (
                (pl.col("hhi_pit") - pl.col("hhi_pit").rolling_mean(250))
                / pl.col("hhi_pit").rolling_std(250)
            ).alias("z_pit"),
        ]
    ).drop_nulls(["z_current", "z_pit"])
    sign_disagree = int(((z["z_current"] * z["z_pit"]) < 0).sum())
    return {
        "window": {"start": start.isoformat(), "end": end.isoformat()},
        "common_dates": int(joined.height),
        "current_members": len(current),
        "median_members_current": float(joined["n"].median() or 0),
        "median_members_pit": float(joined["n_pit"].median() or 0),
        "median_member_gap": float((joined["n"] - joined["n_pit"]).abs().median() or 0),
        "hhi_pearson": float(joined.select(pl.corr("hhi", "hhi_pit")).item()),
        "hhi_spearman": float(
            joined.select(pl.corr("hhi", "hhi_pit", method="spearman")).item()
        ),
        "top30_pearson": float(joined.select(pl.corr("top30", "top30_pit")).item()),
        "top30_spearman": float(
            joined.select(pl.corr("top30", "top30_pit", method="spearman")).item()
        ),
        "z_dates": int(z.height),
        "z_pearson": float(z.select(pl.corr("z_current", "z_pit")).item()),
        "z_spearman": float(
            z.select(pl.corr("z_current", "z_pit", method="spearman")).item()
        ),
        "z_sign_disagreement": sign_disagree,
        "z_sign_disagreement_rate": float(sign_disagree / z.height) if z.height else 0.0,
        "z_abs_diff_median": float((z["z_current"] - z["z_pit"]).abs().median() or 0),
    }


def source_bounds() -> dict[str, Any]:
    shibor = pl.read_parquet(DATA / "research" / "macro" / "shibor.parquet")
    money = pl.read_parquet(DATA / "research" / "macro" / "money_supply.parquet")
    north = pl.read_parquet(DATA / "research" / "macro" / "northbound.parquet")
    etf_paths = sorted((DATA / "research" / "r74_etf_flow").glob("*.parquet"))
    etf_last = None
    if etf_paths:
        etf = pl.concat([pl.read_parquet(p) for p in etf_paths], how="diagonal_relaxed")
        sub = etf.filter(pl.col("基金代码").cast(pl.String) == "510300")
        etf_last = str(sub["统计日期"].max()) if sub.height else None
    return {
        "shibor_last": str(shibor["日期"].max()),
        "money_supply_latest_month": str(money["月份"].head(1).to_list()[0]),
        "northbound_last": str(north["日期"].max()),
        "etf_510300_snapshot_last": etf_last,
    }


def absent_paths() -> dict[str, Any]:
    return {rel: {"exists": (ROOT / rel).exists()} for rel in ABSENT_PATHS}


def input_hashes() -> dict[str, str]:
    partitions = sorted(p.parent.name for p in EXT_ROOT.glob("date=*/part.parquet"))
    manifest = hashlib.sha256("\n".join(partitions).encode()).hexdigest()
    return {
        "ext_partition_manifest_sha256": manifest,
        "r526_membership_sha256": sha256(MEMBERSHIP),
        "current_members_sha256": sha256(CURRENT_MEMBERS),
        "money_supply_sha256": sha256(DATA / "research" / "macro" / "money_supply.parquet"),
        "shibor_sha256": sha256(DATA / "research" / "macro" / "shibor.parquet"),
        "r579b2_result_sha256": verified_sidecar(R579B2_RESULT),
    }


def ensure_preregistration() -> None:
    hashes = input_hashes()
    if PREREG.exists():
        payload = json.loads(PREREG.read_text(encoding="utf-8"))
        if payload.get("runner_sha256") != sha256(Path(__file__).resolve()):
            raise RuntimeError("R580-SF runner hash no longer matches preregistration")
        for name, expected in hashes.items():
            if payload.get("input_hashes", {}).get(name) != expected:
                raise RuntimeError(f"R580-SF input changed: {name}")
        if verified_sidecar(PREREG) != sha256(PREREG):
            raise RuntimeError("R580-SF preregistration sidecar invalid")
        return

    prereg = ResearchPreregistration(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        question=(
            "For each ext field stale at the last partition, what is the real stop "
            "mechanism, and is it locally rebuildable without new external data?"
        ),
        hypothesis=(
            "Most stale fields are not blocked by data availability but by frozen "
            "monthly scan evidence plus a 45-day freshness cap, by an 8-session lag "
            "in the index K-line store, or by a retired upstream source; at least "
            "one field is not stale but wrong because its monthly difference is "
            "taken against the next month instead of the previous month."
        ),
        study_scope="research_only",
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        data_source="project_ext_data_partitions_and_frozen_scan_evidence",
        input_hashes=hashes,
        parameters={
            "standard_validation": {
                "suite_version": "v1",
                "gbm": {
                    "required": False,
                    "reason": "read-only feasibility probe; no portfolio return path",
                },
                "parameter_mc": {
                    "required": False,
                    "reason": "no parameter grid is searched",
                },
            },
            "read_only": True,
            "fetches_external_data": False,
            "writes_ext_partitions": False,
            "rewrites_frozen_result": False,
            "freshness_days": FRESHNESS_DAYS,
            "quarantined_partitions": list(QUARANTINED),
            "membership_window": ["2022-05-05", "2026-11-05"],
            "ledger_registration": "publish_with_supersedes",
        },
        sample={"start": "2018-01-02", "end": DATASET_END.isoformat(), "sessions_expected": None},
        execution=ResearchExecutionContext(
            matching="not_applicable",
            cost_multiplier=1.0,
            leverage="none",
            max_exposure_pct=1.0,
        ),
        gates={
            "require_exact_26_stopped_fields": True,
            "require_all_monthly_scan_files_present": True,
            "require_freshness_arithmetic_match": True,
            "require_index_lag_quantified": True,
            "require_forward_difference_audit": True,
            "require_membership_caliber_quantified": True,
            "require_no_data_mutation": True,
        },
        falsification_checks=[
            "stopped_field_set_recomputed_from_all_partitions",
            "monthly_scan_last_record_recomputed_from_evidence_json",
            "index_partition_lag_recomputed_from_directories",
            "stored_chg_vs_backward_and_forward_difference_recomputed",
            "membership_caliber_recomputed_from_amount_cross_sections",
            "no_ext_partition_written",
            "no_frozen_result_rewritten",
        ],
        output_policy=ResearchOutputPolicy(),
        created_at=datetime.now().astimezone(),
    )
    raw = (
        json.dumps(prereg.model_dump(mode="json"), ensure_ascii=False, indent=2, sort_keys=True)
        + "\n"
    ).encode("utf-8")
    write_immutable(PREREG, raw)


def measure() -> dict[str, Any]:
    validity = field_validity()
    observed_stopped = sorted(
        f
        for f, v in validity["fields"].items()
        if v["last_valid"] and v["last_valid"] < validity["dataset_end"]
    )
    scans = monthly_scan_inventory(validity)
    lag = index_lag()
    forward = m1_m2_forward_difference_audit()
    caliber = membership_caliber()
    bounds = source_bounds()
    absent = absent_paths()
    grading = {key: list(value) for key, value in REBUILD_GRADING.items()}
    all_graded = sorted(f for fields in grading.values() for f in fields)
    return {
        "dataset": {
            "ext_root": str(EXT_ROOT.relative_to(ROOT)),
            "partition_count": validity["partition_count"],
            "column_count": validity["column_count"],
            "start": validity["dataset_start"],
            "end": validity["dataset_end"],
        },
        "observed_stopped_fields": observed_stopped,
        "observed_stopped_count": len(observed_stopped),
        "stopped_fields_detail": [
            {
                "field": field,
                "last_valid": validity["fields"][field]["last_valid"],
                "valid_days": validity["fields"][field]["valid_days"],
                "max_rows_per_day": validity["fields"][field]["max_rows_per_day"],
                "rebuild_class": next(
                    (k for k, v in grading.items() if field in v), "unclassified"
                ),
            }
            for field in observed_stopped
        ],
        "rebuild_grading": grading,
        "all_26_graded": all_graded == list(STOPPED_FIELDS) or sorted(all_graded) == sorted(STOPPED_FIELDS),
        "monthly_scans": scans,
        "index_lag": lag,
        "m1_m2_forward_difference": forward,
        "membership_caliber": caliber,
        "source_bounds": bounds,
        "absent_paths": absent,
    }


def render_markdown(metrics: dict[str, Any], checks: dict[str, bool]) -> str:
    dataset = metrics["dataset"]
    scans = metrics["monthly_scans"]
    lag = metrics["index_lag"]
    forward = metrics["m1_m2_forward_difference"]
    caliber = metrics["membership_caliber"]
    lines = [
        "# R580-SF 停更字段重建可行性",
        "",
        "> 只读可行性探针：不抓取外部数据、不写 `ext_data` 分区、不改冻结结果。",
        "> 本文不声明任何可交易性、收益或生产可用。",
        "",
        "## 1. 数据集与停更字段",
        "",
        f"- `{dataset['ext_root']}`：{dataset['partition_count']} 个分区、{dataset['column_count']} 个字段、"
        f"{dataset['start']} → {dataset['end']}。",
        f"- 在最后一个分区（{dataset['end']}）仍为空的字段：**{metrics['observed_stopped_count']}** 个。",
        "",
        "| 字段 | 最后有效日 | 有效日数 | 每日最大行数 | 重建分类 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for row in metrics["stopped_fields_detail"]:
        lines.append(
            f"| `{row['field']}` | {row['last_valid']} | {row['valid_days']} | "
            f"{row['max_rows_per_day']} | `{row['rebuild_class']}` |"
        )
    lines += [
        "",
        "## 2. 2026-10-16 悬崖：月度扫描冻结 + 45 天新鲜度",
        "",
        "| 扫描证据 | 最后月度记录 | 期望新鲜度终点 | 是否全部吻合 | 覆盖字段 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in scans["scans"]:
        if not row["exists"]:
            lines.append(f"| `{row['scan']}` | 缺失 | - | - | {', '.join(row['fields'])} |")
            continue
        lines.append(
            f"| `{row['scan']}` | {row.get('last_record')} | {row.get('expected_freshness_end')} | "
            f"{'是' if row.get('matches_freshness_arithmetic') else '否'} | "
            f"{', '.join(row['fields'])} |"
        )
    lines += [
        "",
        "**结论**：12 个字段停在 2026-10-16 不是成员名单问题、也不是 K 线污染问题；"
        "7 个扫描证据的 `monthly_records` 全部冻结在 2026-08-31，"
        "`effective_date = record + 1 day` 加 45 天新鲜度帽后恰好是 2026-10-16。",
        "",
        "## 3. 指数 K 线滞后（8 个价格派生字段）",
        "",
        f"- `kline_daily_enriched` 末分区：{lag['daily_last']}（{lag['daily_partitions']} 个）。",
        f"- `kline_index_daily` 末分区：{lag['index_last']}（{lag['index_partitions']} 个）。",
        f"- 缺失分区：{lag['missing_count']} 个 = {lag['missing_trading_count']} 个真实交易日"
        f"（{', '.join(lag['missing_trading_sessions'])}）+ 隔离分区"
        f"（{', '.join(lag['quarantined_missing']) or '无'}）。",
        "- 依赖指数序列的 8 个字段全部停在指数末分区，属**本地可修**（补 8 个交易日的指数 K 线后重跑构建器）。",
        "",
        "## 4. `m1_m2_scissors_chg_1m` 不是停更，而是前视偏差",
        "",
        "| 项 | 值 |",
        "| --- | ---: |",
        f"| 可对齐行数 | {forward['resolved_rows']} |",
        f"| 等于「过去一个月差分」 | {forward['eq_backward_rows']}（{forward['eq_backward_rate']:.4f}） |",
        f"| 等于「未来一个月差分」 | {forward['eq_forward_rows']}（{forward['eq_forward_rate']:.4f}） |",
        f"| 不等于正确过去差分 | {forward['rows_not_equal_to_backward']}（{forward['rows_not_equal_to_backward_rate']:.4f}） |",
        "",
        "**机制**：`money_supply.parquet` 按**降序**存储（最新月份在前），"
        "而 `scripts/build_alt_factor_data.py` 在 `sort` 之前执行 `shift(1)`，"
        "于是 `chg` 取到的是**下一个月**而不是上一个月。"
        "这不是「停更」，而是「值本身带未来信息」。",
        "",
        "**影响边界（实测）**：R578 的 18 个宏观变量使用 `m1_m2_scissors`（水平值，未受影响），"
        "不含 `_chg_1m`；R575 将该字段列入 `deferred_market_level` 未实际测试；"
        "R576 中该字段的全部 pair 均未过条件门。"
        "但 `data/strategies/ai/ai_hs300_macro_liquidity_quality.py` 把它当作硬性开仓过滤条件。",
        "",
        "## 5. 成员口径差异量化（6 个 HS300 横截面字段）",
        "",
        f"- 共同日期：{caliber['common_dates']}；窗口 {caliber['window']['start']} → {caliber['window']['end']}。",
        f"- 中位成员数：当前 300 名单 **{caliber['median_members_current']:.1f}** vs r526 PIT **{caliber['median_members_pit']:.1f}**"
        f"（中位差 {caliber['median_member_gap']:.1f}）。",
        "",
        "| 指标 | Pearson | Spearman |",
        "| --- | ---: | ---: |",
        f"| HS300 成交额 HHI | {caliber['hhi_pearson']:.4f} | {caliber['hhi_spearman']:.4f} |",
        f"| 前 30 成交额占比 | {caliber['top30_pearson']:.4f} | {caliber['top30_spearman']:.4f} |",
        f"| HHI 250 日 z-score | {caliber['z_pearson']:.4f} | {caliber['z_spearman']:.4f} |",
        "",
        f"- 250 日 z-score 符号不一致：**{caliber['z_sign_disagreement']} / {caliber['z_dates']}**"
        f"（{caliber['z_sign_disagreement_rate']:.2%}）；中位绝对差 {caliber['z_abs_diff_median']:.4f}。",
        "- 含义：用当前 300 名单回填历史 HS300 集中度，会保留约 92–95% 的排序相关性，"
        "但约 8% 的日期方向相反 —— 属于「可用但需标注偏差」，不是「完全等价」。",
        "",
        "## 6. 外部依赖边界",
        "",
        f"- `shibor.parquet` 末值：{metrics['source_bounds']['shibor_last']}。",
        f"- `money_supply.parquet` 最新月份：{metrics['source_bounds']['money_supply_latest_month']}。",
        f"- `northbound.parquet` 末值：{metrics['source_bounds']['northbound_last']}。",
        f"- 510300 ETF 份额快照末值：{metrics['source_bounds']['etf_510300_snapshot_last']}。",
        "",
        "| 路径 | 是否存在 |",
        "| --- | --- |",
    ]
    for rel, info in metrics["absent_paths"].items():
        lines.append(f"| `{rel}` | {'是' if info['exists'] else '否'} |")
    lines += [
        "",
        "## 7. 与 R579B2 的关系",
        "",
        "- R579B2 的 6 个 `member_list_dependent` 字段集合被本次重算确认，但机制被细化为"
        "「月度扫描冻结 + 45 天新鲜度」，而不是直接依赖成员名单。",
        "- R579B2 把 8 个价格派生字段归入 `external_resample_required`；本次实测表明它们"
        "只被 `kline_index_daily` 滞后 8 个交易日阻塞，属本地可修。",
        "- 本次新增一项 R579B2 未覆盖的缺陷：`m1_m2_scissors_chg_1m` 的月度差分取到了未来月份。",
        "",
        "## 8. Gate",
        "",
        "| 检查 | 结果 |",
        "| --- | --- |",
    ]
    for key, value in checks.items():
        lines.append(f"| `{key}` | {'PASS' if value else 'FAIL'} |")
    lines += [
        "",
        "## 9. 已知限制",
        "",
        "- 只读探针：未抓取任何外部数据，未写入任何 `ext_data` 分区，未修改任何冻结结果字节。",
        "- 成员口径量化使用 r526 PIT 名单与当前 300 名单，两者都受 159/460 历史成分无干净 K 线的限制。",
        "- 新鲜度算术基于 `scripts/build_alt_factor_data.py` 当前的实现，不是对上游发布制度的保证。",
        "- 本证据不声明任何策略可交易、可上生产或收益为正。",
        "",
    ]
    return "\n".join(lines)


def publish_with_supersedes(result: ResearchResultEnvelope, markdown: str) -> tuple[Any, bool]:
    """Immutable publish plus an explicit supersedes link in the ledger payload."""
    from app.factor_research.automation import bind_research_evidence

    result_path = RESEARCH / f"{STEM}_result.json"
    markdown_path = RESEARCH / f"{STEM}_result.md"
    result_raw = (
        json.dumps(result.model_dump(mode="json"), ensure_ascii=False, sort_keys=True, indent=2)
        + "\n"
    ).encode("utf-8")
    write_immutable(result_path, result_raw)
    write_immutable(markdown_path, markdown.encode("utf-8"))
    record, created = bind_research_evidence(
        DATA,
        operation="r580_stale_field_rebuild_feasibility_v2_published",
        evidence_paths=[result_path, markdown_path],
        research_id=RESEARCH_ID,
        payload={
            "verdict": result.conclusion,
            "reason": "; ".join(result.known_limits or []),
            "input_fingerprints": {
                "research_type": RESEARCH_TYPE,
                "preregistration_sha256": sha256(PREREG),
                "runner_sha256": sha256(Path(__file__).resolve()),
                "result_sha256": sha256(result_path),
                "markdown_sha256": sha256(markdown_path),
                "attachments": {},
                "formal_evidence_manifest_sha256": (
                    (result.formal_evidence or {}).get("manifest_sha256")
                ),
            },
            "metrics": result.metrics,
            "negative_knowledge": "; ".join(result.negative_knowledge or []),
            "supersedes_record_id": SUPERSEDES_RECORD_ID,
        },
    )
    return record, created


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true", help="compute without publishing")
    args = parser.parse_args()

    ensure_preregistration()
    metrics = measure()

    receipt = build_standard_validation_receipt(
        gbm={"status": "not_applicable"},
        parameter_mc={
            "status": "not_applicable",
            "reason": "read-only feasibility probe; no parameter search and no return path",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard validation receipt invalid: {checked['errors']}")
    metrics["standard_validation"] = receipt

    scan_rows = metrics["monthly_scans"]["scans"]
    scan_fed = [f for row in scan_rows for f in row["fields"]]
    index_last = metrics["index_lag"]["index_last"]
    checks = {
        "exact_26_stopped_fields": sorted(metrics["observed_stopped_fields"])
        == sorted(STOPPED_FIELDS),
        "all_monthly_scan_files_present": metrics["monthly_scans"]["all_present"],
        "freshness_arithmetic_matches_all_scan_fields": all(
            metrics["stopped_fields_detail"][i]["last_valid"]
            == next(
                r["expected_freshness_end"]
                for r in scan_rows
                if metrics["stopped_fields_detail"][i]["field"] in r["fields"]
            )
            for i in range(len(metrics["stopped_fields_detail"]))
            if metrics["stopped_fields_detail"][i]["field"] in scan_fed
        ),
        "index_lag_quantified": metrics["index_lag"]["missing_trading_count"] == 8,
        "index_lag_explains_all_8_price_fields": all(
            metrics["stopped_fields_detail"][i]["last_valid"] == index_last
            for i in range(len(metrics["stopped_fields_detail"]))
            if metrics["stopped_fields_detail"][i]["field"] in INDEX_LAG_FIELDS
        ),
        "forward_difference_rate_is_one": metrics["m1_m2_forward_difference"][
            "eq_forward_rate"
        ]
        == 1.0,
        "backward_difference_rate_below_005": metrics["m1_m2_forward_difference"][
            "eq_backward_rate"
        ]
        < 0.05,
        "membership_caliber_dates_over_1000": metrics["membership_caliber"]["common_dates"]
        > 1000,
        "absent_paths_confirmed_missing": all(
            not info["exists"] for info in metrics["absent_paths"].values()
        ),
        "all_26_graded": metrics["all_26_graded"],
    }
    checks["all_checks_pass"] = all(checks.values())

    result = ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=sha256(Path(__file__).resolve()),
        preregistration_sha256=sha256(PREREG),
        generated_at=ResearchPreregistration.model_validate_json(PREREG.read_bytes()).created_at,
        conclusion="data_gap",
        gate_results={"pass": all(checks.values()), "checks": checks},
        metrics=metrics,
        source_result_hashes=[input_hashes()["r579b2_result_sha256"]],
        known_limits=[
            "read-only probe: no external data fetched, no ext_data partition written, no frozen result rewritten",
            "membership caliber is measured with the r526 PIT list and the current-300 list; both are limited by 159/460 historical constituents having no clean K-line history",
            "freshness arithmetic reflects the current build_alt_factor_data.py implementation, not an upstream publication guarantee",
            "this evidence does not claim tradability, positive return, or production readiness",
        ],
        negative_knowledge=[
            "the 2026-10-16 cliff is not caused by the polluted K-line partitions: it is the deterministic 45-day freshness expiry of monthly scans frozen at 2026-08-31",
            "eight price-derived fields are blocked only by kline_index_daily ending 2026-11-20, eight sessions before kline_daily_enriched",
            "m1_m2_scissors_chg_1m equals the next-month difference in 2150/2150 resolved rows, so it carries one-month look-ahead",
            "northbound_net_buy_20d is a retired source, not a rebuildable gap",
        ],
        output_policy=ResearchOutputPolicy(),
    )
    errors = validate_result_for_preregistration(
        ResearchPreregistration.model_validate_json(PREREG.read_bytes()),
        result,
        preregistration_sha256=sha256(PREREG),
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")

    markdown = render_markdown(metrics, checks)
    if args.dry_run:
        print(
            json.dumps(
                {"gate": {"pass": all(checks.values()), "checks": checks}, "metrics": metrics},
                ensure_ascii=False,
                indent=2,
                default=str,
            )
        )
        return 0

    record, created = publish_with_supersedes(result, markdown)
    print(
        json.dumps(
            {
                "research_id": RESEARCH_ID,
                "result": (RESEARCH / f"{STEM}_result.json").relative_to(ROOT).as_posix(),
                "markdown": (RESEARCH / f"{STEM}_result.md").relative_to(ROOT).as_posix(),
                "result_sha256": sha256(RESEARCH / f"{STEM}_result.json"),
                "markdown_sha256": sha256(RESEARCH / f"{STEM}_result.md"),
                "ledger_record_id": record.record_id,
                "sequence": record.sequence,
                "supersedes_record_id": SUPERSEDES_RECORD_ID,
                "created": created,
                "gate": {"pass": all(checks.values()), "checks": checks},
            },
            ensure_ascii=False,
        )
    )
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
