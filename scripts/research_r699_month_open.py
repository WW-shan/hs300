#!/usr/bin/env python3
"""R699: recurring early-month relative performance, one fixed high raw tilt on K7."""

import importlib.util
from pathlib import Path

import polars as pl
from research_r696_gap_recovery import _run_candidate

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R699"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r699_month_open"
RUNNER = "scripts/research_r699_month_open.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r699_month_open_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r699-month-open-plan.md"
CANDIDATE_VARIANT = "month_open_high_raw_w0p05"
SOURCES = (
    "r630_fixed_current_universe_evaluation",
    "r673a_runtime_score_weight_recovery",
    "r694_peer_rally_participation",
    "r695_window_reset",
    "r696_gap_recovery",
)
TITLE = "月初相对表现的跨月重复性"
FORMULA = "前十二个完整月的月初前三个市场交易日日均相对对数收益减同月余下日期日均值，取有效月差的中位数。"
HYPOTHESIS = "月初反复出现的相对强势可能在持有期内延续。加入 K7 后两项训练增量均为正。"
LIMITS = [
    "固定当前 283 只，历史至 2026-11-05，有幸存者、重复选择、行业及财务重建偏差。",
    "全池缺 2026-10-15。其余日弱势、行业与市场敏感度均可影响排名，无法识别买盘来源。",
    "仅本地历史诊断，不采集、同步、定时运行、激活或生成订单与纸面目标。",
]


def _private_round():
    # R691 owns a private R690 CLI and R686/R675 scoring chain. Never edit shared imports.
    spec = importlib.util.spec_from_file_location(
        "_r699_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.base = module._private_round()
    module.adapter, module.engine = module.base.round_adapter, module.base.engine
    module.engine.FACTOR_ID = "r699_raw"
    return module


prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime


def selection_protocol():
    return {
        **base.selection_protocol(),
        "version": "r699_month_open_return_first_v1",
    }


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def r699_feature_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    """Compare early and later daily returns across prior calendar months."""
    date, close, volume = pl.col("date"), pl.col("close"), pl.col("volume")
    valid = pl.all_horizontal(
        x.is_finite() & (x > 0) for x in (close, volume)
    ).fill_null(False)
    calendar = (
        quotes.select("date")
        .unique()
        .sort("date")
        .with_row_index("session")
        .with_columns((date.dt.year() * 12 + date.dt.month()).alias("month"))
        .with_columns((date.cum_count().over("month") <= 3).alias("opening"))
    )
    adjacent = pl.col("session").cast(pl.Int64).diff().over("symbol") == 1
    pair = adjacent & valid & valid.shift().over("symbol")
    ret = pl.col("ret")
    daily = (
        quotes.select("date", "symbol", "close", "volume")
        .join(calendar, on="date", validate="m:1")
        .sort("symbol", "date")
        .with_columns(
            pl.when(pair)
            .then((close / close.shift().over("symbol")).log())
            .alias("ret")
        )
        .with_columns(
            pl.when(ret.count().over("date") >= 30)
            .then(ret - ret.median().over("date"))
            .alias("relative"),
            ret.rolling_sum(20, min_samples=20).over("symbol").alias("_mom20"),
            ret.rolling_sum(120, min_samples=120).over("symbol").alias("_mom120"),
            (ret > 0)
            .cast(pl.Float64)
            .rolling_mean(20, min_samples=20)
            .over("symbol")
            .alias("_up20"),
        )
    )
    keys = ["symbol", "month"]
    opening = pl.col("opening")
    first = pl.col("relative").filter(opening)
    rest = pl.col("relative").filter(~opening)
    # Shift each completed observation into the next 12 calendar months only.
    history = (
        daily.group_by(keys)
        .agg(
            pl.when(first.count() == 3).then(first.mean()).alias("_first"),
            pl.when(rest.count() >= 8).then(rest.mean()).alias("_rest"),
        )
        .drop_nulls()
        .join(
            pl.DataFrame({"lag": range(1, 13)}, schema={"lag": pl.Int32}), how="cross"
        )
        .with_columns((pl.col("month") + pl.col("lag")).alias("month"))
        .group_by(keys)
        .agg(
            pl.len().alias("_r699_months"),
            (pl.col("_first") - pl.col("_rest")).median().alias("spread"),
            pl.col("_first", "_rest").median(),
        )
    )
    return (
        daily.join(history, on=keys, how="left", validate="m:1")
        .select(
            "date",
            "symbol",
            pl.col("_r699_months").fill_null(0),
            pl.when(valid & (pl.col("_r699_months") >= 8))
            .then(pl.col("spread"))
            .alias("r699_raw"),
            "_first",
            "_rest",
            "_mom20",
            "_mom120",
            "_up20",
        )
        .sort("date", "symbol")
    )


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    quotes = loaded["candidate_panel"]
    features = r699_feature_panel(quotes)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R699 missing candidate window or incomplete score")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    references = {
        "K7": runtime.SCORE_FIELD,
        "月初": "_first",
        "其余日": "_rest",
        "20 日动量": "_mom20",
        "120 日动量": "_mom120",
        "20 日上涨比例": "_up20",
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
        hashes[f"r699_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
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
    evidence = (
        ROOT / "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence"
    )
    for key in ("r27_macro_calendar", "r190_delivery_week"):
        hashes[key] = parameters["source_results"][key] = runtime.verify_sidecar(
            evidence / f"{key}.json"
        )
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": FORMULA,
        "calendar": "fixed pool date union",
        "opening_days": 3,
        "min_remaining_days": 8,
        "prior_calendar_months": 12,
        "min_valid_months": 8,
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
