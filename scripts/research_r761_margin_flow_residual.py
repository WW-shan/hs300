#!/usr/bin/env python3
"""R761 retests low margin-buying crowding as a core-residual candidate."""

from __future__ import annotations

import importlib.util
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r708_margin_flow as margin  # noqa: E402
import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R761"
PREFIX = "r761_margin_flow_residual"
RUNNER = "scripts/research_r761_margin_flow_residual.py"
TEST_FILE = "backend/tests/test_research_r761_margin_flow_residual.py"
PLAN = "docs/research-audits/2026-12-17-r761-margin-flow-residual-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
CANDIDATE = "static13_cq_margin_flow_low_rank_core_residual_w0p05"
FACTOR_ID = "margin_flow_low_rank_core_residual"
DIRECTION = "high"
WEIGHT = 0.05
RAW_RANK = "_r761_margin_flow_low_rank"
RESIDUAL_RAW = "_r761_margin_flow_residual_raw"
RESIDUAL = "_r761_margin_flow_residual"
RAW_RANK_FIELD = "_r761_margin_flow_residual_high_rank"
FORMULA = (
    "月末融资买入额/同日成交额的低向排名，对 rank(core_score) 做带截距 OLS 残差化，"
    "残差高向分位固定 0.05；缺失保持 R714 对照分。"
)
LIMITS = [
    "固定 R630 的 283 只股票；R50 融资快照是本地重建代理，月末快照后的首个项目交易日生效。",
    "R708 是买入额占成交额代理，不是净融资或余额变化；新快照缺股保持 null，不用旧值填充。",
    "只测试低向原始排名对核心的残差化固定 0.05，不扩展窗口、方向、权重或状态网格。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r761_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R761 cannot load R717 base")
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


def combine_margin_residual(frame: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    work = frame.with_columns(
        r715.r652._directional_percentile_expr("r708_raw", "low").alias(RAW_RANK),
        numerator.alias("_r761_core_num"),
        denominator.alias("_r761_core_den"),
        (numerator / denominator * 100.0).alias("core_score"),
        base_num.alias("_r761_base_num"),
        base_den.alias("_r761_base_den"),
    )
    work, diagnostics = r715.r652._residualize_rank_against_core(
        work, RAW_RANK, RESIDUAL_RAW, RESIDUAL
    )
    score = r715.r664._composite_score_expr(
        numerator=pl.col("_r761_base_num")
        + pl.when(pl.col(RESIDUAL).is_not_null()).then(WEIGHT * pl.col(RESIDUAL)).otherwise(0.0),
        denominator=pl.col("_r761_base_den")
        + pl.when(pl.col(RESIDUAL).is_not_null()).then(WEIGHT).otherwise(0.0),
    )
    return work.with_columns(score.alias(CANDIDATE)), diagnostics


def _module_high(module: Any):
    original = module._module

    def build():
        m = original()
        m.engine.FACTOR_ID = FACTOR_ID
        m.engine.FACTOR_DIRECTION = DIRECTION
        m.engine.FACTOR_MODE = "rank-core-residual"
        m.engine.RAW_RANK_FIELD = RAW_RANK_FIELD
        m.engine.SCORE_FIELD = CANDIDATE
        m.engine.BASELINE_SCORE_FIELD = CONTROL
        m.engine.CANDIDATE_WEIGHT = WEIGHT
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    quotes = data["candidate_panel"].filter(pl.col("date").is_between(start, end))
    dates = sorted(quotes["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    margin_frame = margin.margin_panel(data["candidate_panel"])
    panel = (
        panel.join(
            base_scores.select("date", "symbol", CONTROL),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .join(margin_frame, on=["date", "symbol"], how="left", validate="1:1")
    )
    scored, residual_diag = combine_margin_residual(panel)
    max_diff = float(
        scored.select(
            (
                r715.r664._composite_score_expr(
                    numerator=pl.col("_r761_base_num"),
                    denominator=pl.col("_r761_base_den"),
                )
                - pl.col(CONTROL)
            )
            .abs()
            .max()
        ).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R761 baseline reconstruction mismatch: {max_diff}")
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
    signal_scored = scored.filter(pl.col("date").is_between(start, end))
    valid_rows = signal_scored.filter(pl.col(RESIDUAL).is_not_null()).height
    full_grid_rows = len(dates) * len(symbols)
    diagnostics.update(
        {
            "margin_source": {
                "snapshots": len(margin.snapshot_paths()),
                "mapped_rows": margin_frame.height,
                "mapped_non_null": margin_frame.filter(pl.col("r708_raw").is_not_null()).height,
                "first_signal_date": str(margin_frame.filter(pl.col("r708_raw").is_not_null())["date"].min()),
                "last_signal_date": str(margin_frame.filter(pl.col("r708_raw").is_not_null())["date"].max()),
            },
            "residual_diagnostics": r715._ordered_diagnostics(residual_diag),
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": valid_rows / full_grid_rows if full_grid_rows else None,
            "score_panel_coverage": valid_rows / signal_scored.height if signal_scored.height else None,
            "valid_rows": valid_rows,
            "valid_days": signal_scored.filter(pl.col(RESIDUAL).is_not_null())["date"].n_unique(),
            "signal_window_rows": signal_scored.height,
            "full_grid_rows": full_grid_rows,
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    validation = metrics["validation_confirmation"]
    lines = [
        "# R761 低融资买盘核心残差",
        "",
        FORMULA,
        "",
        f"训练平均年化超额差 {point['mean_incremental_excess_annual']:+.4%}，"
        f"复合收益差 {point['compounded_incremental_return']:+.4%}；"
        f"训练资格：`{point.get('selection_eligible', validation.get('selected_variant') is not None)}`；"
        f"验证状态：`{validation['status']}`。",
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
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in LIMITS)
    return "\n".join(lines) + "\n"


def _study(module: Any, loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str) -> Any:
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
            "融资买盘低向残差未提供稳定增量时保留为历史负知识，不调窗口、方向或权重网格。"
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
            "r761_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r761_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r761_plan_sha256": baseline.sha256(ROOT / PLAN),
        }
    )
    result["question"] = (
        "月末融资买盘拥挤的低向原始排名，对核心残差化后能否在 R714 当前对照上提高成本后收益？"
    )
    result["hypothesis"] = (
        "融资买盘拥挤中与核心独立的部分可能包含交易行为信息；固定残差高向 0.05 检验其增量，"
        "证据不足则保留负知识。"
    )
    result["parameters"]["plan"] = PLAN
    result["parameters"]["score_diagnostics"] = diagnostics
    result["parameters"]["candidate_binding"] = {
        "factor_id": FACTOR_ID,
        "variant": CANDIDATE,
        "direction": DIRECTION,
        "weight": WEIGHT,
        "mode": "rank-core-residual",
        "raw_direction": "low",
        "formula": FORMULA,
    }
    result["falsification_checks"] = [
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选；缺失不转成零或正。",
        "残差必须逐日对核心分数回归，至少 30 个有效标的；不足时保持 null。",
        "融资快照缺股或月末窗口不明时保持 null，不填零、不沿用旧值。",
        "不因单月亏损、单折落后、单窗回撤或 IC 未达标增加机械淘汰条件。",
    ]
    result["gates"]["known_limits"] = LIMITS
    return result


def main(argv: list[str] | None = None) -> None:
    module = _base_module()
    module._module = _module_high(module)
    module.build_scores = build_scores
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(
        module, loaded, diagnostics, original_payload
    )
    module.study = lambda loaded, diagnostics, frozen, digest: _study(
        module, loaded, diagnostics, frozen, digest
    )
    module.report = _report
    module.main(argv)


if __name__ == "__main__":
    main()
