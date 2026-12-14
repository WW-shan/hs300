#!/usr/bin/env python3
"""R702: fixed low raw 5/60 return volatility ratio tilt on equal-weight K7."""

import hashlib
import importlib.util
from pathlib import Path

import polars as pl
from research_r696_gap_recovery import ROOT
from research_r696_gap_recovery import _report as _high_report

RESEARCH_ID = "R702"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r702_vol_regime"
RUNNER = "scripts/research_r702_vol_regime.py"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r702_vol_regime_preregistration.json"
PLAN = "docs/research-audits/2026-12-14-r702-vol-regime-plan.md"
FACTOR_ID = "vol_regime_5_60"
CANDIDATE_VARIANT = "vol_regime_5_60_low_raw_w0p05"
SOURCES = (
    "r579_untested_price_factor_screen",
    "r630_fixed_current_universe_evaluation",
    "r661a_full_library_incremental_screen",
    "r663c_factor_reuse",
    "r671a2_skew_reserve_lineage",
    "r673a_runtime_score_weight_recovery",
)
TITLE = "个股短期波动收缩"
FORMULA = "个股近 5 次收盘简单收益的样本标准差除以近 60 次的样本标准差。"
HYPOTHESIS = (
    "短期波动相对自身历史收缩，可能表示交易冲击消退。低比率股票加入 K7 后两项成本后训练增量均为正。"
)
LIMITS = [
    "R579 在 stable7 下拒绝此因子，训练增量 IC 为 −0.005259，q 为 0.38733158。",
    "R661A 因候选上限保留为 weak_diagnostic。训练低向 partial NW t 为 0.754804，低于 R671A2 的观察参考值 1。",
    "原始比率与 K7 和各参照的训练相关仅披露。波动收缩也可能来自长期分母偏大或交易不活跃。",
    "固定当前 283 只，历史截至 2026-11-05。存在幸存者、历史重复选择及行业和基础财务重建偏差。",
    "仅本地历史诊断，不采集、同步、调度、激活或生成订单和纸面目标。",
]


def _report(metrics, **kwargs):
    # R696's renderer hardcodes high ranks. Only change the isolated round's wording.
    text = _high_report(metrics, **kwargs)
    original = "高向原始排名以 0.05 加入 K7"
    if text.count(original) != 1:
        raise RuntimeError("R696 report direction wording drift")
    return text.replace(original, "低向原始排名以 0.05 加入 K7")


def _private_round():
    spec = importlib.util.spec_from_file_location(
        "_r702_execution", ROOT / "scripts/research_r696_gap_recovery.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module._report = _report
    prior = module._private_round()
    scorer = prior.engine
    scorer.FACTOR_ID, scorer.FACTOR_DIRECTION = FACTOR_ID, "low"
    scorer.RAW_RANK_FIELD = f"_{PREFIX}_low_raw_rank"
    scorer.EXPECTED_FACTOR_DEFINITION = (
        "sha256:3a35b1045abfc74728b31fa32214167d836795efc577d8a18d46fe0afa270967"
    )
    scorer.EXPECTED_TRAIN_PARTIAL_NW_T = 0.754804
    return module, prior


execution, prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime


def selection_protocol():
    return {**base.selection_protocol(), "version": "r702_vol_regime_return_first_v1"}


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def candidate_factor_binding():
    # R675 verifies the factor and catalog digests, lookahead audit, low sign and train t.
    binding = engine.candidate_factor_binding(ROOT)
    source = engine._read_r661a_factor_row(ROOT)
    orientation = source["orientation"]
    if (
        source["disposition"] != "weak_diagnostic"
        or source["candidate_decision_reason"] != "candidate_cap_reached"
        or source["candidate_eligible"] is not True
        or source["dependencies"] != ["close"]
        or orientation["selected_orientation"] != "train_raw_ic"
        or orientation["selected_sign"] != -1
        or orientation["original_sign"] != -1
        or orientation["selection_basis"] != "train_only_partial_nw_t"
        or orientation["validation_used"] is not False
        or orientation["recent_used"] is not False
    ):
        raise RuntimeError("R661A vol_regime_5_60 lineage or training direction drift")
    return {
        **binding,
        **engine.candidate_spec(),
        **orientation,
        "formula": FORMULA,
        "pit_basis": "adjusted close only, observed symbol rows through signal close",
        "direction_source": "R661A train_raw_ic and hypothesis on fading trading shocks",
        "candidate_decision_reason": source["candidate_decision_reason"],
        "fast": 5,
        "slow": 60,
        "ddof": 1,
        "warmup_bars": 61,
        "cross_section_min": 30,
        "state_gate": False,
        "prior_negative_knowledge": "R579 stable7 rejected",
    }


def r702_feature_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    from app.data_quality.kline_partitions import non_trading_day_filter
    from app.factor_research import builtin_parameter_evaluators as factors
    from app.strategy.scoring import materialize_scoring_columns

    prices = (
        quotes.select("symbol", "date", "close")
        .filter(non_trading_day_filter() & (pl.col("date") <= engine.shared.CUTOFF))
        .sort("symbol", "date")
    )
    if prices.select("symbol", "date").is_duplicated().any():
        raise ValueError("duplicate R702 symbol/date")
    # Same virtual factor and unpadded, per-stock observation clock as R661A / R634A.
    panel = materialize_scoring_columns(prices, [FACTOR_ID])
    for label, fn, n in [
        ("_r702_vol5", factors.annual_volatility, 5),
        ("_r702_vol60", factors.annual_volatility, 60),
        ("_r702_mom20", factors.momentum, 20),
        ("_r702_mom120", factors.momentum, 120),
    ]:
        values, column, _ = fn(prices, n)
        panel = panel.with_columns(values[column].alias(label))
    return panel.drop("close").sort("date", "symbol")


def _train_correlations(scored):
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    references = {
        "K7": runtime.SCORE_FIELD,
        "5 日年化波动率": "_r702_vol5",
        "60 日年化波动率": "_r702_vol60",
        "20 日动量": "_r702_mom20",
        "120 日动量": "_r702_mom120",
    }
    return {k: adapter._daily_correlation(train, FACTOR_ID, v) for k, v in references.items()}


def _raw_factor_sha256(scored: pl.DataFrame) -> str:
    raw = (
        engine._window_rows(scored, *runtime.OUTER_WINDOWS["full"])
        .select("date", "symbol", FACTOR_ID)
        .sort("date", "symbol")
    )
    return hashlib.sha256(raw.write_csv().encode("utf-8")).hexdigest()


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    features = r702_feature_panel(loaded["candidate_panel"])
    panel = loaded["panel"].join(features, on=["date", "symbol"], how="left", validate="1:1")
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] != 1 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R702 score or R661A full-coverage factor drift")
    diag["raw_factor_sha256"] = _raw_factor_sha256(scored)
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
        hashes[f"r702_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    for module, role in (
        (prior, "K7 preregistration"),
        (execution, "K7 execution and reporting"),
    ):
        path = Path(module.__file__).relative_to(ROOT).as_posix()
        parameters["bound_research_helpers"][path] = {
            "owner_research_id": RESEARCH_ID,
            "role": role,
            "sha256": runtime.sha256(ROOT / path),
        }
    for path in (
        "backend/app/factor_research/builtin_parameter_evaluators.py",
        "backend/app/factors/registry.py",
        "backend/app/strategy/scoring.py",
        "backend/app/data_quality/kline_partitions.py",
        "scripts/research_r634a_core_orthogonality_screen.py",
    ):
        hashes[path] = runtime.sha256(ROOT / path)
    hashes["r702_raw_factor_sha256"] = parameters["score_diagnostics"]["raw_factor_sha256"]
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **candidate_factor_binding(),
        "raw_hash_scope": "full window UTF-8 CSV date,symbol,vol_regime_5_60 ordered by date,symbol",
    }
    return engine.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _run():
    return execution._run_candidate(
        base, adapter, _load_candidate_prepared, TITLE, FORMULA, HYPOTHESIS, LIMITS
    )


base._preregistration_payload = _preregistration_payload
base._run = _run

if __name__ == "__main__":
    raise SystemExit(base.main())
