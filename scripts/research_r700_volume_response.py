#!/usr/bin/env python3
"""R700: completed responses to volume surges, one fixed high raw tilt on K7."""

import importlib.util
from pathlib import Path

import polars as pl
from research_r696_gap_recovery import _run_candidate

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R700"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r700_volume_response"
RUNNER = "scripts/research_r700_volume_response.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r700_volume_response_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r700-volume-response-plan.md"
CANDIDATE_VARIANT = "volume_response_high_raw_w0p05"
SOURCES = (
    "r535a_full_family_census",
    "r630_fixed_current_universe_evaluation",
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r676_vol_price_corr_residual_v5",
    "r677a_turnover_z",
    "r691_peer_amount_resilience",
    "r699_month_open",
)
TITLE = "放量后的延迟反应"
FORMULA = "成交量达到前五个市场日均量两倍，观察随后五日相对对数收益之和。过去 252 个市场日内至少五次有效完成，取中位数。"
HYPOTHESIS = "同一股票历次放量后的相对强势可能重复。加入 K7 后两项训练增量均为正。"
LIMITS = [
    "固定当前 283 只，历史至 2026-11-05，有幸存者、重复选择、行业及财务重建偏差。",
    "全池缺 2026-10-15。事件多少与波动暴露可影响排名，日线不能辨认资金动机。",
    "仅本地历史诊断，不采集、同步、定时运行、激活或生成订单与纸面目标。",
]


def _private_round():
    # R691 owns a private R690 CLI and R686/R675 scoring chain. Never edit shared imports.
    spec = importlib.util.spec_from_file_location(
        "_r700_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.base = module._private_round()
    module.adapter, module.engine = module.base.round_adapter, module.base.engine
    module.engine.FACTOR_ID = "r700_raw"
    return module


prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime


def selection_protocol():
    return {
        **base.selection_protocol(),
        "version": "r700_volume_response_return_first_v1",
    }


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def r700_feature_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    from app.factor_research import builtin_parameter_evaluators as factors

    keys = ["symbol", "date"]
    close, volume = pl.col("close"), pl.col("volume")
    valid = pl.all_horizontal(
        x.is_finite() & (x > 0) for x in (close, volume)
    ).fill_null(False)
    daily = (
        quotes.select("symbol")
        .unique()
        .join(quotes.select("date").unique(), how="cross")
        .join(
            quotes.select(*keys, "close", "volume", pl.lit(True).alias("present")),
            on=keys,
            how="left",
            validate="1:1",
        )
        .sort(keys)
        .with_row_index("row")
        .with_columns(pl.when(valid).then(pl.col("close", "volume")))
    )
    for label, fn, n in [
        ("_ratio", factors.volume_ratio, 5),
        ("_corr", factors.volume_price_corr, 20),
        ("_vol", factors.annual_volatility, 20),
        ("_mom20", factors.momentum, 20),
        ("_mom120", factors.momentum, 120),
    ]:
        values, column, _ = fn(daily, n)
        daily = daily.with_columns(values[column].alias(label))
    # Each symbol has a contiguous, padded block. Cooldown depends only on the trigger.
    accepted = []
    last = {}
    for symbol, i in (
        daily.filter(pl.col("_ratio") >= 2).select("symbol", "row").iter_rows()
    ):
        if i - last.get(symbol, -6) > 5:
            last[symbol] = i
            accepted.append(i)
    ret = pl.col("ret")
    event = pl.col("response")
    return (
        daily.with_columns(
            (close / close.shift().over("symbol")).log().alias("ret"),
            pl.col("row").is_in(accepted).shift(5).over("symbol").alias("completed"),
            (volume.rolling_mean(5) / volume.rolling_mean(20))
            .over("symbol")
            .alias("_trend"),
        )
        .with_columns(
            pl.when(ret.count().over("date") >= 30)
            .then(ret - ret.median().over("date"))
            .alias("relative")
        )
        .with_columns(
            pl.when(pl.col("completed"))
            .then(pl.col("relative").rolling_sum(5, min_samples=5).over("symbol"))
            .alias("response")
        )
        .with_columns(
            event.is_not_null()
            .cast(pl.Int32)
            .rolling_sum(252, min_samples=1)
            .over("symbol")
            .alias("_r700_count"),
            pl.when(valid)
            .then(event.rolling_median(252, min_samples=5).over("symbol"))
            .alias("r700_raw"),
        )
        .filter("present")
        .select(
            *keys,
            "r700_raw",
            "_r700_count",
            "_ratio",
            "_trend",
            "_vol",
            "_corr",
            "_mom20",
            "_mom120",
        )
        .sort("date", "symbol")
    )


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    quotes = loaded["candidate_panel"]
    features = r700_feature_panel(quotes)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R700 missing candidate window or incomplete score")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    references = {
        "K7": runtime.SCORE_FIELD,
        "有效事件次数": "_r700_count",
        "五日量比": "_ratio",
        "五日对二十日均量比": "_trend",
        "20 日量价相关": "_corr",
        "20 日波动率": "_vol",
        "20 日动量": "_mom20",
        "120 日动量": "_mom120",
    }
    correlations = {
        k: adapter._daily_correlation(train, engine.FACTOR_ID, v)
        for k, v in references.items()
    }
    return {
        **loaded,
        "panel": scored,
        "prepared_by_window": prepared,
        "prepared_matrix": matrix,
        "score_binding": binding,
        "score_fingerprint": runtime.canonical_sha256(binding),
        "score_diagnostics": diag,
        "train_daily_rank_correlations": correlations,
    }


def _preregistration_payload(loaded=None):
    payload = prior._preregistration_payload(loaded or _load_candidate_prepared())
    hashes = payload["input_hashes"]
    for item in ("runner", "test", "plan"):
        hashes[f"r700_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    path = Path(prior.__file__).relative_to(ROOT).as_posix()
    parameters["bound_research_helpers"][path] = {
        "owner_research_id": RESEARCH_ID,
        "role": "K7 preregistration",
        "sha256": runtime.sha256(ROOT / path),
    }
    helper = "scripts/research_r696_gap_recovery.py"
    parameters["bound_research_helpers"][helper] = {
        "owner_research_id": RESEARCH_ID,
        "role": "K7 execution and reporting",
        "sha256": runtime.sha256(ROOT / helper),
    }
    for path in (
        "backend/app/factor_research/builtin_parameter_evaluators.py",
        "backend/tests/fixtures/custom_signals/volume_surge.json",
    ):
        hashes[path] = runtime.sha256(ROOT / path)
    for key in (
        "r416_sentiment_interaction_2026-11-22",
        "r474_panic_reversal_standalone_2026-11-22",
    ):
        hashes[key] = parameters["source_results"][key] = runtime.verify_sidecar(
            base.RESEARCH_DIR / f"{key}.json"
        )
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": FORMULA,
        "calendar": "fixed pool date union",
        "prior_days": 5,
        "min_volume_ratio": 2,
        "response_and_cooldown_days": 5,
        "window_by_completion": 252,
        "minimum_events": 5,
        "min_daily_returns": 30,
        "cross_section_min": 30,
        "pit_status": "reconstruction_proxy",
        "direction_source": "economic hypothesis without IC selection",
    }
    return engine.ResearchPreregistration.model_validate(payload).model_dump(
        mode="json"
    )


def _run():
    return _run_candidate(
        base, adapter, _load_candidate_prepared, TITLE, FORMULA, HYPOTHESIS, LIMITS
    )


base._preregistration_payload = _preregistration_payload
base._run = _run

if __name__ == "__main__":
    raise SystemExit(base.main())
