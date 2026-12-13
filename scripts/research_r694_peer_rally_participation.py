#!/usr/bin/env python3
"""R694: relative participation in peer rallies, one fixed high raw tilt on K7."""

import hashlib
import importlib.util
import json
from datetime import datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R694"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r694_peer_rally_participation"
RUNNER = "scripts/research_r694_peer_rally_participation.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r694_peer_rally_participation_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r694-peer-rally-plan.md"
CANDIDATE_VARIANT = "peer_rally_participation_high_raw_w0p05"
SOURCES = (
    "r567_industry_context",
    "r661a_full_library_incremental_screen",
    "r662r5_recovery",
    "r663c_factor_reuse",
    "r673a_runtime_score_weight_recovery",
    "r691_peer_amount_resilience",
    "r692_industry_attribution",
)
HYPOTHESIS = "行业明显领涨时反复跑赢同行的个股可能更能参与后续上涨。加入 K7 后两项训练增量均为正。"
LIMITS = [
    "固定当前 283 只，历史截至 2026-11-05。存在幸存者、重复选择及行业和基础财务重建偏差。",
    "市场日历取股票池可见日期并集。2026-10-15 股票池无行情，该日不占窗口。",
    "行业样本小或事件不足会限制覆盖。高波动、普通动量和市场上行敏感度可能产生类似表现。",
    "仅本地历史诊断，不采集、同步、定时运行、激活或生成订单和纸面目标。",
]


def _private_round():
    # R691 owns a private R690 CLI and R686/R675 scoring chain. Never edit shared imports.
    spec = importlib.util.spec_from_file_location(
        "_r694_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.base = module._private_round()
    module.adapter, module.engine = module.base.round_adapter, module.base.engine
    module.engine.FACTOR_ID = "r694_raw"
    return module


prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime


def selection_protocol():
    return {**base.selection_protocol(), "version": "r694_peer_rally_return_first_v1"}


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def r694_feature_panel(candidate_panel: pl.DataFrame) -> pl.DataFrame:
    source = candidate_panel.select(
        "date",
        "symbol",
        pl.col("industry_l1").cast(pl.String).str.strip_chars().alias("_r694_industry"),
        pl.col("close", "volume").cast(pl.Float64),
        pl.lit(True).alias("observed"),
    )
    # Missing stock dates consume a market day and invalidate the next change.
    daily = (
        source.select("symbol")
        .unique()
        .join(source.select("date").unique(), how="cross")
        .join(source, on=["symbol", "date"], how="left", validate="1:1")
        .sort("symbol", "date")
    )
    price, volume, industry = (
        pl.col("close"),
        pl.col("volume"),
        pl.col("_r694_industry"),
    )
    valid = (
        price.is_finite()
        & (price > 0)
        & volume.is_finite()
        & (volume > 0)
        & (industry != "")
    )
    eligible = (
        valid
        & valid.shift().over("symbol")
        & (industry == industry.shift().over("symbol"))
    )
    change = price / price.shift().over("symbol") - 1
    daily = daily.with_columns(
        pl.when(eligible & change.is_finite()).then(change).alias("r")
    )
    # Sorted prefix/suffix sums keep the triggering peers independent of the stock itself.
    group = ["date", "_r694_industry"]
    r = pl.col("r")
    value = r.fill_null(0.0)
    daily = daily.with_columns(
        (r.count().over(group).cast(pl.Int32) - r.is_not_null().cast(pl.Int32)).alias(
            "_r694_peers"
        ),
        (r.count().over("date") - r.count().over(group)).alias("_r694_outside"),
        (
            value.cum_sum().shift(1, fill_value=0.0)
            + value.cum_sum(reverse=True).shift(-1, fill_value=0.0)
        )
        .over(group)
        .alias("peer_sum"),
        (
            value.cum_sum().last().over("date") - value.cum_sum().last().over(group)
        ).alias("outside_sum"),
    )
    p = pl.col("peer_sum") / pl.col("_r694_peers")
    m = pl.col("outside_sum") / pl.col("_r694_outside")
    pair = (
        r.is_not_null() & (pl.col("_r694_peers") >= 4) & (pl.col("_r694_outside") >= 1)
    )
    event = pair & (p >= 0.01) & (p - m >= 0.005)
    daily = daily.with_columns(
        pair.alias("pair"),
        event.alias("_r694_event"),
        pair.cast(pl.Int32)
        .rolling_sum(120, min_samples=1)
        .over("symbol")
        .alias("_r694_pairs"),
        event.cast(pl.Int32)
        .rolling_sum(120, min_samples=1)
        .over("symbol")
        .alias("_r694_events"),
        pl.when(event)
        .then(r - p)
        .rolling_median(120, min_samples=8)
        .over("symbol")
        .alias("median"),
    )
    return (
        daily.filter("observed")
        .select(
            "date",
            "symbol",
            "_r694_industry",
            "_r694_peers",
            "_r694_outside",
            "_r694_pairs",
            "_r694_event",
            "_r694_events",
            pl.when(pl.col("pair") & (pl.col("_r694_pairs") >= 90))
            .then(pl.col("median"))
            .alias("r694_raw"),
        )
        .sort("date", "symbol")
    )


def _coverage(features):
    by_industry = (
        features.group_by(pl.col("_r694_industry").fill_null("").replace("", "unknown"))
        .agg(
            pl.len().alias("rows"),
            pl.col("r694_raw").count().alias("valid"),
            pl.col("_r694_event").sum().alias("event_rows"),
        )
        .sort("_r694_industry")
    )
    valid = features.filter(pl.col("r694_raw").is_not_null())
    return {
        "rows": features.height,
        "valid": valid.height,
        "median_events": valid["_r694_events"].median(),
        "median_pairs": valid["_r694_pairs"].median(),
        "event_rows": features["_r694_event"].sum(),
        "industries": {
            row.pop("_r694_industry"): row for row in by_industry.iter_rows(named=True)
        },
    }


def _beta_hash(frame: pl.DataFrame) -> str:
    csv = (
        frame.select("symbol", "date", "beta_asymmetry_120d")
        .sort("symbol", "date")
        .write_csv()
    )
    return hashlib.sha256(csv.encode("utf-8")).hexdigest()


def _train_correlations(scored, quotes):
    from app.factor_research.builtin_parameter_evaluators import (
        annual_volatility,
        momentum,
    )
    from app.factor_research.extended_parameter_data import (
        CUTOFF_EXT_DATASET_2026_11_05,
        load_existing_ext_factors,
    )
    from app.factor_research.extended_parameter_evaluators import industry_window_frame

    start, end = runtime.OUTER_WINDOWS["train"]
    prices = (
        quotes.select("date", "symbol", "close", "industry_l1")
        .filter(pl.col("date") <= end)
        .sort("symbol", "date")
    )
    train = engine._window_rows(scored, start, end).select(
        "date", "symbol", "r694_raw", runtime.SCORE_FIELD
    )
    keys = ["date", "symbol"]
    references = {
        "20日相对行业强度": industry_window_frame(prices, "stock_relative", 20),
        "60日相对行业强度": industry_window_frame(prices, "stock_relative", 60),
        "20日动量": momentum(prices, 20),
        "20日年化波动率": annual_volatility(prices, 20),
    }
    for name, (frame, field, _) in references.items():
        train = train.join(
            frame.select(*keys, pl.col(field).alias(name)),
            on=keys,
            how="left",
            validate="1:1",
        )
    beta = "beta_asymmetry_120d"
    existing = load_existing_ext_factors(
        ROOT / "data", {beta: beta}, dataset_id=CUTOFF_EXT_DATASET_2026_11_05
    )
    train = train.join(existing, on=keys, how="left", validate="1:1")
    fields = {"K7": runtime.SCORE_FIELD, **{s: s for s in references}, beta: beta}
    correlations = {
        name: adapter._daily_correlation(train, "r694_raw", field)
        for name, field in fields.items()
    }
    return correlations, _beta_hash(train)


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    quotes = loaded["candidate_panel"]
    features = r694_feature_panel(quotes)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R694 missing candidate window or incomplete score")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    diag["rally_coverage"] = {
        w: _coverage(engine._window_rows(scored, *bounds))
        for w, bounds in runtime.OUTER_WINDOWS.items()
    }
    correlations, beta_hash = _train_correlations(scored, quotes)
    diag["train_beta_asymmetry_120d_sha256"] = beta_hash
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
    # R691 builds the same evidence, replay and validation bindings from our private globals.
    payload = prior._preregistration_payload(loaded or _load_candidate_prepared())
    hashes = payload["input_hashes"]
    hashes["r694_train_beta_asymmetry_120d_sha256"] = payload["parameters"][
        "score_diagnostics"
    ]["train_beta_asymmetry_120d_sha256"]
    for item in ("runner", "test", "plan"):
        hashes[f"r694_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    for path in (
        Path(prior.__file__).relative_to(ROOT).as_posix(),
        "backend/app/factor_research/builtin_parameter_evaluators.py",
        "backend/app/factor_research/extended_parameter_evaluators.py",
        "backend/app/factor_research/extended_parameter_data.py",
    ):
        parameters["bound_research_helpers"][path] = {
            "owner_research_id": RESEARCH_ID,
            "role": "preregistration and train reference factors",
            "sha256": runtime.sha256(ROOT / path),
        }
    payload["question"] = "行业领涨日的个股相对参与度能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": "median(r - p | p >= 0.01 and p - m >= 0.005)",
        "r": "adjusted close / previous market day adjusted close - 1",
        "p": "equal mean r of eligible same-industry peers excluding self",
        "m": "equal mean r of eligible stocks outside the industry",
        "eligible": "positive finite close and volume, same nonempty industry on both adjacent market days",
        "calendar": "fixed pool date union including current day",
        "current_pair_required": True,
        "market_days": 120,
        "min_pairs": 90,
        "min_events": 8,
        "min_peers": 4,
        "min_outside": 1,
        "cross_section_min": 30,
        "pit_status": "reconstruction_proxy",
        "direction_source": "economic hypothesis without IC selection",
        "beta_reference": "alt_hs300_v8_cutoff_2026_11_05.beta_asymmetry_120d",
        "beta_hash_scope": "aligned train rows including nulls, UTF-8 CSV of symbol,date,beta_asymmetry_120d sorted by symbol,date",
    }
    return engine.ResearchPreregistration.model_validate(payload).model_dump(
        mode="json"
    )


def _report(metrics):
    design = metrics["design"]
    diag = design["score_diagnostics"]
    validation = metrics["validation_confirmation"]
    verdict = (
        "训练未入选，验证仅作诊断。"
        if validation["not_run_as_confirmation"]
        else (
            "训练入选，验证确认。"
            if validation["validation_confirmed"]
            else "训练入选，验证未确认。"
        )
    )
    lines = [
        "# R694 行业上涨日的个股相对参与度",
        "",
        verdict,
        "",
        HYPOTHESIS,
        "",
        "取近 120 个市场日中同行涨幅至少 1% 且领先行业外至少 0.5 个百分点时的个股相对同行收益中位数。高向原始排名以 0.05 加入 K7，缺失时保留原分数。",
        "",
        "## 训练增量（2x，候选减 K7，百分点）",
        "",
        "连续训练保留跨年持仓，仅披露。",
        "",
        "| 口径 | 年化超额差 | 累计收益差 |",
        "|---|---:|---:|",
    ]
    for key, label in [("folds", "分折均值与复合收益"), ("continuous", "连续训练")]:
        d = metrics["train_comparison"][key]
        lines.append(
            f"| {label} | {100 * d['annual_excess_delta']:+.4f} | {100 * d['total_return_delta']:+.4f} |"
        )
    lines.extend(
        [
            "",
            "## 事件与覆盖",
            "",
            "事件按股票日计数。配对日和事件日的中位数取自有效候选的滚动窗口。",
            "",
            "| 窗口 | 覆盖率 | 事件股票日 | 配对日中位数 | 事件日中位数 |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for w, row in diag["rally_coverage"].items():
        lines.append(
            f"| {w} | {diag['windows'][w]['candidate_coverage']:.2%} | {row['event_rows']} | {row['median_pairs']} | {row['median_events']} |"
        )
    lines.extend(
        [
            "",
            "| 训练期行业 | 有效股票日 | 全部股票日 | 事件股票日 |",
            "|---|---:|---:|---:|",
        ]
    )
    for industry, row in diag["rally_coverage"]["train"]["industries"].items():
        lines.append(
            f"| {industry} | {row['valid']} | {row['rows']} | {row['event_rows']} |"
        )
    lines.extend(["", "## 训练期日均秩相关", ""])
    for label, row in design["train_daily_rank_correlations"].items():
        value = "unknown" if row["mean"] is None else f"{row['mean']:.4f}"
        lines.append(f"- {label} {value}，共 {row['n_dates']} 日")
    lines.extend(
        [
            "",
            "## 成本与风险",
            "",
            "| 窗口 | 成本 | 组合 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 平均盈亏比 | Profit factor |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for section in ("fold_profiles", "profiles"):
        for variant, windows in metrics["risk_return"][section].items():
            for window, costs in windows.items():
                for cost, row in costs.items():
                    values = [
                        window,
                        cost,
                        "K7" if variant == engine.CONTROL_VARIANT else "K7 + R694",
                    ]
                    for i, k in enumerate(
                        (
                            "annualized_return",
                            "annualized_excess",
                            "max_drawdown",
                            "sharpe",
                            "avg_win_loss_ratio",
                            "profit_factor",
                        )
                    ):
                        value = runtime._number(row.get(k))
                        values.append(
                            "unknown"
                            if value is None
                            else format(value, ".4%" if i < 3 else ".4f")
                        )
                    lines.append("| " + " | ".join(values) + " |")
    return "\n".join([*lines, "", "## 限制", "", *["- " + s for s in LIMITS], ""])


def _run():
    if any(
        p.exists() for p in (base.RESULT_PATH, base.MARKDOWN_PATH, base.ATTEMPT_PATH)
    ):
        raise FileExistsError("R694 has a result or attempt")
    loaded = _load_candidate_prepared()
    checked = base.preflight(loaded)
    design = json.loads(base.PREREG_PATH.read_bytes())["parameters"]
    benchmark = engine.shared._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    recorded = json.loads(engine.recovery.RESULT_PATH.read_bytes())["metrics"]["runs"]
    runs = base._replay_controls(loaded, recorded)
    prepared = engine.prepare_candidate_bindings(loaded)
    for row in engine.run_plan()["new_runs"]:
        key = f"{CANDIDATE_VARIANT}|{row['window']}|{row['cost']}"
        run = engine._formal_run(loaded, row, prepared[key])
        run.update(
            label=f"r694_{row['window']}_{row['cost']}",
            source="R694 candidate formal peer_rally_participation high raw 0.05",
        )
        runs[key] = run
    if any(
        len({r[key] for r in runs.values()}) != 24
        for key in ("run_id", "manifest_sha256")
    ):
        raise RuntimeError("Incomplete R694 manifest grid")
    selection = adapter.select_candidate_increment(engine.aggregate_fold_point(runs))
    validation = engine.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    receipt, attachments = adapter._analysis(runs, selection)
    risk = engine.performance_analysis(
        runs, loaded["hs300"], loaded["runtime_fixed"]["industries"]
    )
    metrics = {
        "design": design,
        "runs": [engine._public_run(r) for r in runs.values()],
        "risk_return": risk,
        "selection": selection,
        "train_comparison": base._train_comparison(runs, selection["points"][0]),
        "validation_confirmation": validation,
        "standard_validation": receipt,
    }
    gates = {
        "new_formal_run_count": 12,
        "reused_manifest_count": 12,
        "active_version": None,
        "selected_variant": selection["selected_variant"],
        "validation_status": validation["status"],
        "validation_confirmed": validation["validation_confirmed"],
        "not_run_as_confirmation": validation["not_run_as_confirmation"],
    }
    result = engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=runtime.sha256(ROOT / RUNNER),
        preregistration_sha256=checked["preregistration_sha256"],
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results=gates,
        metrics=metrics,
        source_result_hashes=list(design["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=[
            f"R694 train selected={selection['selection_eligible']}, validation={validation['status']}. No same-axis follow-up grid."
        ],
        output_policy=runtime.output_policy(),
    )
    published = engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=base.PREREG_PATH,
        result=result,
        markdown=_report(metrics),
        operation="r694_peer_rally_participation_published",
        attachments=attachments,
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "gates": gates,
    }


base._preregistration_payload = _preregistration_payload
base._run = _run

if __name__ == "__main__":
    raise SystemExit(base.main())
