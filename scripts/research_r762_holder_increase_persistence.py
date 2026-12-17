#!/usr/bin/env python3
"""R762 tests 180-day persistent shareholder-increase announcements on R714."""

from __future__ import annotations

import bisect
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

RESEARCH_ID = "R762"
PREFIX = "r762_holder_increase_persistence"
RUNNER = "scripts/research_r762_holder_increase_persistence.py"
TEST_FILE = "backend/tests/test_research_r762_holder_increase_persistence.py"
PLAN = "docs/research-audits/2026-12-17-r762-holder-increase-persistence-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "holder_increase_persistence_180d"
CANDIDATE = "static13_cq_holder_increase_persistence_high_w0p05"
DIRECTION = "high"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r762_holder_increase_high_rank"
CUTOFF = date(2026, 11, 5)
HOLDER_TRADE = ROOT / "data/research/r62_holder_trade/raw_all.parquet"
LOOKBACK_DAYS = 180
FORMULA = (
    "重要股东增持事件的180日金额×月度持续性：S为窗口内公告的占总股本比例合计，"
    "M为不同年月数，F=S×(1+0.5×min(max(M-1,0),2))；公告日盘后生效，高向0.05。"
)
LIMITS = [
    "固定 R630 的 283 只股票；r62 是本地历史重建快照，公告日为供应商披露日，未独立核验交易所原始公告。",
    "只保留公告日不早于变动截止日的增持记录；不使用变动开始日或截止日作为信号时点，避免未来信息泄露。",
    "没有增持事件时因子为真实零；比例、公告日或变动截止日缺失的记录不进入事件集，不填零。",
    "事件集中在少数股东和少数月份；与 alt 库90日净增持因子存在中等相关，不能声称完全独立。",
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


def _float_or_none(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    if parsed != parsed or parsed in (float("inf"), float("-inf")):
        return None
    return parsed


def build_event_table(
    source: pl.DataFrame,
    symbols: list[str],
    *,
    cutoff: date = CUTOFF,
) -> tuple[dict[str, list[tuple[date, int, float]]], dict[str, Any]]:
    """Return per-symbol deduplicated increase events as (announcement, month, ratio).

    The function is deliberately separate from parquet I/O so synthetic tests can
    prove PIT exclusion, completion-date filtering, deduplication and zero policy.
    """
    required = {
        "代码",
        "股东名称",
        "持股变动信息-增减",
        "持股变动信息-变动数量",
        "持股变动信息-占总股本比例",
        "变动截止日",
        "公告日",
    }
    if missing := required - set(source.columns):
        raise ValueError(f"holder-trade source missing columns: {sorted(missing)}")
    code_to_symbol = {symbol[:6]: symbol for symbol in symbols}
    if len(code_to_symbol) != len(symbols):
        raise ValueError("symbol prefixes are not unique")

    frame = (
        source.filter(pl.col("持股变动信息-增减") == "增持")
        .with_columns(
            pl.col("代码").cast(pl.String).str.slice(0, 6).alias("_code"),
            pl.col("公告日").cast(pl.Date).alias("_announce"),
            pl.col("变动截止日").cast(pl.Date).alias("_end"),
            pl.col("股东名称").cast(pl.String).alias("_holder"),
            pl.col("持股变动信息-变动数量").cast(pl.Float64).alias("_quantity"),
            pl.col("持股变动信息-占总股本比例").cast(pl.Float64).alias("_ratio"),
        )
        .filter(pl.col("_code").is_in(list(code_to_symbol)))
        .filter(
            pl.col("_announce").is_not_null()
            & pl.col("_end").is_not_null()
            & pl.col("_ratio").is_not_null()
            & (pl.col("_announce") >= pl.col("_end"))
            & (pl.col("_announce") <= cutoff)
        )
        .unique(
            subset=["_code", "_announce", "_holder", "_quantity", "_ratio"],
            keep="first",
        )
        .sort(["_code", "_announce", "_holder"])
    )
    events: dict[str, list[tuple[date, int, float]]] = {symbol: [] for symbol in symbols}
    dropped_completion = source.filter(
        pl.col("持股变动信息-增减") == "增持"
    ).height - frame.height
    for row in frame.select("_code", "_announce", "_ratio").iter_rows(named=True):
        symbol = code_to_symbol[row["_code"]]
        announce = _as_date(row["_announce"])
        ratio = _float_or_none(row["_ratio"])
        if announce is None or ratio is None:
            continue
        events[symbol].append((announce, announce.year * 12 + announce.month, ratio))
    for symbol in events:
        events[symbol].sort(key=lambda item: item[0])
    diagnostics = {
        "source_rows": source.height,
        "increase_rows": source.filter(pl.col("持股变动信息-增减") == "增持").height,
        "kept_rows": frame.height,
        "dropped_rows": dropped_completion,
        "symbols_with_events": sum(bool(rows) for rows in events.values()),
        "events": sum(len(rows) for rows in events.values()),
        "cutoff": cutoff.isoformat(),
    }
    return events, diagnostics


def holder_increase_panel(
    source: pl.DataFrame,
    dates: list[date],
    symbols: list[str],
    *,
    cutoff: date = CUTOFF,
    lookback_days: int = LOOKBACK_DAYS,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if any(day > cutoff for day in ordered_dates):
        raise ValueError("signal date exceeds frozen cutoff")
    if lookback_days <= 0:
        raise ValueError("lookback_days must be positive")
    events, event_diag = build_event_table(source, symbols, cutoff=cutoff)
    rows: list[dict[str, Any]] = []
    nonzero = 0
    for symbol in symbols:
        symbol_events = events[symbol]
        event_dates = [item[0] for item in symbol_events]
        for day in ordered_dates:
            start = day - timedelta(days=lookback_days)
            left = bisect.bisect_left(event_dates, start)
            right = bisect.bisect_left(event_dates, day)
            window = symbol_events[left:right]
            if not window:
                value = 0.0
            else:
                total_ratio = sum(item[2] for item in window)
                months = len({item[1] for item in window})
                multiplier = 1.0 + 0.5 * min(max(months - 1, 0), 2)
                value = total_ratio * multiplier
                nonzero += 1
            rows.append({"date": day, "symbol": symbol, FACTOR_ID: value})
    frame = pl.DataFrame(rows).sort(["date", "symbol"])
    daily = (
        frame.filter(pl.col(FACTOR_ID) > 0)
        .group_by("date")
        .agg(pl.len().alias("n"))
        .sort("date")
    )
    counts = daily["n"].to_list() if daily.height else []
    diagnostics = {
        **event_diag,
        "signal_rows": frame.height,
        "nonzero_rows": nonzero,
        "nonzero_ratio": nonzero / frame.height if frame.height else None,
        "valid_dates": daily.height,
        "daily_nonzero_min": min(counts) if counts else None,
        "daily_nonzero_p10": sorted(counts)[max(0, int(len(counts) * 0.1) - 1)] if counts else None,
        "daily_nonzero_median": sorted(counts)[len(counts) // 2] if counts else None,
        "daily_nonzero_max": max(counts) if counts else None,
        "days_with_at_least_20": sum(1 for count in counts if count >= 20),
        "lookback_days": lookback_days,
    }
    return frame, diagnostics


def holder_increase_panel_from_file(
    dates: list[date], symbols: list[str]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    if not HOLDER_TRADE.exists():
        raise FileNotFoundError("R762 holder-trade source is missing")
    source = pl.read_parquet(HOLDER_TRADE)
    frame, diagnostics = holder_increase_panel(source, dates, symbols)
    diagnostics["source_sha256"] = hashlib.sha256(HOLDER_TRADE.read_bytes()).hexdigest()
    return frame, diagnostics


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r762_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R762 cannot load R717 base")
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
    factor, factor_diag = holder_increase_panel_from_file(dates, symbols)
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
        base_num.alias("_r762_base_num"),
        base_den.alias("_r762_base_den"),
        (base_num / base_den * 100.0).alias("_r762_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r762_base_check") - pl.col(CONTROL)).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R762 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(FACTOR_ID, DIRECTION).cast(pl.Float64).alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r762_base_num"),
            denominator=pl.col("_r762_base_den"),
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
    diagnostics.update(
        {
            "holder_increase": factor_diag,
            "quarterly_flags": {"not_applicable": True},
            "industry_breadth": {"not_applicable": True},
            "baseline_reconstruction_max_abs_diff": max_diff,
            "factor_coverage_full": float(scored.select(pl.col(FACTOR_ID).is_not_null().mean()).item()),
            "factor_nonzero_full": float((scored[FACTOR_ID] > 0).mean()),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        "# R762 股东增持金额×月度持续性 180 日",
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
            "股东增持金额与月度持续性未提供稳定增量时保留为历史负知识，不反向、不调权、不扩展窗口或权重网格。"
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
            "r762_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r762_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r762_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r762_holder_trade_sha256": diagnostics["holder_increase"]["source_sha256"],
        }
    )
    result["question"] = (
        "重要股东增持公告的180日金额×月度持续性，能否在 R714 当前对照上提高成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "连续多月增持代表重要股东的长期信心；固定高向排名与0.05权重检验其是否提供独立增量，"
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
        "公告日盘后生效，禁止使用变动截止日作为信号时点；缺失不填零、不反向回选、不扩展权重或窗口网格。",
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
