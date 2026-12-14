#!/usr/bin/env python3
"""R705 tests a single high raw tilt for turnover-weighted unrealized gains on K7."""

import hashlib
import importlib.util
from datetime import date
from pathlib import Path

import numpy as np
import polars as pl
from research_r696_gap_recovery import _run_candidate

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R705"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r705_capital_overhang"
RUNNER = "scripts/research_r705_capital_overhang.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r705_capital_overhang_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r705-capital-overhang-plan.md"
FACTOR_ID = "r705_raw"
CANDIDATE_VARIANT = "capital_overhang_high_raw_w0p05"
LOOKBACK = 240
SOURCES = (
    "r630_fixed_current_universe_evaluation",
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r675a_vwap_bias_recovery",
    "r677a_turnover_z",
    "r680_momentum_20d",
    "r686_distance_to_high_60d",
    "r700_volume_response",
)
TITLE = "换手加权浮盈压力"
FORMULA = (
    "用前 240 个市场日的换手率乘以后续至昨日的未换手比例连乘积作为权重，"
    "加权平均前复权收盘价得到成本。今日收盘价减去成本，再除以今日收盘价。"
)
HYPOTHESIS = (
    "持有人过早止盈可能延缓利好反映。高浮盈压力股票随后补涨，加入 K7 后两项成本后训练增量均为正。"
)
LIMITS = [
    "固定当前 283 只，历史至 2026-11-05。存在幸存者、重复选择、行业和财务重建偏差。全池缺 2026-10-15。",
    "换手率以百分数记录。可用历史流通股本不足时可能回退到最新股本，属于 reconstruction_proxy。",
    "每日随机换手、收盘价代表成交成本和有限历史都属于近似。动量、价格位置及交易活跃度也可能解释信号。",
    "信号日每行业至多 3 只入场候选，存量持仓无行业上限。撮合先处理日内止损等卖出，再按开盘价撮合买入，开盘时可能尚无相应资金和仓位。",
    "仅本地历史诊断，不采集、同步、调度、激活或生成订单与纸面目标。",
]


def _private_round():
    # The R700 pattern isolates R691's CLI, scoring and execution helpers per study.
    spec = importlib.util.spec_from_file_location(
        "_r705_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.base = module._private_round()
    module.base.__doc__ = __doc__
    module.adapter, module.engine = module.base.round_adapter, module.base.engine
    module.engine.FACTOR_ID = FACTOR_ID
    return module


prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime
REFERENCES = {
    "K7": runtime.SCORE_FIELD,
    "20 日动量": "_r705_mom20",
    "120 日动量": "_r705_mom120",
    "240 日动量": "_r705_mom240",
    "距 60 日峰值": "_r705_high60",
    "距 240 日峰值": "_r705_high240",
    "20 日平均换手率": "_r705_turn20",
    "60 日换手率 z 分数": "_r705_turn_z60",
    "以前 240 日等权收盘价估算的浮盈": "_r705_equal",
}


def selection_protocol():
    return {**base.selection_protocol(), "version": "r705_capital_overhang_return_first_v1"}


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def _overhang(daily: pl.DataFrame, days: int) -> pl.Series:
    """Vectorize each lag across every stock and date without a 3-D window copy."""
    close = daily["close"].to_numpy().reshape(-1, days)
    turnover = daily["turnover_rate"].to_numpy().reshape(-1, days) / 100.0
    raw = np.full_like(close, np.nan)
    current = close[:, LOOKBACK:]
    survival = np.ones_like(current)
    total = np.zeros_like(current)
    gain = np.zeros_like(current)
    # Walk backwards. A full turnover zeroes older weights without a log or division.
    # NaNs deliberately propagate even through zero weights. A gap voids the window.
    for lag in range(1, LOOKBACK + 1):
        history = slice(LOOKBACK - lag, -lag)
        rate = turnover[:, history]
        weight = survival * rate
        total += weight
        gain += weight * (current - close[:, history])
        survival *= 1.0 - rate
    # Centering before summation gives exact zero for a flat price history.
    with np.errstate(over="ignore", invalid="ignore"):
        np.divide(gain, total, out=raw[:, LOOKBACK:], where=total > 0)
        raw[:, LOOKBACK:] /= current
    raw[~np.isfinite(raw)] = np.nan
    return pl.Series(FACTOR_ID, raw.ravel(), nan_to_null=True)


def _filtered_quotes(quotes: pl.DataFrame) -> pl.DataFrame:
    from app.data_quality.kline_partitions import non_trading_day_filter

    fields = ["close", "volume", "turnover_rate"]
    for field in fields:
        dtype = quotes.schema.get(field)
        if dtype is None or (dtype != pl.Null and not dtype.is_numeric()):
            raise ValueError(f"R705 requires numeric {field}")
    source = quotes.filter(
        non_trading_day_filter() & pl.col("date").is_between(date(2019, 1, 1), engine.shared.CUTOFF)
    ).select("date", "symbol", pl.col(fields).cast(pl.Float64))
    if not source.height or source["symbol"].null_count():
        raise ValueError("R705 requires dated stock quotes")
    if source.select("date", "symbol").is_duplicated().any():
        raise ValueError("duplicate R705 symbol/date")
    return source


def _source_binding(quotes: pl.DataFrame):
    source = _filtered_quotes(quotes).sort("date", "symbol")
    dates = source["date"].unique().sort()
    start, end = runtime.OUTER_WINDOWS["full"]
    warmup = int((dates < start).sum())
    if warmup < LOOKBACK or start not in dates or dates[-1] != end:
        raise RuntimeError("R705 incomplete warmup or research dates")
    rates = source["turnover_rate"]
    valid = (rates.is_finite() & rates.is_between(0, 100)).fill_null(False)
    return {
        "sha256": hashlib.sha256(source.write_csv().encode("utf-8")).hexdigest(),
        "columns": source.columns,
        "first_date": str(dates[0]),
        "last_date": str(dates[-1]),
        "warmup_dates": warmup,
        "first_required_date": str(dates[warmup - LOOKBACK]),
        "market_dates": len(dates),
        "missing_stock_dates": len(dates) * source["symbol"].n_unique() - source.height,
        "missing_or_invalid_turnover": int((~valid).sum()),
    }


def r705_feature_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    from app.factor_research import builtin_parameter_evaluators as factors

    keys = ["symbol", "date"]
    source = _filtered_quotes(quotes).with_columns(pl.lit(True).alias("present"))
    dates = source.select("date").unique()
    close, volume, turnover = pl.col("close"), pl.col("volume"), pl.col("turnover_rate")
    traded = close.is_finite() & (close > 0) & volume.is_finite() & (volume > 0)
    daily = (
        source.select("symbol")
        .unique()
        .join(dates, how="cross")
        .join(source, on=keys, how="left", validate="1:1")
        .sort(keys)
        .with_columns(
            pl.when(traded).then(close),
            pl.when(turnover.is_finite() & turnover.is_between(0, 100)).then(turnover),
        )
    )
    panel = daily.with_columns(
        _overhang(daily, dates.height),
        (1.0 - close.shift(1).rolling_mean(LOOKBACK).over("symbol") / close).alias("_r705_equal"),
    )
    for label, evaluator, n in (
        ("_r705_mom20", factors.momentum, 20),
        ("_r705_mom120", factors.momentum, 120),
        ("_r705_mom240", factors.momentum, LOOKBACK),
        ("_r705_high60", factors.distance_to_high, 60),
        ("_r705_high240", factors.distance_to_high, LOOKBACK),
        ("_r705_turn20", factors.turnover_level, 20),
        ("_r705_turn_z60", factors.turnover_crowding, 60),
    ):
        values, column, _ = evaluator(daily, n)
        panel = panel.with_columns(values[column].alias(label))
    return (
        panel.filter("present")
        .drop("close", "volume", "turnover_rate", "present")
        .sort("date", "symbol")
    )


def _train_correlations(scored):
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    return {k: adapter._daily_correlation(train, FACTOR_ID, v) for k, v in REFERENCES.items()}


def _raw_factor_sha256(scored):
    raw = (
        engine._window_rows(scored, *runtime.OUTER_WINDOWS["full"])
        .select("date", "symbol", FACTOR_ID)
        .sort("date", "symbol")
    )
    return hashlib.sha256(raw.write_csv().encode("utf-8")).hexdigest()


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    source = _source_binding(loaded["candidate_panel"])
    features = r705_feature_panel(loaded["candidate_panel"])
    panel = loaded["panel"].join(features, on=["date", "symbol"], how="left", validate="1:1")
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R705 missing candidate window or incomplete score")
    diag["raw_factor_sha256"] = _raw_factor_sha256(scored)
    diag["filtered_source"] = source
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    return {
        **loaded,
        "panel": scored,
        "prepared_by_window": prepared,
        "prepared_matrix": matrix,
        "score_binding": binding,
        "score_fingerprint": runtime.canonical_sha256(binding),
        "score_diagnostics": diag,
        "train_daily_rank_correlations": _train_correlations(scored),
    }


def _preregistration_payload(loaded=None):
    payload = prior._preregistration_payload(loaded or _load_candidate_prepared())
    hashes = payload["input_hashes"]
    for item in ("runner", "test", "plan"):
        hashes[f"r705_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    for path, role in (
        ("scripts/research_r691_peer_amount_resilience.py", "K7 preregistration"),
        ("scripts/research_r696_gap_recovery.py", "K7 execution and reporting"),
    ):
        parameters["bound_research_helpers"][path] = {
            "owner_research_id": RESEARCH_ID,
            "role": role,
            "sha256": runtime.sha256(ROOT / path),
        }
    for path in (
        "backend/app/factor_research/builtin_parameter_evaluators.py",
        "backend/app/data_quality/kline_partitions.py",
        "backend/app/indicators/pipeline.py",
        "backend/app/share_capital.py",
    ):
        hashes[path] = runtime.sha256(ROOT / path)
    hashes["r705_raw_factor_sha256"] = parameters["score_diagnostics"]["raw_factor_sha256"]
    hashes["r705_filtered_source_sha256"] = parameters["score_diagnostics"]["filtered_source"][
        "sha256"
    ]
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": FORMULA,
        "cost_weight": "u_s * product(1-u_j for s < j < t)",
        "calendar": "fixed pool date union, filtered to 2019-01-01 through 2026-11-05",
        "prior_market_days": LOOKBACK,
        "warmup_bars": LOOKBACK + 1,
        "price_basis": "enriched qfq close",
        "turnover_unit": "enriched percent, u = turnover_rate / 100 in [0,1]",
        "validity": "positive finite close and volume through t, all prior rates valid, total weight > 0",
        "pit_status": "reconstruction_proxy",
        "pit_basis": "announced historical float shares may fall back to latest instrument shares",
        "cross_section_min": 30,
        "direction_source": "economic hypothesis without IC selection",
        "raw_hash_scope": "full window UTF-8 CSV date,symbol,r705_raw ordered by date,symbol",
        "source_hash_scope": "filtered enriched UTF-8 CSV including warmup ordered by date,symbol",
        "train_references": REFERENCES,
    }
    return engine.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _run():
    return _run_candidate(
        base, adapter, _load_candidate_prepared, TITLE, FORMULA, HYPOTHESIS, LIMITS
    )


base._preregistration_payload = _preregistration_payload
base._run = _run

if __name__ == "__main__":
    raise SystemExit(base.main())
