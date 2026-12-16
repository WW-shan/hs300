#!/usr/bin/env python3
"""R754 tests natural-person holder crowding changes in R87 top-ten lists."""

from __future__ import annotations

import importlib.util
import sys
from collections import defaultdict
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

RESEARCH_ID = "R754"
PREFIX = "r754_natural_holder_crowding"
RUNNER = "scripts/research_r754_natural_holder_crowding.py"
TEST_FILE = "backend/tests/test_research_r754_natural_holder_crowding.py"
PLAN = "docs/research-audits/2026-12-17-r754-natural-holder-crowding-plan.md"
RESEARCH_PREREGISTRATION = f"data/factor_research/research/{PREFIX}_preregistration_v2.json"
PREREG = ROOT / RESEARCH_PREREGISTRATION
CONTROL = "static13_cq"
FACTOR_ID = "d7_natural_holder_ratio_chg"
CANDIDATE = "static13_cq_natural_holder_ratio_chg_low_w0p05"
DIRECTION = "low"
WEIGHT = 0.05
RAW_RANK_FIELD = "_r754_natural_holder_low_rank"
CUTOFF = date(2026, 11, 5)
HOLDER_DIR = ROOT / "data/research/r87_sina_holder_full"
ALLOWED_TYPES = {"境内法人股", "国有股", "境外法人股", "自然人股"}
PLACEHOLDER_NAMES = {"", "-", "--", "无", "N/A", "None", "null"}
FORMULA = (
    "相邻完整季度前十名流通股东中 holder_type=自然人股 的 free_float_ratio 合计之差；"
    "较晚公告日后的首个项目交易日可见，低向 0.05，缺值保持 R714 对照分。"
)
LIMITS = [
    "固定 R630 的 283 只股票；R87 股东名单是本地查询日重建代理，公告日不能证明供应商原始发布时间。",
    "前十名名单会截断自然人身份，股东更名、名义持有人、类别口径变化和第十名边界变化未被消除。",
    "只配对相邻完整季度；公告缺失、报告不完整或季度断档保持 null，不填零、不跨季沿用。",
    "只测试固定的自然人类别占比变化和低向 0.05，不扩展其他投资者类别、窗口、方向或权重网格。",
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


def _quarter_index(value: date) -> int:
    return 4 * value.year + value.month // 3


def _floor_quarter(day: date) -> int:
    return 4 * day.year + (
        -1 if day.month <= 4 else 1 if day.month <= 8 else 2 if day.month <= 10 else 3
    )


def _complete_quarter(rows: list[dict[str, Any]], period_end: date) -> tuple[date | None, float | None]:
    ranks = [row.get("holder_rank") for row in rows]
    names = [str(row.get("holder_name") or "").strip() for row in rows]
    types = [row.get("holder_type") for row in rows]
    ratios = [row.get("free_float_ratio") for row in rows]
    announcements = {
        _as_date(row.get("announce_date"))
        for row in rows
        if row.get("announce_date") is not None
    }
    announcement = next(iter(announcements)) if len(announcements) == 1 else None
    ratios_valid = all(
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and 0.0 <= float(value) <= 100.0
        for value in ratios
    )
    valid = (
        len(rows) == 10
        and len(set(ranks)) == 10
        and set(ranks) == set(range(1, 11))
        and all(name and name not in PLACEHOLDER_NAMES for name in names)
        and ratios_valid
        and all(holder_type in ALLOWED_TYPES for holder_type in types)
        and announcement is not None
        and period_end < announcement <= CUTOFF
    )
    if not valid:
        return announcement, None
    natural = sum(
        float(ratio)
        for ratio, holder_type in zip(ratios, types, strict=True)
        if holder_type == "自然人股"
    )
    return announcement, natural


def compute_natural_holder_panel(
    source: pl.DataFrame,
    dates: list[date],
    symbols: list[str],
    *,
    cutoff: date = CUTOFF,
) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Build the point-in-time factor from an already-loaded holder frame.

    The function is deliberately separate from parquet I/O so synthetic tests
    can prove visibility, invalid-report clearing, and lack of cross-quarter
    carry-forward without touching benchmark returns.
    """
    required = {
        "symbol",
        "period_end",
        "announce_date",
        "holder_rank",
        "holder_name",
        "free_float_ratio",
        "holder_type",
    }
    if missing := required - set(source.columns):
        raise ValueError(f"holder source missing columns: {sorted(missing)}")
    ordered_dates = sorted(set(dates))
    if not ordered_dates or ordered_dates != list(dates):
        raise ValueError("signal dates must be non-empty, unique, and sorted")
    if any(day > cutoff for day in ordered_dates):
        raise ValueError("signal date exceeds frozen cutoff")
    by_quarter: dict[tuple[str, date], list[dict[str, Any]]] = defaultdict(list)
    non_quarter_rows = 0
    for row in source.iter_rows(named=True):
        period_end = _as_date(row.get("period_end"))
        if period_end is None or (period_end.month, period_end.day) not in {
            (3, 31),
            (6, 30),
            (9, 30),
            (12, 31),
        }:
            non_quarter_rows += 1
            continue
        if period_end > cutoff:
            continue
        by_quarter[(str(row.get("symbol")), period_end)].append(row)

    history: dict[str, dict[int, tuple[date, date, float | None]]] = defaultdict(dict)
    complete_quarters = 0
    for (symbol, period_end), rows in by_quarter.items():
        announcement, natural = _complete_quarter(rows, period_end)
        # A newer incomplete report must still move the latest-quarter cursor so
        # an older complete report cannot resurrect after its deadline.
        reported = min(
            (
                value
                for value in (_as_date(row.get("announce_date")) for row in rows)
                if value is not None
            ),
            default=date.max,
        )
        history[symbol][_quarter_index(period_end)] = (reported, period_end, natural)
        complete_quarters += int(natural is not None and announcement is not None)

    rows: list[tuple[date, str, float]] = []
    paired_complete_quarters = 0
    with_natural_either = 0
    nonzero_delta_pairs = 0
    for symbol in symbols:
        quarters = history.get(symbol, {})
        values: dict[int, tuple[date, float]] = {}
        for quarter, (announcement, _period_end, natural) in quarters.items():
            previous = quarters.get(quarter - 1)
            if natural is None or previous is None or previous[2] is None:
                continue
            previous_announcement, _, previous_natural = previous
            visible = max(announcement, previous_announcement)
            delta = natural - previous_natural
            values[quarter] = (visible, delta)
            paired_complete_quarters += 1
            with_natural_either += int(natural != 0.0 or previous_natural != 0.0)
            nonzero_delta_pairs += int(delta != 0.0)
        events = sorted(
            (announcement, quarter)
            for quarter, (announcement, _, _) in quarters.items()
        )
        index = 0
        latest = -1
        for day in ordered_dates:
            while index < len(events) and events[index][0] < day:
                latest = max(latest, events[index][1])
                index += 1
            if (
                latest >= _floor_quarter(day)
                and latest in values
                and values[latest][0] < day
            ):
                rows.append((day, symbol, values[latest][1]))

    frame = pl.DataFrame(
        rows,
        schema={"date": pl.Date, "symbol": pl.String, FACTOR_ID: pl.Float64},
        orient="row",
    ).sort(["date", "symbol"])
    diagnostics = {
        "source_rows": source.height,
        "source_files": len(symbols),
        "non_quarter_rows": non_quarter_rows,
        "quarters": len(by_quarter),
        "complete_quarters": complete_quarters,
        "incomplete_quarters": len(by_quarter) - complete_quarters,
        "paired_complete_quarters": paired_complete_quarters,
        "pairs_with_natural_either": with_natural_either,
        "nonzero_delta_pairs": nonzero_delta_pairs,
        "signal_rows": frame.height,
        "visible_dates": frame["date"].n_unique() if frame.height else 0,
        "visible_symbols": frame["symbol"].n_unique() if frame.height else 0,
    }
    return frame, diagnostics


def _source_digest(symbols: list[str]) -> str:
    import hashlib

    digest = hashlib.sha256()
    for symbol in sorted(symbols):
        path = HOLDER_DIR / f"{symbol}.parquet"
        if not path.is_file():
            raise FileNotFoundError(f"missing R87 holder file: {path}")
        digest.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).hexdigest().encode())
    return digest.hexdigest()


def natural_holder_panel(
    dates: list[date], symbols: list[str]
) -> tuple[pl.DataFrame, dict[str, Any]]:
    paths = [HOLDER_DIR / f"{symbol}.parquet" for symbol in sorted(symbols)]
    if not all(path.is_file() for path in paths):
        missing = [str(path) for path in paths if not path.is_file()]
        raise FileNotFoundError(f"R87 holder source missing: {missing[:3]}")
    source = pl.scan_parquet(paths).select(
        "symbol",
        "period_end",
        "announce_date",
        "holder_rank",
        "holder_name",
        "free_float_ratio",
        "holder_type",
    ).collect()
    frame, diagnostics = compute_natural_holder_panel(source, dates, sorted(set(symbols)))
    manifest = HOLDER_DIR / "manifest.json"
    diagnostics.update(
        {
            "source_sha256": _source_digest(symbols),
            "manifest_sha256": baseline.sha256(manifest) if manifest.is_file() else None,
        }
    )
    return frame, diagnostics


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r754_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R754 cannot load R717 base")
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
    factor, factor_diag = natural_holder_panel(dates, symbols)
    panel = (
        panel.join(
            base_scores.select("date", "symbol", CONTROL),
            on=["date", "symbol"],
            how="left",
            validate="1:1",
        )
        .join(factor, on=["date", "symbol"], how="left", validate="1:1")
    )
    columns = r715._core_columns()
    numerator, denominator, _ = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(
        0.25 * pl.col("_r657_rank_cash_quality_residual")
    ).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    check = panel.with_columns(
        base_num.alias("_r754_base_num"),
        base_den.alias("_r754_base_den"),
        (base_num / base_den * 100.0).alias("_r754_base_check"),
    )
    max_diff = float(
        check.select((pl.col("_r754_base_check") - pl.col(CONTROL)).abs().max()).item()
        or 0.0
    )
    if max_diff > 1e-10:
        raise RuntimeError(f"R754 baseline reconstruction mismatch: {max_diff}")
    scored = check.with_columns(
        r715.r652._directional_percentile_expr(FACTOR_ID, DIRECTION).alias(RAW_RANK_FIELD)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r754_base_num"),
            denominator=pl.col("_r754_base_den"),
            candidate_rank=pl.col(RAW_RANK_FIELD),
            candidate_weight=WEIGHT,
        ).alias(CANDIDATE)
    )
    score_frame = scored.select("date", "symbol", CONTROL, CANDIDATE).sort(
        ["date", "symbol"]
    )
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
    valid_rows = factor.height
    diagnostics.update(
        {
            "holder_source": factor_diag,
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
            "valid_days": factor["date"].n_unique() if factor.height else 0,
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
        }
    )
    return loaded, diagnostics


def _report(metrics: dict[str, Any]) -> str:
    point = metrics["selection"]["points"][0]
    validation = metrics["validation_confirmation"]
    lines = [
        "# R754 前十流通股东自然人持股拥挤变化",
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
            f"{fmt('calmar')}|{fmt('average_profit_loss_ratio')}|"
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
            "自然人大户持股变化未提供稳定增量时保留为历史负知识，不据单窗结果翻转方向、调权或扩展类别网格。"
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
            "r754_runner_sha256": baseline.sha256(ROOT / RUNNER),
            "r754_test_sha256": baseline.sha256(ROOT / TEST_FILE),
            "r754_plan_sha256": baseline.sha256(ROOT / PLAN),
            "r754_holder_source_sha256": diagnostics["holder_source"]["source_sha256"],
            "r754_holder_manifest_sha256": diagnostics["holder_source"]["manifest_sha256"],
        }
    )
    result["question"] = (
        "前十大流通股东中自然人合计持股比例的相邻完整季度下降，"
        "能否在 R714 当前对照上提高成本后收益或风险补偿？"
    )
    result["hypothesis"] = (
        "自然人持股比例上升可能代表可交易筹码中的个人大户/情绪拥挤；"
        "固定低向排名与 0.05 权重可检验其是否应被低配，证据不足则保留负知识。"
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
        "公告日、完整十名、季度连续性或股东类别不明时保持 null，不补零、不跨季回填。",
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
