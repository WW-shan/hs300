#!/usr/bin/env python3
"""R708 month-end margin purchases relative to same-day turnover on K7."""

import argparse
import json
from datetime import date, datetime
from pathlib import Path

import polars as pl
import research_r690_peer_accrual_improvement as history
import research_r706_action_participation as previous
import research_r707_macro_timing as timing

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT_START = date(2022, 4, 29)
SNAPSHOT_END = date(2026, 10, 30)
CUTOFF = date(2026, 11, 5)
MIN_STOCKS = 30
FACTOR_ID = "r708_raw"


def snapshot_paths() -> list[Path]:
    directory = ROOT / "data/research/r50_margin"
    exchanges = ("sse", "szse")
    dates = sorted(
        {
            day
            for market in exchanges
            for path in directory.glob(f"{market}_*.parquet")
            if SNAPSHOT_START
            <= (day := date.fromisoformat(path.stem.split("_")[1]))
            <= SNAPSHOT_END
        }
    )
    paths = [directory / f"{market}_{day}.parquet" for day in dates for market in exchanges]
    if (
        len(dates) != 55
        or len({(d.year, d.month) for d in dates}) != 55
        or dates[0] != SNAPSHOT_START
        or dates[-1] != SNAPSHOT_END
        or not all(path.is_file() for path in paths)
    ):
        raise ValueError("R708 requires 55 paired month-end snapshots")
    return paths


def margin_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    paths = snapshot_paths()
    flows = (
        pl.scan_parquet(paths, include_file_paths="_file")
        .select("_file", "symbol", "snapshot_date", "exchange", "financing_buy")
        .collect()
    )
    partitions = flows.select("_file", "snapshot_date", "exchange").unique()
    if partitions.height != len(paths) or any(
        Path(path).stem != f"{exchange}_{day}" for path, day, exchange in partitions.iter_rows()
    ):
        raise ValueError("R708 margin partition date or exchange mismatch")
    return r708_feature_panel(quotes, flows.drop("_file"))


def r708_feature_panel(quotes: pl.DataFrame, snapshots: pl.DataFrame) -> pl.DataFrame:
    from app.data_quality.kline_partitions import non_trading_day_filter

    source = quotes.filter(
        non_trading_day_filter() & pl.col("date").is_between(SNAPSHOT_START, CUTOFF)
    ).select("date", "symbol", "amount")
    flows = snapshots.filter(pl.col("snapshot_date").is_between(SNAPSHOT_START, SNAPSHOT_END))
    for frame, day, field in (
        (source, "date", "amount"),
        (flows, "snapshot_date", "financing_buy"),
    ):
        if not frame.schema[field].is_numeric() and frame.schema[field] != pl.Null:
            raise ValueError(f"R708 requires numeric {field}")
        if frame["symbol"].null_count() or frame.select(day, "symbol").is_duplicated().any():
            raise ValueError(f"missing or duplicate R708 symbol/{day}")

    # Use one shared snapshot clock, including months with no valid pairs in the pool.
    # The first quoted market date strictly after each snapshot sees its new cross-section.
    calendar = (
        source.select("date")
        .unique()
        .sort("date")
        .join_asof(
            flows.select("snapshot_date").unique().sort("snapshot_date"),
            left_on="date",
            right_on="snapshot_date",
            strategy="backward",
            allow_exact_matches=False,
        )
    )
    keys = ["snapshot_date", "symbol"]
    paired = flows.join(source.rename({"date": "snapshot_date"}), on=keys, how="inner")
    buy, amount = pl.col("financing_buy").cast(pl.Float64), pl.col("amount").cast(pl.Float64)
    ratio = buy / amount
    valid = buy.is_finite() & (buy >= 0) & amount.is_finite() & (amount > 0) & ratio.is_finite()
    group = ["snapshot_date", "exchange"]
    count = pl.len().over(group)
    rank = ratio.rank(method="average").over(group)
    ranked = paired.filter(valid).select(
        *keys, pl.when(count >= MIN_STOCKS).then(rank / count).alias(FACTOR_ID)
    )
    return (
        source.select("date", "symbol")
        .join(calendar, on="date", how="left")
        .join(ranked, on=keys, how="left", validate="m:1")
        .select("date", "symbol", FACTOR_ID)
        .sort("date", "symbol")
    )


RESEARCH_ID = "R708"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r708_margin_flow"
RUNNER = "scripts/research_r708_margin_flow.py"
PLAN = "docs/research-audits/2026-12-15-r708-margin-flow-plan.md"
RESEARCH_PREREGISTRATION = "data/factor_research/research/r708_margin_flow_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
CANDIDATE = "static13_cq_margin_flow_low_w0p05"
FACTORS = sorted(timing.R578.FACTOR_DIRECTIONS)
runtime = history.runtime
SOURCES = (
    "r630_fixed_current_universe_evaluation",
    "r657a_k6_cash_quality",
    "r659a_cash_quality_execution_budget",
    "r661a_full_library_incremental_screen",
    "r662r5_recovery",
    "r673a_runtime_score_weight_recovery",
    "r707_macro_timing",
)
FORMULA = "月末当天融资买入额 / 同日成交额，按交易所内平均秩除有效数。下一交易日收盘起按当日全池作低向排名。"
LIMITS = [
    "固定当前 283 只，存在幸存者、重复选择、财务修订和行业快照偏差。验证窗已被历史研究使用，无独立样本外结论。",
    "融资快照缺少发布时间和完整金额单位。按交易所分组可消除组内统一正倍率。次日可用属于 reconstruction_proxy。",
    "两组均用 K7 静态回退，关闭 EP，保留现金质量残差 0.25。结果限于此对照，无法推断旧门控组合的增量。",
    "信号日每行业最多 3 只候选，存量无同类上限。旧撮合先处理日内止损等卖出再按开盘买入，可能高估可用资金和名额。",
    "仅本地历史诊断，无联网采集、同步、调度、杠杆、订单、纸面目标或激活。",
]


def selection_protocol():
    return {**history.selection_protocol(), "version": "r708_static_margin_flow_return_first_v1"}


# Both arms need new manifests. R690 gives each arm a private R675 execution adapter.
adapter = history._private_adapter()
engine = adapter.engine
control_engine = history._private_adapter().engine
for module in (adapter, engine):
    module.RESEARCH_ID, module.CONTROL_VARIANT, module.CANDIDATE_VARIANT = (
        RESEARCH_ID,
        CONTROL,
        CANDIDATE,
    )
    module.VARIANTS = (CONTROL, CANDIDATE)
    module.selection_protocol = selection_protocol
adapter.PREFIX = PREFIX
engine.FACTOR_ID, engine.FACTOR_DIRECTION = FACTOR_ID, "low"
engine.SCORE_FIELD, engine.BASELINE_SCORE_FIELD = CANDIDATE, CONTROL
engine.RAW_RANK_FIELD = "_r708_low_rank"
control_engine.CANDIDATE_VARIANT = control_engine.SCORE_FIELD = CONTROL


def score_panel(panel):
    ranks = [pl.col("_r635_core_rank_" + f) for f in FACTORS]
    static = panel.with_columns(
        pl.sum_horizontal(ranks).alias("_core_numerator"),
        pl.sum_horizontal([r.is_not_null().cast(pl.Float64) for r in ranks]).alias(
            "_core_denominator"
        ),
        pl.lit(True).alias("_fallback"),
        pl.lit(0).alias("_n_active"),
    )
    numerator, denominator = runtime.base._base_terms_expr()
    base = runtime.base._composite_score_expr(numerator=numerator, denominator=denominator)
    return engine.candidate_rank_frame(static.with_columns(base.alias(CONTROL))).with_columns(
        runtime.base._composite_score_expr(
            numerator=numerator,
            denominator=denominator,
            candidate_rank=pl.col(engine.RAW_RANK_FIELD),
            candidate_weight=engine.CANDIDATE_WEIGHT,
        ).alias(CANDIDATE)
    )


def run_rows():
    return [
        {**row, "variant": v}
        for v in engine.VARIANTS
        for row in runtime.run_plan()["new_runs"]
        if row["variant"] == runtime.CONTROL_VARIANT
    ]


def aligned_profile(run, index):
    dates = [str(x["date"])[:10] for x in run["curve"]]
    if len(dates) < 2 or dates[1:] != sorted(d for d in index if dates[0] < d <= dates[-1]):
        raise ValueError("R708 index return calendar mismatch")
    return runtime.base._r651()._performance_profile(
        run["curve"],
        run["trades"],
        index,
        start=date.fromisoformat(dates[0]),
        end=date.fromisoformat(dates[-1]),
    )


def prepare():
    loaded = previous._load_k7_inputs()
    _, pre, _, _ = timing.prior._source(ROOT, "R673A")
    timing.prior._check_prepared(
        loaded, pre, "R673A", runtime.sha256(ROOT / "data/hs300/current_members.json")
    )
    quotes = loaded["candidate_panel"]
    panel = loaded["panel"].join(
        margin_panel(quotes), on=["date", "symbol"], how="left", validate="1:1"
    )
    scores = score_panel(panel).sort("date", "symbol")
    diag = engine._score_diagnostics(engine._window_rows(scores, *runtime.OUTER_WINDOWS["full"]))
    diag["benchmark_source"] = previous._benchmark_binding(loaded["service"])
    diag["raw_factor_sha256"] = previous._csv_sha256(scores.select("date", "symbol", FACTOR_ID))
    prepared, bindings = {}, {}
    for key, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, scores, list(engine.VARIANTS))
        if engine._r630()._prepared_preview(item) != loaded["prepared_matrix"][key]:
            raise ValueError("R708 market matrix drift")
        prepared[key] = item
        bindings[key] = {
            v: engine._r630().array_digest(item.market_data.fields[v]) for v in engine.VARIANTS
        }
    return {
        **loaded,
        "panel": scores,
        "prepared_by_window": prepared,
        "score_binding": bindings,
        "score_diagnostics": diag,
    }


def execution(loaded, row):
    v, w, c = row["variant"], row["window"], row["cost"]
    arm = engine if v == CANDIDATE else control_engine
    config = arm._config_for(loaded, v, w, c)
    prepared = loaded["prepared_by_window"][w]
    if not all(arm._config_checks(config, prepared, w, c, loaded["service"]).values()):
        raise ValueError("R708 execution mismatch")
    return arm, dict(config=config, prepared=prepared, score_binding=loaded["score_binding"][w])


def config_digest(loaded, row):
    from app.backtest.evidence import json_digest

    service = loaded["service"]
    config = execution(loaded, row)[1]["config"]
    strategy = service.strategy_engine.get(config.strategy_id)
    effective = service._config_to_dict(config)
    effective["params"] = service._normalize_params(config.params, strategy)
    return json_digest(effective)


def current_inputs(loaded):
    runtime_binding = loaded["current_runtime_binding"]
    hashes = {k: v for k, v in loaded["input_hashes"].items() if not k.startswith("runtime_")}
    for relative, digest in runtime_binding["files"].items():
        hashes["runtime_" + relative.replace("/", "_").replace(".", "_")] = digest
    hashes["runtime_code_sha256"] = runtime_binding["code_sha256"]
    return hashes


def design(loaded):
    files = [
        Path(m.__file__)
        for m in (
            timing,
            timing.prior,
            previous,
            history,
            adapter,
            adapter.scoring,
            engine,
            runtime,
            runtime.base,
            runtime.r657,
            runtime.base._r651(),
            engine._r630(),
            runtime.base._r644()._r554(),
            loaded["p5"],
        )
    ]
    files.extend(
        ROOT / f"data/financials/{table}/part.parquet"
        for table in ("balance_sheet", "cash_flow", "income", "metrics")
    )
    files.extend(
        ROOT / p
        for p in (
            "backend/app/data_quality/kline_partitions.py",
            "backend/app/strategy/research/factor_rank_research.py",
            "backend/tests/test_research_r708_margin_flow.py",
        )
    )
    hashes = {
        **current_inputs(loaded),
        "r708_plan_sha256": runtime.sha256(ROOT / PLAN),
        **{p.relative_to(ROOT).as_posix(): runtime.sha256(p) for p in files + snapshot_paths()},
    }
    sources = {
        name: runtime.verify_sidecar(PREREG.parent / f"{name}_result.json") for name in SOURCES
    }
    configs = [config_digest(loaded, row) for row in run_rows()]
    params = dict(
        plan=PLAN,
        portfolio_binding_required=True,
        source_results=sources,
        control_variant=CONTROL,
        control_rule="R657A static fallback: all 13 core ranks, EP off, cash-quality residual 0.25",
        candidate_binding={
            **engine.candidate_spec(),
            "formula": FORMULA,
            "pit_status": "reconstruction_proxy",
        },
        windows=runtime.ALL_WINDOWS,
        run_budget={"new": 24, "reuse": 0, "runs": run_rows()},
        execution_config_sha256=configs,
        score_diagnostics=loaded["score_diagnostics"],
        score_fingerprint=runtime.canonical_sha256(loaded["score_binding"]),
        prepared_matrix_binding=dict(
            windows=loaded["prepared_matrix"], score_binding=loaded["score_binding"]
        ),
        runtime_code_binding=loaded["current_runtime_binding"],
        selection_protocol=selection_protocol(),
        bootstrap=dict(
            block_size=20, paths=2000, seed_base=68600, windows=list(runtime.OUTER_WINDOWS)
        ),
        standard_validation=adapter.VALIDATION,
    )
    return engine.ResearchPreregistration.model_validate(
        dict(
            research_id=RESEARCH_ID,
            research_type=RESEARCH_TYPE,
            study_scope="research_only",
            runner=RUNNER,
            runner_sha256=runtime.sha256(ROOT / RUNNER),
            input_hashes=hashes,
            question="月末单日融资买入占比低的股票能否提高静态回退组合的成本后收益？",
            hypothesis="集中杠杆买盘可能透支需求并增加未来卖压。低向 0.05 提高三折平均年化超额和复合收益。",
            data_source="project",
            parameters=params,
            sample=dict(
                fixed_symbols=283,
                survivorship_bias=True,
                historical_pit_claim=False,
                cutoff=str(CUTOFF),
            ),
            execution=dict(
                matching="open_t+1", cost_multiplier=2, leverage="none", max_exposure_pct=1.0
            ),
            gates=dict(
                known_limits=LIMITS,
                selection=selection_protocol(),
                formal_chain=dict(new_runs=24, reuse=0),
            ),
            falsification_checks=[
                "训练两项增量未同时严格为正则不入选。",
                "入选后验证年化超额及增量均为正才作历史确认。",
            ],
            output_policy=runtime.output_policy(),
            created_at=datetime.now().astimezone(),
        )
    ).model_dump(mode="json")


def report(metrics):
    point = metrics["selection"]["points"][0]
    continuous = metrics["train_comparison"]["continuous"]
    validation = metrics["validation_confirmation"]
    decision = (
        "未入选，验证仅作诊断"
        if validation["not_run_as_confirmation"]
        else (
            "训练入选，历史验证确认"
            if validation["validation_confirmed"]
            else "训练入选，历史验证未确认"
        )
    )
    lines = [
        "# R708 月末单日融资买入占比",
        "",
        FORMULA,
        "",
        decision + "。",
        f"训练三折年化超额差均值 {point['mean_incremental_excess_annual']:+.4%}，复合收益差 {point['compounded_incremental_return']:+.4%}。连续训练年化超额差 {continuous['annual_excess_delta']:+.4%}。",
        "每折重置初始资金并于期末结算。连续训练保留跨年持仓，仅作解释。同期超额从首个实际净值日之后计算。",
        "",
        "| 组合 | 窗口 | 成本 | 年化 | 年化超额 | 最大回撤 | Sharpe | 胜率 | 平均盈亏比 | 利润因子 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in metrics["runs"]:
        risk = row["profile"]
        label = "基准" if row["variant"] == CONTROL else "加融资流量"
        cells = [label, row["window"], row["cost"]]
        for field in (
            "annualized_return",
            "annualized_excess",
            "max_drawdown",
            "sharpe",
            "win_rate",
            "avg_win_loss_ratio",
            "profit_factor",
        ):
            fmt = ".2f" if field in ("sharpe", "avg_win_loss_ratio", "profit_factor") else ".2%"
            cells.append(format(risk[field], fmt) if risk[field] is not None else "unknown")
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join([*lines, "", *["- " + s for s in LIMITS], ""]) + "\n"


def study(loaded, plan, digest):
    benchmark = runtime.base._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    runs, public = {}, []
    for row in run_rows():
        arm, prepared = execution(loaded, row)
        run = arm._formal_run(loaded, row, prepared)
        profile = aligned_profile(run, loaded["hs300"])
        run["metrics"] = {
            "excess_hs300_annual": profile["annualized_excess"],
            "excess_sharpe": profile["excess_sharpe"],
        }
        run["stats"].update(
            total_return=profile["total_return"],
            annual_return=profile["annualized_return"],
            max_drawdown=profile["max_drawdown"],
        )
        runs["|".join(row[k] for k in ("variant", "window", "cost"))] = run
        public.append(
            {
                **row,
                **{
                    k: run[k]
                    for k in ("run_id", "manifest_path", "manifest_sha256", "formal_evidence")
                },
                "profile": profile,
                "curve_sha256": runtime.canonical_sha256(run["curve"]),
            }
        )
    if any(len({r[k] for r in public}) != 24 for k in ("manifest_sha256", "run_id")):
        raise ValueError("R708 incomplete run grid")
    point = engine.aggregate_fold_point(runs)
    selection = adapter.select_candidate_increment(point)
    validation = engine.validation_confirmation(selection, runs)
    receipt, attachments = adapter._analysis(runs, selection)
    train = engine._window_rows(loaded["panel"], *runtime.OUTER_WINDOWS["train"])
    metrics = dict(
        design=plan["parameters"],
        runs=public,
        selection=selection,
        validation_confirmation=validation,
        standard_validation=receipt,
        # R690's comparison helper looks up its own control and candidate names.
        train_comparison=history._train_comparison(
            {
                f"{key}|train|2x": runs[f"{variant}|train|2x"]
                for key, variant in zip(history.engine.VARIANTS, engine.VARIANTS, strict=True)
            },
            point,
        ),
        train_daily_rank_correlations={
            col: adapter._daily_correlation(train, engine.RAW_RANK_FIELD, col)
            for col in (CONTROL, "core_score", "_r657_rank_cash_quality_residual")
        },
    )
    gates = dict(
        new_formal_run_count=24,
        reused_manifest_count=0,
        selected_variant=selection["selected_variant"],
        active_version=None,
        validation_status=validation["status"],
        validation_confirmed=validation["validation_confirmed"],
        not_run_as_confirmation=validation["not_run_as_confirmation"],
    )
    result = engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=plan["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results=gates,
        source_result_hashes=list(plan["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=["单日融资流量无法识别投资动机。不得按结果反选方向、阈值或权重。"],
        output_policy=runtime.output_policy(),
    )
    return engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG,
        result=result,
        markdown=report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("binding-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    if args.run or args.preflight:
        digest, raw = timing.prior._read_verified_sidecar(PREREG)
        frozen = json.loads(raw)
        if args.run and any(
            PREREG.with_name(PREFIX + suffix).exists()
            for suffix in ("_result.json", "_attempt.json")
        ):
            raise FileExistsError("R708 has a result or attempt")
    loaded = prepare()
    plan = design(loaded)
    if args.run or args.preflight:
        if {**plan, "created_at": frozen["created_at"]} != frozen:
            raise ValueError("R708 binding drift")
        if args.run:
            try:
                publication = study(loaded, frozen, digest)
            except Exception as exc:
                if not PREREG.with_name(PREFIX + "_result.json").exists():
                    attempt = dict(
                        research_id=RESEARCH_ID,
                        status="attempt_1_failed_before_result_publication",
                        error=str(exc),
                        runner_sha256=frozen["runner_sha256"],
                        preregistration_sha256=digest,
                        impact={"result_published": False},
                    )
                    engine._write_immutable(
                        PREREG.with_name(PREFIX + "_attempt.json"), json.dumps(attempt).encode()
                    )
                raise
            print(publication.ledger_record_id, publication.result_sha256)
            return
    if args.freeze_preregistration:
        engine._write_immutable(
            PREREG,
            (
                json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
                + "\n"
            ).encode(),
        )
    print(RESEARCH_ID, plan["parameters"]["score_fingerprint"], len(run_rows()))


if __name__ == "__main__":
    main()
