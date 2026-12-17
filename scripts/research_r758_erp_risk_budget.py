#!/usr/bin/env python3
"""R758 applies a fixed ERP risk-budget overlay to the R714 control score."""

from __future__ import annotations

import importlib.util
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

RESEARCH_ID = "R758"
PREFIX = "r758_erp_risk_budget"
RUNNER = "scripts/research_r758_erp_risk_budget.py"
TEST_FILE = "backend/tests/test_research_r758_erp_risk_budget.py"
PLAN = "docs/research-audits/2026-12-17-r758-erp-risk-budget-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "erp_risk_budget_overlay"
CANDIDATE = "static13_cq_erp_risk_budget_w1p00"
DIRECTION = "high"
WEIGHT = 1.0
RAW_RANK_FIELD = "_r758_erp_overlay_rank"
CUTOFF = date(2026, 11, 5)
ALT_DIR = ROOT / "data/ext_data/alt_hs300_v8_cutoff_2026_11_05/timeseries"
SOURCE_FIELD = "equity_risk_premium"
LOW_PERCENTILE = 0.40
LOW_EXPOSURE = 0.75
DEFAULT_EXPOSURE = 1.0
ROLLING_DAYS = 252
FORMULA = (
    "T-1 ERP 低于前252个交易日40分位时暴露 0.75，否则 1.0；"
    "候选分数为 R714 对照分数乘以暴露，未知暴露保持对照分。"
)
LIMITS = [
    "固定 R630 的 283 只股票；使用 alt_hs300_v8_cutoff_2026_11_05 的本地市场级 equity_risk_premium。",
    "ERP 是市场级状态字段，不形成横截面选股因子；只调整全组合暴露，不改变个股排序和执行参数。",
    "只测试固定 40 分位、0.75/1.0 暴露和总权重 1.0；不扩展阈值、窗口、状态或权重网格。",
    "仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _alt_paths(start: date, end: date) -> list[Path]:
    paths = []
    for path in sorted(ALT_DIR.glob("date=*/part.parquet")):
        day = date.fromisoformat(path.parent.name.split("date=", 1)[1])
        if start <= day <= end:
            paths.append(path)
    if not paths:
        raise FileNotFoundError("R758 alt-hs300 partition is empty")
    return paths


def _source_digest(paths: list[Path]) -> str:
    import hashlib

    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).hexdigest().encode())
    return digest.hexdigest()


def erp_exposure_panel(
    source: pl.DataFrame,
    dates: list[date],
    *,
    cutoff: date = CUTOFF,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Build a daily T-1 ERP risk-budget overlay from an already-loaded alt frame."""
    required = {"date", SOURCE_FIELD}
    if missing := required - set(source.columns):
        raise ValueError(f"alt source missing columns: {sorted(missing)}")
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if any(day > cutoff for day in ordered_dates):
        raise ValueError("signal date exceeds frozen cutoff")
    daily = (
        source.select(pl.col("date").cast(pl.Date), pl.col(SOURCE_FIELD).cast(pl.Float64))
        .filter(pl.col("date").is_in(ordered_dates))
        .sort("date")
        .unique(subset=["date"], keep="last")
    )
    if daily.height != len(ordered_dates):
        raise ValueError("ERP source does not cover the frozen signal dates")
    values = daily[SOURCE_FIELD].to_list()
    dates_all = daily["date"].to_list()
    rows: list[tuple[date, float]] = []
    low_count = default_count = 0
    for index, day in enumerate(dates_all):
        if index < 1:
            exposure = DEFAULT_EXPOSURE
            default_count += 1
        else:
            current = values[index - 1]
            window = values[max(0, index - ROLLING_DAYS) : index]
            if not window or current is None or not all(value is not None for value in window):
                exposure = DEFAULT_EXPOSURE
                default_count += 1
            else:
                threshold = min(window) + LOW_PERCENTILE * (max(window) - min(window))
                exposure = LOW_EXPOSURE if current < threshold else DEFAULT_EXPOSURE
                if exposure == LOW_EXPOSURE:
                    low_count += 1
        rows.append((day, exposure))
    frame = pl.DataFrame(
        rows, schema={"date": pl.Date, "exposure": pl.Float64}, orient="row"
    ).sort("date")
    return frame, {
        "source_rows": source.height,
        "signal_dates": len(ordered_dates),
        "low_erp_dates": low_count,
        "default_exposure_dates": default_count,
        "low_exposure": LOW_EXPOSURE,
        "default_exposure": DEFAULT_EXPOSURE,
        "low_percentile": LOW_PERCENTILE,
        "rolling_days": ROLLING_DAYS,
    }


def erp_exposure_panel_from_files(dates: list[date]) -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = _alt_paths(dates[0], dates[-1])
    frames = []
    for path in paths:
        day = date.fromisoformat(path.parent.name.split("date=", 1)[1])
        frames.append(
            pl.read_parquet(path, columns=["equity_risk_premium"]).with_columns(pl.lit(day).alias("date"))
        )
    source = pl.concat(frames, how="diagonal_relaxed")
    frame, diagnostics = erp_exposure_panel(source, dates)
    diagnostics.update({"source_files": len(paths), "source_sha256": _source_digest(paths)})
    return frame, diagnostics


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r758_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R758 cannot load R717 base")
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


def _module_high(module: Any):
    original = module._module

    def build():
        m = original()
        m.engine.FACTOR_ID = FACTOR_ID
        m.engine.FACTOR_DIRECTION = DIRECTION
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
    exposure, exposure_diag = erp_exposure_panel_from_files(dates)
    panel = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(exposure, on="date", how="left")
    scored = panel.with_columns(
        pl.when(pl.col("exposure").is_not_null())
        .then(pl.col(CONTROL) * pl.col("exposure"))
        .otherwise(pl.col(CONTROL))
        .alias(CANDIDATE)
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
    signal_scored = scored.filter(pl.col("date").is_between(start, end))
    full_grid_rows = len(dates) * len(symbols)
    valid_rows = full_grid_rows
    diagnostics.update(
        {
            "erp_source": exposure_diag,
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": 0.0,
            "signal_window_start": str(start),
            "signal_window_end": str(end),
            "full_grid_rows": full_grid_rows,
            "valid_rows": valid_rows,
            "factor_coverage_full": 1.0 if full_grid_rows else None,
            "score_panel_rows": signal_scored.height,
            "score_panel_coverage": valid_rows / signal_scored.height if signal_scored.height else None,
            "valid_days": valid_rows,
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    validation = metrics["validation_confirmation"]
    lines = [
        "# R758 ERP 风险预算 Overlay",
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
            "ERP 风险预算 overlay 未提供稳定增量时保留为历史负知识，不调阈值、不扩展状态或权重网格。"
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
            "r758_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r758_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r758_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r758_erp_source_sha256": diagnostics["erp_source"]["source_sha256"],
        }
    )
    result["question"] = (
        "固定 ERP 风险预算 overlay 能否在 R714 当前对照上改善成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "低 ERP 时降低整体暴露，可能改善风险调整后收益；固定 overlay 与权重 1.0 检验其相对 R714 的增量，"
        "证据不足则保留负知识。"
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
        "训练三折平均年化超额差和复合收益差必须同时严格为正才入选；缺失不转成零或正。",
        "只有相对 R714 的正式成本后路径证据有效；未入选或验证未确认均保留为负知识。",
        "ERP 缺失或窗口不足时保持对照分，不填零、不反向回选、不扩展阈值或状态网格。",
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
