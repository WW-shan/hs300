#!/usr/bin/env python3
"""Build and verify a versioned parity-corrected alt-event extension table."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from collections.abc import Iterable
from datetime import date
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "backend", ROOT / "scripts"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.services.ext_data import (  # noqa: E402
    INTERNAL_CONFIG_MARKER,
    ExtConfig,
    ExtConfigStore,
    ExtField,
)
from app.services.fs_utils import atomic_write_parquet  # noqa: E402

CORRECTED_ID = "alt_hs300_event_parity_2026_11_30"
CORRECTED_LABEL = "HS300 event parity correction 2026-11-30"
EVENT_FIELDS = (
    "lhb_net_buy_ratio_20d",
    "lhb_inst_net_buy_ratio_20d",
    "lhb_event_count_20d_low",
    "repurchase_event_60d",
    "block_trade_ratio_20d_low",
    "block_premium_20d",
)
FIELD_LABELS = {
    "lhb_net_buy_ratio_20d": "龙虎榜净买额占市场成交额20日衰减",
    "lhb_inst_net_buy_ratio_20d": "龙虎榜机构净买额占市场成交额20日衰减",
    "lhb_event_count_20d_low": "龙虎榜上榜次数20日衰减反向",
    "repurchase_event_60d": "回购计划公告60日衰减",
    "block_trade_ratio_20d_low": "大宗交易成交额占流通市值20日衰减反向",
    "block_premium_20d": "大宗交易成交额加权折溢率20日衰减",
}
DEFAULT_REPORT = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "alt_hs300_event_parity_correction_2026-11-30.json"
)
DEFAULT_OUTPUT = ROOT / "data" / "ext_data" / CORRECTED_ID / "timeseries"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _directory_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    for child in sorted(item for item in path.rglob("*") if item.is_file()):
        digest.update(child.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(child.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _load_builder() -> Any:
    path = ROOT / "scripts" / "build_alt_factor_data.py"
    spec = importlib.util.spec_from_file_location("alt_event_parity_builder", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_actual(root: Path) -> pl.DataFrame:
    paths = sorted(
        (root / "data" / "ext_data" / "alt_hs300" / "timeseries").glob(
            "date=*/part.parquet"
        )
    )
    return (
        pl.scan_parquet([str(path) for path in paths], include_file_paths="_source_path")
        .select(
            [
                "symbol",
                pl.col("_source_path")
                .str.extract(r"date=(\d{4}-\d{2}-\d{2})", 1)
                .str.to_date(strict=False)
                .alias("date"),
                *EVENT_FIELDS,
            ]
        )
        .collect()
        .sort(["symbol", "date"])
    )


def dense_event_frame(
    dates: Iterable[date],
    symbols: Iterable[str],
    sparse_frames: dict[str, pl.DataFrame],
) -> pl.DataFrame:
    """Cross-join the current calendar and zero-fill all six event fields."""
    calendar = pl.DataFrame({"date": list(dates)}).join(
        pl.DataFrame({"symbol": list(symbols)}), how="cross"
    )
    combined = calendar
    for name in ("lhb", "repurchase", "block"):
        frame = sparse_frames.get(name)
        if frame is None or frame.is_empty():
            continue
        combined = combined.join(frame, on=["symbol", "date"], how="left")
    for field in EVENT_FIELDS:
        if field not in combined.columns:
            combined = combined.with_columns(pl.lit(None, dtype=pl.Float64).alias(field))
    return (
        combined.select("symbol", "date", *EVENT_FIELDS)
        .with_columns([pl.col(field).fill_null(0.0) for field in EVENT_FIELDS])
        .sort(["date", "symbol"])
    )


def audit_event_parity(
    actual: pl.DataFrame,
    expected: pl.DataFrame,
    *,
    required_dates: Iterable[date],
    observed_dates: Iterable[date],
) -> dict[str, Any]:
    """Compare every event field without dropping sparse or zero-filled rows."""
    missing = sorted(set(required_dates) - set(observed_dates))
    joined = actual.join(expected, on=["symbol", "date"], how="full", coalesce=True, suffix="_expected")
    fields = {}
    for field in EVENT_FIELDS:
        expected_column = f"{field}_expected"
        actual_series = joined[field] if field in joined.columns else pl.Series(field, [])
        expected_series = (
            joined[expected_column]
            if expected_column in joined.columns
            else pl.Series(expected_column, [])
        )
        difference = (actual_series.fill_null(0.0) - expected_series.fill_null(0.0)).abs()
        mismatch = difference > 1e-9
        fields[field] = {
            "checked_rows": joined.height,
            "mismatch_rows": int(mismatch.sum()),
            "max_abs_difference": round(float(difference.max() or 0.0), 12),
            "actual_nonzero_rows": int((actual_series.fill_null(0.0) != 0.0).sum()),
            "expected_nonzero_rows": int(
                (expected_series.fill_null(0.0) != 0.0).sum()
            ),
      }
    return {
        "fields": fields,
        "missing_dates": [item.isoformat() for item in missing],
        "observed_date_count": len(set(observed_dates)),
        "required_date_count": len(set(required_dates)),
        "pass": not missing and all(row["mismatch_rows"] == 0 for row in fields.values()),
    }


def write_corrected_dataset(
    frame: pl.DataFrame,
    output_directory: Path,
    *,
    data_dir: Path,
) -> int:
    output_directory = Path(output_directory)
    if output_directory.exists():
        raise FileExistsError(f"corrected dataset already exists: {output_directory}")
    cfg = ExtConfig(
        id=CORRECTED_ID,
        label=CORRECTED_LABEL,
        mode="timeseries",
        fields=[ExtField(field, "float", FIELD_LABELS[field]) for field in EVENT_FIELDS],
        description=(
            "Versioned parity correction for LHB, repurchase and block-trade event fields. "
            "The original alt_hs300 timeseries remains unchanged for historical reproducibility."
        ),
    )
    ExtConfigStore(data_dir).upsert(cfg)
    marker = data_dir / "ext_data" / CORRECTED_ID / INTERNAL_CONFIG_MARKER
    marker.write_text("internal versioned research dataset\n", encoding="utf-8")
    output_directory.mkdir(parents=True, exist_ok=False)
    count = 0
    for part in frame.sort(["date", "symbol"]).partition_by("date", maintain_order=True):
        day = part["date"][0]
        target = output_directory / f"date={day.isoformat()}" / "part.parquet"
        target.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_parquet(part.drop("date"), target)
        count += 1
    return count


def _write_immutable(path: Path, payload: dict[str, Any]) -> str:
    if path.exists() or path.with_name(path.name + ".sha256").exists():
        raise FileExistsError(f"research report already exists: {path}")
    raw = (
        json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False)
        + "\n"
    ).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    digest = hashlib.sha256(raw).hexdigest()
    path.with_name(path.name + ".sha256").write_text(
        f"{digest}  {path.name}\n", encoding="ascii"
    )
    return digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=ROOT)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--output-dataset", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--build-dataset", action="store_true")
    args = parser.parse_args()
    source_root = args.source_root.resolve()
    builder = _load_builder()
    dates, symbols = builder._calendar()
    sparse = {
        "lhb": builder._lhb_daily(dates, symbols),
        "repurchase": builder._repurchase_daily(dates, symbols),
        "block": builder._block_trade_daily(dates, symbols),
    }
    expected = dense_event_frame(dates, symbols, sparse)
    actual = _load_actual(source_root)
    before = audit_event_parity(
        actual,
        expected,
        required_dates=dates,
        observed_dates=actual["date"].unique().to_list(),
    )
    corrected_audit = None
    corrected_digest = None
    partition_count = None
    if args.build_dataset:
        partition_count = write_corrected_dataset(
            expected, args.output_dataset, data_dir=source_root / "data"
        )
        corrected = _load_actual_from_path(args.output_dataset)
        corrected_audit = audit_event_parity(
            corrected,
            expected,
            required_dates=dates,
            observed_dates=corrected["date"].unique().to_list(),
        )
        corrected_digest = _directory_sha256(args.output_dataset)
        if not corrected_audit["pass"]:
            raise RuntimeError("corrected event dataset failed its own parity audit")
    payload = {
        "schema_version": 1,
        "kind": "alt_event_parity_correction",
        "generated_at": date.today().isoformat(),
        "root_cause": (
            "The existing alt_hs300 timeseries was built before the current calendar/source "
            "snapshot. It omits 2026-10-15 and its stale event decay/source values diverge "
            "from a rebuild using the current raw LHB, repurchase and block-trade caches. "
            "The original dataset is left unchanged for historical reproducibility."
        ),
        "source_dataset": "data/ext_data/alt_hs300/timeseries",
        "source_dataset_sha256": _directory_sha256(
            source_root / "data" / "ext_data" / "alt_hs300" / "timeseries"
        ),
        "corrected_dataset": f"data/ext_data/{CORRECTED_ID}/timeseries",
        "corrected_dataset_sha256": corrected_digest,
        "corrected_partition_count": partition_count,
        "before": before,
        "after": corrected_audit,
        "field_disposition": {field: "retained_and_recomputed" for field in EVENT_FIELDS},
        "known_limits": [
            "The original historical extension table is not overwritten.",
            "The corrected dataset is a versioned local input and must be selected explicitly.",
            "Parity proves agreement with the current project builder and raw caches, not source-vendor authenticity.",
        ],
    }
    digest = _write_immutable(args.report, payload)
    record = ResearchLedger(ROOT / "data").append(
        "alt_event_parity_correction_published",
        actor="research",
        payload={
            "evidence_refs": [
                {
                    "path": args.report.relative_to(ROOT).as_posix(),
                    "sha256": digest,
                }
            ],
            "input_fingerprints": {
                "source_dataset_sha256": payload["source_dataset_sha256"],
                "corrected_dataset_sha256": corrected_digest,
                "field_disposition": payload["field_disposition"],
            },
            "metrics": {
                "before_mismatch_rows": {
                    field: row["mismatch_rows"] for field, row in before["fields"].items()
                },
                "after_pass": corrected_audit["pass"] if corrected_audit else None,
            },
            "verdict": "corrected_versioned" if corrected_audit else "audited",
            "reason": payload["root_cause"],
        },
    )
    print(
        json.dumps(
            {
                "report": args.report.relative_to(ROOT).as_posix(),
                "report_sha256": digest,
                "ledger_record_id": record.record_id,
                "before_pass": before["pass"],
                "after_pass": corrected_audit["pass"] if corrected_audit else None,
            },
            ensure_ascii=False,
        )
    )
    return 0


def _load_actual_from_path(path: Path) -> pl.DataFrame:
    paths = sorted(Path(path).glob("date=*/part.parquet"))
    return (
        pl.scan_parquet([str(item) for item in paths], include_file_paths="_source_path")
        .select(
            [
                "symbol",
                pl.col("_source_path")
                .str.extract(r"date=(\d{4}-\d{2}-\d{2})", 1)
                .str.to_date(strict=False)
                .alias("date"),
                *EVENT_FIELDS,
            ]
        )
        .collect()
        .sort(["symbol", "date"])
    )


if __name__ == "__main__":
    raise SystemExit(main())
