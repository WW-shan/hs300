#!/usr/bin/env python3
"""R778 tests MA60 bias (low) on the R714 control."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R778"
PREFIX = "r778_ma60_bias"
RUNNER = "scripts/research_r778_ma60_bias.py"
TEST_FILE = "backend/tests/test_research_r778_ma60_bias.py"
PLAN = "docs/research-audits/2026-12-17-r778-ma60-bias-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "ma60_bias"
CANDIDATE = "static13_cq_ma60_bias_low_w0p05"
DIRECTION = "low"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r778_ma60_bias_low_rank"
FORMULA = (
    "ma60_bias = close / MA60 - 1，MA60 为截至信号日收盘的 60 个交易日简单均线；"
    "低向 0.05，缺失保持 null 并保留对照分。"
)
LIMITS = [
    "固定 R630 的 283 只股票；价格来自 R714 冻结复权收盘价，存在幸存者偏差。",
    "ma60_bias 是价格因子，可能受行业和风格暴露影响；与既有趋势/反转因子可能相关，不能声称完全独立。",
    "只测试固定 low 方向、raw 排名、权重 0.05，不做 residual、blend 或状态门控；缺失保持 null，不填零。",
    "失败即关闭 ma60/macd/ema60/momentum 同族扩展，不扩权、不反向、不扩 0.05→0.10 或窗口/持有期网格；仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def ma60_bias_panel(
    prices: pl.DataFrame,
    dates: list[date],
    symbols: list[str],
    *,
    window: int = 60,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if window <= 0:
        raise ValueError("window must be positive")
    frame = (
        prices.filter(pl.col("symbol").is_in(symbols))
        .select("symbol", "date", "close")
        .with_columns(pl.col("close").cast(pl.Float64))
        .sort(["symbol", "date"])
        .with_columns(
            (
                pl.col("close")
                / pl.col("close").rolling_mean(window).over("symbol")
                - 1.0
            ).alias(FACTOR_ID)
        )
        .select("symbol", "date", FACTOR_ID)
    )
    grid = pl.DataFrame(
        {
            "date": [day for day in ordered_dates for _ in symbols],
            "symbol": [symbol for _ in ordered_dates for symbol in symbols],
        },
        schema={"date": pl.Date, "symbol": pl.String},
    )
    frame = grid.join(frame, on=["date", "symbol"], how="left", validate="1:1").sort(
        ["date", "symbol"]
    )
    valid = frame.filter(pl.col(FACTOR_ID).is_not_null())
    per_date = valid.group_by("date").agg(pl.len().alias("n"))
    diagnostics = {
        "signal_rows": frame.height,
        "valid_rows": valid.height,
        "coverage": valid.height / frame.height if frame.height else None,
        "valid_dates": valid["date"].n_unique(),
        "symbols": valid["symbol"].n_unique(),
        "min_cross_section": int(per_date["n"].min()) if per_date.height else None,
        "median_cross_section": float(per_date["n"].median()) if per_date.height else None,
        "window": window,
    }
    return frame, diagnostics


def ma60_bias_panel_from_base(
    dates: list[date], symbols: list[str]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    prices = baseline.base()["candidate_panel"]
    return ma60_bias_panel(prices, dates, symbols)


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r778_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R778 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.RESEARCH_ID = RESEARCH_ID
    module.PREFIX = PREFIX
    module.RUNNER = RUNNER
    module.TEST_FILE = TEST_FILE
    module.PLAN = PLAN
    module.RESEARCH_PREREGISTRATION = RESEARCH_PREREGISTRATION
    module.PREREG = PREREG
    module.CONTROL = CONTROL
    module.FACTOR_ID = FACTOR_ID
    module.CANDIDATE = CANDIDATE
    module.FORMULA = FORMULA
    module.RAW_RANK_FIELD = RAW_RANK_FIELD
    module.LIMITS = LIMITS
    return module


def _module_low(module: Any):
    original = module._module

    def build():
        m = original()
        m.engine.FACTOR_ID = FACTOR_ID
        m.engine.FACTOR_DIRECTION = DIRECTION
        m.engine.RAW_RANK_FIELD = RAW_RANK_FIELD
        m.engine.SCORE_FIELD = CANDIDATE
        m.engine.BASELINE_SCORE_FIELD = CONTROL
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    dates = sorted(panel["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    factor, factor_diag = ma60_bias_panel_from_base(dates, symbols)
    panel = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(factor, on=["date", "symbol"], how="left", validate="1:1")
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r778_base_num"),
        base_den.alias("_r778_base_den"),
        (base_num / base_den * 100.0).alias("_r778_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r778_base_check") - pl.col(CONTROL)).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R778 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(FACTOR_ID, DIRECTION)
        .cast(pl.Float64)
        .alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r778_base_num"),
            denominator=pl.col("_r778_base_den"),
            candidate_rank=pl.col(RAW_RANK_FIELD),
            candidate_weight=WEIGHT,
        ).alias(CANDIDATE)
    )
    score_frame = scored.select("date", "symbol", CONTROL, CANDIDATE).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared, bindings = {}, {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [CANDIDATE])
        prepared[window] = item
        bindings[window] = {
            **loaded["score_binding"][window],
            CANDIDATE: baseline.r630.array_digest(item.market_data.fields[CANDIDATE]),
        }
    loaded["prepared_by_window"], loaded["score_binding"], loaded["panel"] = (
        prepared,
        bindings,
        score_frame,
    )
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window = scored.filter(pl.col("date").is_between(start, end))
    window_coverage = float(
        window.select(pl.col(FACTOR_ID).is_not_null().mean()).item() or 0.0
    )
    diagnostics.update(
        {
            "ma60_bias": {**factor_diag, "window_coverage": window_coverage},
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": window_coverage,
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R778 MA60 乖离低向",
        "",
        FORMULA,
        "",
        f"训练平均年化超额差 {point['mean_incremental_excess_annual']:+.4%}，复合收益差 {point['compounded_incremental_return']:+.4%}。",
        "",
        "|组合|窗口|成本|年化收益|年化超额|最大回撤|Sharpe|Sortino|Calmar|盈亏比|利润因子|胜率|",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for row in metrics["runs"]:
        profile = row["profile"]

        def fmt(key: str, percent: bool = False, profile=profile) -> str:
            value = profile.get(key)
            if value is None:
                return "unknown"
            return f"{value:.2%}" if percent else f"{value:.2f}"

        lines.append(
            f"|{row['variant']}|{row['window']}|{row['cost']}|"
            f"{fmt('annualized_return', True)}|{fmt('annualized_excess', True)}|"
            f"{fmt('max_drawdown', True)}|{fmt('sharpe')}|{fmt('sortino')}|"
            f"{fmt('calmar')}|{fmt('avg_win_loss_ratio')}|"
            f"{fmt('profit_factor')}|{fmt('win_rate', True)}|"
        )
    lines.extend(["", "## 限制", "", *["- " + item for item in LIMITS], ""])
    return "\n".join(lines) + "\n"


def _study(
    module: Any,
    loaded: dict[str, Any],
    diagnostics: dict[str, Any],
    frozen: dict[str, Any],
    digest: str,
) -> Any:
    runs = module.formal_runs(loaded)
    metrics, attachments, _ = module.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=RESEARCH_ID,
        research_type=module.RESEARCH_TYPE,
        runner=RUNNER,
        runner_sha256=frozen["runner_sha256"],
        preregistration_sha256=digest,
        generated_at=datetime.now().astimezone(),
        conclusion="diagnostic_only",
        metrics=metrics,
        gate_results={
            "new_formal_run_count": 24,
            "active_version": None,
            "selected_variant": selection["selected_variant"],
            "validation_confirmed": validation["validation_confirmed"],
        },
        source_result_hashes=list(frozen["parameters"]["source_results"].values()),
        known_limits=LIMITS,
        negative_knowledge=[
            "MA60乖离未提供稳定增量时保留为历史负知识，关闭 ma60/macd/ema60/momentum 同族扩展，不扩权、不反向、不扩网格。"
        ],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=module.PREREG,
        result=result,
        markdown=_report(metrics),
        operation=PREFIX + "_published",
        attachments=attachments,
    )


def preregistration_payload(
    module: Any,
    loaded: dict[str, Any],
    diagnostics: dict[str, Any],
    original_payload: Any,
) -> dict[str, Any]:
    result = original_payload(loaded, diagnostics)
    for key in (
        "r717_runner_sha256",
        "r717_test_sha256",
        "r717_plan_sha256",
        "income_part_sha256",
        "industry_history_sha256",
    ):
        result["input_hashes"].pop(key, None)
    result["input_hashes"].update(
        {
            "r778_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r778_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r778_plan_sha256": baseline.sha256(ROOT / PLAN),
        }
    )
    result["question"] = (
        "收盘价相对 MA60 的负乖离（低向）能否在 R714 当前对照上提高成本后收益或提供可解释的风险补偿？"
    )
    result["hypothesis"] = (
        "若中周期过度反应使价格低于 MA60 后回归，固定 low 0.05 应改善训练三折平均年化超额和复合收益；"
        "若训练增量、validation 确认或 full 成本路径失败，则保留为负知识并关闭 ma60/macd/ema60/momentum 同族扩展。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": WEIGHT,
        "formula": FORMULA,
    }
    result["falsification_checks"] = [
        "训练选择只看 train：f1/f2/f3 平均增量年化超额 > 0 且三折复合增量收益 > 0 才 selection_eligible；缺失或非有限值不转成零或正。",
        "训练入选后只做一次 validation 确认：validation 绝对超额 > 0 且候选减对照 > 0，否则记 train_selected_validation_unconfirmed 并关闭该 variant；不得用 recent/full 回选。",
        "full 2x 与 3x 相对对照年化超额均须 > 0；若 full Calmar < 对照 Calmar 且 full 2x 年化超额 < 2.0%，记 no_risk_compensation 并关闭；年化超额 ≥ 2.0% 时允许作为高收益/高回撤折中保留复核，不因 MDD 单独淘汰。",
        "训练增量任一非正记 train_increment_failed；full 2x/3x 路径失败记 full_path_or_cost_failed。",
        "任一条触发后关闭 ma60/macd/ema60/momentum 同族扩展：不扩 0.05→0.10、不反向、不 residual/blend/state gate、不扩窗口或持有期网格；只有新的经济字段、信息集或新可证伪机制才允许重新预注册。",
        "不因单月亏损、单折落后或 IC 未达标增加机械淘汰条件；不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
    ]
    result["gates"]["known_limits"] = LIMITS
    return result


def _candidate_fields(loaded: dict[str, Any]) -> dict[str, Any]:
    windows: dict[str, Any] = {}
    for window, item in loaded["prepared_by_window"].items():
        fields = item.market_data.fields
        windows[window] = {
            "control_present": CONTROL in fields,
            "candidate_present": CANDIDATE in fields,
            "dates": len(item.market_data.timestamp_labels),
            "symbols": len(item.market_data.symbols),
            "candidate_sha256": loaded["score_binding"][window].get(CANDIDATE),
        }
    return {
        "variant_fields": [CONTROL, CANDIDATE],
        "windows": windows,
        "all_present": all(row["control_present"] and row["candidate_present"] for row in windows.values()),
    }


def _run_main(module: Any, argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    args = parser.parse_args(argv)
    loaded, diagnostics = build_scores()
    if args.design_check:
        print(
            json.dumps(
                {
                    "research_id": RESEARCH_ID,
                    "runs": len(module.run_rows(module._module())),
                    "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
                    "coverage": diagnostics["factor_coverage_full"],
                    "baseline_reconstruction_max_abs_diff": diagnostics[
                        "baseline_reconstruction_max_abs_diff"
                    ],
                    "ma60_bias": diagnostics["ma60_bias"],
                    "candidate_fields": _candidate_fields(loaded),
                },
                ensure_ascii=False,
            )
        )
        return
    if args.freeze_preregistration:
        raw = (
            json.dumps(
                module.preregistration_payload(loaded, diagnostics),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
            + "\n"
        ).encode()
        baseline.r710.source.engine._write_immutable(PREREG, raw)
        print(RESEARCH_ID, PREREG)
        return
    frozen = json.loads(PREREG.read_bytes())
    digest = baseline.r710.runtime.verify_sidecar(PREREG)
    current = module.preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError("R778 binding drift")
    if args.preflight:
        print(RESEARCH_ID, digest, "preflight pass")
        return
    publication = module.study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module._module = _module_low(module)
    module.build_scores = build_scores
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(
        module, loaded, diagnostics, original_payload
    )
    module.study = lambda loaded, diagnostics, frozen, digest: _study(
        module, loaded, diagnostics, frozen, digest
    )
    module.report = _report

    def delegate(cli: list[str] | None = None) -> None:
        _run_main(module, cli)

    module.main = delegate
    module.main(argv)


if __name__ == "__main__":
    main()
