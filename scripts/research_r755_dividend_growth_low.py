#!/usr/bin/env python3
"""R755 tests low dividend-growth-TTM as a reused state candidate."""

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

RESEARCH_ID = "R755"
PREFIX = "r755_dividend_growth_low"
RUNNER = "scripts/research_r755_dividend_growth_low.py"
TEST_FILE = "backend/tests/test_research_r755_dividend_growth_low.py"
PLAN = "docs/research-audits/2026-12-17-r755-dividend-growth-low-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "d8_dividend_growth_ttm"
CANDIDATE = "static13_cq_dividend_growth_ttm_low_w0p05"
DIRECTION = "low"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r755_dividend_growth_low_rank"
CUTOFF = date(2026, 11, 5)
ALT_DIR = ROOT / "data/ext_data/alt_hs300_v8_cutoff_2026_11_05/timeseries"
FORMULA = (
    "扩展表 dividend_growth_ttm 的横截面低向排名，固定权重 0.05；"
    "缺失保持 R714 对照分，不填零、不反向回选、不扩展窗口或权重网格。"
)
LIMITS = [
    "固定 R630 的 283 只股票；使用 alt_hs300_v8_cutoff_2026_11_05 本地历史扩展表，不联网、不采集新数据。",
    "dividend_growth_ttm 是时序扩展字段，原始快照日期是本地重建代理，不能声称严格首发公告时点。",
    "只测试固定低向 0.05；缺失保持对照分，不填零、不反向回选、不扩展权重、方向、状态或窗口网格。",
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


def dividend_growth_panel(
    source: pl.DataFrame,
    dates: list[date],
    symbols: list[str],
    *,
    cutoff: date = CUTOFF,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Build the point-in-time factor from an already-loaded alt-field frame."""
    required = {"symbol", "date", "dividend_growth_ttm"}
    if missing := required - set(source.columns):
        raise ValueError(f"alt source missing columns: {sorted(missing)}")
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if any(day > cutoff for day in ordered_dates):
        raise ValueError("signal date exceeds frozen cutoff")
    frame = source.filter(
        pl.col("symbol").cast(pl.String).is_in(sorted(set(symbols)))
        & pl.col("date").cast(pl.Date).is_between(ordered_dates[0], ordered_dates[-1])
    ).select(
        pl.col("date").cast(pl.Date),
        pl.col("symbol").cast(pl.String),
        pl.col("dividend_growth_ttm").cast(pl.Float64),
    )
    if frame.height != len(ordered_dates) * len(symbols):
        raise ValueError("alt source does not cover the frozen signal grid")
    valid_rows = frame.filter(pl.col("dividend_growth_ttm").is_not_null()).height
    return frame.sort(["date", "symbol"]), {
        "source_rows": source.height,
        "source_symbols": source["symbol"].n_unique(),
        "source_dates": source["date"].n_unique(),
        "signal_rows": frame.height,
        "valid_rows": valid_rows,
        "missing_rows": frame.height - valid_rows,
        "coverage": valid_rows / frame.height if frame.height else None,
        "symbols_with_valid": frame.filter(pl.col("dividend_growth_ttm").is_not_null())["symbol"].n_unique(),
        "valid_dates": frame.filter(pl.col("dividend_growth_ttm").is_not_null())["date"].n_unique(),
    }


def _alt_paths(start: date, end: date) -> list[Path]:
    paths = []
    for path in sorted(ALT_DIR.glob("date=*/part.parquet")):
        day = date.fromisoformat(path.parent.name.split("date=", 1)[1])
        if start <= day <= end:
            paths.append(path)
    if not paths:
        raise FileNotFoundError("R755 alt-hs300 partition is empty")
    return paths


def _source_digest(paths: list[Path]) -> str:
    import hashlib

    digest = hashlib.sha256()
    for path in paths:
        digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).hexdigest().encode())
    return digest.hexdigest()


def dividend_growth_panel_from_files(
    dates: list[date], symbols: list[str]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = _alt_paths(dates[0], dates[-1])
    frames = []
    for path in paths:
        day = date.fromisoformat(path.parent.name.split("date=", 1)[1])
        frames.append(
            pl.read_parquet(path, columns=["symbol", "dividend_growth_ttm"]).with_columns(
                pl.lit(day).alias("date")
            )
        )
    source = pl.concat(frames, how="diagonal_relaxed")
    frame, diagnostics = dividend_growth_panel(source, dates, symbols)
    diagnostics.update({"source_files": len(paths), "source_sha256": _source_digest(paths)})
    return frame, diagnostics


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r755_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R755 cannot load R717 base")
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
    data = baseline.base()
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    quotes = data["candidate_panel"].filter(pl.col("date").is_between(start, end))
    dates = sorted(quotes["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    factor, factor_diag = dividend_growth_panel_from_files(dates, symbols)
    factor = factor.rename({"dividend_growth_ttm": FACTOR_ID})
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
        base_num.alias("_r755_base_num"),
        base_den.alias("_r755_base_den"),
        (base_num / base_den * 100.0).alias("_r755_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r755_base_check") - pl.col(CONTROL)).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R755 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(FACTOR_ID, DIRECTION).alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r755_base_num"),
            denominator=pl.col("_r755_base_den"),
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
    signal_scored = scored.filter(pl.col("date").is_between(start, end))
    full_grid_rows = len(dates) * len(symbols)
    valid_rows = factor_diag["valid_rows"]
    diagnostics.update(
        {
            "alt_source": factor_diag,
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "signal_window_start": str(start),
            "signal_window_end": str(end),
            "full_grid_rows": full_grid_rows,
            "valid_rows": valid_rows,
            "factor_coverage_full": valid_rows / full_grid_rows if full_grid_rows else None,
            "score_panel_rows": signal_scored.height,
            "score_panel_coverage": (
                valid_rows / signal_scored.height if signal_scored.height else None
            ),
            "valid_days": factor_diag["valid_dates"],
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    validation = metrics["validation_confirmation"]
    lines = [
        "# R755 现金分红 TTM 增长率低向复用",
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
            "现金分红增长率未提供稳定增量时保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。"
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
            "r755_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r755_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r755_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r755_alt_source_sha256": diagnostics["alt_source"]["source_sha256"],
        }
    )
    result["question"] = (
        "现金分红 TTM 增长率低向排名，能否在 R714 当前对照上提高成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "历史筛选建议 low 方向；固定低向排名与 0.05 权重检验其是否提供独立增量，"
        "证据不足则保留为历史负知识。"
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
        "字段缺失保持 null，不填零、不反向回选、不扩展权重或窗口网格。",
        "不因单月亏损、单折落后、单窗回撤或 IC 未达标增加机械淘汰条件。",
    ]
    result["gates"]["known_limits"] = LIMITS
    return result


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
    module.main(argv)


if __name__ == "__main__":
    main()
