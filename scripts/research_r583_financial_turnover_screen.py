#!/usr/bin/env python3
"""R583A: re-screen the newly materialised financial turnover factors on v4.

This is a statistical screen only.  It reuses R581's IC, incremental,
correlation, coverage and gate implementations verbatim through module import;
the only new data path is the versioned ``alt_hs300_v4_2026_12_04`` extension
dataset, which contains the two PIT financial-turnover columns added in this
round.  No portfolio path is simulated and no active version is published.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.factor_research.catalog import all_factors  # noqa: E402
from app.factors.registry import get_factor  # noqa: E402

RESEARCH_ID = "R583A"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r583_financial_turnover_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r583a_financial_turnover_screen_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r583a_financial_turnover_screen_result.json"
MARKDOWN = RESEARCH / "r583a_financial_turnover_screen_result.md"
TABLE = RESEARCH / "r583a_financial_turnover_screen_candidates.csv"

V4_ID = "alt_hs300_v4_2026_12_04"
V4_ROOT = DATA / "ext_data" / V4_ID
V4_TIMESERIES = V4_ROOT / "timeseries"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R581_RESULT = RESEARCH / "r581_untested_factor_screen_result.json"
R530_RESULT = RESEARCH / "r530_unified_factor_library_mc_result.json"
R583_ORIGINAL_RESULT = RESEARCH / "r583_financial_turnover_screen_result.json"

# Canonical catalog ids.  The v4 source column for pledge is the unprefixed
# ``pledge_ratio_low``; the panel aliases it to the registered extension id so
# it can share R581's evaluation path unchanged.
CANDIDATES: tuple[str, ...] = (
    "inventory_turnover_ttm",
    "receivable_turnover_ttm",
    "ext_alt_hs300_pledge_ratio_low",
)
SOURCE_COLUMNS: dict[str, str] = {
    "inventory_turnover_ttm": "inventory_turnover_ttm",
    "receivable_turnover_ttm": "receivable_turnover_ttm",
    "ext_alt_hs300_pledge_ratio_low": "pledge_ratio_low",
}

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)


def _load_module(name: str) -> Any:
    path = ROOT / "scripts" / f"{name}.py"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


R581 = _load_module("research_r581_untested_factor_screen")


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _tree_sha256(root: Path) -> str:
    """Hash a versioned dataset by relative path, size and exact bytes."""
    digest = hashlib.sha256()
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix()
        digest.update(relative.encode("utf-8"))
        digest.update(b"\0")
        digest.update(str(path.stat().st_size).encode("ascii"))
        digest.update(b"\0")
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
    return digest.hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


def _write_immutable(path: Path, raw: bytes) -> None:
    if path.exists():
        raise FileExistsError(f"immutable research artifact already exists: {path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
    path.with_name(path.name + ".sha256").write_text(
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n", encoding="ascii"
    )


def _input_hashes() -> dict[str, str]:
    return {
        "v4_dataset": _tree_sha256(V4_ROOT),
        "membership": sha256(MEMBERSHIP),
        "industry": sha256(INDUSTRY),
        "r581_result": sha256(R581_RESULT),
        "r530_result": sha256(R530_RESULT),
        **(
            {"r583_original_result": sha256(R583_ORIGINAL_RESULT)}
            if R583_ORIGINAL_RESULT.exists()
            else {}
        ),
    }


def factor_specs() -> dict[str, dict[str, Any]]:
    catalog = {spec.id: spec for spec in all_factors()}
    out: dict[str, dict[str, Any]] = {}
    for factor_id in CANDIDATES:
        spec = get_factor(factor_id) or catalog.get(factor_id)
        if spec is None:
            raise RuntimeError(f"R583A factor is not registered: {factor_id}")
        out[factor_id] = {
            "factor_id": factor_id,
            "label": R581.FACTOR_LABELS[factor_id],
            "source_field": SOURCE_COLUMNS[factor_id],
            "loader": "alt_hs300_v4_timeseries",
            "kind": spec.kind,
            "warmup_bars": spec.warmup_bars,
            "scale_free": bool(spec.scale_free),
            "dependencies": sorted(spec.dependencies),
        }
    return out


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "After materialising inventory_turnover_ttm and "
            "receivable_turnover_ttm from balance_sheet+income in the v4 PIT "
            "extension dataset, do they clear coverage and incremental gates "
            "on the r526 PIT HS300 universe, and does pledge_ratio_low remain "
            "a data-gap candidate?"
        ),
        "hypothesis": (
            "The two turnover factors will exceed the 0.75 coverage floor after "
            "the PIT evaluator fix; final selection still requires all frozen "
            "standalone, validation, incremental, FDR and stable7-correlation "
            "gates.  No factor is promoted by this screen."
        ),
        "candidates": list(CANDIDATES),
        "candidate_specs": factor_specs(),
        "data_source": {
            "dataset_id": V4_ID,
            "path": str(V4_ROOT.relative_to(ROOT)),
            "mode": "timeseries",
            "field_aliases": {SOURCE_COLUMNS[fid]: fid for fid in CANDIDATES},
            "note": (
                "Versioned internal ext_data; ignored by the active extension "
                "registry and consumed only through this research runner."
            ),
        },
        "windows": {
            "start": START.isoformat(),
            "train_end": TRAIN_END.isoformat(),
            "validation_start": VALIDATION_START.isoformat(),
            "validation_end": VALIDATION_END.isoformat(),
            "recent_start": RECENT_START.isoformat(),
            "end": END.isoformat(),
        },
        "execution": {
            "horizon": R581.HORIZON,
            "minimum_cross_section": R581.MINIMUM_CROSS_SECTION,
            "incremental_weight": R581.INCREMENTAL_WEIGHT,
            "neutralization": "industry_l1 + log_float_mv",
            "forward_return": "close.shift(-5).over(symbol)/close - 1",
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "minimum_coverage": R581.MINIMUM_COVERAGE,
            "minimum_valid_dates": R581.MINIMUM_VALID_DATES,
            "minimum_train_ic": R581.MINIMUM_TRAIN_IC,
            "max_incremental_p": R581.MAX_INCREMENTAL_P,
            "max_fdr_q": R581.MAX_FDR_Q,
            "max_stable7_correlation": R581.MAX_STABLE7_CORRELATION,
            "validation_ic_positive": True,
            "recent_is_diagnostic_only": True,
        },
        "orientation_protocol": {
            "rule": "train_sign",
            "train_window_used_for_orientation": [START.isoformat(), TRAIN_END.isoformat()],
            "validation_and_recent_used_for_orientation": False,
            "rationale": (
                "The financial catalog declares direction=high, but the "
                "cross-sectional percentile orientation is still fixed from the "
                "training window only, matching R581."
            ),
        },
        "data_integrity": {
            "quarantined_partitions": list(R581.QUARANTINED_PARTITIONS),
            "dropped_partitions": list(R581.DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(R581.FULL_MARKET_SNAPSHOT_DATES),
            "snapshot_handling": (
                "full-market snapshots are universe-normalised to the r526 PIT "
                "cross-section; they are not deleted because they are real "
                "trading days and deleting them would distort horizon=5 returns"
            ),
            "max_daily_cross_section_asserted": 300,
        },
        "survivorship_disclosure": {
            "membership_source": "r526_unified_pit_bundle_window/daily_snapshots.parquet",
            "valid_cross_section_median": 248,
            "valid_cross_section_min": 208,
            "valid_cross_section_max": 300,
            "sessions_below_250": 637,
            "sessions_total": 1093,
            "note": (
                "Effective cross-section is below the nominal 300 on most "
                "sessions because the PIT membership file only reports symbols "
                "that had a live snapshot that day."
            ),
        },
        "coverage_reference": {
            "prior_round": "R581",
            "prior_dataset": "alt_hs300 (v3-era fields; not v4)",
            "expected_change": (
                "inventory/receivable should move from the R581 data-gap "
                "coverage to >=0.75; pledge_ratio_low is re-measured on v4 and "
                "may remain source-limited"
            ),
        },
        "standard_validation": {
            "schema_version": 1,
            "suite_version": "v1",
            "gbm": {
                "required": False,
                "status": "not_applicable",
                "reason": "Statistical factor screen produces no portfolio path",
            },
            "parameter_mc": {
                "required": False,
                "status": "not_applicable",
                "reason": "Candidate formulas are frozen before evaluation",
            },
        },
        "output_policy": {
            "active_version": None,
            "research_only": True,
            "no_portfolio_claim": True,
        },
    }


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R583A preregistration already exists: {PREREG}")
    design = scientific_design()
    payload = {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "question": design["question"],
        "hypothesis": design["hypothesis"],
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": sha256(Path(__file__).resolve()),
        "data_source": f"project_data_{V4_ID}",
        "input_hashes": _input_hashes(),
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "cost_multiplier": design["execution"]["cost_multiplier"],
            "leverage": design["execution"]["leverage"],
            "matching": design["execution"]["matching"],
            "max_exposure_pct": design["execution"]["max_exposure_pct"],
        },
        "gates": {
            "coverage_min": R581.MINIMUM_COVERAGE,
            "valid_dates_min": R581.MINIMUM_VALID_DATES,
            "train_ic_min": R581.MINIMUM_TRAIN_IC,
            "incremental_nw_p_max": R581.MAX_INCREMENTAL_P,
            "fdr_q_max": R581.MAX_FDR_Q,
            "stable7_correlation_max": R581.MAX_STABLE7_CORRELATION,
            "incremental_train_positive": True,
            "validation_ic_positive": True,
            "recent_is_diagnostic_only": True,
        },
        "falsification_checks": [
            "Coverage below 0.75 or fewer than 500 valid dates leaves the factor in data_gap.",
            "A non-positive validation IC rejects the candidate even if training IC is high.",
            "A non-positive training incremental delta or incremental NW p>0.20 rejects the candidate.",
            "A BH-FDR q>0.20 rejects the candidate.",
            "A stable7 mean absolute correlation >0.85 rejects the candidate.",
            "No portfolio, paper-target, order or production policy is emitted.",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path) -> None:
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    verify_sidecar(root / RESEARCH_PREREGISTRATION)
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R583A runner hash no longer matches preregistration")
    for name, value in _input_hashes().items():
        if value != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R583A input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R583A candidate set changed")


def _build_factor_panel(prices: pl.DataFrame) -> pl.DataFrame:
    ext = (
        pl.scan_parquet(
            str(V4_TIMESERIES / "date=*" / "part.parquet"),
            hive_partitioning=True,
        )
        .filter((pl.col("date") >= START) & (pl.col("date") <= END))
        .select([
            "symbol",
            "date",
            pl.col("inventory_turnover_ttm"),
            pl.col("receivable_turnover_ttm"),
            pl.col("pledge_ratio_low").alias("ext_alt_hs300_pledge_ratio_low"),
        ])
        .collect()
        .sort(["symbol", "date"])
    )
    duplicates = ext.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("R583A v4 extension panel has duplicate symbol/date rows")
    return prices.join(ext, on=["symbol", "date"], how="left").sort(["symbol", "date"])


def _prior_r581_coverage() -> dict[str, float]:
    payload = json.loads(R581_RESULT.read_text(encoding="utf-8"))
    rows = (payload.get("metrics") or {}).get("candidates") or {}
    return {
        factor_id: float((rows.get(factor_id) or {}).get("coverage", {}).get("factor_non_null_ratio"))
        for factor_id in CANDIDATES
        if (rows.get(factor_id) or {}).get("coverage", {}).get("factor_non_null_ratio") is not None
    }


def build_payload(
    *,
    base: pl.DataFrame,
    candidate_rows: dict[str, dict[str, Any]],
    panel_evidence: dict[str, Any],
) -> dict[str, Any]:
    R581._assign_fdr(candidate_rows)
    prior = _prior_r581_coverage()
    for factor_id in sorted(candidate_rows):
        candidate_rows[factor_id]["gate"] = R581.candidate_gate(candidate_rows[factor_id])
        candidate_rows[factor_id]["prior_r581_coverage"] = prior.get(factor_id)
        candidate_rows[factor_id]["source_field"] = SOURCE_COLUMNS[factor_id]

    finalists = [fid for fid, row in sorted(candidate_rows.items()) if row["gate"]["selection_pass"]]
    data_gaps = [
        fid
        for fid, row in sorted(candidate_rows.items())
        if not row["gate"]["selection_checks"].get("coverage_ge_0_75", False)
        or not row["gate"]["selection_checks"].get("valid_dates_ge_500", False)
    ]
    rejected = sorted(fid for fid in candidate_rows if fid not in set(finalists))

    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Statistical factor screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "Candidate formulas are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R583A standard validation failed: {checked['errors']}")

    coverage_values = [row["coverage"]["factor_non_null_ratio"] for row in candidate_rows.values()]
    negative = [
            "R583A statistical screen: finalists=" + (", ".join(finalists) if finalists else "none"),
        "Rejected candidates (retained as negative knowledge): " + ", ".join(rejected),
        "Pledge coverage remains source-limited: "
        + f"{candidate_rows['ext_alt_hs300_pledge_ratio_low']['coverage']['factor_non_null_ratio']:.4%} "
        + "of r526 membership rows in the frozen window.",
        "All candidates remain research-only (active_version=null); none are promoted.",
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "inputs": {
            "quarantined_partitions": list(R581.QUARANTINED_PARTITIONS),
            "dropped_partitions": list(R581.DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(R581.FULL_MARKET_SNAPSHOT_DATES),
            "v4_dataset": str(V4_ROOT.relative_to(ROOT)),
            "v4_dataset_sha256": _tree_sha256(V4_ROOT),
            **panel_evidence,
        },
        "baseline": {
            "members": "stable7 (r547 _stable_core)",
            "dataset_rows": base.height,
        },
        "candidates": candidate_rows,
        "finalists": finalists,
        "rejected": rejected,
        "data_gaps": data_gaps,
        "coverage_summary": {
            "minimum": min(coverage_values) if coverage_values else 0.0,
            "maximum": max(coverage_values) if coverage_values else 0.0,
        },
        "standard_validation": receipt,
        "conclusion": "watch_only" if finalists else "rejected",
        "known_limits": [
            "Historical constituent and industry vintages are reconstructed project inputs, not provider publication snapshots.",
            "Survivorship: the r526 PIT cross-section reports a median of 248 of 300 names, and 637 of 1093 sessions fall below 250 names.",
            "Orientation for every candidate is fixed from the training window only; validation and recent windows are strictly out-of-sample.",
            "The five full-market snapshot dates are universe-normalised to the r526 PIT cross-section rather than deleted, because deleting real trading days would distort horizon=5 forward returns.",
            "The two turnover fields use a four-quarter cumulative-to-single-quarter reconstruction and year-ago average balances; stale announce timestamps fall back to the statutory deadline under financial_pit semantics.",
            "The v4 extension dataset is an internal research input; it is not an active extension configuration and does not alter production factor availability.",
            "Pledge source snapshots remain sparse; a coverage failure is a source-wide data gap, not a formula result.",
            "R583A is a windowed amendment of the already-published R583 run; the original R583 artifacts remain immutable.",
            "No portfolio path, transaction cost, capacity or production claim is made; this is a statistical screen only.",
        ],
        "negative_knowledge": negative,
        "output_policy": {"active_version": None},
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# {RESEARCH_ID} 财务周转率与质押因子筛查（窗口化修订）",
        "",
        "> statistical_screen；不产生任何组合收益结论；`active_version=null`。",
        "",
        "## 数据完整性",
        "",
        f"- v4 数据集：`{payload['inputs']['v4_dataset']}`",
        f"- 隔离清单（全部声明）：{', '.join(payload['inputs']['quarantined_partitions'])}",
        f"- 直接丢弃：{', '.join(payload['inputs']['dropped_partitions'])}（非交易日）",
        f"- 全市场快照按 r526 PIT 横截面归一：{', '.join(payload['inputs']['full_market_snapshot_dates'])}",
        "",
        "## 覆盖率变化",
        "",
        "| 因子 | R581 覆盖率 | R583A v4 覆盖率 | 变化 |",
        "| --- | ---: | ---: | ---: |",
    ]
    for fid, row in sorted(payload["candidates"].items()):
        old = row.get("prior_r581_coverage")
        new = row["coverage"]["factor_non_null_ratio"]
        delta = None if old is None else new - old
        lines.append(
            f"| `{fid}` | {old:.2%} | {new:.2%} | {delta:+.2%} |"
            if old is not None and delta is not None
            else f"| `{fid}` | n/a | {new:.2%} | n/a |"
        )
    lines += [
        "",
        "## 3 个候选",
        "",
        "| 因子 | 源字段 | 覆盖率 | 有效日期 | train IC | validation IC | recent IC | 增量Δ | 增量p | q | stable7 corr | 判定 |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for fid, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        raw = row["raw_ic"]
        inc = row["incremental"]["train"]
        gate = row["gate"]
        lines.append(
            f"| `{fid}` | `{row['source_field']}` | {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates']} "
            f"| {raw['train'].get('directional_ic')} | {raw['validation'].get('directional_ic')} "
            f"| {raw['recent'].get('directional_ic')} | {inc.get('directional_delta')} "
            f"| {inc.get('p_value')} | {row.get('q_value')} "
            f"| {row.get('correlation_to_stable7')} "
            f"| {'PASS' if gate['selection_pass'] else 'reject'} |"
        )
    lines += [
        "",
        "## 入选与缺口",
        "",
        f"- finalists：{', '.join(payload['finalists']) if payload['finalists'] else '无'}",
        f"- rejected：{len(payload['rejected'])} 个（已写入负知识）",
        f"- data gaps：{', '.join(payload['data_gaps']) if payload['data_gaps'] else '无'}",
        "",
        "## 边界",
        "",
        *[f"- {item}" for item in payload["known_limits"]],
        "",
    ]
    return "\n".join(lines)


def _candidate_csv(payload: dict[str, Any]) -> bytes:
    rows = []
    for fid, row in sorted(payload["candidates"].items()):
        rows.append(
            {
                "factor_id": fid,
                "source_field": row["source_field"],
                "coverage": row["coverage"]["factor_non_null_ratio"],
                "prior_r581_coverage": row.get("prior_r581_coverage"),
                "valid_dates": row["coverage"]["valid_dates"],
                "train_ic": row["train_ic"],
                "validation_ic": row["validation_ic"],
                "recent_ic": row["recent_ic"],
                "full_ic": row["full_ic"],
                "incremental_train_delta": row["incremental"]["train"].get("directional_delta"),
                "incremental_train_p": row["incremental"]["train"].get("p_value"),
                "q_value": row.get("q_value"),
                "correlation_to_stable7": row.get("correlation_to_stable7"),
                "selection_pass": row["gate"]["selection_pass"],
            }
        )
    return (pl.DataFrame(rows).write_csv() + "\n").encode()


def publish_result(payload: dict[str, Any]) -> dict[str, Any]:
    prereg_hash = verify_sidecar(PREREG)
    prereg = json.loads(PREREG.read_text(encoding="utf-8"))
    result = ResearchResultEnvelope.model_validate(
        {
            "schema_version": 1,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": prereg["runner_sha256"],
            "preregistration_sha256": prereg_hash,
            "generated_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "conclusion": payload["conclusion"],
            "gate_results": {
                "finalists": payload["finalists"],
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
                "selection_uses_recent": False,
                "orientation_uses_validation": False,
                "coverage_summary": payload["coverage_summary"],
            },
            "metrics": payload,
            "source_result_hashes": [
                sha256(R581_RESULT),
                sha256(R530_RESULT),
                _tree_sha256(V4_ROOT),
                *([sha256(R583_ORIGINAL_RESULT)] if R583_ORIGINAL_RESULT.exists() else []),
            ],
            "formal_evidence": None,
            "known_limits": payload["known_limits"],
            "negative_knowledge": payload["negative_knowledge"],
            "output_policy": payload["output_policy"],
        }
    )
    return publish_research_artifacts(
        DATA,
        preregistration_path=PREREG,
        result=result,
        markdown=render_markdown(payload),
        operation="r583_financial_turnover_screen_published",
        attachments=[(TABLE.name, _candidate_csv(payload))],
    ).__dict__


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = R581._load_membership(root)
    prices, panel_evidence = R581.build_price_panel(membership)
    factor_panel = _build_factor_panel(prices)
    base = R581._build_base(root, membership, prices)

    panel = factor_panel.join(membership, on=["symbol", "date"], how="inner").sort(
        ["date", "symbol"]
    )
    panel = panel.filter((pl.col("date") >= START) & (pl.col("date") <= END))
    panel_evidence["evaluation_panel_rows"] = panel.height
    panel_evidence["evaluation_dates"] = panel["date"].n_unique()
    widths = panel.group_by("date").len()["len"]
    if widths.len() == 0:
        raise RuntimeError("R583A evaluation panel is empty")
    if int(widths.max()) > 300:
        raise RuntimeError(f"R583A daily cross-section exceeds 300 rows: {int(widths.max())}")

    candidate_rows = {
        factor_id: R581._evaluate_candidate(factor_id, base, panel)
        for factor_id in CANDIDATES
    }
    return build_payload(base=base, candidate_rows=candidate_rows, panel_evidence=panel_evidence)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--freeze-preregistration", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    if args.freeze_preregistration:
        path = freeze_preregistration(ROOT)
        print(json.dumps({"preregistration": path.relative_to(ROOT).as_posix()}))
        return 0
    if args.preflight:
        print(json.dumps(scientific_design(), ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if RESULT.exists() or MARKDOWN.exists() or TABLE.exists():
        raise FileExistsError("R583A result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
                "coverage": {
                    fid: row["coverage"]["factor_non_null_ratio"]
                    for fid, row in payload["candidates"].items()
                },
                "published_result": str(published.get("result_path")),
                "ledger_record_id": published.get("ledger_record_id"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
