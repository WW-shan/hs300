#!/usr/bin/env python3
"""R763 tests low year-over-year asset growth on the R714 control."""

from __future__ import annotations

import hashlib
import importlib.util
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

RESEARCH_ID = "R763"
PREFIX = "r763_asset_growth_low"
RUNNER = "scripts/research_r763_asset_growth_low.py"
TEST_FILE = "backend/tests/test_research_r763_asset_growth_low.py"
PLAN = "docs/research-audits/2026-12-17-r763-asset-growth-low-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "asset_growth_yoy_low"
CANDIDATE = "static13_cq_asset_growth_low_high_w0p05"
DIRECTION = "high"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r763_asset_growth_high_rank"
CUTOFF = date(2026, 11, 5)
BALANCE_SHEET = ROOT / "data/financials/balance_sheet/part.parquet"
FORMULA = (
    "总资产同比扩张低向：-(total_assets_t/total_assets_{t-4季度}-1)，"
    "取当前期与上年同期公告日较晚者次日起可用，较旧报告不得覆盖较新报告；高向0.05。"
)
LIMITS = [
    "固定 R630 的 283 只股票；资产负债表是本地修订快照，公告日为供应商披露日，未独立核验交易所原始公告。",
    "报告期必须严格相隔四个季度；当前或上年同期总资产缺失、非正或公告日缺失时因子为 null，保持对照分，不填零。",
    "较旧报告期晚到不得覆盖已可见的较新报告期；较新报告期缺值或无效时清除旧值，不回填。",
    "总资产扩张可能同时反映并购、债务融资、会计重估和行业差异，不能单独识别投资效率；与 R756 股权供给因子共享部分稀释含义但不是同一字段。",
    "只测试固定高向0.05，不扩展窗口、方向、权重、状态或参数网格；仅做本地历史诊断，不联网、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _as_date(value: Any) -> date | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(str(value)[:10])


def _period_index_expr() -> pl.Expr:
    return pl.col("period_end").dt.year() * 4 + ((pl.col("period_end").dt.month() - 1) // 3 + 1)


def asset_growth_records(
    source: pl.DataFrame,
    symbols: list[str],
    *,
    cutoff: date = CUTOFF,
) -> tuple[dict[str, list[tuple[date, int, float | None]]], dict[str, Any]]:
    """Build visibility-aware asset-growth records per symbol.

    Each record is (effective_date, period_index, value_or_none). A None value
    clears a previously visible value when a newer period has missing inputs.
    """
    required = {"symbol", "period_end", "announce_date", "total_assets"}
    if missing := required - set(source.columns):
        raise ValueError(f"balance-sheet source missing columns: {sorted(missing)}")
    frame = (
        source.filter(pl.col("symbol").is_in(symbols))
        .with_columns(
            pl.col("symbol").cast(pl.String),
            pl.col("period_end").cast(pl.Date),
            pl.col("announce_date").cast(pl.Date),
            pl.col("total_assets").cast(pl.Float64),
        )
        .filter(
            pl.col("period_end").is_not_null()
            & pl.col("announce_date").is_not_null()
            & (pl.col("announce_date") <= cutoff)
        )
        .sort(["symbol", "period_end", "announce_date"])
        .unique(subset=["symbol", "period_end"], keep="last")
        .sort(["symbol", "period_end"])
        .with_columns(_period_index_expr().alias("_period"))
    )
    prior = frame.select(
        "symbol",
        (pl.col("_period") + 4).alias("_period"),
        pl.col("total_assets").alias("_assets_lag4"),
        pl.col("announce_date").alias("_announce_lag4"),
    )
    frame = frame.join(prior, on=["symbol", "_period"], how="left", validate="1:1")
    records: dict[str, list[tuple[date, int, float | None]]] = {symbol: [] for symbol in symbols}
    valid_rows = 0
    for row in frame.select(
        "symbol", "_period", "total_assets", "_assets_lag4", "announce_date", "_announce_lag4"
    ).iter_rows(named=True):
        symbol = row["symbol"]
        period = int(row["_period"])
        current_assets = row["total_assets"]
        prior_assets = row["_assets_lag4"]
        announce = _as_date(row["announce_date"])
        prior_announce = _as_date(row["_announce_lag4"])
        value: float | None = None
        if (
            current_assets is not None
            and prior_assets is not None
            and current_assets > 0
            and prior_assets > 0
            and announce is not None
            and prior_announce is not None
        ):
            value = -(current_assets / prior_assets - 1.0)
            valid_rows += 1
        effective = max(announce or date.min, prior_announce or date.min) + timedelta(days=1)
        records[symbol].append((effective, period, value))
    for symbol in records:
        records[symbol].sort(key=lambda item: (item[0], item[1]))
    diagnostics = {
        "source_rows": source.height,
        "symbols": len(symbols),
        "symbols_with_records": sum(bool(items) for items in records.values()),
        "records": sum(len(items) for items in records.values()),
        "valid_rows": valid_rows,
        "cutoff": cutoff.isoformat(),
    }
    return records, diagnostics


def asset_growth_panel(
    source: pl.DataFrame,
    dates: list[date],
    symbols: list[str],
    *,
    cutoff: date = CUTOFF,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if any(day > cutoff for day in ordered_dates):
        raise ValueError("signal date exceeds frozen cutoff")
    records, diag = asset_growth_records(source, symbols, cutoff=cutoff)
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        items = records[symbol]
        current_period = -1
        current_value: float | None = None
        cursor = 0
        for day in ordered_dates:
            while cursor < len(items) and items[cursor][0] <= day:
                _, period, value = items[cursor]
                if period > current_period:
                    current_period = period
                    current_value = value
                cursor += 1
            rows.append({"date": day, "symbol": symbol, FACTOR_ID: current_value})
    frame = pl.DataFrame(
        rows,
        schema={"date": pl.Date, "symbol": pl.String, FACTOR_ID: pl.Float64},
    ).sort(["date", "symbol"])
    valid = frame.filter(pl.col(FACTOR_ID).is_not_null())
    per_date = valid.group_by("date").agg(pl.len().alias("n")).sort("date")
    diag.update(
        {
            "signal_rows": frame.height,
            "valid_signal_rows": valid.height,
            "coverage": valid.height / frame.height if frame.height else None,
            "valid_dates": valid["date"].n_unique(),
            "symbols_with_valid": valid["symbol"].n_unique(),
            "min_cross_section": int(per_date["n"].min()) if per_date.height else None,
            "median_cross_section": float(per_date["n"].median()) if per_date.height else None,
        }
    )
    return frame, diag


def asset_growth_panel_from_file(
    dates: list[date], symbols: list[str]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    if not BALANCE_SHEET.exists():
        raise FileNotFoundError("R763 balance-sheet source is missing")
    source = pl.read_parquet(BALANCE_SHEET)
    frame, diagnostics = asset_growth_panel(source, dates, symbols)
    diagnostics["source_sha256"] = hashlib.sha256(BALANCE_SHEET.read_bytes()).hexdigest()
    return frame, diagnostics


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r763_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R763 cannot load R717 base")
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
        m.engine.CANDIDATE_VARIANT = CANDIDATE
        m.engine.VARIANTS = (CONTROL, CANDIDATE)
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def build_scores() -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    dates = sorted(panel["date"].unique().to_list())
    symbols = sorted(panel["symbol"].unique().to_list())
    factor, factor_diag = asset_growth_panel_from_file(dates, symbols)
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
        base_num.alias("_r763_base_num"),
        base_den.alias("_r763_base_den"),
        (base_num / base_den * 100.0).alias("_r763_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r763_base_check") - pl.col(CONTROL)).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R763 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(FACTOR_ID, DIRECTION).cast(pl.Float64).alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r763_base_num"),
            denominator=pl.col("_r763_base_den"),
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
            "asset_growth": {**factor_diag, "window_coverage": window_coverage},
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
        "# R763 总资产同比扩张低向",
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
            "总资产扩张低向未提供稳定增量时保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。"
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
            "r763_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r763_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r763_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r763_balance_sheet_sha256": diagnostics["asset_growth"]["source_sha256"],
        }
    )
    result["question"] = (
        "总资产同比扩张低向（投资/稀释机制），能否在 R714 当前对照上提高成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "较低的总资产扩张意味着更少的资本占用和稀释压力；固定高向排名与0.05权重检验其是否提供独立增量，"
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
        "报告期严格相隔四个季度；较旧报告不得覆盖较新报告，较新报告缺值必须清除旧值。",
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
