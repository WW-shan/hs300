#!/usr/bin/env python3
"""R581: first-pass screen of 19 never-referenced catalog factors.

Scope
-----
`app.factor_research.catalog.all_factors()` returns 214 registered factors.
Cross-checking every published `data/factor_research/research/*result.json` and
`*preregistration.json` for literal factor-id references leaves 19 factors that
have never appeared in any published study.  This runner produces their first
IC / coverage / incremental evidence.

This is a *statistical screen*: it makes no portfolio-return claim, publishes no
active version, and does not promote any factor to production.

Data-integrity contract
-----------------------
`data/kline_daily_enriched` has 2163 date partitions.  Six of them are flagged
by `app.data_quality.kline_partitions`:

* ``2026-10-15`` — non-trading-day residue (1 row, ``002294.SZ``).
* ``2026-10-16 / 19 / 20 / 21 / 22`` — full-market snapshots (5563-5570 rows
  vs the normal 228-301).

Handling (declared up front, and echoed into the published ``inputs`` block):

* ``2026-10-15`` is dropped outright: it is not a trading day, so keeping it
  would create a spurious session in the forward-return calendar.
* The five full-market snapshots are **retained but universe-normalised**: each
  is inner-joined to the r526 PIT snapshot for that exact date, which removes
  roughly 5,260 non-member rows per day and restores a 299-300 row HS300
  cross-section.  Dropping those five dates outright would remove five *real*
  trading days and silently stretch every ``horizon=5`` forward return that
  spans the gap.
* All six dates are listed in ``QUARANTINED_PARTITIONS`` and reported in
  ``inputs``; the per-date cross-section is asserted to stay <= 300.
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

from app.backtest import stats_v2  # noqa: E402
from app.backtest.fundamentals import (  # noqa: E402
    attach_fundamental_factors,
    load_fundamental_snapshot,
)
from app.data_quality.kline_partitions import (  # noqa: E402
    FULL_MARKET_SNAPSHOT_PARTITIONS,
    NON_TRADING_DAY_PARTITIONS,
    quarantine_filter,
)
from app.factor_research.extended_parameter_data import (  # noqa: E402
    load_existing_ext_factors,
)
from app.factor_research.incremental import (  # noqa: E402
    pairwise_cross_sectional_correlation,
)
from app.factor_research.neutralization import (  # noqa: E402
    industry_size_neutral_score,
)
from app.factor_research.research_contract import (  # noqa: E402
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.signal_scan import calculate_rank_ic  # noqa: E402
from app.factor_research.standard_validation import (  # noqa: E402
    build_standard_validation_receipt,
    check_standard_validation_constraints,
)
from app.factors.registry import get_factor  # noqa: E402
from app.indicators.pipeline import compute_indicators  # noqa: E402
from app.strategy.scoring import scoring_value_expr  # noqa: E402

RESEARCH_ID = "R581"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r581_untested_factor_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r581_untested_factor_screen_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r581_untested_factor_screen_result.json"
MARKDOWN = RESEARCH / "r581_untested_factor_screen_result.md"
TABLE = RESEARCH / "r581_untested_factor_screen_candidates.csv"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R579_RESULT = RESEARCH / "r579_untested_price_factor_screen_result.json"
R530_RESULT = RESEARCH / "r530_unified_factor_library_mc_result.json"

START = date(2022, 5, 5)
TRAIN_END = date(2024, 12, 31)
VALIDATION_START = date(2025, 1, 1)
VALIDATION_END = date(2025, 10, 13)
RECENT_START = date(2025, 10, 14)
END = date(2026, 11, 5)
LOAD_START = date(2019, 1, 1)

HORIZON = 5
MINIMUM_CROSS_SECTION = 30
MINIMUM_COVERAGE = 0.75
MINIMUM_VALID_DATES = 500
MINIMUM_TRAIN_IC = 0.005
MAX_INCREMENTAL_P = 0.20
MAX_FDR_Q = 0.20
MAX_STABLE7_CORRELATION = 0.85
INCREMENTAL_WEIGHT = 0.2

# ---------------------------------------------------------------------------
# Candidate pool: the 19 catalog factors with zero literal references in any
# published result / preregistration JSON (verified 2026-12-04).
# ---------------------------------------------------------------------------
EXT_CANDIDATES: tuple[str, ...] = (
    "ext_alt_hs300_dividend_ttm_cash",
    "ext_alt_hs300_fund_holding_value_chg_qoq_low",
    "ext_alt_hs300_holder_top10_free_float_share",
    "ext_alt_hs300_hs300_stock_rel_industry_top3_flag",
    "ext_alt_hs300_pledge_ratio_low",
)
PRICE_CANDIDATES: tuple[str, ...] = (
    "change_pct",
    "gap_return",
    "vwap_bias",
    "log_amount",
    "kdj_k",
    "kdj_d",
    "kdj_j",
    "kdj_kd_diff",
    "macd_hist",
    "macd_dif_pct",
    "macd_dea_pct",
    "macd_hist_pct",
)
FINANCIAL_CANDIDATES: tuple[str, ...] = (
    "inventory_turnover_ttm",
    "receivable_turnover_ttm",
)
CANDIDATES: tuple[str, ...] = EXT_CANDIDATES + PRICE_CANDIDATES + FINANCIAL_CANDIDATES

FACTOR_LABELS: dict[str, str] = {
    "change_pct": "日涨跌幅",
    "gap_return": "隔夜跳空收益",
    "vwap_bias": "收盘相对 VWAP 偏离",
    "log_amount": "成交额对数（非尺度无关）",
    "kdj_k": "KDJ-K",
    "kdj_d": "KDJ-D",
    "kdj_j": "KDJ-J",
    "kdj_kd_diff": "KDJ K−D 差",
    "macd_hist": "MACD 柱（非尺度无关）",
    "macd_dif_pct": "MACD DIF 相对收盘",
    "macd_dea_pct": "MACD DEA 相对收盘",
    "macd_hist_pct": "MACD 柱相对收盘",
    "inventory_turnover_ttm": "存货周转率(TTM)",
    "receivable_turnover_ttm": "应收周转率(TTM)",
    "ext_alt_hs300_dividend_ttm_cash": "股息(TTM 现金)",
    "ext_alt_hs300_fund_holding_value_chg_qoq_low": "基金持仓市值环比变化",
    "ext_alt_hs300_holder_top10_free_float_share": "前十大股东自由流通占比",
    "ext_alt_hs300_hs300_stock_rel_industry_top3_flag": "HS300 行业内相对前三标记",
    "ext_alt_hs300_pledge_ratio_low": "质押比例低位",
}

# Full-market snapshot dates are retained but universe-normalised.
FULL_MARKET_SNAPSHOT_DATES: tuple[str, ...] = tuple(
    value.date.isoformat() for value in FULL_MARKET_SNAPSHOT_PARTITIONS
)
# Non-trading-day residue is dropped outright.
DROPPED_PARTITIONS: tuple[str, ...] = tuple(
    f"date={value.date.isoformat()}" for value in NON_TRADING_DAY_PARTITIONS
)
# Every quarantined date, declared for the published ``inputs`` block.
QUARANTINED_PARTITIONS: tuple[str, ...] = (
    tuple(f"date={v.date.isoformat()}" for v in NON_TRADING_DAY_PARTITIONS)
    + tuple(f"date={v.date.isoformat()}" for v in FULL_MARKET_SNAPSHOT_PARTITIONS)
)

INDICATOR_NEEDS: frozenset[str] = frozenset(
    {
        "change_pct",
        "prev_close",
        "kdj_k",
        "kdj_d",
        "kdj_j",
        "macd_dif",
        "macd_dea",
        "macd_hist",
        "vwap",
        "amount_ma",
        "volume",
        "amount",
        "close",
    }
)

PRICE_COLUMNS: tuple[str, ...] = (
    "symbol",
    "date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "amount",
    "turnover_rate",
    "consecutive_limit_ups",
)


# ---------------------------------------------------------------------------
# small utilities (mirroring the R575 / R579 published conventions)
# ---------------------------------------------------------------------------
def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sidecar(path: Path) -> str:
    sidecar = path.with_name(path.name + ".sha256")
    if not sidecar.is_file():
        raise RuntimeError(f"missing sidecar: {path}")
    parts = sidecar.read_text(encoding="ascii").strip().split()
    if len(parts) != 2 or parts[1] != path.name or parts[0] != sha256(path):
        raise RuntimeError(f"invalid sidecar: {path}")
    return parts[0]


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


def _input_paths(root: Path) -> dict[str, Path]:
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "r579_result": root / R579_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
    }


def factor_specs() -> dict[str, dict[str, Any]]:
    """Registry + catalog backed declarations for the 19 candidates."""
    from app.factor_research.catalog import all_factors

    catalog = {spec.id: spec for spec in all_factors()}
    out: dict[str, dict[str, Any]] = {}
    for factor_id in CANDIDATES:
        spec = get_factor(factor_id) or catalog.get(factor_id)
        if spec is None:
            raise RuntimeError(f"R581 factor is not registered: {factor_id}")
        out[factor_id] = {
            "factor_id": factor_id,
            "label": FACTOR_LABELS[factor_id],
            "kind": spec.kind,
            "warmup_bars": spec.warmup_bars,
            "scale_free": bool(spec.scale_free),
            "dependencies": sorted(spec.dependencies),
            "loader": (
                "extension_timeseries"
                if factor_id in EXT_CANDIDATES
                else "financial_pit"
                if factor_id in FINANCIAL_CANDIDATES
                else "price_indicators"
            ),
        }
    return out


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the 19 catalog factors that have never appeared in any published "
            "study carry standalone or incremental cross-sectional information "
            "on the r526 PIT HS300 universe?"
        ),
        "hypothesis": (
            "At least one of the 19 untested factors clears the frozen coverage, "
            "training-IC, validation, incremental and FDR gates, and is therefore "
            "worth a dedicated follow-up study.  No factor is promoted to "
            "production by this screen."
        ),
        "candidates": list(CANDIDATES),
        "candidate_specs": factor_specs(),
        "windows": {
            "start": START.isoformat(),
            "train_end": TRAIN_END.isoformat(),
            "validation_start": VALIDATION_START.isoformat(),
            "validation_end": VALIDATION_END.isoformat(),
            "recent_start": RECENT_START.isoformat(),
            "end": END.isoformat(),
        },
        "execution": {
            "horizon": HORIZON,
            "minimum_cross_section": MINIMUM_CROSS_SECTION,
            "incremental_weight": INCREMENTAL_WEIGHT,
            "neutralization": "industry_l1 + log_float_mv",
            "forward_return": "close.shift(-5).over(symbol)/close - 1",
        },
        "gates": {
            "minimum_coverage": MINIMUM_COVERAGE,
            "minimum_valid_dates": MINIMUM_VALID_DATES,
            "minimum_train_ic": MINIMUM_TRAIN_IC,
            "max_incremental_p": MAX_INCREMENTAL_P,
            "max_fdr_q": MAX_FDR_Q,
            "max_stable7_correlation": MAX_STABLE7_CORRELATION,
            "validation_ic_positive": True,
            "recent_is_diagnostic_only": True,
        },
        "orientation_protocol": {
            "rule": "train_sign",
            "train_window_used_for_orientation": [START.isoformat(), TRAIN_END.isoformat()],
            "validation_and_recent_used_for_orientation": False,
            "rationale": (
                "The registry declares direction='none' for these technical "
                "indicators, so orientation is fixed from the training window "
                "only and then confirmed out-of-sample in validation and recent."
            ),
        },
        "data_integrity": {
            "quarantined_partitions": list(QUARANTINED_PARTITIONS),
            "dropped_partitions": list(DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(FULL_MARKET_SNAPSHOT_DATES),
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
        "scale_free_handling": {
            "scale_free_false_factors": [
                factor_id
                for factor_id in CANDIDATES
                if not factor_specs()[factor_id]["scale_free"]
            ],
            "treatment": (
                "industry+size neutralised IC is reported for every candidate in "
                "addition to raw directional IC; a candidate with scale_free=False "
                "is judged on the neutralised series in the narrative but the gate "
                "table uses raw directional IC for comparability with R575/R579."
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
        raise FileExistsError(f"R581 preregistration already exists: {PREREG}")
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
        "data_source": "project_data_with_r526_pit_membership",
        "input_hashes": {name: sha256(path) for name, path in _input_paths(root).items()},
        "parameters": design,
        "sample": design["windows"],
        "execution": {
            "cost_multiplier": 2,
            "leverage": "none",
            "matching": "signal_close_to_t5_close_return",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "train_ic_min": MINIMUM_TRAIN_IC,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "incremental_train_positive": True,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "validation_ic_positive": True,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "falsification_checks": [
            "selection_uses_training_and_validation_only",
            "recent_not_used_for_selection",
            "orientation_uses_training_window_only",
            "no_portfolio_return_claim",
            "quarantined_partitions_declared",
            "all_19_candidates_explicitly_classified",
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
        raise RuntimeError("R581 runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R581 input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(CANDIDATES):
        raise RuntimeError("R581 candidate set changed")


# ---------------------------------------------------------------------------
# panel construction
# ---------------------------------------------------------------------------
def _load_membership(root: Path) -> pl.DataFrame:
    r579 = _load_module("research_r579_untested_price_factor_screen")
    return r579._load_membership(root)


def _partition_paths() -> list[Path]:
    paths = sorted((DATA / "kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(DATA / "kline_daily_enriched")
    keep = [path for path in paths if path.parent.name not in set(DROPPED_PARTITIONS)]
    if len(keep) != len(paths) - len(DROPPED_PARTITIONS):
        raise RuntimeError("R581 dropped partition is missing from the price store")
    return keep


def build_price_panel(membership: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Universe-normalised price panel with forward returns and size proxy."""
    paths = _partition_paths()
    prices = (
        pl.scan_parquet(
            [str(path) for path in paths],
            missing_columns="insert",
            extra_columns="ignore",
            hive_partitioning=False,
        )
        .filter(pl.col("symbol").is_in(sorted(membership["symbol"].unique().to_list())))
        .filter((pl.col("date") >= LOAD_START) & (pl.col("date") <= END))
        .select(list(PRICE_COLUMNS))
        .collect()
        .sort(["symbol", "date"])
    )

    snapshot_dates = [date.fromisoformat(value) for value in FULL_MARKET_SNAPSHOT_DATES]
    ordinary = prices.filter(~pl.col("date").is_in(snapshot_dates))
    snapshots = (
        prices.filter(pl.col("date").is_in(snapshot_dates))
        .join(membership, on=["date", "symbol"], how="inner")
        .select(PRICE_COLUMNS)
    )
    prices = pl.concat([ordinary, snapshots], how="vertical").sort(["symbol", "date"])

    duplicates = prices.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicates.height:
        raise RuntimeError("R581 price panel has duplicate symbol/date rows")

    raw_widths = (
        prices.filter(pl.col("date").is_in(snapshot_dates))
        .group_by("date")
        .len()
        .sort("date")
    )
    prices = prices.with_columns(
        (
            pl.col("close").shift(-HORIZON).over("symbol") / pl.col("close") - 1.0
        ).alias("forward_return_5d"),
        pl.when((pl.col("turnover_rate") > 0) & (pl.col("volume") > 0))
        .then((pl.col("close") * pl.col("volume") / pl.col("turnover_rate")).log())
        .otherwise(None)
        .alias("log_float_mv"),
    )

    r530 = _load_module("research_r530_unified_factor_library_mc")
    industry = r530.load_pit_industry(ROOT)
    prices = r530.map_industry_asof(prices, industry).sort(["symbol", "date"])

    evidence = {
        "price_rows_after_universe_normalisation": prices.height,
        "snapshot_cross_sections_after_normalisation": {
            row["date"].isoformat(): int(row["len"]) for row in raw_widths.to_dicts()
        },
    }
    return prices, evidence


def build_factor_panel(prices: pl.DataFrame) -> pl.DataFrame:
    """Materialise the indicator closure plus ext and financial factor columns."""
    base_cols = [c for c in PRICE_COLUMNS if c in prices.columns]
    indicators = compute_indicators(
        prices.select(base_cols + ["forward_return_5d", "log_float_mv", "industry_l1"]),
        needed=set(INDICATOR_NEEDS),
        assume_sorted=False,
    )

    expressions: list[pl.Expr] = []
    missing: list[str] = []
    for name in PRICE_CANDIDATES:
        expression = scoring_value_expr(indicators.columns, name)
        if expression is None:
            missing.append(name)
            continue
        expressions.append(expression.cast(pl.Float64).alias(name))
    if missing:
        raise RuntimeError(f"R581 scoring expressions unavailable: {missing}")

    frame = indicators.with_columns(expressions).select(
        [
            "symbol",
            "date",
            "close",
            "forward_return_5d",
            "industry_l1",
            "log_float_mv",
            *PRICE_CANDIDATES,
        ]
    )

    ext_map = {f: f.removeprefix("ext_alt_hs300_") for f in EXT_CANDIDATES}
    ext = load_existing_ext_factors(DATA, ext_map)
    frame = frame.join(ext, on=["symbol", "date"], how="left")

    snapshot = load_fundamental_snapshot(DATA)
    if snapshot is None:
        raise RuntimeError("R581 financial snapshot unavailable")
    frame = attach_fundamental_factors(frame, snapshot, list(FINANCIAL_CANDIDATES))

    return frame.sort(["symbol", "date"])


# ---------------------------------------------------------------------------
# evaluation
# ---------------------------------------------------------------------------
def _ic_summary(ic: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    from app.factor_research.parameter_mc import stats_for_period

    return stats_for_period(ic, start, end, 1, horizon=HORIZON, include_distribution=True)


def _delta_summary(paired: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    values = paired.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).select((pl.col("combined_ic") - pl.col("base_ic")).alias("delta"))["delta"].to_numpy()
    if values.size <= HORIZON + 2:
        return {"n_dates": int(values.size), "directional_delta": None, "nw_t": None, "p_value": None}
    nw = stats_v2.newey_west_t(values, lag=HORIZON)
    return {
        "n_dates": int(values.size),
        "directional_delta": round(float(values.mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
        "p_value": (
            round(float(stats_v2.normal_two_sided_p(nw[0])), 8) if nw is not None else None
        ),
    }


def _coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    valid = panel.filter(pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite())
    widths = valid.group_by("date").len().sort("date")["len"]
    return {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
    }


def _raw_panel(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    return panel.select(
        "symbol",
        "date",
        "forward_return_5d",
        "industry_l1",
        "log_float_mv",
        pl.col(factor_id).alias("_candidate_score"),
        pl.when(pl.col(factor_id).is_not_null() & (denominator > 0))
        .then(pl.col(factor_id).rank("average").over("date") / denominator)
        .otherwise(None)
        .alias("_candidate_pct"),
    ).filter(pl.col("_candidate_score").is_not_null())


def _direction_adjust(frame: pl.DataFrame, sign: float) -> pl.DataFrame:
    return frame.with_columns(
        (
            pl.col("_candidate_pct")
            if sign >= 0
            else (1.0 - pl.col("_candidate_pct"))
        ).alias("_candidate_pct_directional")
    )


def _evaluate_candidate(
    factor_id: str,
    base: pl.DataFrame,
    panel: pl.DataFrame,
) -> dict[str, Any]:
    raw = _raw_panel(panel, factor_id)
    raw_ic = calculate_rank_ic(
        raw, "_candidate_pct", "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    )
    if raw_ic.is_empty():
        raise RuntimeError(f"R581 candidate has no rank IC: {factor_id}")

    train_frame = raw_ic.filter((pl.col("date") >= START) & (pl.col("date") <= TRAIN_END))
    if train_frame.is_empty():
        raise RuntimeError(f"R581 candidate has no training IC: {factor_id}")
    train_ic_mean = float(train_frame["ic"].mean())
    sign = 1.0 if train_ic_mean >= 0.0 else -1.0

    directional = _direction_adjust(raw, sign)
    directional_ic = calculate_rank_ic(
        directional,
        "_candidate_pct_directional",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )
    neutralized = industry_size_neutral_score(
        directional,
        score_column="_candidate_pct_directional",
        industry_column="industry_l1",
        size_column="log_float_mv",
        output_column="_candidate_neutral",
        minimum_cross_section=MINIMUM_CROSS_SECTION,
    )
    neutral_ic = calculate_rank_ic(
        neutralized, "_candidate_neutral", "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    )

    stats = {
        "train": _ic_summary(directional_ic, START, TRAIN_END),
        "validation": _ic_summary(directional_ic, VALIDATION_START, VALIDATION_END),
        "recent": _ic_summary(directional_ic, RECENT_START, END),
        "full": _ic_summary(directional_ic, START, END),
    }
    neutral_stats = {
        "train": _ic_summary(neutral_ic, START, TRAIN_END),
        "validation": _ic_summary(neutral_ic, VALIDATION_START, VALIDATION_END),
        "recent": _ic_summary(neutral_ic, RECENT_START, END),
        "full": _ic_summary(neutral_ic, START, END),
    }

    work = base.join(
        directional.select(
            "symbol",
            "date",
            "forward_return_5d",
            pl.col("_candidate_pct_directional").alias("_candidate_pct"),
        ),
        on=["symbol", "date"],
        how="inner",
    ).sort(["date", "symbol"])
    if work.is_empty():
        raise RuntimeError(f"R581 candidate has no overlap with baseline: {factor_id}")
    work = work.with_columns(
        (
            (1.0 - INCREMENTAL_WEIGHT) * pl.col("_base_pct")
            + INCREMENTAL_WEIGHT * pl.col("_candidate_pct")
        ).alias("_combined_pct")
    )
    base_ic = calculate_rank_ic(
        work, "_base_pct", "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    )
    combined_ic = calculate_rank_ic(
        work, "_combined_pct", "forward_return_5d", minimum=MINIMUM_CROSS_SECTION
    )
    paired = (
        base_ic.select(["date", pl.col("ic").alias("base_ic")])
        .join(combined_ic.select(["date", pl.col("ic").alias("combined_ic")]), on="date", how="inner")
        .sort("date")
    )
    _, correlations = pairwise_cross_sectional_correlation(
        work, {"stable7": "_base_pct", "candidate": "_candidate_pct"},
        minimum_symbols=MINIMUM_CROSS_SECTION,
    )
    corr = correlations.get("stable7|candidate") or correlations.get("candidate|stable7") or {}

    return {
        "factor_id": factor_id,
        "label": FACTOR_LABELS[factor_id],
        "train_sign": int(sign),
        "train_ic_unsigned": round(train_ic_mean, 6),
        "coverage": _coverage(panel, factor_id),
        "raw_ic": stats,
        "neutralized_ic": neutral_stats,
        "train_ic": stats["train"].get("directional_ic"),
        "validation_ic": stats["validation"].get("directional_ic"),
        "recent_ic": stats["recent"].get("directional_ic"),
        "full_ic": stats["full"].get("directional_ic"),
        "incremental": {
            "train": _delta_summary(paired, START, TRAIN_END),
            "validation": _delta_summary(paired, VALIDATION_START, VALIDATION_END),
            "recent": _delta_summary(paired, RECENT_START, END),
            "full": _delta_summary(paired, START, END),
        },
        "correlation_to_stable7": (
            round(abs(float(corr["mean_abs"])), 6)
            if corr.get("mean_abs") is not None
            else None
        ),
        "effective_cross_section": {
            "minimum": int(work.group_by("date").len()["len"].min()),
            "median": round(float(work.group_by("date").len()["len"].median()), 3),
            "maximum": int(work.group_by("date").len()["len"].max()),
        },
    }


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    coverage = candidate.get("coverage") or {}
    incremental = candidate.get("incremental") or {}
    train_inc = incremental.get("train") or {}
    checks = {
        "coverage_ge_0_75": float(coverage.get("factor_non_null_ratio") or 0.0) >= MINIMUM_COVERAGE,
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "train_ic_ge_0_005": float(candidate.get("train_ic") or 0.0) >= MINIMUM_TRAIN_IC,
        "validation_ic_positive": float(candidate.get("validation_ic") or 0.0) > 0.0,
        "incremental_train_positive": float(train_inc.get("directional_delta") or 0.0) > 0.0,
        "incremental_nw_p_le_0_20": (
            train_inc.get("p_value") is not None
            and float(train_inc["p_value"]) <= MAX_INCREMENTAL_P
        ),
        "fdr_q_le_0_20": (
            candidate.get("q_value") is not None and float(candidate["q_value"]) <= MAX_FDR_Q
        ),
        "stable7_corr_le_0_85": (
            candidate.get("correlation_to_stable7") is None
            or float(candidate["correlation_to_stable7"]) <= MAX_STABLE7_CORRELATION
        ),
    }
    diagnostics = {
        "recent_ic_positive": float(candidate.get("recent_ic") or 0.0) > 0.0,
        "recent_incremental_positive": float(
            (incremental.get("recent") or {}).get("directional_delta") or 0.0
        ) > 0.0,
    }
    selection_pass = all(checks.values())
    return {
        "checks": {**checks, **diagnostics},
        "selection_checks": checks,
        "selection_pass": selection_pass,
        "recent_is_diagnostic_only": True,
        "conclusion": "finalist" if selection_pass else "rejected",
    }


def _assign_fdr(rows: dict[str, dict[str, Any]]) -> None:
    ids = sorted(rows)
    incremental_p = [
        (rows[f]["incremental"].get("train") or {}).get("p_value") for f in ids
    ]
    raw_p = [(rows[f]["raw_ic"].get("train") or {}).get("p_value") for f in ids]
    incremental_q = stats_v2.bh_fdr_qvalues(incremental_p)
    raw_q = stats_v2.bh_fdr_qvalues(raw_p)
    for fid, inc_q, raw_qv in zip(ids, incremental_q, raw_q, strict=True):
        rows[fid]["q_value"] = round(float(inc_q), 8) if inc_q is not None else None
        rows[fid]["raw_q_value"] = round(float(raw_qv), 8) if raw_qv is not None else None


def build_payload(
    *,
    base: pl.DataFrame,
    candidate_rows: dict[str, dict[str, Any]],
    panel_evidence: dict[str, Any],
) -> dict[str, Any]:
    _assign_fdr(candidate_rows)
    for fid in sorted(candidate_rows):
        candidate_rows[fid]["gate"] = candidate_gate(candidate_rows[fid])
    finalists = [f for f, row in sorted(candidate_rows.items()) if row["gate"]["selection_pass"]]

    data_gaps = [
        f
        for f, row in sorted(candidate_rows.items())
        if not row["gate"]["selection_checks"].get("coverage_ge_0_75", False)
        or not row["gate"]["selection_checks"].get("valid_dates_ge_500", False)
    ]
    rejected = sorted(f for f in candidate_rows if f not in set(finalists))

    receipt = build_standard_validation_receipt(
        {"status": "not_applicable", "reason": "Statistical factor screen produces no portfolio path"},
        {"status": "not_applicable", "reason": "Candidate formulas are frozen before evaluation"},
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R581 standard validation failed: {checked['errors']}")

    coverage_values = [
        row["coverage"]["factor_non_null_ratio"] for row in candidate_rows.values()
    ]
    negative = [
        "R581 statistical screen: finalists=" + (", ".join(finalists) if finalists else "none"),
        "Rejected candidates (retained as negative knowledge): " + ", ".join(rejected),
        "All 19 factors remain research-only (active_version=null); none are promoted.",
    ]
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "inputs": {
            "quarantined_partitions": list(QUARANTINED_PARTITIONS),
            "dropped_partitions": list(DROPPED_PARTITIONS),
            "full_market_snapshot_dates": list(FULL_MARKET_SNAPSHOT_DATES),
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
            "Rolling indicator windows are computed on the 460 ever-member price panel before the daily membership join, so windows are not distorted by membership gaps.",
            "No portfolio path, transaction cost, or capacity claim is made; this is a statistical screen only.",
            "Extension fields are declared PIT, not independently byte-audited in this round.",
        ],
        "negative_knowledge": negative,
        "output_policy": {"active_version": None},
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        f"# {RESEARCH_ID} 未测因子首轮筛查",
        "",
        "> statistical_screen；不产生任何组合收益结论；`active_version=null`。",
        "",
        "## 数据完整性",
        "",
        f"- 隔离清单（全部声明）：{', '.join(payload['inputs']['quarantined_partitions'])}",
        f"- 直接丢弃：{', '.join(payload['inputs']['dropped_partitions'])}（非交易日）",
        f"- 全市场快照按 r526 PIT 横截面归一：{', '.join(payload['inputs']['full_market_snapshot_dates'])}",
        "",
        "## 19 个候选",
        "",
        "| 因子 | 覆盖率 | 有效日期 | train IC | validation IC | recent IC | 增量Δ | 增量p | q | stable7 corr | 判定 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for fid, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        raw = row["raw_ic"]
        inc = row["incremental"]["train"]
        gate = row["gate"]
        lines.append(
            f"| `{fid}` | {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates']} "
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
            },
            "metrics": payload,
            "source_result_hashes": [sha256(R579_RESULT), sha256(R530_RESULT)],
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
        operation="r581_untested_factor_screen_published",
    ).__dict__


def _write_table(payload: dict[str, Any]) -> None:
    rows = []
    for fid, row in sorted(payload["candidates"].items()):
        rows.append(
            {
                "factor_id": fid,
                "label": row["label"],
                "loader": factor_specs()[fid]["loader"],
                "coverage": row["coverage"]["factor_non_null_ratio"],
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
    raw = (pl.DataFrame(rows).write_csv() + "\n").encode()
    _write_immutable(TABLE, raw)


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = _load_membership(root)
    prices, panel_evidence = build_price_panel(membership)
    factor_panel = build_factor_panel(prices)
    base = _build_base(root, membership, prices)

    # Evaluation sample = the r526 PIT daily cross-section.
    panel = factor_panel.join(membership, on=["symbol", "date"], how="inner").sort(
        ["date", "symbol"]
    )
    widths = panel.group_by("date").len()["len"]
    if widths.len() == 0:
        raise RuntimeError("R581 evaluation panel is empty")
    if int(widths.max()) > 300:
        raise RuntimeError(f"R581 daily cross-section exceeds 300 rows: {int(widths.max())}")

    candidate_rows = {
        fid: _evaluate_candidate(fid, base, panel) for fid in CANDIDATES
    }
    return build_payload(base=base, candidate_rows=candidate_rows, panel_evidence=panel_evidence)


def _build_base(root: Path, membership: pl.DataFrame, panel: pl.DataFrame) -> pl.DataFrame:
    r530 = _load_module("research_r530_unified_factor_library_mc")
    r547 = _load_module("research_r547_incremental_factor_screen")
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    core = r547._stable_core(root, context, membership)
    return core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )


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
        raise FileExistsError("R581 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    _write_table(payload)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
                "rejected": payload["rejected"],
                "data_gaps": payload["data_gaps"],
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
