#!/usr/bin/env python3
"""R706 tests the high raw post-action trading participation ratio on K7."""

import hashlib
import importlib.util
from datetime import date
from pathlib import Path
from unittest.mock import patch

import polars as pl
from research_r696_gap_recovery import _run_candidate

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R706"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r706_action_participation"
RUNNER = "scripts/research_r706_action_participation.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r706_action_participation_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r706-action-participation-plan.md"
FACTOR_ID = "r706_raw"
CANDIDATE_VARIANT = "action_participation_high_raw_w0p05"
ACTIONS = "data/adj_factor/all.parquet"
START = date(2019, 1, 1)
WINDOW = 5
MAX_AGE = 251
MIN_STOCKS = 30
EPSILON = 1e-10
SOURCES = (
    "r630_fixed_current_universe_evaluation",
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r680_momentum_20d",
    "r682_log_amount",
    "r691_peer_amount_resilience",
    "r700_volume_response",
)
TITLE = "公司行动实施后的成交参与度"
FORMULA = (
    "成交额除以当日股票池有效成交额中位数，得到相对成交额。"
    "最近一次实施日后五个市场日的相对成交额中位数除以实施日前五日的中位数。"
    "实施当日不入比率，实施后第 5 至 251 日可用，遇新事件立即重置。"
)
HYPOTHESIS = (
    "公司行动落地后，短期交易动机消退。相对成交参与度仍高的股票可能有持续需求，"
    "加入 K7 后两项成本后训练增量均为正。"
)
LIMITS = [
    "固定当前 283 只，历史截至 2026-11-05。存在幸存者、重复选择、行业和财务重建偏差。全池缺 2026-10-15。",
    "本地单次除权因子仅代理实施日期，属于 reconstruction_proxy。缺少明细和逐时点版本，无法区分行动类型或排除修订。",
    "成交额不能识别交易动机或净买入。事件密度、流动性和动量均可能解释重合。",
    "K7 宏观状态沿用滞后一日的序列和全训练窗中位数，训练折内存在后续观测影响。",
    "沿用旧风险表作冻结口径比较。边界月可能跨窗，f2、f3 与验证窗的基准可能多计首日。",
    "信号日每行业至多 3 只入场候选，存量持仓无行业上限。撮合先处理日内止损等卖出，再按开盘价撮合买入，开盘时可能尚无相应资金和仓位。",
    "仅本地历史诊断，不采集、同步、调度、激活或生成订单与纸面目标。",
]


def _private_round():
    # Keep the shared CLI, scoring and evidence helpers private to this study, as in R705.
    spec = importlib.util.spec_from_file_location(
        "_r706_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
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
    "成交额": "_r706_amount",
    "20 日平均成交额": "_r706_level20",
    "成交额相对前 20 日均值的变化": "_r706_ratio20",
    "20 日动量": "_r706_mom20",
    "120 日动量": "_r706_mom120",
    "距实施日的市场日数": "_r706_age",
}


def selection_protocol():
    return {**base.selection_protocol(), "version": "r706_action_participation_return_first_v1"}


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def _load_k7_inputs(load=None):
    """Skip the two unused R531 IC tables while this CLI loads the frozen K7 inputs."""
    import research_r532_factor_library_core_stability as r532

    def core_only(inputs, representatives):
        candidates = {
            row["family_id"]: inputs["candidates"][row["family_id"]] for row in representatives
        }
        core = inputs["r531"]._core_frame(
            representatives, candidates, inputs["frames"], inputs["membership"]
        )
        return core, None, None

    # R533 consumes only core. R691's payload also reaches R533 via a second R673 load.
    with patch.object(r532, "build_core", core_only):
        return runtime._load_prepared(ROOT) if load is None else load()


def _filtered_inputs(quotes: pl.DataFrame, actions: pl.DataFrame):
    from app.data_quality.kline_partitions import non_trading_day_filter

    for frame, column in ((quotes, "amount"), (quotes, "close"), (actions, "ex_factor")):
        dtype = frame.schema.get(column)
        if dtype is None or (dtype != pl.Null and not dtype.is_numeric()):
            raise ValueError(f"R706 requires numeric {column}")
    source = quotes.filter(
        non_trading_day_filter() & pl.col("date").is_between(START, engine.shared.CUTOFF)
    ).select("date", "symbol", pl.col("amount", "close").cast(pl.Float64))
    if not source.height or source["symbol"].null_count():
        raise ValueError("R706 requires dated stock quotes")
    # Retain actions on non-market days. They terminate older signals immediately.
    scoped = actions.filter(
        pl.col("trade_date").is_between(START, engine.shared.CUTOFF)
        & pl.col("symbol").is_in(source["symbol"].unique().implode())
    ).select("symbol", "trade_date", pl.col("ex_factor").cast(pl.Float64))
    for frame, key in ((source, "date"), (scoped, "trade_date")):
        if frame.select("symbol", key).is_duplicated().any():
            raise ValueError(f"duplicate R706 symbol/{key}")
    factor = pl.col("ex_factor")
    events = scoped.filter(
        factor.is_finite() & (factor > 0) & ((factor - 1.0).abs() > EPSILON)
    ).select("symbol", pl.col("trade_date").alias("date"))
    return source, scoped, events


def _positive(value):
    return pl.when(value.is_finite() & (value > 0)).then(value)


def r706_feature_panel(quotes: pl.DataFrame, actions: pl.DataFrame) -> pl.DataFrame:
    from app.factor_research import builtin_parameter_evaluators as factors

    source, _, events = _filtered_inputs(quotes, actions)
    keys = ["symbol", "date"]
    dates = source.select("date").unique().sort("date").with_row_index("session")
    amount, day = pl.col("amount"), pl.col("date")
    # Mark the latest reset before removing non-market rows. Missing quotes still
    # consume their session, including when the stock has no print on the event day.
    daily = (
        source.select("symbol")
        .unique()
        .join(dates, how="cross")
        .join(
            source.with_columns(pl.lit(True).alias("present")), on=keys, how="left", validate="1:1"
        )
        .join(events.with_columns(day.alias("event")), on=keys, how="full", coalesce=True)
        .sort(keys)
        .with_columns(pl.col("event").forward_fill().over("symbol"))
        .filter(pl.col("session").is_not_null())
        .with_columns(_positive(amount), _positive(pl.col("close")))
    )
    group = ["symbol", "event"]
    event_session = pl.when(day == pl.col("event")).then(pl.col("session"))
    relative = amount / amount.median().over("date")
    daily = daily.with_columns(
        (pl.col("session") - event_session.forward_fill().over(group)).alias("_r706_age"),
        pl.when(amount.count().over("date") >= MIN_STOCKS)
        .then(_positive(relative))
        .alias("relative"),
    )
    # At e+5 the two complete trailing windows end at e+5 and e-1. No future shift.
    median = pl.col("relative").rolling_median(WINDOW, min_samples=WINDOW)
    ratio = (median / median.shift(WINDOW + 1)).over("symbol")
    age = pl.col("_r706_age")
    daily = daily.with_columns(
        pl.when((age == WINDOW) & amount.shift(WINDOW).over("symbol").is_not_null())
        .then(_positive(ratio))
        .alias("completed")
    )
    panel = daily.with_columns(
        pl.when(amount.is_not_null() & age.is_between(WINDOW, MAX_AGE))
        .then(pl.col("completed").forward_fill().over(group))
        .alias(FACTOR_ID),
        amount.alias("_r706_amount"),
    )
    for label, evaluator, n in (
        ("_r706_level20", factors.amount_level, 20),
        ("_r706_ratio20", factors.amount_ratio, 20),
        ("_r706_mom20", factors.momentum, 20),
        ("_r706_mom120", factors.momentum, 120),
    ):
        values, column, _ = evaluator(daily, n)
        panel = panel.with_columns(values[column].alias(label))
    return (
        panel.filter("present")
        .select("date", "symbol", FACTOR_ID, pl.col("^_r706_.*$"))
        .sort("date", "symbol")
    )


def _csv_sha256(frame):
    return hashlib.sha256(frame.write_csv().encode("utf-8")).hexdigest()


def _source_binding(quotes, actions):
    source, scoped, events = _filtered_inputs(quotes, actions)
    source = source.sort("date", "symbol")
    dates = source["date"].unique().sort()
    start, end = runtime.OUTER_WINDOWS["full"]
    warmup = int((dates < start).sum())
    required = MAX_AGE + WINDOW
    if warmup < required or start not in dates or dates[-1] != end:
        raise RuntimeError("R706 incomplete warmup or research dates")
    return {
        "amount_sha256": _csv_sha256(source.select("date", "symbol", "amount")),
        "close_sha256": _csv_sha256(source.select("date", "symbol", "close")),
        "actions_sha256": _csv_sha256(scoped.sort("trade_date", "symbol")),
        "actions_path": ACTIONS,
        "action_rows": scoped.height,
        "event_count": events.height,
        "event_symbols": events["symbol"].n_unique(),
        "off_calendar_events": int((~events["date"].is_in(dates.implode())).sum()),
        "first_date": str(dates[0]),
        "last_date": str(dates[-1]),
        "warmup_dates": warmup,
        "first_required_date": str(dates[warmup - required]),
        "market_dates": len(dates),
        "missing_stock_dates": len(dates) * source["symbol"].n_unique() - source.height,
        "missing_or_invalid_amount": source.select(_positive(pl.col("amount")).null_count()).item(),
    }


def _benchmark_binding(service):
    r554 = engine.shared._r644()._r554()
    frame = (
        service.engine.repo.get_index_daily(
            "000300.SH", r554.START, r554.END, columns=["date", "close"]
        )
        .select("date", "close")
        .sort("date")
    )
    if not frame.height or frame["date"].is_duplicated().any():
        raise RuntimeError("R706 missing or duplicate benchmark dates")
    return {
        "symbol": "000300.SH",
        "sha256": _csv_sha256(frame),
        "rows": frame.height,
        "first_date": str(frame["date"][0]),
        "last_date": str(frame["date"][-1]),
    }


def _train_correlations(scored):
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    return {k: adapter._daily_correlation(train, FACTOR_ID, v) for k, v in REFERENCES.items()}


def _raw_factor_sha256(scored):
    raw = (
        engine._window_rows(scored, *runtime.OUTER_WINDOWS["full"])
        .select("date", "symbol", FACTOR_ID)
        .sort("date", "symbol")
    )
    return _csv_sha256(raw)


def _load_candidate_prepared():
    loaded = _load_k7_inputs()
    quotes = loaded["candidate_panel"]
    symbols = loaded["universe"]["selected_symbols"]
    if set(quotes["symbol"].unique()) != set(symbols):
        raise RuntimeError("R706 quote universe differs from K7")
    actions = (
        pl.scan_parquet(ROOT / ACTIONS)
        .select("symbol", "trade_date", "ex_factor")
        .filter(
            pl.col("symbol").is_in(symbols)
            & pl.col("trade_date").is_between(START, engine.shared.CUTOFF)
        )
        .collect()
    )
    source = _source_binding(quotes, actions)
    features = r706_feature_panel(quotes, actions)
    panel = loaded["panel"].join(features, on=["date", "symbol"], how="left", validate="1:1")
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R706 missing candidate window or incomplete score")
    diag["raw_factor_sha256"] = _raw_factor_sha256(scored)
    diag["filtered_source"] = source
    diag["benchmark_source"] = _benchmark_binding(loaded["service"])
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
    loaded = loaded or _load_candidate_prepared()
    payload = _load_k7_inputs(lambda: prior._preregistration_payload(loaded))
    hashes = payload["input_hashes"]
    for item in ("runner", "test", "plan"):
        hashes[f"r706_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    for path, role in (
        ("scripts/research_r531_factor_library_core.py", "frozen core frame"),
        (
            "scripts/research_r532_factor_library_core_stability.py",
            "frozen core inputs, unused IC omitted",
        ),
        ("scripts/research_r554_industry_neutral_confirmation.py", "benchmark loading"),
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
    ):
        hashes[path] = runtime.sha256(ROOT / path)
    diag = parameters["score_diagnostics"]
    hashes["r706_raw_factor_sha256"] = diag["raw_factor_sha256"]
    hashes["r706_hs300_daily_sha256"] = diag["benchmark_source"]["sha256"]
    for key in ("amount_sha256", "close_sha256", "actions_sha256"):
        hashes[f"r706_{key}"] = diag["filtered_source"][key]
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": FORMULA,
        "actions": ACTIONS,
        "event": "finite positive ex_factor and abs(ex_factor - 1) > 1e-10 on trade_date",
        "calendar": "fixed pool date union, filtered to 2019-01-01 through 2026-11-05",
        "warmup_market_days": MAX_AGE + WINDOW,
        "market_median_min_positive_amounts": MIN_STOCKS,
        "pre_and_post_market_days": WINDOW,
        "age_inclusive": [WINDOW, MAX_AGE],
        "validity": "positive finite amounts on e and t, both windows complete, latest event only including off-calendar resets",
        "pit_status": "reconstruction_proxy",
        "pit_basis": "local implementation date proxy without vintage history or event type",
        "cross_section_min": MIN_STOCKS,
        "direction_source": "economic hypothesis without IC selection",
        "hash_scope": "UTF-8 CSV ordered by date then symbol, including warmup for amount, close and all scoped action rows, full window for raw values",
        "benchmark_hash_scope": "R554 local 000300.SH date,close ordered by date before return calculation",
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
