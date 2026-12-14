#!/usr/bin/env python3
"""R707 compares K7 closing signal sets under two macro threshold calendars."""

import argparse
import json
from dataclasses import replace
from datetime import datetime
from pathlib import Path

import numpy as np
import polars as pl
import research_r688_trade_attribution as prior

from app.backtest.matrix import MatrixPipelineConfig, MatrixStrategyPipeline
from app.backtest.strategy import StrategyBacktestService
from app.factor_research.research_contract import (
    ResearchPreregistration,
    ResearchResultEnvelope,
    publish_research_artifacts,
)
from app.factor_research.standard_validation import build_standard_validation_receipt
from app.strategy.engine import StrategyEngine
from app.strategy.scoring import (
    effective_neutralize,
    effective_scoring,
    effective_scoring_directions,
)

RESEARCH_ID = "R707"
RESEARCH_TYPE = "statistical_screen"
RUNNER = "scripts/research_r707_macro_timing.py"
PLAN = "docs/research-audits/2026-12-14-r707-macro-timing-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r707_macro_timing_preregistration.json"
ROOT = Path(__file__).resolve().parents[1]
PREREG = ROOT / RESEARCH_PREREGISTRATION
R673 = prior.recovery.base
R578 = R673.r657._r578()
WINDOW = 252
SOURCES = (
    "r577a_pair_level_gate_amendment",
    "r657a_k6_cash_quality",
    "r659a_cash_quality_execution_budget",
    "r673a_runtime_score_weight_recovery",
)
LIMITS = [
    "R576 与 R577 合并训练和验证样本筛选交互，R577A 沿用的 73 对已使用验证期。此处只改变阈值。",
    "固定当前 283 只股票，存在幸存者偏差。行业、财务及宏观历史为重建数据，缺少完整发布时间与版本，不能证明 PIT 或独立样本外表现。",
    "仅统计收盘信号。行业上限约束信号候选，不含持仓、资金、次日可交易性或成交检查。未计算收益或 IC。",
]


def trailing_t1_states(macro, field):
    # Only the median skips gaps. The observation follows the original date axis.
    values = macro.select("date", pl.col(field).cast(pl.Float64)).sort("date")
    if not values.height or values["date"].null_count() or values["date"].is_duplicated().any():
        raise ValueError("R707 requires unique macro dates")
    value = pl.col(field)
    medians = values.filter(value.is_finite()).select(
        "date", value.rolling_median(WINDOW, min_samples=WINDOW).alias("_threshold")
    )
    lag = pl.when(value.is_finite()).then(value).shift(1).alias("_state_value")
    return (
        values.select("date", lag)
        .join_asof(medians, on="date", strategy="backward", allow_exact_matches=False)
        .with_columns((pl.col("_state_value") > pl.col("_threshold")).cast(pl.Int8).alias("_high"))
    )


def build_gate_frame(states, pairs, factors):
    # R578.build_score_panel keeps missing votes in the denominator.
    directions = {"high_state_better": 1, "low_state_better": 0}
    votes = {factor: [] for factor in factors}
    for pair in pairs:
        state = pl.col(f"_state_{pair['macro_id']}")
        votes[pair["factor_id"]].append((state == directions[pair["direction"]]).fill_null(False))
    supports = [
        (pl.sum_horizontal(v) / len(v)).alias(f"_support_{factor}") for factor, v in votes.items()
    ]
    active = [(pl.col(f"_support_{f}") >= 0.5).cast(pl.Int8).alias(f"_active_{f}") for f in factors]
    return (
        states.select("date", *supports)
        .with_columns(active)
        .with_columns(
            pl.sum_horizontal([pl.col(f"_active_{f}") for f in factors]).alias("_n_active")
        )
        .with_columns((pl.col("_n_active") < R578.MIN_ACTIVE_FACTORS).alias("_fallback"))
        .with_columns((R673.r657._ep_weight_expr(7) > 0).alias("_ep_on"))
    )


def materialize_k7_score(panel, gate, factors):
    # R657A already materialized daily ranks and cash residuals against static core_score.
    ranks = [f"_r635_core_rank_{f}" for f in factors]
    frame = panel.select(
        "symbol", "date", *ranks, "_r657_rank_ep_raw", "_r657_rank_cash_quality_residual"
    ).join(gate, on="date", how="left", validate="m:1", maintain_order="left")
    if frame["_n_active"].null_count():
        raise ValueError("R707 gate calendar gap")
    terms = [
        pl.when(pl.col("_fallback") | (pl.col(f"_active_{f}") == 1)).then(pl.col(rank))
        for f, rank in zip(factors, ranks, strict=True)
    ]
    frame = frame.with_columns(
        pl.sum_horizontal([term.fill_null(0.0) for term in terms]).alias("_core_numerator"),
        pl.sum_horizontal([term.is_not_null().cast(pl.Float64) for term in terms]).alias(
            "_core_denominator"
        ),
    )
    numerator, denominator = R673.base._base_terms_expr()
    score = R673.base._composite_score_expr(numerator=numerator, denominator=denominator)
    return frame.select(
        "date",
        "symbol",
        "_n_active",
        "_fallback",
        "_core_numerator",
        "_core_denominator",
        score.alias("_score"),
    )


def signal_sets(market, strategy, config, days):
    overrides = config.overrides or {}
    service = StrategyBacktestService
    params = service._normalize_params(config.params, strategy)
    if (
        config.hs300
        or config.entry_filters
        or config.regime_filter
        or StrategyEngine._effective_overlay(overrides)
        or params["entry_score"] != 70
        or params["top_rank"] != 20
        or params["max_industry_positions"] != 3
        or not params["industry_by_symbol"]
        or params["scoring"] != {R673.SCORE_FIELD: 1.0}
        or params["directions"] != {R673.SCORE_FIELD: "high"}
    ):
        raise ValueError("R707 K7 signal configuration drift")
    pipeline = MatrixPipelineConfig(
        basic_filter=service._effective_basic_filter(strategy, overrides),
        scoring=effective_scoring(strategy.meta.get("scoring"), overrides),
        scoring_directions=effective_scoring_directions(overrides),
        order_by=strategy.meta.get("order_by"),
        descending=bool(strategy.meta.get("descending", True)),
        neutralize=effective_neutralize(strategy.meta, overrides),
        industry_by_symbol=params["industry_by_symbol"],
        max_industry_positions=params["max_industry_positions"],
    )
    entries = MatrixStrategyPipeline().run(strategy.matrix_strategy, market, params, pipeline).entry
    dates = {str(day): day for day in days}
    return {
        dates[label[:10]]: frozenset(market.symbols[i] for i in np.flatnonzero(row))
        for label, row in zip(market.timestamp_labels, entries, strict=True)
        if label[:10] in dates
    }


def compare_signal_sets(days, old, new):
    if not days or sorted(set(days)) != days or set(days) != old.keys() or old.keys() != new.keys():
        raise ValueError("R707 signal dates inconsistent")
    changed = sum(old[d] != new[d] for d in days)
    return dict(
        sessions=len(days),
        changed_sessions=changed,
        changed_session_rate=changed / len(days),
        mean_intersection=sum(len(old[d] & new[d]) for d in days) / len(days),
        baseline_candidates=sum(map(len, old.values())),
        rolling_candidates=sum(map(len, new.values())),
        above_ten_percent=changed * 10 > len(days),
    )


def gate_stats(days, old, new, changes):
    if any(frame["date"].to_list() != days for frame in (old, new, changes)):
        raise ValueError("R707 gate calendar drift")
    a, b = old["_ep_on"], new["_ep_on"]
    return dict(
        threshold_changes=changes["threshold_changes"].sum(),
        state_changes=changes["state_changes"].sum(),
        baseline_ep_days=a.sum(),
        rolling_ep_days=b.sum(),
        ep_switch_days=(a != b).sum(),
    )


def check_control(panel, rebuilt):
    exact = ["date", "symbol", "_n_active", "_fallback", "_core_denominator"]
    if not panel.select(exact).equals(rebuilt.select(exact)):
        raise ValueError("R707 K7 control keys, gate or denominator drift")
    for field, target in (("_core_numerator", "_core_numerator"), (R673.SCORE_FIELD, "_score")):
        left, right = panel[field].to_numpy(), rebuilt[target].to_numpy()
        if not np.isfinite(left).any() or not np.allclose(
            left, right, atol=1e-9, rtol=0, equal_nan=True
        ):
            raise ValueError(f"R707 K7 control drift in {field}")
    return float(np.nanmax(np.abs(left - right)))


def daily_gates(macro, pairs, factors):
    """Pair one threshold and one state per field and session before joining stocks."""
    r576 = R673.r657._r644()._r576()
    start, end = R673.OUTER_WINDOWS["train"]
    macro = macro.filter(pl.col("date") <= end).sort("date")
    days = macro.filter(pl.col("date") >= start).select("date")
    old, new, thresholds, states = [], [], [], []
    for field in sorted({p["macro_id"] for p in pairs}):
        a = r576.state_frame(macro, field, start=start, train_end=end).filter(
            pl.col("date") >= start
        )
        b = trailing_t1_states(macro, field).filter(pl.col("date") >= start)
        if (
            not a["date"].equals(b["date"])
            or not a["_state_value"].equals(b["_state_value"])
            or not b["_threshold"].is_finite().fill_null(False).all()
        ):
            raise ValueError(f"R707 insufficient history or lag drift for {field}")
        old.append(a["_high"].alias(f"_state_{field}"))
        new.append(b["_high"].alias(f"_state_{field}"))
        thresholds.append(a["_threshold"] != b["_threshold"])
        states.append(a["_high"].ne_missing(b["_high"]))
    changes = days.with_columns(
        pl.sum_horizontal(thresholds).alias("threshold_changes"),
        pl.sum_horizontal(states).alias("state_changes"),
    )
    return (
        build_gate_frame(days.with_columns(old), pairs, factors),
        build_gate_frame(days.with_columns(new), pairs, factors),
        changes,
    )


def static_input_hashes():
    # R673A's frozen receipt binds its seven prepared axes and original scores.
    # No live panel, gate, matrix or observation from either arm is needed here.
    r630 = R673.r657._r644()._r630()
    hashes = {
        prefix: R673.verify_sidecar(PREREG.parent / f"{prefix}_result.json") for prefix in SOURCES
    }
    pre_digest, raw = prior._read_verified_sidecar(prior.recovery.PREREG_PATH)
    pre = json.loads(raw)
    for name, digest in {
        "kline_daily_enriched_full": r630.tree_hash(r630.KLINE)["sha256"],
        "kline_daily_enriched_through_2026_11_05": r630.tree_hash(r630.KLINE, end=R578.END)[
            "sha256"
        ],
        "v3_timeseries": r630.tree_hash(r630.V3_TIMESERIES)["sha256"],
        "confirmed_pairs": R578.confirmed_pair_hash(R578.load_confirmed_pairs(ROOT)),
        "membership": R673.sha256(r630.MEMBERSHIP),
        "industry": R673.sha256(r630.INDUSTRY),
    }.items():
        if pre["input_hashes"][name] != digest:
            raise ValueError(f"R707 R673A source drift in {name}")
        hashes[name] = digest
    hashes["current_members"] = R673.sha256(r630.CURRENT_MEMBERS)
    hashes["R673A_preregistration"] = pre_digest
    hashes["matrix_and_scores"] = R673.canonical_sha256(
        pre["parameters"]["prepared_matrix_binding"]
    )
    for path in (
        PLAN,
        "backend/tests/test_research_r707_macro_timing.py",
        prior.RUNNER,
        R673.RUNNER,
        R578.RUNNER,
        r630.RUNNER,
        R673.r657.RUNNER,
        R673.base.RUNNER,
        "scripts/research_r706_action_participation.py",
        "scripts/research_r576_macro_conditional_ic.py",
        "scripts/research_r654_high_return_residual_composition.py",
        "scripts/research_factor_increment_p5.py",
        "backend/app/strategy/research/factor_rank_research.py",
        "backend/app/backtest/matrix.py",
        "backend/app/backtest/strategy.py",
        "backend/app/factor_research/extended_parameter_data.py",
        *[
            f"data/financials/{table}/part.parquet"
            for table in ("balance_sheet", "cash_flow", "income", "metrics")
        ],
    ):
        hashes[path] = R673.sha256(ROOT / path)
    return hashes


def design():
    validation = build_standard_validation_receipt(
        {"required": False, "status": "not_applicable", "reason": "No portfolio path."},
        {"required": False, "status": "not_applicable", "reason": "One fixed contrast, no search."},
        artifacts=[],
    )
    return ResearchPreregistration.model_validate(
        dict(
            research_id=RESEARCH_ID,
            research_type=RESEARCH_TYPE,
            study_scope="research_only",
            runner=RUNNER,
            runner_sha256=R673.sha256(ROOT / RUNNER),
            input_hashes=static_input_hashes(),
            question="仅改变宏观门控的中位数估计期，K7 收盘候选集合会在哪些训练折发生实质变化？",
            hypothesis="三个训练折中至少两折的候选集合变化天数严格超过该折交易日的 10%。",
            data_source="local R673A equal K7, fixed 283 and R577A pair table",
            parameters=dict(
                method="rolling_t1_macro_gate_signal_sensitivity",
                rolling_window=WINDOW,
                statistic="Last 252 finite observations strictly before t vs R576 full train median. Unchanged shift(1), ties low.",
                gate="R577A 73 pairs, missing votes count zero, support >= 0.5, fallback below 2, EP at 7",
                candidates="K7 R673A equal, normalized score >=70, top20, industry cap3 and project basic filters at close",
                comparison="Daily membership changes, mean intersection size, threshold and state changes by field-day, EP switch days",
                selection=False,
                pair_selection_used_validation=True,
                standard_validation=validation,
            ),
            sample=dict(
                folds=R673.FOLDS,
                historical_pit_claim=False,
                survivorship_bias=True,
                cutoff=str(R578.END),
            ),
            execution=dict(
                matching="signal_close_only", cost_multiplier=2, leverage="none", max_exposure_pct=1
            ),
            gates=dict(backtests=0, parameter_search=False, factor_selection=False),
            falsification_checks=[
                "At most one fold strictly above 10% fails the hypothesis.",
                "Abort on frozen source, matrix, control score, lag, calendar or config drift.",
            ],
            output_policy=R673.output_policy(),
            created_at=datetime.now().astimezone(),
        )
    ).model_dump(mode="json")


def study(hashes):
    from research_r706_action_participation import _load_k7_inputs

    _, pre, sources, _ = prior._source(ROOT, "R673A")
    loaded = _load_k7_inputs()
    prior._check_prepared(loaded, pre, "R673A", hashes["current_members"])
    service, p5 = loaded["service"], loaded["p5"]
    pairs = R578.load_confirmed_pairs(ROOT)
    factors = sorted(R578.FACTOR_DIRECTIONS)
    if R578.confirmed_pair_hash(pairs) != hashes["confirmed_pairs"]:
        raise ValueError("R707 pair drift")
    old, new, changes = daily_gates(R578._load_macro_frame(ROOT), pairs, factors)
    error = 0.0
    rows = []
    for fold in R673.FOLDS:
        key = fold["id"]
        config = R673._config_for(loaded, R673.CONTROL_VARIANT, key, "2x")
        strategy = service.strategy_engine.get(config.strategy_id)
        effective = service._config_to_dict(config)
        effective["params"] = service._normalize_params(config.params, strategy)
        if effective != prior._manifest(ROOT, sources[key])["config"]:
            raise ValueError(f"R707 {key} signal config drift")
        prepared = loaded["prepared_by_window"][key]
        market = prepared.market_data
        dates = p5._market_dates(market)
        mask = np.array([config.start <= d <= config.end for d in dates])
        if not np.array_equal(mask, prepared.entry_time_mask):
            raise ValueError(f"R707 {key} matrix signal calendar drift")
        days = [d for d, use in zip(dates, mask, strict=True) if use]
        panel = loaded["panel"].filter(pl.col("date").is_in(days))
        if (
            panel["date"].unique().sort().to_list() != days
            or panel.select("date", "symbol").is_duplicated().any()
        ):
            raise ValueError(f"R707 {key} panel calendar or key drift")
        error = max(error, check_control(panel, materialize_k7_score(panel, old, factors)))
        scored = materialize_k7_score(panel, new, factors).with_columns(panel[R673.SCORE_FIELD])
        aligned = p5._extend_prepared_with_panel(
            prepared, scored, [R673.SCORE_FIELD, "_score"]
        ).market_data
        original = market.fields[R673.SCORE_FIELD]
        if not np.array_equal(
            original[mask], aligned.fields[R673.SCORE_FIELD][mask], equal_nan=True
        ):
            raise ValueError(f"R707 {key} control matrix score drift")
        # Only replace fold rows. Keep the source matrix, including warmup, immutable.
        trial = np.where(mask[:, None], aligned.fields["_score"], original)
        trial.flags.writeable = False
        alt = replace(market, fields={**market.fields, R673.SCORE_FIELD: trial})
        baseline = signal_sets(market, strategy, config, days)
        rolling = signal_sets(alt, strategy, config, days)
        daily = [f.filter(pl.col("date").is_in(days)) for f in (old, new, changes)]
        rows.append(
            dict(
                fold=key,
                **compare_signal_sets(days, baseline, rolling),
                **gate_stats(days, *daily),
                dates_sha256=prior.json_digest(list(map(str, days))),
            )
        )
    return rows, error


def envelope(plan, digest, rows, error):
    if [row["fold"] for row in rows] != [f["id"] for f in R673.FOLDS]:
        raise ValueError("R707 requires three ordered training folds")
    count = sum(row["above_ten_percent"] for row in rows)
    return ResearchResultEnvelope.model_validate(
        {
            **{
                k: plan[k]
                for k in (
                    "research_id",
                    "research_type",
                    "runner",
                    "runner_sha256",
                    "output_policy",
                )
            },
            "preregistration_sha256": digest,
            "generated_at": datetime.now().astimezone(),
            "conclusion": "diagnostic_only",
            "gate_results": plan["gates"],
            "metrics": dict(
                standard_validation=plan["parameters"]["standard_validation"],
                folds=rows,
                fold_count_above_threshold=count,
                supported=count >= 2,
                control_max_abs_error=error,
            ),
            "source_result_hashes": [plan["input_hashes"][key] for key in SOURCES],
            "known_limits": LIMITS,
            "negative_knowledge": [
                "Changes in membership alone cannot establish predictive value."
            ],
        }
    )


def report(metrics):
    decision = "支持" if metrics["supported"] else "不支持"
    lines = [
        "# R707 K7 收盘候选对宏观中位数时点的敏感性",
        "",
        f"{metrics['fold_count_above_threshold']} 折的候选集合变化比例严格超过 10%，{decision}至少两折的假设。",
        "",
        "仅将训练全窗中位数换为信号日前最近 252 个有限观测的中位数。两组从归一化评分至少 70 分的股票中取前 20 名，应用每行业 3 只上限和基础过滤。交集为过滤后每日共同候选数的平均值，包含空集合日。阈值与状态变化按指标和日期计数。EP 开启天数按原版和滚动版列示。",
        "",
        "| 折 | 交易日 | 集合变化日 | 变化比例 | 平均交集 | 阈值变化 | 状态变化 | EP 开启日 | EP 切换日 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in metrics["folds"]:
        lines.append(
            f"| {r['fold'].upper()} | {r['sessions']} | {r['changed_sessions']} | "
            f"{r['changed_session_rate']:.2%} | {r['mean_intersection']:.2f} | "
            f"{r['threshold_changes']} | {r['state_changes']} | "
            f"{r['baseline_ep_days']}/{r['rolling_ep_days']} | {r['ep_switch_days']} |"
        )
    return "\n".join([*lines, "", *["- " + note for note in LIMITS], ""])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    for option in ("design-check", "freeze-preregistration", "run"):
        action.add_argument("--" + option, action="store_true")
    args = parser.parse_args(argv)
    if args.run:
        digest, raw = prior._read_verified_sidecar(PREREG)
        frozen = json.loads(raw)
        if {**design(), "created_at": frozen["created_at"]} != frozen:
            raise ValueError("R707 frozen plan or input drift")
        result = envelope(frozen, digest, *study(frozen["input_hashes"]))
        published = publish_research_artifacts(
            ROOT / "data",
            preregistration_path=PREREG,
            result=result,
            markdown=report(result.metrics),
            operation="r707_macro_timing_published",
        )
        print(published.ledger_record_id, published.result_sha256)
        return
    plan = design()
    if args.freeze_preregistration:
        with prior.FileLock(ROOT / "data/factor_research/.write.lock"):
            if PREREG.exists() or Path(str(PREREG) + ".sha256").exists():
                raise FileExistsError(PREREG)
            prior.atomic_write_json(PREREG, plan)
            prior.atomic_write_sidecar(PREREG)
    print(plan["gates"])


if __name__ == "__main__":
    main()
