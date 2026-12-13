#!/usr/bin/env python3
"""R696: monthly gap recovery, one fixed high raw tilt on K7."""

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R696"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r696_gap_recovery"
RUNNER = "scripts/research_r696_gap_recovery.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r696_gap_recovery_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r696-r697-plan.md"
CANDIDATE_VARIANT = "gap_recovery_high_raw_w0p05"
SOURCES = (
    "r535a_full_family_census",
    "r566_intraday_overnight_structure",
    "r630_fixed_current_universe_evaluation",
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r695_window_reset",
)
TITLE = "跳空后的收复能力"
HYPOTHESIS = "相近幅度下低开收复比高开失守更频繁，可能反映持续支撑。加入 K7 后两项训练增量均为正。"
FORMULA = "前六个完整自然月，分幅度层计算低开收复率减高开失守率，以两侧较少笔数加权，取有效月中位数。"
LIMITS = [
    "固定当前 283 只，历史至 2026-11-05，有幸存者、重复选择、行业及财务重建偏差。",
    "股票池日期并集不含 2026-10-15。日线无法识别订单来源，跳空大小、上涨频率与动量可能解释信号。",
    "仅本地历史诊断，不采集、同步、定时运行、激活或生成订单和纸面目标。",
]


def _private_round():
    # R691 owns a private R690 CLI and R686/R675 scoring chain. Never edit shared imports.
    spec = importlib.util.spec_from_file_location(
        "_r696_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.base = module._private_round()
    module.adapter, module.engine = module.base.round_adapter, module.base.engine
    module.engine.FACTOR_ID = "r696_raw"
    return module


prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime


def selection_protocol():
    return {**base.selection_protocol(), "version": "r696_gap_recovery_return_first_v1"}


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def _r696_previous_months(daily: pl.DataFrame) -> pl.DataFrame:
    opening, close, previous = pl.col("open"), pl.col("close"), pl.col("previous")
    low, high = opening < previous, opening > previous
    # Absorb rounding error for prices exactly at the two inclusive boundaries.
    gap = (opening - previous).abs() / previous
    bucket = (
        pl.when(gap <= 0.005 + 1e-14)
        .then(0)
        .when(gap <= 0.01 + 1e-14)
        .then(1)
        .otherwise(2)
    )
    keys = ["symbol", "month"]
    weight = pl.col("weight")
    monthly = (
        daily.filter(pl.col("pair") & (opening != previous))
        .group_by(*keys, bucket.alias("bucket"))
        .agg(
            pl.min_horizontal(low.sum(), high.sum()).alias("weight"),
            (
                (close >= previous).filter(low).mean()
                - (close <= previous).filter(high).mean()
            ).alias("spread"),
        )
        .filter(weight > 0)
        .sort(*keys, "bucket")
        .group_by(keys, maintain_order=True)
        .agg(
            weight.sum(),
            ((pl.col("spread") * weight).sum() / weight.sum()).alias("score"),
        )
        .filter(weight >= 3)
    )
    # A qualified month contributes to exactly the next six calendar months,
    # including months with no trades. The current month's events never enter.
    return (
        monthly.join(
            pl.DataFrame({"offset": range(1, 7)}, schema={"offset": pl.Int32}),
            how="cross",
        )
        .with_columns((pl.col("month") + pl.col("offset")).alias("month"))
        .group_by(keys)
        .agg(pl.len().alias("_r696_months"), pl.col("score").median().alias("median"))
    )


def r696_feature_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    """Use the previous six complete months of matched gap-recovery events."""
    source = quotes.select(
        "date",
        "symbol",
        pl.col("open", "close", "volume").cast(pl.Float64),
        pl.lit(True).alias("observed"),
    )
    opening, close, volume = pl.col("open"), pl.col("close"), pl.col("volume")
    valid = pl.all_horizontal(
        x.is_finite() & (x > 0) for x in (opening, close, volume)
    ).fill_null(False)
    date = pl.col("date")
    daily = (
        source.select("symbol")
        .unique()
        .join(source.select("date").unique(), how="cross")
        .join(source, on=["date", "symbol"], how="left", validate="1:1")
        .sort("symbol", "date")
        .with_columns(
            (date.dt.year() * 12 + date.dt.month()).alias("month"),
            close.shift().over("symbol").alias("previous"),
            (valid & valid.shift().over("symbol")).fill_null(False).alias("pair"),
        )
    )
    previous = pl.col("previous")
    pair = pl.col("pair")

    def total20(value):
        return pl.when(pair).then(value).rolling_sum(20, min_samples=20).over("symbol")

    return (
        daily.with_columns(
            total20((opening / previous).log().clip(-0.2, 0.2)).alias("_r696_gap20"),
            total20((close / opening).log().clip(-0.2, 0.2)).alias("_r696_day20"),
            (total20((close > previous).cast(pl.Float64)) / 20).alias("_r696_up20"),
        )
        .with_columns(
            pl.when(pl.col("_r696_up20").is_not_null())
            .then(close / close.shift(20).over("symbol") - 1)
            .alias("_r696_mom20")
        )
        .filter("observed")
        .join(
            _r696_previous_months(daily),
            on=["symbol", "month"],
            how="left",
            validate="m:1",
        )
        .select(
            "date",
            "symbol",
            pl.when(pair & (pl.col("_r696_months") >= 4))
            .then(pl.col("median"))
            .alias("r696_raw"),
            pl.col("_r696_months").fill_null(0),
            "_r696_gap20",
            "_r696_day20",
            "_r696_up20",
            "_r696_mom20",
            (pl.col("_r696_gap20") - pl.col("_r696_day20")).alias("_r696_diff20"),
        )
        .sort("date", "symbol")
    )


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    quotes = loaded["candidate_panel"]
    features = r696_feature_panel(quotes)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R696 missing candidate window or incomplete score")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    references = {
        "K7": runtime.SCORE_FIELD,
        "隔夜": "_r696_gap20",
        "日内": "_r696_day20",
        "上涨比例": "_r696_up20",
        "动量": "_r696_mom20",
        "隔夜减日内": "_r696_diff20",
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
        hashes[f"r696_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    path = Path(prior.__file__).relative_to(ROOT).as_posix()
    parameters["bound_research_helpers"][path] = {
        "owner_research_id": RESEARCH_ID,
        "role": "K7 preregistration",
        "sha256": runtime.sha256(ROOT / path),
    }
    history = {
        "r170": ROOT
        / "data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r170_overnight_intraday_scan.json",
        "r661a_amendment": base.RESEARCH_DIR
        / "r661a_prior_component_label_amendment_2026-12-10.json",
    }
    for key, file in history.items():
        hashes[key] = parameters["source_results"][key] = runtime.verify_sidecar(file)
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": FORMULA,
        "gap_upper_bounds": [0.005, 0.01],
        "minimum_month_weight": 3,
        "required_months": 4,
        "lookback_complete_months": 6,
        "cross_section_min": 30,
        "pit_status": "reconstruction_proxy",
        "direction_source": "economic hypothesis without IC selection",
    }
    return engine.ResearchPreregistration.model_validate(payload).model_dump(
        mode="json"
    )


def _report(metrics, *, title, formula, hypothesis, limits):
    research_id = metrics["design"]["run_plan"]["research_id"]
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
        f"# {research_id} {title}",
        "",
        verdict,
        "",
        f"预注册假设为「{hypothesis}」",
        "",
        formula + "高向原始排名以 0.05 加入 K7，缺失时保留原分数。",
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
    lines.extend(["", "## 候选覆盖", ""])
    for window, values in diag["windows"].items():
        lines.append(f"- {window} {values['candidate_coverage']:.2%}")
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
                        "K7"
                        if variant == design["control_variant"]
                        else f"K7 + {research_id}",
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
    return "\n".join([*lines, "", "## 限制", "", *["- " + s for s in limits], ""])


def _run_candidate(base, adapter, load, title, formula, hypothesis, limits):
    engine, runtime = base.engine, base.runtime
    rid = base.RESEARCH_ID
    variant = base.CANDIDATE_VARIANT
    if any(
        p.exists() for p in (base.RESULT_PATH, base.MARKDOWN_PATH, base.ATTEMPT_PATH)
    ):
        raise FileExistsError(f"{rid} has a result or attempt")
    loaded = load()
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
        key = f"{variant}|{row['window']}|{row['cost']}"
        run = engine._formal_run(loaded, row, prepared[key])
        run.update(
            label=f"{rid.lower()}_{row['window']}_{row['cost']}",
            source=f"{rid} candidate formal {variant}",
        )
        runs[key] = run
    if any(
        len({r[key] for r in runs.values()}) != 24
        for key in ("run_id", "manifest_sha256")
    ):
        raise RuntimeError(f"Incomplete {rid} manifest grid")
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
        research_id=rid,
        research_type=RESEARCH_TYPE,
        runner=base.RUNNER,
        runner_sha256=runtime.sha256(ROOT / base.RUNNER),
        preregistration_sha256=checked["preregistration_sha256"],
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        gate_results=gates,
        metrics=metrics,
        source_result_hashes=list(design["source_results"].values()),
        known_limits=limits,
        negative_knowledge=[
            f"{rid} train selected={selection['selection_eligible']}, validation={validation['status']}. No same-axis follow-up grid."
        ],
        output_policy=runtime.output_policy(),
    )
    published = engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=base.PREREG_PATH,
        result=result,
        markdown=_report(
            metrics, title=title, formula=formula, hypothesis=hypothesis, limits=limits
        ),
        operation=f"{base.PREFIX}_published",
        attachments=attachments,
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "gates": gates,
    }


def _run():
    return _run_candidate(
        base, adapter, _load_candidate_prepared, TITLE, FORMULA, HYPOTHESIS, LIMITS
    )


base._preregistration_payload = _preregistration_payload
base._run = _run

if __name__ == "__main__":
    raise SystemExit(base.main())
