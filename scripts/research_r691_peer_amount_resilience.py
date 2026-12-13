#!/usr/bin/env python3
"""R691: test a single leave-one-out peer amount contraction slope on K7."""

import importlib.util
import json
from datetime import datetime
from pathlib import Path

import polars as pl
from pydantic_core import to_jsonable_python

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R691"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r691_peer_amount_resilience.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r691_peer_amount_resilience_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r691-peer-amount-plan.md"
PREFIX = "r691_peer_amount_resilience"
CANDIDATE_VARIANT = "peer_amount_resilience_high_raw_w0p05"
SOURCES = (
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r676_vol_price_corr_residual_v5",
    "r677a_turnover_z",
    "r682_log_amount",
    "r690_peer_accrual_improvement",
)
HYPOTHESIS = "行业成交需求收缩时，成交额敏感度较低的个股可能更有韧性。加入 K7 后两项训练增量均为正。"
LIMITS = [
    "固定当前 283 只，历史截至 2026-11-05，存在幸存者、样本重复选择和行业及基础财务重建偏差。",
    "市场日历按股票池可见日期并集。2026-10-15 股票池没有行情，ETF 有记录，该日不占本窗口。",
    "成交额不能识别买卖方向。低敏感度可能反映个股事件或波动特征。",
    "仅本地历史诊断，不采集、同步、定时运行、激活或生成订单和纸面目标。",
]


def _private_round():
    # Isolate the existing CLI, preflight and evidence helpers from concurrent imports.
    spec = importlib.util.spec_from_file_location(
        "_r691_round", ROOT / "scripts/research_r690_peer_accrual_improvement.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
    module.RESULT_PATH = module.RESEARCH_DIR / f"{PREFIX}_result.json"
    module.MARKDOWN_PATH = module.RESULT_PATH.with_suffix(".md")
    module.ATTEMPT_PATH = module.RESEARCH_DIR / f"{PREFIX}_attempt.json"
    module.round_adapter = module._private_adapter()
    module.engine = module.round_adapter.engine
    module.engine.FACTOR_ID = "r691_raw"
    return module


base = _private_round()
adapter, engine, runtime = base.round_adapter, base.engine, base.runtime


def selection_protocol():
    return {**base.selection_protocol(), "version": "r691_peer_amount_return_first_v1"}


adapter.selection_protocol = engine.selection_protocol = selection_protocol


def r691_feature_panel(candidate_panel: pl.DataFrame) -> pl.DataFrame:
    """Negative slope of own log amount changes on contracting leave-one-out peers."""
    source = candidate_panel.select(
        "date",
        "symbol",
        pl.col("industry_l1").cast(pl.String).str.strip_chars().alias("industry"),
        pl.col("amount").cast(pl.Float64),
        pl.lit(True).alias("observed"),
    )
    # A missing quote consumes a market date and also invalidates the next change.
    daily = (
        source.select("symbol")
        .unique()
        .join(source.select("date").unique(), how="cross")
        .join(source, on=["symbol", "date"], how="left", validate="1:1")
        .sort("symbol", "date")
    )
    amount, sector = pl.col("amount"), pl.col("industry")
    prev = amount.shift().over("symbol")
    eligible = (
        (sector != "")
        & (sector == sector.shift().over("symbol"))
        & amount.is_finite()
        & (amount > 0)
        & prev.is_finite()
        & (prev > 0)
    ).fill_null(False)
    daily = daily.with_columns(
        pl.when(eligible).then(amount).alias("a"),
        pl.when(eligible).then(prev).alias("b"),
    )
    # Fixed symbol order for both sums. Prefix and suffix exclude self without subtraction.
    group = ["date", "industry"]
    a, b = pl.col("a"), pl.col("b")
    daily = daily.with_columns(
        (a.count().over(group).cast(pl.Int32) - a.is_not_null().cast(pl.Int32)).alias(
            "_r691_peers"
        ),
        *[
            (
                v.fill_null(0).cum_sum().shift(1, fill_value=0)
                + v.fill_null(0).cum_sum(reverse=True).shift(-1, fill_value=0)
            )
            .over(group)
            .alias(name)
            for v, name in [(a, "peers_now"), (b, "peers_prev")]
        ],
    )
    now, before = pl.col("peers_now"), pl.col("peers_prev")
    x, y = (a / b).log(), (now / before).log()
    pair = ((pl.col("_r691_peers") >= 4) & x.is_finite() & y.is_finite()).fill_null(
        False
    )
    down = pair & (y < 0)
    daily = daily.with_columns(
        pl.when(pair).then(a / (a + now)).alias("_r691_share"),
        pair.cast(pl.Int32)
        .rolling_sum(60, min_samples=1)
        .over("symbol")
        .alias("_r691_pairs"),
        down.cast(pl.Int32)
        .rolling_sum(60, min_samples=1)
        .over("symbol")
        .alias("_r691_contractions"),
        pl.when(down).then(x).alias("x"),
        pl.when(down).then(y).alias("y"),
    )
    var = pl.col("y").rolling_var(60, min_samples=15).over("symbol")
    cov = pl.rolling_cov("x", "y", window_size=60, min_samples=15).over("symbol")
    # Explicit range rejects round-off after an old distinct value rolls out.
    distinct = (
        pl.col("y").rolling_max(60, min_samples=15)
        > pl.col("y").rolling_min(60, min_samples=15)
    ).over("symbol")
    slope = -cov / var
    return (
        daily.with_columns(
            pl.when(
                pl.col("_r691_share").is_not_null()
                & (pl.col("_r691_pairs") >= 45)
                & distinct
                & (var > 0)
                & slope.is_finite()
            )
            .then(slope)
            .alias("r691_raw")
        )
        .filter("observed")
        .select(
            "date",
            "symbol",
            "r691_raw",
            "_r691_peers",
            "_r691_pairs",
            "_r691_contractions",
            "_r691_share",
        )
        .sort("date", "symbol")
    )


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    quotes = loaded["candidate_panel"]
    features = r691_feature_panel(quotes)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R691 missing candidate window or incomplete score")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"]).join(
        quotes.select("date", "symbol", "amount", "turnover_rate"),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    peers = {
        "K7": runtime.SCORE_FIELD,
        "静态份额": "_r691_share",
        "成交额": "amount",
        "换手率": "turnover_rate",
        "低特质波动": "_r635_core_rank_ext_alt_hs300_idio_vol_60d_low",
    }
    diag["train_valid_medians"] = (
        train.filter(pl.col("r691_raw").is_not_null())
        .select(pl.col("_r691_peers", "_r691_pairs", "_r691_contractions").median())
        .row(0, named=True)
    )
    return {
        **loaded,
        "panel": scored,
        "prepared_by_window": prepared,
        "prepared_matrix": matrix,
        "score_binding": binding,
        "score_fingerprint": runtime.canonical_sha256(binding),
        "score_diagnostics": diag,
        "train_daily_rank_correlations": {
            key: adapter._daily_correlation(train, "r691_raw", field)
            for key, field in peers.items()
        },
    }


def _preregistration_payload(loaded=None):
    loaded = loaded or _load_candidate_prepared()
    original = runtime._preregistration_payload(ROOT)
    if (
        loaded["current_runtime_binding"]
        != original["parameters"]["runtime_code_binding"]
    ):
        raise RuntimeError("R691 runtime drift")
    sources = {
        key: runtime.verify_sidecar(base.RESEARCH_DIR / f"{key}_result.json")
        for key in SOURCES
    }
    helpers = original["parameters"]["bound_research_helpers"]
    for module in (base, adapter, engine, engine.recovery, adapter.scoring):
        path = Path(module.__file__)
        helpers[path.relative_to(ROOT).as_posix()] = {
            "owner_research_id": RESEARCH_ID,
            "role": "K7 control, scoring, execution and evidence",
            "sha256": runtime.sha256(path),
        }
    plan = engine.run_plan()
    spec = {
        **engine.candidate_spec(),
        "formula": "-cov(x,y | y < 0) / var(y | y < 0)",
        "x": "log amount change",
        "y": "log change of matched peer total excluding self",
        "calendar": "fixed pool date union",
        "current_pair_required": True,
        "market_days": 60,
        "min_pairs": 45,
        "min_peers": 4,
        "min_contractions": 15,
        "cross_section_min": 30,
        "pit_status": "reconstruction_proxy",
        "direction_source": "economic hypothesis without IC selection",
    }
    parameters = {
        **{
            k: loaded[k]
            for k in (
                "score_fingerprint",
                "score_diagnostics",
                "train_daily_rank_correlations",
            )
        },
        "plan": PLAN,
        "source_results": sources,
        "bound_research_helpers": helpers,
        "candidate_binding": spec,
        "control_variant": engine.CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "portfolio_binding_required": True,
        "runtime_code_binding": loaded["current_runtime_binding"],
        "prepared_matrix_binding": {
            "windows": loaded["prepared_matrix"],
            "score_binding": loaded["score_binding"],
        },
        "prepared_signatures": {
            key: runtime.canonical_sha256(to_jsonable_python(row["prepared_signature"]))
            for key, row in engine.prepare_candidate_bindings(loaded).items()
        },
        "control_manifest_reuse": [
            {k: row[k] for k in ("key", "run_id", "manifest_sha256", "manifest_path")}
            for row in engine.control_records(ROOT)
        ],
        "run_plan": plan,
        "run_budget": plan["counts"],
        "selection_protocol": selection_protocol(),
        "execution": {
            **runtime.FROZEN_EXECUTION,
            "position_sizing": "equal",
            "hs300": False,
        },
        "standard_validation": adapter.VALIDATION,
        "bootstrap": {
            "block_size": 20,
            "paths": 2000,
            "seed_base": 68600,
            "windows": list(runtime.OUTER_WINDOWS),
        },
        "data_policy": {
            "fixed_symbols": 283,
            "cutoff": str(engine.shared.CUTOFF),
            "local_only": True,
            "network": False,
            "schedule": False,
        },
    }
    hashes = {
        **original["input_hashes"],
        **sources,
        "r691_runner_sha256": runtime.sha256(ROOT / RUNNER),
        "r691_test_sha256": runtime.sha256(
            ROOT / "backend/tests" / ("test_" + Path(RUNNER).name)
        ),
        "r691_plan_sha256": runtime.sha256(ROOT / PLAN),
    }
    return engine.ResearchPreregistration.model_validate(
        {
            **original,
            "research_id": RESEARCH_ID,
            "runner": RUNNER,
            "research_type": RESEARCH_TYPE,
            "runner_sha256": hashes["r691_runner_sha256"],
            "question": "同行收缩日的低成交额敏感度能否增加 K7 的成本后收益？",
            "hypothesis": HYPOTHESIS,
            "input_hashes": hashes,
            "parameters": parameters,
            "gates": {
                "known_limits": LIMITS,
                "selection": selection_protocol(),
                "formal_chain": {
                    **original["gates"]["formal_chain"],
                    "new_runs": 12,
                    "reuse": 12,
                },
            },
            "falsification_checks": [
                "训练三折平均年化超额差和复合收益差须为正。",
                "仅入选后验证绝对及增量超额双正才确认。",
                "控制曲线、评分、执行或证据不一致则停止。",
            ],
            "created_at": datetime.now().astimezone(),
        }
    ).model_dump(mode="json")


def _report(metrics):
    design = metrics["design"]
    validation = metrics["validation_confirmation"]
    verdict = (
        "训练未入选。验证仅作诊断。"
        if validation["not_run_as_confirmation"]
        else (
            "训练入选，验证确认。"
            if validation["validation_confirmed"]
            else "训练入选，验证未确认。"
        )
    )
    lines = [
        "# R691 同行成交额收缩时的交易韧性",
        "",
        verdict,
        "",
        "预注册假设为「" + HYPOTHESIS + "」",
        "在过去 60 个市场日的同行收缩日取成交额变化回归斜率的负值。高向原始排名以 0.05 加入 K7，缺失时保留原分数。",
        "",
        "## 训练增量（2x，候选减 K7，百分点）",
        "",
        "独立折从现金开始并在期末结算。连续训练保留跨年持仓，仅披露。",
        "",
        "| 口径 | 年化超额差 | 累计收益差 |",
        "|---|---:|---:|",
    ]
    for key, label in [("folds", "分折均值与复合收益"), ("continuous", "连续训练")]:
        delta = metrics["train_comparison"][key]
        lines.append(
            f"| {label} | {100 * delta['annual_excess_delta']:+.4f} | {100 * delta['total_return_delta']:+.4f} |"
        )
    diag = design["score_diagnostics"]
    med = diag["train_valid_medians"]
    lines += [
        "",
        "## 训练期可计算性与日均秩相关",
        "",
        f"训练覆盖 {diag['windows']['train']['candidate_coverage']:.2%}，全期覆盖 {diag['windows']['full']['candidate_coverage']:.2%}。训练有效样本的同行数、有效配对日、收缩日中位数依次为 {med['_r691_peers']:g}、{med['_r691_pairs']:g}、{med['_r691_contractions']:g}。",
        "",
    ]
    for label, row in design["train_daily_rank_correlations"].items():
        value = "unknown" if row["mean"] is None else f"{row['mean']:.4f}"
        lines.append(f"- {label} {value}，共 {row['n_dates']} 日")
    lines += [
        "",
        "## 成本与风险",
        "",
        "| 窗口 | 成本 | 组合 | 年化收益 | 年化超额 | 最大回撤 | Sharpe | 平均盈亏比 | Profit factor |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    fields = (
        "annualized_return",
        "annualized_excess",
        "max_drawdown",
        "sharpe",
        "avg_win_loss_ratio",
        "profit_factor",
    )
    for section in ("fold_profiles", "profiles"):
        for variant, windows in metrics["risk_return"][section].items():
            for window, costs in windows.items():
                for cost, row in costs.items():
                    values = [
                        window,
                        cost,
                        "K7" if variant == engine.CONTROL_VARIANT else "K7 + R691",
                    ]
                    for i, k in enumerate(fields):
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
        raise FileExistsError("R691 has a result or attempt")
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
            label=f"r691_{row['window']}_{row['cost']}",
            source="R691 candidate formal peer_amount_resilience high raw 0.05",
        )
        runs[key] = run
    if any(
        len({r[key] for r in runs.values()}) != 24
        for key in ("run_id", "manifest_sha256")
    ):
        raise RuntimeError("Incomplete R691 manifest grid")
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
            f"R691 train selected={selection['selection_eligible']}, validation={validation['status']}. No same-axis follow-up grid."
        ],
        output_policy=runtime.output_policy(),
    )
    published = engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=base.PREREG_PATH,
        result=result,
        markdown=_report(metrics),
        operation="r691_peer_amount_resilience_published",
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
