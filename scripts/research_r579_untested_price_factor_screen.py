#!/usr/bin/env python3
"""R579: first statistical screen of seven never-tested price/volume factors.

This runner evaluates the only seven catalog factors that, as of
catalog/library_manifest_2026-12-03_v2.json, were never referenced by any
research JSON in data/factor_research/research/*.json:

    amplitude_trend_20_60, atr_14, mom_accel_20_60, rsi_14_delta_5d,
    vol_regime_5_60, vol_trend_5_10, vol_trend_5_60

All seven are registered in backend/app/factors/registry.py and dispatched by
backend/app/strategy/scoring.py.  The enriched K-line store does NOT persist
their intermediate columns, so this runner materialises the dependency closure
through app.indicators.pipeline.compute_indicators before evaluating each
factor expression.

This is a statistical screen.  It produces no portfolio path, no order, no
paper target, and no active version.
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

RESEARCH_ID = "R579"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r579_untested_price_factor_screen.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r579_untested_price_factor_screen_preregistration.json"
)

DATA = ROOT / "data"
RESEARCH = DATA / "factor_research" / "research"
PREREG = ROOT / RESEARCH_PREREGISTRATION
RESULT = RESEARCH / "r579_untested_price_factor_screen_result.json"
MARKDOWN = RESEARCH / "r579_untested_price_factor_screen_result.md"
MEMBERSHIP = RESEARCH / "r526_unified_pit_bundle_window" / "daily_snapshots.parquet"
INDUSTRY = RESEARCH / "r526_unified_pit_bundle_window" / "industry_history.parquet"
R578_RESULT = RESEARCH / "r578_macro_gated_portfolio_result.json"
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

FACTORS: tuple[str, ...] = (
    "amplitude_trend_20_60",
    "atr_14",
    "mom_accel_20_60",
    "rsi_14_delta_5d",
    "vol_regime_5_60",
    "vol_trend_5_10",
    "vol_trend_5_60",
)

FACTOR_LABELS: dict[str, str] = {
    "amplitude_trend_20_60": "振幅趋势（20日/60日）",
    "atr_14": "ATR(14) 原值（非尺度无关）",
    "mom_accel_20_60": "动量加速度（20日 − 60日）",
    "rsi_14_delta_5d": "RSI(14) 五日变化",
    "vol_regime_5_60": "波动率状态（5日/60日）",
    "vol_trend_5_10": "成交量趋势（5日/10日）",
    "vol_trend_5_60": "成交量趋势（5日/60日）",
}

# 中间指标列闭包。enriched K 线只存 15 列原始 OHLCV，不含这些列。
INDICATOR_NEEDS: frozenset[str] = frozenset(
    {
        "amplitude",
        "atr_14",
        "momentum_20d",
        "momentum_60d",
        "rsi_14",
        "vol_ma5",
        "vol_ma10",
        "prev_close",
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

# 2026-10-15 不是交易日：kline_index_daily 无该分区，r526 无该 session，
# 仅有 002294.SZ 一行。若保留，会把一个伪交易日插入 forward_return_5d
# 的 shift(-5) 窗口，因此必须整分区排除。
EXCLUDED_PARTITIONS: tuple[str, ...] = ("date=2026-10-15",)

# 这 5 个分区是全市场快照（5563–5570 行），但它们是真实交易日。
# 若整分区排除，会人为制造 5 个交易日缺口并破坏 forward_return_5d。
# 因此保留，但逐行 join 当日 r526 名单，只保留当日真实成分股。
FULL_MARKET_SNAPSHOT_DATES: tuple[str, ...] = (
    "2026-10-16",
    "2026-10-19",
    "2026-10-20",
    "2026-10-21",
    "2026-10-22",
)

# atr_14 的 scale_free=False；除 rank IC 外额外报告行业+规模中性化 IC，
# 并同时报告 atr_pct 作为尺度无关参照。
SUPPLEMENTARY_FACTORS: tuple[str, ...] = ("atr_pct",)

STABLE7 = (
    {"family_id": "amount_level", "parameter": 120, "tier": "P2"},
    {"family_id": "bollinger_width", "parameter": 10, "tier": "P2"},
    {"family_id": "dividend_yield_quantile", "parameter": 0.7, "tier": "P4"},
    {"family_id": "fund_holding_ratio_absolute", "parameter": -0.05, "tier": "P3"},
    {"family_id": "max_return", "parameter": 60, "tier": "P2"},
    {"family_id": "turnover_level", "parameter": 120, "tier": "P2"},
    {"family_id": "vol_of_vol", "parameter": 20, "tier": "P1"},
)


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
        f"{hashlib.sha256(raw).hexdigest()}  {path.name}\n",
        encoding="ascii",
    )


def _input_paths(root: Path) -> dict[str, Path]:
    return {
        "membership": root / MEMBERSHIP.relative_to(ROOT),
        "industry": root / INDUSTRY.relative_to(ROOT),
        "r578_result": root / R578_RESULT.relative_to(ROOT),
        "r530_result": root / R530_RESULT.relative_to(ROOT),
    }


def factor_specs() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for factor_id in FACTORS:
        spec = get_factor(factor_id)
        if spec is None:
            raise RuntimeError(f"R579 factor is not registered: {factor_id}")
        out[factor_id] = {
            "factor_id": factor_id,
            "label": FACTOR_LABELS[factor_id],
            "kind": spec.kind,
            "warmup_bars": int(spec.warmup_bars),
            "scale_free": bool(spec.scale_free),
            "dependencies": sorted(spec.dependencies),
            "data_class": "price",
            "pit_status": "not_applicable",
            "direction_prior": "none_two_sided",
            "cross_section_type": "unknown",
        }
    return out


def scientific_design() -> dict[str, Any]:
    return {
        "question": (
            "Do the seven price/volume factors that have never appeared in any "
            "project research JSON carry stable cross-sectional information, and "
            "do they add incremental information beyond the train+validation "
            "stable-seven baseline?"
        ),
        "hypothesis": (
            "At least one of the seven never-tested price/volume factors will show "
            "a train-selected rank IC magnitude at or above 0.005, a positive "
            "validation directional IC, and positive incremental IC against the "
            "stable-seven baseline without exceeding 0.85 correlation."
        ),
        "pre_freeze_exploratory_ic_observed": False,
        "blindness_status": "never_referenced_by_any_research_json",
        "protocol_status": "confirmatory_sign_selected_on_train_only",
        "pre_freeze_exposure_disclosure": (
            "These seven factors appear in no research JSON (full-text scan of 568 "
            "files). No IC, coverage, incremental or correlation statistic had been "
            "computed for them before this preregistration. The catalog carries "
            "research=null for all seven."
        ),
        "candidates": list(FACTORS),
        "supplementary_references": list(SUPPLEMENTARY_FACTORS),
        "factor_specs": factor_specs(),
        "sign_policy": {
            "selection": "sign chosen on train window only",
            "train_window": [str(START), str(TRAIN_END)],
            "validation_window": [str(VALIDATION_START), str(VALIDATION_END)],
            "recent_window": [str(RECENT_START), str(END)],
            "recent_role": "diagnostic_only_not_used_for_selection",
        },
        "horizons": [HORIZON],
        "baseline": "stable7 rank-percentile composite from R547",
        "windows": {
            "load_start": str(LOAD_START),
            "start": str(START),
            "train_end": str(TRAIN_END),
            "validation_start": str(VALIDATION_START),
            "validation_end": str(VALIDATION_END),
            "recent_start": str(RECENT_START),
            "end": str(END),
        },
        "data_integrity": {
            "excluded_partitions": list(EXCLUDED_PARTITIONS),
            "excluded_partition_reasons": {
                "date=2026-10-15": (
                    "not a trading day: absent from kline_index_daily and from the "
                    "r526 membership calendar; single spurious 002294.SZ row"
                )
            },
            "full_market_snapshot_partitions": {
                date_str: (
                    "real trading day with 5563-5570 rows; rows are kept only when "
                    "(date, symbol) joins the r526 daily membership"
                )
                for date_str in FULL_MARKET_SNAPSHOT_DATES
            },
            "symbol_universe_rule": (
                "price rows are restricted to the 460 r526 ever-members; "
                "evaluation sample is restricted to the 300 symbols in the r526 "
                "snapshot for that date"
            ),
        },
        "survivorship_bias_disclosure": {
            "status": "known_and_quantified_not_removable_in_this_round",
            "source": "docs/superpowers/specs/2026-12-04-next-research-round-design.md#2",
            "window_sessions": 1093,
            "effective_cross_section_min": 208,
            "effective_cross_section_median": 248,
            "effective_cross_section_max": 300,
            "sessions_below_250": 637,
            "sessions_below_200": 0,
            "sessions_below_30": 0,
            "cause": (
                "kline_daily_enriched contains clean price history only for the "
                "current 300 members plus 601059.SH; 159 of the 460 r526 members "
                "have no clean price rows at all"
            ),
            "direction_of_bias": "portfolio returns would be overstated, not understated",
            "mitigation": (
                "report the per-date valid cross-section for every factor and state "
                "the survivorship limitation in known_limits; no attempt is made to "
                "impute missing delisted/removed constituents"
            ),
        },
        "gates": {
            "coverage_min": MINIMUM_COVERAGE,
            "valid_dates_min": MINIMUM_VALID_DATES,
            "train_abs_ic_min": MINIMUM_TRAIN_IC,
            "validation_directional_ic_positive": True,
            "incremental_train_positive": True,
            "incremental_nw_p_max": MAX_INCREMENTAL_P,
            "fdr_q_max": MAX_FDR_Q,
            "stable7_correlation_max": MAX_STABLE7_CORRELATION,
            "incremental_weight": INCREMENTAL_WEIGHT,
            "recent_policy": "report_only_not_used_for_selection",
        },
        "execution": {
            "matching": "signal_close_to_t5_close_return",
            "cost_multiplier": 2,
            "leverage": "none",
            "max_exposure_pct": 1.0,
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
                "reason": "Factor formulas are frozen registry definitions",
            },
        },
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
    }


def freeze_preregistration(root: Path) -> Path:
    root = Path(root)
    if PREREG.exists() or PREREG.with_name(PREREG.name + ".sha256").exists():
        raise FileExistsError(f"R579 preregistration already exists: {PREREG}")
    inputs = _input_paths(root)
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
        "input_hashes": {name: sha256(path) for name, path in inputs.items()},
        "parameters": design,
        "sample": design["windows"],
        "execution": design["execution"],
        "gates": design["gates"],
        "falsification_checks": [
            "sign_selected_on_train_only",
            "recent_not_used_for_selection",
            "no_portfolio_return_claim",
            "no_active_version_or_order",
            "all_seven_candidates_were_absent_from_every_prior_research_json",
            "non_trading_day_2026_10_15_excluded_before_forward_return_shift",
            "full_market_snapshot_rows_restricted_to_daily_r526_membership",
            "survivorship_bias_quantified_and_declared",
            "atr_14_scale_dependence_disclosed_and_neutralized_ic_reported",
        ],
        "output_policy": design["output_policy"],
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    raw = (json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
    _write_immutable(PREREG, raw)
    return PREREG


def _verify_binding(root: Path) -> None:
    prereg = json.loads((root / RESEARCH_PREREGISTRATION).read_text(encoding="utf-8"))
    verify_sidecar(root / RESEARCH_PREREGISTRATION)
    if prereg["runner_sha256"] != sha256(Path(__file__).resolve()):
        raise RuntimeError("R579 runner hash no longer matches preregistration")
    for name, path in _input_paths(root).items():
        if sha256(path) != prereg["input_hashes"].get(name):
            raise RuntimeError(f"R579 input changed: {name}")
    if set(prereg["parameters"]["candidates"]) != set(FACTORS):
        raise RuntimeError("R579 candidate set changed")


def _load_membership(root: Path) -> pl.DataFrame:
    r547 = _load_module("research_r547_incremental_factor_screen")
    return r547._load_membership(root)


def _partition_paths() -> list[Path]:
    paths = sorted((DATA / "kline_daily_enriched").glob("date=*/part.parquet"))
    if not paths:
        raise FileNotFoundError(DATA / "kline_daily_enriched")
    excluded = set(EXCLUDED_PARTITIONS)
    kept = [path for path in paths if path.parent.name not in excluded]
    if len(kept) != len(paths) - len(excluded):
        raise RuntimeError("R579 excluded partition is missing from the price store")
    return kept


def build_price_panel(membership: pl.DataFrame) -> pl.DataFrame:
    """Clean price panel with forward returns, size proxy and PIT industry.

    Order of operations matters:
      1. drop the non-trading-day partition before any shift(-5);
      2. keep only the 460 ever-members;
      3. on the five full-market snapshot dates, keep only rows that join the
         r526 snapshot for that exact date (drops ~5120 non-members per day);
      4. compute forward_return_5d and log_float_mv on that clean series;
      5. map PIT industry;
      6. inner-join the daily membership so the evaluation sample is exactly
         the r526 session cross-section.
    """
    paths = _partition_paths()
    prices = (
        pl.scan_parquet([str(path) for path in paths], extra_columns="ignore")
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

    duplicate_rows = prices.group_by(["symbol", "date"]).len().filter(pl.col("len") > 1)
    if duplicate_rows.height:
        raise RuntimeError("R579 price panel has duplicate symbol/date rows")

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

    panel = (
        prices.join(membership, on=["symbol", "date"], how="inner")
        .sort(["date", "symbol"])
    )
    widths = panel.group_by("date").len()["len"]
    if widths.len() == 0:
        raise RuntimeError("R579 panel is empty")
    if int(widths.max()) > 300:
        raise RuntimeError(f"R579 daily cross-section exceeds 300 rows: {int(widths.max())}")
    return panel


def build_factor_panel(panel: pl.DataFrame) -> pl.DataFrame:
    """Materialise the indicator closure and the seven factor expressions."""
    base_cols = [column for column in PRICE_COLUMNS if column in panel.columns]
    indicators = compute_indicators(
        panel.select(base_cols + ["forward_return_5d", "log_float_mv", "industry_l1"]),
        needed=set(INDICATOR_NEEDS),
        assume_sorted=False,
    )

    names = [*FACTORS, *SUPPLEMENTARY_FACTORS]
    expressions: list[pl.Expr] = []
    missing: list[str] = []
    for name in names:
        expression = scoring_value_expr(indicators.columns, name)
        if expression is None:
            missing.append(name)
            continue
        expressions.append(expression.cast(pl.Float64).alias(name))
    if missing:
        raise RuntimeError(f"R579 scoring expressions unavailable: {missing}")

    return (
        indicators.with_columns(expressions)
        .select(
            [
                "symbol",
                "date",
                "close",
                "forward_return_5d",
                "industry_l1",
                "log_float_mv",
                *names,
            ]
        )
        .filter(pl.col("date") >= START)
        .sort(["date", "symbol"])
    )


def _ic_summary(ic: pl.DataFrame, start: date, end: date, sign: float) -> dict[str, Any]:
    from app.factor_research.parameter_mc import stats_for_period

    return stats_for_period(
        ic,
        start,
        end,
        1 if sign >= 0 else -1,
        horizon=HORIZON,
        include_distribution=True,
    )


def _delta_summary(paired: pl.DataFrame, start: date, end: date) -> dict[str, Any]:
    values = paired.filter(
        (pl.col("date") >= start) & (pl.col("date") <= end)
    ).select((pl.col("combined_ic") - pl.col("base_ic")).alias("delta"))["delta"].to_numpy()
    if values.size <= HORIZON + 2:
        return {
            "n_dates": int(values.size),
            "directional_delta": None,
            "nw_t": None,
            "p_value": None,
        }
    nw = stats_v2.newey_west_t(values, lag=HORIZON)
    return {
        "n_dates": int(values.size),
        "directional_delta": round(float(values.mean()), 6),
        "nw_t": round(float(nw[0]), 6) if nw is not None else None,
        "p_value": (
            round(float(stats_v2.normal_two_sided_p(nw[0])), 8)
            if nw is not None
            else None
        ),
    }


def _coverage(panel: pl.DataFrame, factor_id: str) -> dict[str, Any]:
    valid = panel.filter(
        pl.col(factor_id).is_not_null() & pl.col(factor_id).is_finite()
    )
    widths = valid.group_by("date").len().sort("date")["len"]
    return {
        "rows": panel.height,
        "valid_factor_rows": valid.height,
        "factor_non_null_ratio": round(valid.height / panel.height, 6) if panel.height else 0.0,
        "valid_dates": widths.len(),
        "minimum_cross_section": int(widths.min()) if widths.len() else 0,
        "median_cross_section": round(float(widths.median()), 3) if widths.len() else 0.0,
        "maximum_cross_section": int(widths.max()) if widths.len() else 0,
    }


def _raw_panel(panel: pl.DataFrame, factor_id: str) -> pl.DataFrame:
    denominator = pl.col(factor_id).is_not_null().sum().over("date")
    return (
        panel.select(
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
        )
        .filter(pl.col("_candidate_score").is_not_null() & pl.col("_candidate_score").is_finite())
    )


def _direction_adjust(frame: pl.DataFrame, sign: float) -> pl.DataFrame:
    return frame.with_columns(
        (
            pl.col("_candidate_pct")
            if sign >= 0
            else 1.0 - pl.col("_candidate_pct")
        ).alias("_candidate_pct_directional")
    )


def _evaluate_candidate(
    factor_id: str,
    base: pl.DataFrame,
    panel: pl.DataFrame,
    *,
    with_incremental: bool = True,
) -> dict[str, Any]:
    raw = _raw_panel(panel, factor_id)
    raw_ic = calculate_rank_ic(
        raw,
        "_candidate_pct",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )
    if raw_ic.is_empty():
        raise RuntimeError(f"R579 candidate has no rank IC: {factor_id}")

    train_frame = raw_ic.filter((pl.col("date") >= START) & (pl.col("date") <= TRAIN_END))
    if train_frame.is_empty():
        raise RuntimeError(f"R579 candidate has no training IC: {factor_id}")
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
        neutralized,
        "_candidate_neutral",
        "forward_return_5d",
        minimum=MINIMUM_CROSS_SECTION,
    )

    stats = {
        "train": _ic_summary(directional_ic, START, TRAIN_END, 1.0),
        "validation": _ic_summary(directional_ic, VALIDATION_START, VALIDATION_END, 1.0),
        "recent": _ic_summary(directional_ic, RECENT_START, END, 1.0),
        "full": _ic_summary(directional_ic, START, END, 1.0),
    }
    neutral_stats = {
        "train": _ic_summary(neutral_ic, START, TRAIN_END, 1.0),
        "validation": _ic_summary(neutral_ic, VALIDATION_START, VALIDATION_END, 1.0),
        "recent": _ic_summary(neutral_ic, RECENT_START, END, 1.0),
        "full": _ic_summary(neutral_ic, START, END, 1.0),
    }

    result: dict[str, Any] = {
        "factor_id": factor_id,
        "label": FACTOR_LABELS.get(factor_id, factor_id),
        "train_sign": int(sign),
        "train_ic_unsigned": round(train_ic_mean, 6),
        "coverage": _coverage(panel, factor_id),
        "raw_ic": stats,
        "neutralized_ic": neutral_stats,
        "train_ic": stats["train"].get("directional_ic"),
        "validation_ic": stats["validation"].get("directional_ic"),
        "recent_ic": stats["recent"].get("directional_ic"),
        "full_ic": stats["full"].get("directional_ic"),
    }
    if not with_incremental:
        return result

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
        raise RuntimeError(f"R579 candidate has no overlap with baseline: {factor_id}")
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
        .join(
            combined_ic.select(["date", pl.col("ic").alias("combined_ic")]),
            on="date",
            how="inner",
        )
        .sort("date")
    )
    result["incremental"] = {
        "train": _delta_summary(paired, START, TRAIN_END),
        "validation": _delta_summary(paired, VALIDATION_START, VALIDATION_END),
        "recent": _delta_summary(paired, RECENT_START, END),
        "full": _delta_summary(paired, START, END),
    }
    _, correlations = pairwise_cross_sectional_correlation(
        work,
        {"stable7": "_base_pct", "candidate": "_candidate_pct"},
        minimum_symbols=MINIMUM_CROSS_SECTION,
    )
    corr = (
        correlations.get("stable7|candidate")
        or correlations.get("candidate|stable7")
        or {}
    )
    result["correlation_to_stable7"] = (
        round(abs(float(corr["mean_abs"])), 6)
        if corr.get("mean_abs") is not None
        else None
    )
    result["effective_cross_section"] = {
        "minimum": int(work.group_by("date").len()["len"].min()),
        "median": round(float(work.group_by("date").len()["len"].median()), 3),
        "maximum": int(work.group_by("date").len()["len"].max()),
    }
    return result


def candidate_gate(candidate: dict[str, Any]) -> dict[str, Any]:
    coverage = candidate.get("coverage") or {}
    incremental = candidate.get("incremental") or {}
    train_inc = incremental.get("train") or {}
    checks = {
        "coverage_ge_0_75": (
            float(coverage.get("factor_non_null_ratio") or 0.0) >= MINIMUM_COVERAGE
        ),
        "valid_dates_ge_500": int(coverage.get("valid_dates") or 0) >= MINIMUM_VALID_DATES,
        "abs_train_ic_ge_0_005": (
            abs(float(candidate.get("train_ic") or 0.0)) >= MINIMUM_TRAIN_IC
        ),
        "validation_ic_positive": float(candidate.get("validation_ic") or 0.0) > 0.0,
        "incremental_train_positive": (
            float(train_inc.get("directional_delta") or 0.0) > 0.0
        ),
        "incremental_nw_p_le_0_20": (
            train_inc.get("p_value") is not None
            and float(train_inc["p_value"]) <= MAX_INCREMENTAL_P
        ),
        "fdr_q_le_0_20": (
            candidate.get("q_value") is not None
            and float(candidate["q_value"]) <= MAX_FDR_Q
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
        )
        > 0.0,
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
        (rows[factor_id]["incremental"].get("train") or {}).get("p_value")
        for factor_id in ids
    ]
    raw_p = [
        (rows[factor_id]["raw_ic"].get("train") or {}).get("p_value")
        for factor_id in ids
    ]
    incremental_q = stats_v2.bh_fdr_qvalues(incremental_p)
    raw_q = stats_v2.bh_fdr_qvalues(raw_p)
    for factor_id, inc_q, raw_q_value in zip(ids, incremental_q, raw_q, strict=True):
        rows[factor_id]["q_value"] = (
            round(float(inc_q), 8) if inc_q is not None else None
        )
        rows[factor_id]["raw_q_value"] = (
            round(float(raw_q_value), 8) if raw_q_value is not None else None
        )


def _as_public(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": payload["design"],
        "candidates": payload["candidates"],
        "supplementary": payload["supplementary"],
        "finalists": payload["finalists"],
        "data_gaps": payload["data_gaps"],
        "baseline": payload["baseline"],
        "sensitivity": payload["sensitivity"],
        "conclusion": payload["conclusion"],
        "known_limits": payload["known_limits"],
        "standard_validation": payload["standard_validation"],
        "output_policy": payload["output_policy"],
    }


def build_payload(
    *,
    base: pl.DataFrame,
    candidate_rows: dict[str, dict[str, Any]],
    supplementary_rows: dict[str, dict[str, Any]],
    sensitivity_rows: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    _assign_fdr(candidate_rows)
    for factor_id in sorted(candidate_rows):
        candidate_rows[factor_id]["gate"] = candidate_gate(candidate_rows[factor_id])
    finalists = [
        factor_id
        for factor_id, row in sorted(candidate_rows.items())
        if row["gate"]["selection_pass"]
    ]
    data_gaps = [
        factor_id
        for factor_id, row in sorted(candidate_rows.items())
        if not row["gate"]["selection_checks"].get("coverage_ge_0_75", False)
        or not row["gate"]["selection_checks"].get("valid_dates_ge_500", False)
    ]
    base_coverage = _coverage(
        base.with_columns(pl.col("_base_pct").alias("_base_valid")),
        "_base_valid",
    )
    baseline = {
        "members": [row["family_id"] for row in STABLE7],
        "parameters": STABLE7,
        "coverage": base_coverage,
        "dataset_rows": base.height,
    }
    receipt = build_standard_validation_receipt(
        {
            "status": "not_applicable",
            "reason": "Statistical factor screen produces no portfolio path",
        },
        {
            "status": "not_applicable",
            "reason": "Factor formulas are frozen registry definitions",
        },
        artifacts=[],
    )
    checked = check_standard_validation_constraints(receipt, research_type=RESEARCH_TYPE)
    if not checked["pass"]:
        raise RuntimeError(f"R579 standard validation failed: {checked['errors']}")
    conclusion = "watch_only" if finalists else "rejected"
    return {
        "schema_version": 1,
        "research_id": RESEARCH_ID,
        "research_type": RESEARCH_TYPE,
        "design": scientific_design(),
        "baseline": baseline,
        "candidates": candidate_rows,
        "supplementary": supplementary_rows,
        "sensitivity": sensitivity_rows,
        "finalists": finalists,
        "data_gaps": data_gaps,
        "standard_validation": receipt,
        "conclusion": conclusion,
        "known_limits": [
            "The evaluation cross-section is r526 daily membership intersected with "
            "available K-line prices. 159 of 460 r526 members have no clean price "
            "history; the window median effective cross-section is 248/300.",
            "That survivorship bias overstates long-side portfolio returns; this "
            "screen reports it and does not impute missing constituents.",
            "2026-10-15 is excluded before forward-return shifting because it is not "
            "a trading day and carries a single spurious row.",
            "2026-10-16/19/20/21/22 are full-market snapshots; only rows joining the "
            "r526 snapshot for that exact date are retained.",
            "atr_14 is not scale-free; rank IC plus industry+size neutralized IC are "
            "reported, and atr_pct is included as a scale-free reference.",
            "rsi_14_delta_5d can saturate when rsi_14 sits at 0 or 100. No explicit "
            "winsorization is applied; the per-date rank transform is the declared "
            "bounding policy for that saturation.",
            "Factor sign is selected on the train window only; validation and recent "
            "windows are reported without re-selection.",
            "Recent-year results are diagnostic only and never used for selection.",
            "A statistical IC result is not a portfolio return, order instruction or "
            "production authorization.",
        ],
        "negative_knowledge": [],
        "output_policy": scientific_design()["output_policy"],
    }


def render_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# R579 七个未测纯价量因子首次统计筛选",
        "",
        "> 这是项目数据上的统计筛选，不是组合收益或交易结论。finalist 只代表可以进入下一轮正式测试。",
        "> 七个因子在全项目 568 个 research JSON 中的引用次数均为 0（首次评估）。",
        "",
        "## 基线",
        "",
        f"- stable7：{', '.join(f'`{item}`' for item in payload['baseline']['members'])}",
        f"- 基线覆盖行：{payload['baseline']['coverage']['valid_factor_rows']:,}",
        f"- 最终结论：`{payload['conclusion']}`",
        "",
        "## 候选结果（原始 rank IC，方向在训练窗内选择）",
        "",
        "| 候选 | 覆盖 | valid dates | 有效横截面中位数 | train IC | validation IC | recent IC | 增量 IC | 增量 p | q | stable7 相关 | 中性化 train IC | 筛选 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for factor_id, row in sorted(payload["candidates"].items()):
        cov = row["coverage"]
        raw = row["raw_ic"]
        neutral = row["neutralized_ic"]
        inc = (row.get("incremental") or {}).get("train") or {}
        gate = row["gate"]
        lines.append(
            f"| `{factor_id}` | {cov['factor_non_null_ratio']:.2%} | {cov['valid_dates']} "
            f"| {cov['median_cross_section']} "
            f"| {raw['train'].get('directional_ic')} | {raw['validation'].get('directional_ic')} "
            f"| {raw['recent'].get('directional_ic')} | {inc.get('directional_delta')} "
            f"| {inc.get('p_value')} | {row.get('q_value')} | "
            f"{row.get('correlation_to_stable7')} | "
            f"{neutral['train'].get('directional_ic')} | "
            f"{'PASS' if gate['selection_pass'] else 'reject'} |"
        )
    lines += [
        "",
        "## 入选与数据缺口",
        "",
        f"- finalists：{', '.join(payload['finalists']) if payload['finalists'] else '无'}",
        f"- data gaps：{', '.join(payload['data_gaps']) if payload['data_gaps'] else '无'}",
        "",
        "## 尺度无关参照（atr_pct）",
        "",
        "| 参照 | 覆盖 | train IC | validation IC | recent IC |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for factor_id, row in sorted(payload["supplementary"].items()):
        cov = row["coverage"]
        raw = row["raw_ic"]
        lines.append(
            f"| `{factor_id}` | {cov['factor_non_null_ratio']:.2%} "
            f"| {raw['train'].get('directional_ic')} "
            f"| {raw['validation'].get('directional_ic')} "
            f"| {raw['recent'].get('directional_ic')} |"
        )
    lines += [
        "",
        "## 敏感性：剔除 5 个全市场快照日后重算",
        "",
        "| 候选 | full IC 主口径 | full IC 敏感性 | validation IC 主口径 | validation IC 敏感性 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for factor_id, row in sorted(payload["sensitivity"].items()):
        lines.append(
            f"| `{factor_id}` | {row.get('primary_full_ic')} | {row.get('sensitivity_full_ic')} "
            f"| {row.get('primary_validation_ic')} | {row.get('sensitivity_validation_ic')} |"
        )
    lines += [
        "",
        "## 数据完整性处置",
        "",
        f"- 整分区排除：{', '.join('`' + item + '`' for item in payload['design']['data_integrity']['excluded_partitions'])}",
        f"- 全市场快照（按当日 r526 名单逐行过滤）：{', '.join('`' + item + '`' for item in FULL_MARKET_SNAPSHOT_DATES)}",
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
                "data_gaps": payload["data_gaps"],
                "selection_uses_recent": False,
                "sign_selected_on_train_only": True,
            },
            "metrics": _as_public(payload),
            "source_result_hashes": [
                sha256(R578_RESULT),
                sha256(R530_RESULT),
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
        operation="r579_untested_price_factor_screen_published",
    ).__dict__


def _build_base(
    root: Path, membership: pl.DataFrame, panel: pl.DataFrame
) -> pl.DataFrame:
    r530 = _load_module("research_r530_unified_factor_library_mc")
    r547 = _load_module("research_r547_incremental_factor_screen")
    context = r530._load_context(root, membership)
    context.prices = panel
    context.extended["prices"] = panel
    core = r547._stable_core(root, context, membership)
    return core.with_columns(pl.col("factor_value").alias("_base_pct")).select(
        "symbol", "date", "_base_pct"
    )


def _sensitivity(
    factor_panel: pl.DataFrame,
    primary_rows: dict[str, dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Drop the five full-market snapshot dates and recompute forward returns."""
    snapshot_dates = [date.fromisoformat(value) for value in FULL_MARKET_SNAPSHOT_DATES]
    reduced = (
        factor_panel.filter(~pl.col("date").is_in(snapshot_dates))
        .sort(["symbol", "date"])
        .with_columns(
            (
                pl.col("close").shift(-HORIZON).over("symbol") / pl.col("close") - 1.0
            ).alias("forward_return_5d")
        )
    )
    out: dict[str, dict[str, Any]] = {}
    for factor_id in FACTORS:
        row = _evaluate_candidate(factor_id, pl.DataFrame(), reduced, with_incremental=False)
        out[factor_id] = {
            "primary_full_ic": primary_rows[factor_id]["full_ic"],
            "sensitivity_full_ic": row["full_ic"],
            "primary_validation_ic": primary_rows[factor_id]["validation_ic"],
            "sensitivity_validation_ic": row["validation_ic"],
            "primary_recent_ic": primary_rows[factor_id]["recent_ic"],
            "sensitivity_recent_ic": row["recent_ic"],
            "sensitivity_valid_dates": row["coverage"]["valid_dates"],
        }
    return out


def run_study(root: Path) -> dict[str, Any]:
    _verify_binding(root)
    membership = _load_membership(root)
    prices = build_price_panel(membership)
    factor_panel = build_factor_panel(prices)
    base = _build_base(root, membership, prices)

    candidate_rows = {
        factor_id: _evaluate_candidate(factor_id, base, factor_panel)
        for factor_id in FACTORS
    }
    supplementary_rows = {
        factor_id: _evaluate_candidate(
            factor_id, pl.DataFrame(), factor_panel, with_incremental=False
        )
        for factor_id in SUPPLEMENTARY_FACTORS
    }
    sensitivity_rows = _sensitivity(factor_panel, candidate_rows)
    return build_payload(
        base=base,
        candidate_rows=candidate_rows,
        supplementary_rows=supplementary_rows,
        sensitivity_rows=sensitivity_rows,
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
    if RESULT.exists() or MARKDOWN.exists():
        raise FileExistsError("R579 result already exists; refusing overwrite")
    payload = run_study(ROOT)
    published = publish_result(payload)
    print(
        json.dumps(
            {
                "conclusion": payload["conclusion"],
                "finalists": payload["finalists"],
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
