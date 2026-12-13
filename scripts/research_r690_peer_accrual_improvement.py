#!/usr/bin/env python3
"""R690: one fixed peer valuation × quarterly accrual improvement tilt on K7."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import datetime
from pathlib import Path

import polars as pl
from pydantic_core import to_jsonable_python

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

from app.backtest.fundamentals import (  # noqa: E402
    _latest_effective_snapshot,
    attach_fundamental_factors,
    load_fundamental_snapshot,
)

RESEARCH_ID = "R690"
RESEARCH_TYPE = "diagnostic_simulation"
RUNNER = "scripts/research_r690_peer_accrual_improvement.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r690_peer_accrual_improvement_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r690-peer-accrual-plan.md"
PREFIX = "r690_peer_accrual_improvement"
PREREG_PATH = ROOT / RESEARCH_PREREGISTRATION
RESEARCH_DIR = PREREG_PATH.parent
RESULT_PATH = RESEARCH_DIR / f"{PREFIX}_result.json"
MARKDOWN_PATH = RESULT_PATH.with_suffix(".md")
ATTEMPT_PATH = RESEARCH_DIR / f"{PREFIX}_attempt.json"
CANDIDATE_VARIANT = "peer_accrual_improvement_high_raw_w0p05"
SOURCES = (
    "r565_industry_relative_fundamentals",
    "r661a_full_library_incremental_screen",
    "r673a_runtime_score_weight_recovery",
    "r683_accrual",
    "r684_ocf_ni",
    "r688_trade_attribution",
)
HYPOTHESIS = "同行中估值较低且相邻季度应计下降的公司可能被低估。固定高向原始交互项以 0.05 加入 K7 后，两项训练增量均为正。"
LIMITS = [
    "固定当前 283 只，历史截至 2026-11-05。存在幸存者偏差和事后研究选择，不能推断独立样本外表现。",
    "财务快照使用项目公告日及法定期限回退规则。修订和行业回填可能影响历史，属于 reconstruction_proxy。",
    "整季缺报时沿用最近已披露的连续两季，直至新报告可见。届时若两期不连续，改善值为空。",
    "只评估组合增量，无法识别单个成分的因果贡献。R683 训练入选、验证未确认。",
    "不联网采集、同步或定时运行，无杠杆、订单、纸面目标或激活。",
]


def selection_protocol():
    return {
        **round_adapter.scoring.selection_protocol(),
        "version": "r690_peer_accrual_return_first_v1",
        "validation_policy": "selected_absolute_excess_and_increment_positive",
        "continuous_train": "disclosure_only",
    }


def _private_adapter():
    # R686 owns a private instance of the R675 raw scorer and evidence helpers.
    spec = importlib.util.spec_from_file_location(
        "_r690_adapter", ROOT / "scripts/research_r686_distance_to_high_60d_residual.py"
    )
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)
    for module in (adapter, adapter.engine):
        module.RESEARCH_ID = RESEARCH_ID
        module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
        module.VARIANTS = (module.CONTROL_VARIANT, CANDIDATE_VARIANT)
        module.selection_protocol = selection_protocol
    adapter.PREFIX = PREFIX
    adapter.engine.FACTOR_ID = "r690_raw"
    adapter.engine.FACTOR_DIRECTION = "high"
    adapter.engine.FACTOR_MODE = "raw"
    adapter.engine.SCORE_FIELD = f"{PREFIX}_score"
    adapter.engine.RAW_RANK_FIELD = f"_{PREFIX}_high_rank"
    return adapter


round_adapter = _private_adapter()
engine = round_adapter.engine
runtime = round_adapter.runtime
CONTROL_VARIANT = engine.CONTROL_VARIANT


def _r690_reports(snapshot: pl.DataFrame) -> pl.DataFrame:
    # Pair by accounting period before deduplicating FY and Q1 released together.
    period = pl.col("period_end")
    quarter = period.dt.year() * 4 + period.dt.quarter()
    accrual = pl.col("accrual")
    lag = accrual.shift(1).over("symbol")
    change = lag - accrual
    pairs = snapshot.sort("symbol", "period_end").with_columns(
        pl.col("_announce_accrual").shift(1).over("symbol").alias("_lag_date"),
        pl.when(accrual.is_finite()).then(accrual).alias("_r690_accrual"),
        pl.when((quarter.diff().over("symbol") == 1) & change.is_finite())
        .then(change)
        .alias("_change"),
    )
    # Keep invalid latest pairs so the as-of join cannot carry an older valid pair.
    events = _latest_effective_snapshot(
        pairs, "_announce_accrual", ["_lag_date", "_r690_accrual", "_change"]
    )
    return events.filter(period == period.cum_max().over("symbol"))


def r690_feature_panel(
    candidate_panel: pl.DataFrame, snapshot: pl.DataFrame
) -> pl.DataFrame:
    """R630 daily prices with as-of industry and a workbench quarterly snapshot. High is good."""
    prices = candidate_panel.select("date", "symbol", "industry_l1", "raw_close").sort(
        "symbol", "date"
    )
    metrics = (
        snapshot.filter(pl.col("_announce_metrics").is_not_null())
        .sort("symbol", "_announce_metrics", "period_end")
        .filter(pl.col("period_end") == pl.col("period_end").cum_max().over("symbol"))
    )
    daily = attach_fundamental_factors(
        prices, metrics, ["pb_latest", "roe_latest"]
    ).join_asof(
        _r690_reports(snapshot),
        left_on="date",
        right_on="_effective",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    pb, roe = pl.col("pb_latest"), pl.col("roe_latest")
    ep = roe / (100.0 * pb)
    industry = pl.col("industry_l1").str.strip_chars()
    daily = daily.with_columns(
        pl.when((pb > 0) & pb.is_finite() & (roe > 0) & ep.is_finite())
        .then(ep)
        .alias("_r690_ep"),
        # Current date is gated by _effective. A delayed lag must also be public.
        pl.when(pl.col("date") > pl.col("_lag_date"))
        .then(pl.col("_change"))
        .alias("_r690_improvement"),
        industry.alias("industry_l1"),
    )
    group = ["date", "industry_l1"]
    valid = (
        pl.col("industry_l1").is_not_null()
        & (pl.col("industry_l1") != "")
        & pl.col("_r690_ep").is_not_null()
        & pl.col("_r690_improvement").is_not_null()
    )
    daily = daily.with_columns(valid.sum().over(group).alias("_r690_peer_n"))
    n = pl.col("_r690_peer_n")

    def percentile(column):
        rank = pl.when(valid).then(pl.col(column)).rank("average").over(group)
        return pl.when(n >= 5).then((rank - 0.5) / n)

    return (
        daily.select(
            "date",
            "symbol",
            "_r690_ep",
            "_r690_accrual",
            "_r690_improvement",
            "_r690_peer_n",
            percentile("_r690_ep").alias("_r690_p_ep"),
            percentile("_r690_improvement").alias("_r690_p_improvement"),
        )
        .with_columns(
            (pl.col("_r690_p_ep") * (2 * pl.col("_r690_p_improvement") - 1)).alias(
                "r690_raw"
            )
        )
        .sort("date", "symbol")
    )


def _train_correlations(scored):
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"]).with_columns(
        (-pl.col("_r690_accrual")).alias("_low_accrual")
    )
    peers = {
        "improvement": "_r690_improvement",
        "ep": "_r690_ep",
        "low_accrual": "_low_accrual",
        "k7": runtime.SCORE_FIELD,
        "cash_quality_raw": "_r657_rank_cash_quality_raw",
        "cash_quality_residual": "_r657_rank_cash_quality_residual",
    }
    return {
        key: round_adapter._daily_correlation(train, engine.FACTOR_ID, field)
        for key, field in peers.items()
    }


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    snapshot = load_fundamental_snapshot(ROOT / "data")
    if snapshot is None or snapshot.is_empty():
        raise RuntimeError("R690 missing local quarterly financials")
    features = r690_feature_panel(loaded["candidate_panel"], snapshot)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError(
            "R690 missing candidate window or incomplete composite score"
        )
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
    if loaded is None:
        loaded = _load_candidate_prepared()
    base = runtime._preregistration_payload(ROOT)
    if loaded["current_runtime_binding"] != base["parameters"]["runtime_code_binding"]:
        raise RuntimeError("R690 runtime changed during preparation")
    sources = {
        name: runtime.verify_sidecar(RESEARCH_DIR / f"{name}_result.json")
        for name in SOURCES
    }
    files = {
        "runner": RUNNER,
        "test": "backend/tests/test_" + Path(RUNNER).name,
        "plan": PLAN,
        "fundamentals": "backend/app/backtest/fundamentals.py",
        **{
            name: f"data/financials/{name}/part.parquet"
            for name in ("metrics", "balance_sheet", "income", "cash_flow")
        },
    }
    hashes = {
        **base["input_hashes"],
        **sources,
        **{
            f"r690_{k}_sha256": runtime.sha256(ROOT / path) for k, path in files.items()
        },
        "r683_amendment": runtime.verify_sidecar(
            RESEARCH_DIR / "r683_result_label_amendment_2026-12-13.json"
        ),
    }
    helpers = base["parameters"]["bound_research_helpers"]
    for module in (round_adapter, engine, engine.recovery, round_adapter.scoring):
        path = Path(module.__file__)
        helpers[path.relative_to(ROOT).as_posix()] = {
            "owner_research_id": RESEARCH_ID,
            "role": "ranking, execution, charts or control replay",
            "sha256": runtime.sha256(path),
        }
    prepared = engine.prepare_candidate_bindings(loaded)
    plan = engine.run_plan()
    parameters = {
        **{
            key: loaded[key]
            for key in (
                "score_fingerprint",
                "score_diagnostics",
                "train_daily_rank_correlations",
            )
        },
        "plan": PLAN,
        "source_results": sources,
        "bound_research_helpers": helpers,
        "candidate_binding": {
            **engine.candidate_spec(),
            "formula": "P(roe_latest / (100 * pb_latest)) * (2 * P(accrual[q-1] - accrual[q]) - 1)",
            "peer_rank": "(average_rank - 0.5) / n by date and industry_l1, shared positive ROE/PB and finite improvement sample, n >= 5",
            "cross_section_min": 30,
            "pit_status": "reconstruction_proxy",
            "direction_source": "economic hypothesis, no IC selection",
        },
        "control_variant": CONTROL_VARIANT,
        "candidate_variant": CANDIDATE_VARIANT,
        "portfolio_binding_required": True,
        "runtime_code_binding": loaded["current_runtime_binding"],
        "prepared_matrix_binding": {
            "windows": loaded["prepared_matrix"],
            "score_binding": loaded["score_binding"],
        },
        "prepared_signatures": {
            k: runtime.canonical_sha256(to_jsonable_python(v["prepared_signature"]))
            for k, v in prepared.items()
        },
        "control_manifest_reuse": [
            {k: r[k] for k in ("key", "run_id", "manifest_sha256", "manifest_path")}
            for r in engine.control_records(ROOT)
        ],
        "run_plan": plan,
        "run_budget": plan["counts"],
        "execution": {
            **runtime.FROZEN_EXECUTION,
            "position_sizing": "equal",
            "hs300": False,
        },
        "selection_protocol": selection_protocol(),
        "standard_validation": round_adapter.VALIDATION,
        "bootstrap": {
            "block_size": 20,
            "paths": 2000,
            "seed_base": 68600,
            "windows": list(runtime.OUTER_WINDOWS),
        },
        "data_policy": {
            "fixed_symbols": 283,
            "cutoff": str(engine.shared.CUTOFF),
            "network": False,
            "schedule": False,
            "local_only": True,
        },
    }
    return engine.ResearchPreregistration.model_validate(
        {
            **base,
            "research_id": RESEARCH_ID,
            "research_type": RESEARCH_TYPE,
            "runner": RUNNER,
            "runner_sha256": hashes["r690_runner_sha256"],
            "question": "同行估值加权的相邻季度应计改善能否提高 K7 成本后训练收益？",
            "hypothesis": HYPOTHESIS,
            "input_hashes": hashes,
            "parameters": parameters,
            "gates": {
                "known_limits": LIMITS,
                "selection": selection_protocol(),
                "formal_chain": {
                    **base["gates"]["formal_chain"],
                    "new_runs": 12,
                    "reuse": 12,
                },
            },
            "falsification_checks": [
                "训练三折平均增量年化超额与复合收益差须同时为正。",
                "验证绝对及增量超额均须为正才确认，连续训练和近期仅披露。",
                "控制曲线、矩阵签名、执行或证据不匹配时停止。",
            ],
            "created_at": datetime.now().astimezone(),
        }
    ).model_dump(mode="json")


def preflight(loaded=None):
    digest = runtime.verify_sidecar(PREREG_PATH)
    frozen = json.loads(PREREG_PATH.read_bytes())
    current = _preregistration_payload(loaded)
    current["created_at"] = frozen["created_at"]
    if current != frozen:
        raise RuntimeError(
            f"R690 binding drift: {[k for k in current if current[k] != frozen.get(k)]}"
        )
    return {
        "status": "pass",
        "preregistration_sha256": digest,
        "counts": engine.run_plan()["counts"],
    }


def _train_comparison(runs, point):
    control, candidate = [runs[f"{v}|train|2x"] for v in engine.VARIANTS]
    return {
        "folds": {
            "annual_excess_delta": point["mean_incremental_excess_annual"],
            "total_return_delta": point["compounded_incremental_return"],
            "selection": True,
        },
        "continuous": {
            "annual_excess_delta": candidate["metrics"]["excess_hs300_annual"]
            - control["metrics"]["excess_hs300_annual"],
            "total_return_delta": candidate["stats"]["total_return"]
            - control["stats"]["total_return"],
            "selection": False,
        },
    }


def _report(metrics):
    design = metrics["design"]
    validation = metrics["validation_confirmation"]
    if validation["not_run_as_confirmation"]:
        verdict = "训练未入选。验证数据仅作诊断，未用于确认或重选。"
    else:
        outcome = "验证确认" if validation["validation_confirmed"] else "验证未确认"
        verdict = (
            f"训练入选，{outcome}。验证年化超额 {validation['selected_validation_excess']:.4%}，"
            f"相对 K7 增量 {validation['selected_minus_control'] * 100:+.4f} 个百分点。"
        )
    lines = [
        "# R690 同行估值与相邻季度应计改善",
        "",
        verdict,
        "",
        "## 训练增量（2x，候选减 K7）",
        "",
        "每折从现金开始并在期末结算。连续训练允许跨年持仓。仅三折均值和复合收益差同时为正才入选。",
        "",
        "| 口径 | 年化超额差（百分点） | 累计收益差（百分点） |",
        "|---|---:|---:|",
    ]
    for key, label in [
        ("folds", "分折训练（平均年化超额、复合收益）"),
        ("continuous", "连续训练（仅披露）"),
    ]:
        row = metrics["train_comparison"][key]
        lines.append(
            f"| {label} | {100 * row['annual_excess_delta']:+.4f} | {100 * row['total_return_delta']:+.4f} |"
        )
    lines.extend(
        [
            "",
            "## 候选定义与覆盖",
            "",
            "预注册假设为「" + HYPOTHESIS + "」",
            "用同行 EP 分位乘以居中的应计改善分位，取每日高向原始排名。方向源于经济假设，未用 IC 选择。缺失时保留 K7 原分数。",
            "候选有效行占比为"
            + "、".join(
                f"{w} {row['candidate_coverage']:.2%}"
                for w, row in design["score_diagnostics"]["windows"].items()
            )
            + "。",
            "",
            "训练期每日横截面 Spearman 相关的均值如下。与改善高度相关时，组合差异可能主要来自改善本身。",
            "",
            "| 对照项 | 相关均值 | 有效交易日 |",
            "|---|---:|---:|",
        ]
    )
    labels = {
        "improvement": "应计改善",
        "ep": "EP",
        "low_accrual": "低应计",
        "k7": "K7",
        "cash_quality_raw": "现金质量原始排名",
        "cash_quality_residual": "现金质量残差排名",
    }
    for key, row in design["train_daily_rank_correlations"].items():
        value = "unknown" if row["mean"] is None else f"{row['mean']:.4f}"
        lines.append(f"| {labels[key]} | {value} | {row['n_dates']} |")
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
                        "K7" if variant == CONTROL_VARIANT else "K7 + R690",
                    ]
                    for key in (
                        "annualized_return",
                        "annualized_excess",
                        "max_drawdown",
                        "sharpe",
                        "avg_win_loss_ratio",
                        "profit_factor",
                    ):
                        value = runtime._number(row.get(key))
                        values.append(
                            "unknown"
                            if value is None
                            else format(value, ".4%" if len(values) < 6 else ".4f")
                        )
                    lines.append("| " + " | ".join(values) + " |")
    return "\n".join(
        [*lines, "", "## 限制", "", *["- " + limit for limit in LIMITS], ""]
    )


def _replay_controls(loaded, recorded):
    reference = {
        (r["window"], r["cost"]): r for r in recorded if r["variant"] == CONTROL_VARIANT
    }
    runs = {}
    for record in engine.control_records(ROOT):
        replay = engine.recovery._replay_one(loaded, record)
        original = reference[record["window"], record["cost"]]
        if (
            replay["metrics"]["comparison"]["curve_sha256"]
            != original["metrics"]["comparison"]["curve_sha256"]
        ):
            raise RuntimeError("R673A control curve differs")
        runs[record["key"]] = replay
    return runs


def _run():
    if any(p.exists() for p in (RESULT_PATH, MARKDOWN_PATH, ATTEMPT_PATH)):
        raise FileExistsError("R690 has a result or attempt")
    loaded = _load_candidate_prepared()
    checked = preflight(loaded)
    design = json.loads(PREREG_PATH.read_bytes())["parameters"]
    benchmark = engine.shared._r644()._r554()
    loaded.update(
        hs300=benchmark._load_hs300_returns(loaded["service"]),
        equal_weight=benchmark._load_equal_weight_returns(loaded["candidate_panel"]),
    )
    recorded = json.loads(engine.recovery.RESULT_PATH.read_bytes())["metrics"]["runs"]
    runs = _replay_controls(loaded, recorded)
    prepared = engine.prepare_candidate_bindings(loaded)
    for row in engine.run_plan()["new_runs"]:
        key = f"{CANDIDATE_VARIANT}|{row['window']}|{row['cost']}"
        run = engine._formal_run(loaded, row, prepared[key])
        run.update(
            label=f"r690_{row['window']}_{row['cost']}",
            source="R690 candidate formal peer_accrual_improvement high raw 0.05",
        )
        runs[key] = run
    if any(
        len({r[key] for r in runs.values()}) != 24
        for key in ("run_id", "manifest_sha256")
    ):
        raise RuntimeError("Incomplete R690 manifest grid")
    selection = round_adapter.select_candidate_increment(
        engine.aggregate_fold_point(runs)
    )
    validation = engine.validation_confirmation(selection, runs)
    selection["validation_confirmation"] = validation
    receipt, attachments = round_adapter._analysis(runs, selection)
    risk = engine.performance_analysis(
        runs, loaded["hs300"], loaded["runtime_fixed"]["industries"]
    )
    metrics = {
        "design": design,
        "runs": [engine._public_run(r) for r in runs.values()],
        "risk_return": risk,
        "selection": selection,
        "train_comparison": _train_comparison(runs, selection["points"][0]),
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
            f"R690 train selected={selection['selection_eligible']}, validation={validation['status']}. No same-axis follow-up grid."
        ],
        output_policy=runtime.output_policy(),
    )
    published = engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=PREREG_PATH,
        result=result,
        markdown=_report(metrics),
        operation="r690_peer_accrual_improvement_published",
        attachments=attachments,
    )
    return {
        "ledger_record_id": published.ledger_record_id,
        "result_sha256": published.result_sha256,
        "gates": gates,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for name in (
        "design-check",
        "binding-check",
        "freeze-preregistration",
        "preflight",
        "run",
    ):
        group.add_argument("--" + name, action="store_true")
    args = parser.parse_args(argv)
    if args.design_check:
        info = {
            "research_id": RESEARCH_ID,
            "candidate": engine.candidate_spec(),
            "counts": engine.run_plan()["counts"],
            "output_policy": runtime.output_policy(),
        }
    elif args.binding_check or args.freeze_preregistration:
        payload = _preregistration_payload()
        if args.freeze_preregistration:
            engine._write_immutable(
                PREREG_PATH,
                (
                    json.dumps(
                        payload,
                        ensure_ascii=False,
                        allow_nan=False,
                        sort_keys=True,
                        indent=2,
                    )
                    + "\n"
                ).encode(),
            )
        info = {
            k: payload["parameters"][k]
            for k in (
                "score_diagnostics",
                "score_fingerprint",
                "train_daily_rank_correlations",
                "run_budget",
            )
        }
    elif args.preflight:
        info = preflight()
    else:
        digest = runtime.verify_sidecar(PREREG_PATH)
        try:
            info = _run()
        except Exception as exc:
            if not RESULT_PATH.exists() and not ATTEMPT_PATH.exists():
                attempt = {
                    "research_id": RESEARCH_ID,
                    "status": "attempt_1_failed_before_result_publication",
                    "error": str(exc),
                    "runner_sha256": runtime.sha256(ROOT / RUNNER),
                    "preregistration_sha256": digest,
                    "impact": {"result_published": False},
                }
                engine._write_immutable(
                    ATTEMPT_PATH,
                    (json.dumps(attempt, ensure_ascii=False, indent=2) + "\n").encode(),
                )
            raise
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
