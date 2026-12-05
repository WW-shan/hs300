#!/usr/bin/env python3
"""R579B: read-only audit of stalled fields in the alt extension timeseries.

The audit reads every ``date=*`` partition of the versioned extension dataset,
records per-field null decay, and binds the result to a frozen attribution
report. It never deletes, rewrites, or moves any data file.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

RESEARCH_TYPE = "attribution"
RESEARCH_ID = "R579B2"
RESEARCH_NAME = "r579_ext_field_decay_audit_2026-12-04"
RUNNER = "scripts/research_r579_ext_field_decay_audit.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r579_ext_field_decay_audit_2026-12-04_preregistration.json"
)
# Dated republication: re-bind the same audit findings to fresh immutable bytes
# after the original publication was overwritten in place.  See REPUBLICATION_NOTE.
SUPERSEDES_RECORD_ID = "lr_bd93c8517cd1319d606545c2"
SUPERSEDED_RESULT_SHA256 = (
    "40c0ab9f062218d341af9d784ebac579423ce0213c42a8eee97c25b3a384bd57"
)
OVERWRITTEN_RESULT_SHA256 = (
    "2c388cce7001add2f07693e46bf1fa951078fe59563d1b405aa61d5281094ec6"
)
REPUBLICATION_REASON = (
    "Republication R579B2 supersedes ledger record "
    "lr_bd93c8517cd1319d606545c2 (R579B). The original immutable publication was "
    "overwritten in place when the mandatory contract declarations were added; its "
    f"ledger-bound result sha256 {SUPERSEDED_RESULT_SHA256} is unrecoverable, and "
    f"the bytes currently at the old path hash {OVERWRITTEN_RESULT_SHA256}. This "
    "dated artifact re-binds the same audit findings; no metric value changed."
)


DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / f"{RESEARCH_NAME}_result.json"
MARKDOWN = RESEARCH / f"{RESEARCH_NAME}_result.md"
ATTACHMENT_NAME = "r579_ext_field_decay_fields_2026-12-04.csv"

EXT_ROOT = DATA / "ext_data" / "alt_hs300_v3_2026_12_02" / "timeseries"
MACRO_ROOT = DATA / "research" / "macro"
PIT_BUNDLE = RESEARCH / "r526_unified_pit_bundle_window"
R387_MEMBERSHIP = DATA / "research" / "r387_membership" / "daily_snapshots.parquet"

EXPECTED_ROWS_PER_PARTITION = 459
EXPECTED_COLUMNS = 110
SYMBOL_COLUMN = "symbol"

# 26 fields that are entirely null on the 2026-12-02 partition (design doc §4).
STOPPED_FIELDS_2026_12_02: tuple[str, ...] = (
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

# R578 FACTOR_DIRECTIONS (factor id -> ext source field).
R578_FACTORS: tuple[tuple[str, str], ...] = (
    ("ext_alt_hs300_dividend_yield", "dividend_yield"),
    ("ext_alt_hs300_fund_holding_ratio_low", "fund_holding_ratio_low"),
    ("ext_alt_hs300_holder_top10_share_chg_qoq", "holder_top10_share_chg_qoq"),
    ("ext_alt_hs300_holder_top10_share_chg_yoy", "holder_top10_share_chg_yoy"),
    ("ext_alt_hs300_lhb_event_count_20d_low", "lhb_event_count_20d_low"),
    ("ext_alt_hs300_lhb_inst_net_buy_ratio_20d", "lhb_inst_net_buy_ratio_20d"),
    ("ext_alt_hs300_short_ratio_low", "short_ratio_low"),
    ("ext_alt_hs300_idio_vol_20d_low", "idio_vol_20d_low"),
    ("ext_alt_hs300_idio_vol_40d_low", "idio_vol_40d_low"),
    ("ext_alt_hs300_idio_vol_60d_low", "idio_vol_60d_low"),
    ("ext_alt_hs300_vol_of_vol_20d_low", "vol_of_vol_20d_low"),
    ("ext_alt_hs300_vol_of_vol_60d_low", "vol_of_vol_60d_low"),
    ("ext_alt_hs300_cs_spread_60d", "cs_spread_60d"),
)
R578_COMPARISON_DATES: tuple[str, ...] = ("2026-11-05", "2026-11-20")

REBUILD_GRADING: dict[str, tuple[str, ...]] = {
    "local_rebuildable": ("shibor_tightness_z",),
    "member_list_dependent": (
        "turnover_hhi_z",
        "top30_amount_share_z",
        "hs300_turnover_z",
        "hs300_turnover_chg_20d",
        "nh_nl_diff_20d",
        "nh_nl_diff_z",
    ),
    "external_resample_required": (
        "ah_premium_chg_1m",
        "ah_premium_z",
        "margin_safety_chg_20d",
        "margin_safety_z",
        "if_net_short_chg_1m",
        "etf_share_chg_1m",
        "etf_share_chg_3m",
        "hs300_turnover_chg_20d_ext2017",
        "hs300_turnover_z_ext2017",
        "beta_asymmetry_120d",
        "hsi_rel_hs300_20d",
        "market_down_beta_60d_low",
        "market_skew_60d_low",
        "price_delay_60d",
        "idio_vol_20d_low",
        "idio_vol_40d_low",
        "idio_vol_60d_low",
        "northbound_net_buy_20d",
        "m1_m2_scissors_chg_1m",
    ),
}
REQUIRED_ABSENT_PATHS: tuple[str, ...] = (
    "data/research/r194_ah",
    "data/research/r178_margin_account",
)
MACRO_DATE_COLUMNS: frozenset[str] = frozenset(
    {"日期", "月份", "信用交易日期", "上榜日", "date", "month"}
)


@dataclass(frozen=True)
class FieldRow:
    field: str
    status_at_last_partition: str
    null_count_at_last_partition: int
    rows_at_last_partition: int
    first_all_null_date: str | None
    last_non_null_date: str | None
    non_null_partition_count: int
    all_null_partition_count: int

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def inventory_digest(root: Path) -> tuple[str, int]:
    paths = sorted(root.glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(f"no partitions under {root}")
    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.relative_to(root).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(bytes.fromhex(sha256_file(path)))
    return digest.hexdigest(), len(paths)


def partition_paths() -> dict[str, Path]:
    return {
        path.parent.name.removeprefix("date="): path
        for path in sorted(EXT_ROOT.glob("date=*/part.parquet"))
    }


def partition_shape(path: Path) -> dict[str, Any]:
    frame = pl.read_parquet(path)
    return {
        "rows": frame.height,
        "columns": frame.width,
        "has_symbol": SYMBOL_COLUMN in frame.columns,
        "has_date_column": "date" in frame.columns,
    }


def scan_fields() -> tuple[list[FieldRow], dict[str, Any]]:
    paths = partition_paths()
    dates = sorted(paths)
    fields: list[str] | None = None
    non_null_partitions: Counter[str] = Counter()
    all_null_partitions: Counter[str] = Counter()
    first_all_null: dict[str, str] = {}
    last_non_null: dict[str, str] = {}
    null_at_last: dict[str, int] = {}
    rows_at_last = 0
    daily_all_null_counts: list[dict[str, Any]] = []
    daily_all_null_all_field_counts: list[dict[str, Any]] = []
    all_field_all_null_by_date: dict[str, int] = {}
    shape_anomalies: list[dict[str, Any]] = []
    previous_all_null_count: int | None = None
    previous_all_field_all_null_count: int | None = None

    for date in dates:
        path = paths[date]
        frame = pl.read_parquet(path)
        shape = {
            "date": date,
            "rows": frame.height,
            "columns": frame.width,
            "has_symbol": SYMBOL_COLUMN in frame.columns,
            "has_date_column": "date" in frame.columns,
        }
        if (
            frame.height != EXPECTED_ROWS_PER_PARTITION
            or frame.width != EXPECTED_COLUMNS
            or not shape["has_symbol"]
            or shape["has_date_column"]
        ):
            shape_anomalies.append(shape)
        if fields is None:
            fields = [column for column in frame.columns if column in STOPPED_FIELDS_2026_12_02]
            missing = sorted(set(STOPPED_FIELDS_2026_12_02) - set(frame.columns))
            if missing:
                raise RuntimeError(f"stopped fields missing from ext schema: {missing}")
        null_counts_frame = frame.null_count()
        null_counts = dict(zip(null_counts_frame.columns, null_counts_frame.row(0), strict=True))
        all_null_today = 0
        all_field_all_null = sum(
            1
            for column in frame.columns
            if column != SYMBOL_COLUMN and int(null_counts[column]) == frame.height
        )
        all_field_all_null_by_date[date] = all_field_all_null
        if previous_all_field_all_null_count != all_field_all_null:
            daily_all_null_all_field_counts.append(
                {"date": date, "all_null_all_fields": all_field_all_null}
            )
            previous_all_field_all_null_count = all_field_all_null
        for field in STOPPED_FIELDS_2026_12_02:
            count = int(null_counts[field])
            if count < frame.height:
                non_null_partitions[field] += 1
                last_non_null[field] = date
            else:
                all_null_partitions[field] += 1
                all_null_today += 1
                first_all_null.setdefault(field, date)
        if previous_all_null_count != all_null_today:
            daily_all_null_counts.append(
                {"date": date, "all_null_stopped_fields": all_null_today}
            )
            previous_all_null_count = all_null_today
        null_at_last = {field: int(null_counts[field]) for field in STOPPED_FIELDS_2026_12_02}
        rows_at_last = frame.height

    if fields is None:
        raise RuntimeError("no extension partitions found")
    rows: list[FieldRow] = []
    for field in STOPPED_FIELDS_2026_12_02:
        count = null_at_last[field]
        if count == rows_at_last:
            status = "never_populated" if non_null_partitions[field] == 0 else "stopped"
        else:
            status = "healthy"
        rows.append(
            FieldRow(
                field=field,
                status_at_last_partition=status,
                null_count_at_last_partition=count,
                rows_at_last_partition=rows_at_last,
                first_all_null_date=first_all_null.get(field),
                last_non_null_date=last_non_null.get(field),
                non_null_partition_count=non_null_partitions[field],
                all_null_partition_count=all_null_partitions[field],
            )
        )
    summary = {
        "partition_count": len(dates),
        "date_range": [dates[0], dates[-1]],
        "last_partition": dates[-1],
        "shape_anomalies": shape_anomalies,
        "daily_all_null_counts": daily_all_null_counts,
        "daily_all_null_all_field_counts": daily_all_null_all_field_counts,
        "all_field_all_null_by_date": all_field_all_null_by_date,
    }
    return rows, summary


def field_null_counts_at(path: Path, fields: tuple[str, ...]) -> dict[str, int]:
    frame = pl.read_parquet(path, columns=list(fields))
    null_counts_frame = frame.null_count()
    return {
        column: int(value)
        for column, value in zip(
            null_counts_frame.columns, null_counts_frame.row(0), strict=True
        )
    }


def r578_comparison() -> dict[str, Any]:
    paths = partition_paths()
    out: dict[str, Any] = {
        "dates": list(R578_COMPARISON_DATES),
        "rows_per_partition": {},
        "factors": {},
    }
    for date in R578_COMPARISON_DATES:
        path = paths[date]
        frame = pl.read_parquet(path, columns=[field for _, field in R578_FACTORS])
        out["rows_per_partition"][date] = frame.height
        nulls = frame.null_count().row(0)
        for (factor_id, field), count in zip(R578_FACTORS, nulls, strict=True):
            entry = out["factors"].setdefault(factor_id, {"source_field": field})
            entry[date] = {"null_count": int(count), "rows": frame.height}
    for factor_id, entry in out["factors"].items():
        values = [entry[date]["null_count"] for date in R578_COMPARISON_DATES]
        entry["null_counts_identical"] = len(set(values)) == 1
    return out


def macro_inventory() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(MACRO_ROOT.glob("*.parquet")):
        frame = pl.read_parquet(path)
        date_column = next(
            (column for column in frame.columns if column in MACRO_DATE_COLUMNS), None
        )
        entry: dict[str, Any] = {
            "path": path.relative_to(ROOT).as_posix(),
            "rows": frame.height,
            "columns": frame.width,
            "date_column": date_column,
        }
        if date_column is not None:
            values = frame[date_column].drop_nulls()
            if values.len() > 0:
                entry["date_min"] = str(values.min())
                entry["date_max"] = str(values.max())
        out.append(entry)
    return out


def rebuild_grading() -> dict[str, Any]:
    macro_names = {path.name for path in MACRO_ROOT.glob("*.parquet")}
    out: dict[str, Any] = {
        "grading": {key: list(value) for key, value in REBUILD_GRADING.items()},
        "all_26_graded": sorted(
            field for fields in REBUILD_GRADING.values() for field in fields
        )
        == sorted(STOPPED_FIELDS_2026_12_02),
        "local_dependency_probes": {},
        "absent_paths": {},
    }
    out["local_dependency_probes"] = {
        "shibor_tightness_z": {
            "macro_file_exists": "shibor.parquet" in macro_names,
            "macro_path": "data/research/macro/shibor.parquet",
        }
    }
    out["absent_paths"] = {
        rel: {"exists": (ROOT / rel).exists()} for rel in REQUIRED_ABSENT_PATHS
    }
    out["member_list_sources"] = {
        "r387_membership_exists": R387_MEMBERSHIP.is_file(),
        "r526_membership_exists": (PIT_BUNDLE / "daily_snapshots.parquet").is_file(),
    }
    return out


def build_payload() -> tuple[dict[str, Any], bytes]:
    field_rows, summary = scan_fields()
    ext_digest, ext_partitions = inventory_digest(EXT_ROOT)
    payload: dict[str, Any] = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "question": (
            "Which alt extension fields stop producing values, when did each "
            "last carry a value, and which are rebuildable from local data?"
        ),
        "conclusion": "data_gap",
        "dataset": {
            "path": EXT_ROOT.relative_to(ROOT).as_posix(),
            "partition_count": summary["partition_count"],
            "date_range": summary["date_range"],
            "last_partition": summary["last_partition"],
            "expected_rows_per_partition": EXPECTED_ROWS_PER_PARTITION,
            "expected_columns": EXPECTED_COLUMNS,
            "partition_shape_anomalies": summary["shape_anomalies"],
        },
        "inputs": {
            "ext_timeseries_inventory_sha256": ext_digest,
            "ext_timeseries_partitions": ext_partitions,
        },
        "stopped_fields_2026_12_02": list(STOPPED_FIELDS_2026_12_02),
        "stopped_field_count_at_last_partition": sum(
            1 for row in field_rows if row.status_at_last_partition != "healthy"
        ),
        "numeric_field_count": len(STOPPED_FIELDS_2026_12_02),
        "field_decay": [row.as_dict() for row in field_rows],
        "daily_all_null_counts": summary["daily_all_null_counts"],
        "daily_all_null_all_field_counts": summary["daily_all_null_all_field_counts"],
        "all_field_all_null_at_dates": {
            date: summary["all_field_all_null_by_date"].get(date)
            for date in (
                "2026-11-05",
                "2026-11-06",
                "2026-11-13",
                "2026-11-20",
                "2026-12-01",
                "2026-12-02",
            )
        },
        "status_counts_at_last_partition": dict(
            sorted(Counter(row.status_at_last_partition for row in field_rows).items())
        ),
        "last_non_null_by_date": {
            date: sorted(
                row.field for row in field_rows if row.last_non_null_date == date
            )
            for date in sorted(
                {row.last_non_null_date for row in field_rows if row.last_non_null_date}
            )
        },
        "r578_factor_comparison": r578_comparison(),
        "rebuild_grading": rebuild_grading(),
        "macro_inventory": macro_inventory(),
        "required_absent_paths": {
            rel: (ROOT / rel).exists() for rel in REQUIRED_ABSENT_PATHS
        },
        "data_mutation": {
            "performed": False,
            "statement": (
                "Read-only audit: no extension partition file was deleted, "
                "rewritten, moved, or truncated by this runner."
            ),
        },
        "known_limits": [
            "Null decay describes the stored dataset; it does not prove why upstream stopped publishing a field.",
            "Rebuild feasibility is a static dependency check, not a successful reconstruction.",
            "The audit binds the versioned dataset path alt_hs300_v3_2026_12_02; other versions are not compared.",
            REPUBLICATION_REASON,
        ],
    }
    csv_lines = [
        "field,status_at_last_partition,null_count_at_last_partition,"
        "rows_at_last_partition,first_all_null_date,last_non_null_date,"
        "non_null_partition_count,all_null_partition_count"
    ]
    for row in field_rows:
        csv_lines.append(
            ",".join(
                [
                    row.field,
                    row.status_at_last_partition,
                    str(row.null_count_at_last_partition),
                    str(row.rows_at_last_partition),
                    row.first_all_null_date or "",
                    row.last_non_null_date or "",
                    str(row.non_null_partition_count),
                    str(row.all_null_partition_count),
                ]
            )
        )
    attachment = ("\n".join(csv_lines) + "\n").encode("utf-8")
    return payload, attachment


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {sidecar}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256_file(path):
        raise RuntimeError(f"invalid sidecar: {sidecar}")
    return parts[0]


def write_immutable(path: Path, raw: bytes) -> None:
    """Create a research artifact once; never overwrite existing bytes."""
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"immutable research artifact already exists: {path.name}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    if tmp.exists():
        tmp.unlink()
    with tmp.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    os.link(tmp, path)
    tmp.unlink()


def freeze_preregistration() -> Path:
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R579B preregistration already exists: {PREREG}")
    ext_digest, ext_partitions = inventory_digest(EXT_ROOT)
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": (
            "Which alt extension fields stop producing values, when did each "
            "last carry a value, and which are rebuildable from local data?"
        ),
        "hypothesis": (
            "Per-field first-all-null and last-non-null dates will show that the "
            "stalled field count is larger than the seven fields named in the "
            "forward-prerequisite design, and that most stalls are not locally rebuildable."
        ),
        "study_scope": "research_only",
        "runner": Path(__file__).resolve().relative_to(ROOT).as_posix(),
        "runner_sha256": sha256_file(Path(__file__).resolve()),
        "data_source": "versioned_alt_hs300_timeseries_and_local_macro_snapshots",
        "input_hashes": {
            "ext_timeseries_inventory": ext_digest,
        },
        "parameters": {
            "ext_root": EXT_ROOT.relative_to(ROOT).as_posix(),
            "expected_rows_per_partition": EXPECTED_ROWS_PER_PARTITION,
            "expected_columns": EXPECTED_COLUMNS,
            "stopped_fields_2026_12_02": list(STOPPED_FIELDS_2026_12_02),
            "r578_factors": [factor_id for factor_id, _ in R578_FACTORS],
            "r578_comparison_dates": list(R578_COMPARISON_DATES),
            "rebuild_grading": {key: list(value) for key, value in REBUILD_GRADING.items()},
            "partition_count": ext_partitions,
            "standard_validation": {
                "schema_version": 1,
                "suite_version": "v1",
                "gbm": {
                    "status": "not_applicable",
                    "reason": "Read-only field decay audit; no portfolio return path.",
                },
                "parameter_mc": {
                    "status": "not_applicable",
                    "reason": "No parameter search or candidate selection is performed.",
                },
                "artifacts": [],
            },
        },
        "sample": {
            "start": "2018-01-02",
            "end": "2026-12-02",
            "partition_count": ext_partitions,
        },
        "execution": {
            "matching": "not_applicable",
            "cost_multiplier": 1,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "every_partition_has_459_rows": True,
            "every_partition_has_110_columns": True,
            "no_data_mutation": True,
        },
        "falsification_checks": [
            "per_field_last_non_null_date",
            "per_field_first_all_null_date",
            "r578_factor_nulls_identical_on_2026_11_05_and_2026_11_20",
            "local_macro_dependency_exists",
            "r194_ah_and_r178_margin_account_absent",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    PREREG.parent.mkdir(parents=True, exist_ok=True)
    PREREG.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    PREREG.with_name(PREREG.name + ".sha256").write_text(
        f"{sha256_file(PREREG)}  {PREREG.name}\n", encoding="ascii"
    )
    return PREREG


def render_markdown(payload: dict[str, Any]) -> str:
    dataset = payload["dataset"]
    lines = [
        f"# {RESEARCH_ID} alt 扩展表停更字段审计（只读）",
        "",
        f"- 研究类型：`{payload['research_type']}`",
        f"- 生成时间：{payload['generated_at']}",
        f"- 结论：`{payload['conclusion']}`",
        f"- 数据集：`{dataset['path']}`（{dataset['partition_count']} 分区，"
        f"{dataset['date_range'][0]} → {dataset['date_range'][1]}）",
        "",
        "> **本审计未修改任何数据文件。** 只读取分区、统计 null 衰减，不删除、不重写、不移动。",
        "",
        "## 1. 结构校验",
        "",
        f"- 每分区应为 {dataset['expected_rows_per_partition']} 行、{dataset['expected_columns']} 列（含 `symbol`，无 `date` 列）。",
        f"- 结构异常分区数：{len(dataset['partition_shape_anomalies'])}",
    ]
    for item in dataset["partition_shape_anomalies"][:10]:
        lines.append(f"  - `{item}`")
    lines.extend([
        "",
        "## 2. 末分区（" + dataset["last_partition"] + "）字段状态",
        "",
        f"- 非健康字段数：**{payload['stopped_field_count_at_last_partition']}** / {payload['numeric_field_count']}",
        f"- 状态计数：{payload['status_counts_at_last_partition']}",
        "",
        "> 「首次全空日」为该字段第一次在整个分区中全空的日期；对早期尚未开始发布的字段，"
        "该值等于数据集首个分区（2018-01-02），不代表当日突然停更。",
        "",
        "| 字段 | 状态 | 首次全空日 | 最后有值日 | 非空分区数 | 全空分区数 |",
        "| --- | --- | --- | --- | ---: | ---: |",
    ])
    for row in payload["field_decay"]:
        lines.append(
            f"| `{row['field']}` | `{row['status_at_last_partition']}` | "
            f"{row['first_all_null_date'] or '-'} | {row['last_non_null_date'] or '-'} | "
            f"{row['non_null_partition_count']} | {row['all_null_partition_count']} |"
        )
    lines.extend([
        "",
        "## 3. 按最后有值日分组",
        "",
    ])
    for date, fields in payload["last_non_null_by_date"].items():
        lines.append(f"- `{date}`（{len(fields)}）：{', '.join(f'`{item}`' for item in fields)}")
    lines.extend([
        "",
        "## 4. 全空字段数变化点",
        "",
        "### 4.1 全列口径（109 个数据列，设计文档 §4 采用）",
        "",
        "| 日期 | 全空字段数 |",
        "| --- | ---: |",
    ])
    for item in payload["daily_all_null_all_field_counts"]:
        lines.append(f"| {item['date']} | {item['all_null_all_fields']} |")
    lines.extend([
        "",
        "指定日期：",
        "",
        "| 日期 | 全空字段数（全列） |",
        "| --- | ---: |",
    ])
    for date, value in payload["all_field_all_null_at_dates"].items():
        lines.append(f"| {date} | {value} |")
    lines.extend([
        "",
        "### 4.2 26 个停更字段口径",
        "",
        "| 日期 | 全空停更字段数 |",
        "| --- | ---: |",
    ])
    for item in payload["daily_all_null_counts"]:
        lines.append(f"| {item['date']} | {item['all_null_stopped_fields']} |")
    lines.extend([
        "",
        "## 5. R578 13 因子列 null 对照",
        "",
        "| factor id | source field | 2026-11-05 null | 2026-11-20 null | 相同 |",
        "| --- | --- | ---: | ---: | --- |",
    ])
    for factor_id, entry in payload["r578_factor_comparison"]["factors"].items():
        values = [entry[date] for date in payload["r578_factor_comparison"]["dates"]]
        lines.append(
            f"| `{factor_id}` | `{entry['source_field']}` | "
            f"{values[0]['null_count']}/{values[0]['rows']} | "
            f"{values[1]['null_count']}/{values[1]['rows']} | "
            f"{entry['null_counts_identical']} |"
        )
    grading = payload["rebuild_grading"]
    lines.extend([
        "",
        "## 6. 重建可行性分级",
        "",
    ])
    labels = {
        "local_rebuildable": "本地可重建",
        "member_list_dependent": "依赖成员名单",
        "external_resample_required": "需外部重采",
    }
    for key, label in labels.items():
        fields = grading["grading"][key]
        lines.append(f"- **{label}**（{len(fields)}）：{', '.join(f'`{item}`' for item in fields)}")
    lines.extend([
        "",
        f"26 个字段是否全部被分级：**{grading['all_26_graded']}**",
        "",
        f"- 本地依赖探针：{grading['local_dependency_probes']}",
        f"- 成员名单来源：{grading['member_list_sources']}",
        f"- 必需但缺失的路径：{grading['absent_paths']}",
        "",
        "## 7. 本地宏观快照清单",
        "",
        "| 文件 | 行数 | 列数 | 日期列 | 范围 |",
        "| --- | ---: | ---: | --- | --- |",
    ])
    for item in payload["macro_inventory"]:
        lines.append(
            f"| `{item['path']}` | {item['rows']} | {item['columns']} | "
            f"{item['date_column'] or '-'} | "
            f"{item.get('date_min', '-')} → {item.get('date_max', '-')} |"
        )
    lines.extend([
        "",
        "## 8. 输入绑定",
        "",
    ])
    for key, value in payload["inputs"].items():
        lines.append(f"- `{key}`：`{value}`")
    lines.extend([
        "",
        "## 9. 已知限制",
        "",
    ])
    lines.extend(f"- {item}" for item in payload["known_limits"])
    lines.extend([
        "",
        "## 10. 复现",
        "",
        "```bash",
        f"backend/.venv/bin/python {Path(__file__).resolve().relative_to(ROOT).as_posix()} --run",
        "```",
        "",
    ])
    return "\n".join(lines)


def publish(payload: dict[str, Any], attachment: bytes) -> dict[str, Any]:
    from app.factor_research.automation import bind_research_evidence
    from app.factor_research.research_contract import (
        ResearchPreregistration,
        ResearchResultEnvelope,
        validate_result_for_preregistration,
    )
    from app.factor_research.standard_validation import (
        build_standard_validation_receipt,
        check_standard_validation_constraints,
    )

    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError(f"R579B result already exists: {RESULT}")
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Read-only field decay audit; no portfolio return path.",
        },
        {
            "status": "not_applicable",
            "reason": "No parameter search or candidate selection is performed.",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"standard_validation failed: {checked['errors']}")
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": prereg["runner"],
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": payload["generated_at"],
            "conclusion": payload["conclusion"],
            "gate_results": {
                "stopped_field_count_at_last_partition": payload[
                    "stopped_field_count_at_last_partition"
                ],
                "structure_anomaly_count": len(payload["dataset"]["partition_shape_anomalies"]),
                "all_26_graded": payload["rebuild_grading"]["all_26_graded"],
                "data_mutation": payload["data_mutation"]["performed"],
            },
            "metrics": {
                "standard_validation": receipt,
                "dataset": payload["dataset"],
                "status_counts_at_last_partition": payload["status_counts_at_last_partition"],
                "stopped_field_count_at_last_partition": payload[
                    "stopped_field_count_at_last_partition"
                ],
                "last_non_null_by_date": payload["last_non_null_by_date"],
                "all_field_all_null_at_dates": payload["all_field_all_null_at_dates"],
                "r578_factor_comparison": payload["r578_factor_comparison"],
                "rebuild_grading": payload["rebuild_grading"],
                "macro_inventory": payload["macro_inventory"],
                "inputs": payload["inputs"],
                "known_limits": payload["known_limits"],
            },
            "source_result_hashes": [payload["inputs"]["ext_timeseries_inventory_sha256"]],
            "known_limits": payload["known_limits"],
            "negative_knowledge": [
                f"{row['field']}:{row['status_at_last_partition']}"
                for row in payload["field_decay"]
                if row["status_at_last_partition"] != "healthy"
            ],
            "output_policy": {
                "active_version": None,
                "orders_generated": False,
                "paper_target_generated": False,
                "production_enabled": False,
            },
        }
    )
    result_raw = (
        json.dumps(
            result.model_dump(mode="json"),
            ensure_ascii=False,
            sort_keys=True,
            indent=2,
        )
        + "\n"
    ).encode("utf-8")
    markdown_raw = render_markdown(payload).encode("utf-8")
    prereg_model = ResearchPreregistration.model_validate_json(
        PREREG.read_bytes()
    )
    errors = validate_result_for_preregistration(
        prereg_model, result, preregistration_sha256=prereg_hash
    )
    if errors:
        raise RuntimeError(f"result/preregistration mismatch: {errors}")
    runner_path = ROOT / prereg["runner"]
    if sha256_file(runner_path) != prereg["runner_sha256"]:
        raise RuntimeError("research runner hash no longer matches preregistration")
    attachment_path = RESEARCH / ATTACHMENT_NAME
    write_immutable(RESULT, result_raw)
    try:
        write_immutable(MARKDOWN, markdown_raw)
        write_immutable(attachment_path, attachment)
        record, _created = bind_research_evidence(
            DATA,
            operation="r579b_ext_field_decay_audit_published",
            evidence_paths=[RESULT, MARKDOWN, attachment_path],
            research_id=RESEARCH_ID,
            payload={
                "verdict": result.conclusion,
                "reason": REPUBLICATION_REASON,
                "supersedes_record_id": SUPERSEDES_RECORD_ID,
                "input_fingerprints": {
                    "research_type": RESEARCH_TYPE,
                    "preregistration_sha256": prereg_hash,
                    "runner_sha256": prereg["runner_sha256"],
                    "result_sha256": hashlib.sha256(result_raw).hexdigest(),
                    "markdown_sha256": hashlib.sha256(markdown_raw).hexdigest(),
                    "attachments": {
                        ATTACHMENT_NAME: hashlib.sha256(attachment).hexdigest()
                    },
                },
                "metrics": result.metrics,
            },
        )
    except Exception:
        for created in (attachment_path, MARKDOWN, RESULT):
            if created.exists():
                created.unlink()
        raise
    return {
        "result": RESULT.relative_to(ROOT).as_posix(),
        "markdown": MARKDOWN.relative_to(ROOT).as_posix(),
        "result_sha256": hashlib.sha256(result_raw).hexdigest(),
        "markdown_sha256": hashlib.sha256(markdown_raw).hexdigest(),
        "ledger_record_id": record.record_id,
        "supersedes_record_id": SUPERSEDES_RECORD_ID,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration()
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.run:
        payload, attachment = build_payload()
        print(json.dumps(publish(payload, attachment), ensure_ascii=False, indent=2))
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
