#!/usr/bin/env python3
"""R787 tests asset turnover TTM (high) on the R714 control."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from datetime import date, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any

import polars as pl

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import research_r714_financial_correction_replay as baseline  # noqa: E402
import research_r715_core_factor_ablation as r715  # noqa: E402

from app.backtest import fundamentals  # noqa: E402

RESEARCH_ID = "R787"
FACTOR_ID = "asset_turnover_ttm"
CANDIDATE = "static13_cq_asset_turnover_ttm_high_w0p05"
DIRECTION = "high"

RUNNER = "scripts/research_r787_asset_turnover.py"
TEST_FILE = "backend/tests/test_research_r787_asset_turnover.py"
CONTROL = "static13_cq"
WEIGHT = 0.05
CUTOFF = date(2026, 11, 5)
LIMITS = [
    "固定 R630 的 283 只股票；历史截止 2026-11-05，存在幸存者偏差。",
    "资产周转率由本地财务表按 TTM 连续季度与期初期末平均总资产构造；缺失保持 null，不填零；缺失时保留 R714 对照分。",
    "只测试固定 high raw 0.05，不扩权重、不反向、不残差、不做状态门控。",
    "同一经济机制不重复扩展；若训练增量、validation、full 成本路径或风险补偿失败，保留负知识。",
    "不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合、不生成订单。",
]


def _sha(path: Path) -> str:
    return baseline.sha256(path)


def _verify_sidecar(path: Path) -> str:
    return baseline.r710.runtime.verify_sidecar(path)


def load_factor_panel(factor_id: str) -> pl.DataFrame:
    if factor_id != "asset_turnover_ttm":
        raise ValueError(f"R787 only supports asset_turnover_ttm: {factor_id}")
    pool = set(json.loads((ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json").read_text())["metrics"]["universe"]["selected_symbols"])
    income = pl.read_parquet(ROOT / "data/financials/income/part.parquet").filter(pl.col("symbol").is_in(pool)).select(
        "symbol", pl.col("period_end").cast(pl.Date), pl.col("announce_date").cast(pl.Date), "revenue"
    )
    balance = pl.read_parquet(ROOT / "data/financials/balance_sheet/part.parquet").filter(pl.col("symbol").is_in(pool)).select(
        "symbol", pl.col("period_end").cast(pl.Date), pl.col("announce_date").cast(pl.Date).alias("balance_announce_date"), "total_assets"
    )
    raw = income.join(balance, on=["symbol", "period_end"], how="inner").sort(["symbol", "period_end"])
    rows: list[dict[str, Any]] = []
    for symbol, group in raw.group_by("symbol"):
        values = list(group.sort("period_end").iter_rows(named=True))
        single_revenue: list[float | None] = []
        for index, row in enumerate(values):
            if row["revenue"] is None:
                single_revenue.append(None)
            elif row["period_end"].month == 3:
                single_revenue.append(float(row["revenue"]))
            elif index > 0:
                previous = values[index - 1]
                consecutive = (
                    row["period_end"].year - previous["period_end"].year,
                    row["period_end"].month - previous["period_end"].month,
                ) in ((0, 3), (1, -9))
                single_revenue.append(float(row["revenue"]) - float(previous["revenue"]) if consecutive and previous["revenue"] is not None else None)
            else:
                single_revenue.append(None)
        for index in range(3, len(values)):
            window = values[index - 3 : index + 1]
            if any(value is None for value in single_revenue[index - 3 : index + 1]):
                continue
            if any(
                (b["period_end"].year - a["period_end"].year, b["period_end"].month - a["period_end"].month)
                not in ((0, 3), (1, -9))
                for a, b in pairwise(window)
            ):
                continue
            lag = values[index - 4] if index >= 4 else None
            current = values[index]
            if lag is None or current["total_assets"] is None or lag["total_assets"] is None:
                continue
            average_assets = (float(current["total_assets"]) + float(lag["total_assets"])) / 2.0
            if average_assets <= 0:
                continue
            factor = sum(float(value) for value in single_revenue[index - 3 : index + 1]) / average_assets
            effective_candidates = [
                fundamentals.financial_pit_date(current["period_end"], current["announce_date"]),
                fundamentals.financial_pit_date(current["period_end"], current["balance_announce_date"]),
                fundamentals.financial_pit_date(lag["period_end"], lag["balance_announce_date"]),
            ]
            effective = max(effective_candidates)
            symbol_text = symbol[0] if isinstance(symbol, (tuple, list)) else symbol
            rows.append({"symbol": str(symbol_text), "effective": effective + timedelta(days=1), factor_id: factor})
    if not rows:
        raise RuntimeError("R787 asset turnover panel is empty")
    events = pl.DataFrame(rows).sort(["symbol", "effective"])
    prices = baseline.base()["candidate_panel"].select("symbol", "date", "industry_l1").filter(
        pl.col("industry_l1").is_null() | ~pl.col("industry_l1").is_in(["48", "49"])
    ).select("symbol", "date").sort(["symbol", "date"])
    joined = prices.join_asof(
        events,
        left_on="date",
        right_on="effective",
        by="symbol",
        strategy="backward",
        check_sortedness=False,
    )
    frame = joined.select("date", "symbol", factor_id).sort(["date", "symbol"])
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    coverage = float(frame.filter(pl.col("date").is_between(start, end)).select(pl.col(factor_id).is_not_null().mean()).item() or 0.0)
    if coverage < 0.75:
        raise RuntimeError(f"R787 asset turnover coverage too low: {coverage}")
    return frame


def _base_module() -> Any:
    path = ROOT / "scripts/research_r717_industry_profit_breadth.py"
    spec = importlib.util.spec_from_file_location("_r780_r717_base", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("R787 cannot load R717 base")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _module_direction(module: Any, research_id: str, factor_id: str, variant: str, direction: str) -> Any:
    original = module._module

    def build():
        m = original()
        m.engine.RESEARCH_ID = research_id
        m.engine.FACTOR_ID = factor_id
        m.engine.FACTOR_DIRECTION = direction
        m.engine.RAW_RANK_FIELD = f"_{research_id}_{factor_id}_{direction}_rank"
        m.engine.SCORE_FIELD = variant
        m.engine.BASELINE_SCORE_FIELD = CONTROL
        m.engine.CANDIDATE_VARIANT = variant
        m.engine.VARIANTS = (CONTROL, variant)
        m.engine.CANDIDATE_WEIGHT = WEIGHT
        m.control_engine.CANDIDATE_VARIANT = m.control_engine.SCORE_FIELD = CONTROL
        return m

    return build


def build_scores(factor_id: str, direction: str, variant: str) -> tuple[dict[str, Any], dict[str, Any]]:
    panel, base_scores, diagnostics = r715._base_frame()
    factor = load_factor_panel(factor_id)
    panel = panel.join(
        base_scores.select("date", "symbol", CONTROL),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    ).join(
        factor.select("date", "symbol", factor_id),
        on=["date", "symbol"],
        how="left",
        validate="1:1",
    )
    columns = r715._core_columns()
    numerator, denominator, core_score = r715._core_score(columns)
    cash_valid = pl.col("_r657_rank_cash_quality_residual").is_not_null()
    base_num = numerator + pl.when(cash_valid).then(0.25 * pl.col("_r657_rank_cash_quality_residual")).otherwise(0.0)
    base_den = denominator + pl.when(cash_valid).then(0.25).otherwise(0.0)
    checked = panel.with_columns(
        base_num.alias("_r780_base_num"),
        base_den.alias("_r780_base_den"),
        core_score.alias("core_score"),
        (base_num / base_den * 100.0).alias("_r780_base_check"),
    )
    max_diff = float(checked.select((pl.col("_r780_base_check") - pl.col(CONTROL)).abs().max()).item() or 0.0)
    if max_diff > 1e-10:
        raise RuntimeError(f"R787 baseline reconstruction mismatch: {max_diff}")
    raw_rank = f"_r780_{factor_id}_{direction}_rank"
    scored = checked.with_columns(
        r715.r652._directional_percentile_expr(factor_id, direction).cast(pl.Float64).alias(raw_rank)
    ).with_columns(
        r715.r664._composite_score_expr(
            numerator=pl.col("_r780_base_num"),
            denominator=pl.col("_r780_base_den"),
            candidate_rank=pl.col(raw_rank),
            candidate_weight=WEIGHT,
        ).alias(variant)
    )
    score_frame = scored.select("date", "symbol", CONTROL, variant).sort(["date", "symbol"])
    loaded = baseline._prepare_loaded(base_scores)
    prepared: dict[str, Any] = {}
    bindings: dict[str, Any] = {}
    for window, original in loaded["prepared_by_window"].items():
        item = loaded["p5"]._extend_prepared_with_panel(original, score_frame, [variant])
        prepared[window] = item
        bindings[window] = {**loaded["score_binding"][window], variant: baseline.r630.array_digest(item.market_data.fields[variant])}
    loaded["prepared_by_window"] = prepared
    loaded["score_binding"] = bindings
    loaded["panel"] = score_frame
    start, end = baseline.r710.runtime.OUTER_WINDOWS["full"]
    window = scored.filter(pl.col("date").is_between(start, end))
    coverage = float(window.select(pl.col(factor_id).is_not_null().mean()).item() or 0.0)
    diagnostics.update({
        "factor_panel": {"factor_id": factor_id, "coverage_full": coverage, "direction": direction},
        "baseline_reconstruction_max_abs_diff": max_diff,
        "factor_coverage_full": coverage,
        "quarterly_flags": {"not_applicable": True},
        "industry_breadth": {"not_applicable": True},
    })
    return loaded, diagnostics


def _report(metrics: dict[str, Any], research_id: str, factor_id: str, direction: str) -> str:
    point = metrics["selection"]["points"][0]
    lines = [
        f"# {research_id} {factor_id} {direction} raw 0.05",
        "",
        f"因子：`{factor_id}`；方向：{direction}；raw 排名，权重 0.05；缺失保持 null、保留 R714 对照分。",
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


def _study(module: Any, loaded: dict[str, Any], diagnostics: dict[str, Any], frozen: dict[str, Any], digest: str, factor_id: str, direction: str) -> Any:
    runs = module.formal_runs(loaded)
    metrics, attachments, _ = module.analyse(runs)
    metrics["design"] = frozen["parameters"]
    metrics["score_diagnostics"] = diagnostics
    selection = metrics["selection"]
    validation = metrics["validation_confirmation"]
    result = baseline.r708.engine.ResearchResultEnvelope(
        research_id=frozen["research_id"],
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
            "若训练增量或风险补偿失败，保留为历史负知识，不扩同轴参数、不反向、不残差、不激活组合。"
        ],
        output_policy=baseline.r710.runtime.output_policy(),
    )
    return baseline.r708.engine.publish_research_artifacts(
        ROOT / "data",
        preregistration_path=module.PREREG,
        result=result,
        markdown=_report(metrics, frozen["research_id"], factor_id, direction),
        operation=module.PREFIX + "_published",
        attachments=attachments,
    )


def preregistration_payload(
    module: Any,
    loaded: dict[str, Any],
    diagnostics: dict[str, Any],
    factor_id: str,
    direction: str,
    original_payload: Any,
) -> dict[str, Any]:
    del original_payload
    r714_result = ROOT / "data/factor_research/research/r714_financial_correction_replay_result.json"
    r714_prereg = ROOT / "data/factor_research/research/r714_financial_correction_replay_preregistration.json"
    r630_result = ROOT / "data/factor_research/research/r630_fixed_current_universe_evaluation_result.json"
    current_members = ROOT / "data/hs300/current_members.json"
    template = baseline._verified_template()
    payload = {
        **template,
        "research_id": module.RESEARCH_ID,
        "research_type": "diagnostic_simulation",
        "question": f"`{factor_id}` {direction} 方向 raw 0.05 能否在 R714 当前对照上提高成本后收益或提供可解释风险补偿？",
        "hypothesis": "非金融资产周转率高向若代表资产使用效率，固定 raw 0.05 应改善训练三折平均年化超额和复合收益；否则保留负知识。",
        "study_scope": "research_only",
        "runner": RUNNER,
        "runner_sha256": _sha(ROOT / RUNNER),
        "data_source": "local_R714_R630_asset_turnover",
        "input_hashes": {
            **template["input_hashes"],
            "r714_result_sha256": _verify_sidecar(r714_result),
            "r714_preregistration_sha256": _verify_sidecar(r714_prereg),
            "r630_result_sha256": _verify_sidecar(r630_result),
            "r630_selected_symbols_sha256": json.loads(r630_result.read_text())["metrics"]["universe"]["selected_symbols_sha256"],
            "current_members_sha256": _sha(current_members),
            "r787_runner_sha256": _sha(ROOT / RUNNER),
            "r787_test_sha256": _sha(ROOT / TEST_FILE),
            "r787_plan_sha256": _sha(ROOT / module.PLAN),
            "score_binding_sha256": baseline.r710.runtime.canonical_sha256(loaded["score_binding"]),
        },
        "parameters": {
            "plan": module.PLAN,
            "candidate_binding": {
                "factor_id": factor_id,
                "variant": module.CANDIDATE,
                "direction": direction,
                "weight": WEIGHT,
                "formula": "asset_turnover_ttm = TTM revenue / average(total_assets, total_assets_lag4); high raw 0.05; missing stays null.",
            },
            "coverage": diagnostics["factor_coverage_full"],
            "baseline_reconstruction_max_abs_diff": diagnostics["baseline_reconstruction_max_abs_diff"],
            "standard_validation": {
                "suite_version": "v1",
                "schema_version": 1,
                "status": "not_applicable",
                "reason": "固定 0.05 单因子研究，无参数选择。",
                "artifacts": [],
                "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
                "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
            },
            "source_results": {
                "r714_result": _verify_sidecar(r714_result),
                "r630_result": _verify_sidecar(r630_result),
            },
        },
        "sample": {"universe": "R630 fixed 283 symbols", "cutoff": "2026-11-05"},
        "execution": {
            "cost_multiplier": 2.0,
            "cost_stress_multiplier": 3.0,
            "cost_warning_multiplier": 5.0,
            "leverage": "none",
            "matching": "open_t+1",
            "max_exposure_pct": 1.0,
        },
        "gates": {
            "new_formal_run_count": 24,
            "replay_count": 0,
            "factor_promoted": False,
            "active_version": None,
            "known_limits": LIMITS,
        },
        "falsification_checks": [
            "训练选择只看 train：f1/f2/f3 平均增量年化超额 >0 且三折复合增量收益 >0 才 selection_eligible。",
            "训练入选后只做一次 validation 确认：validation 绝对超额 >0 且候选减对照 >0，否则记 train_selected_validation_unconfirmed。",
            "full 2x/3x 相对对照年化超额均须 >0；若 full Calmar < 对照且 2x 超额 <2.0%，记 no_risk_compensation。",
            "失败后关闭资产周转/资产效率轴，不测方向、权重、残差、行业中性、窗口或持有期网格。",
            "不联网、不采集、不做定时任务、不加杠杆、不做空、不激活组合。",
        ],
        "output_policy": {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    return baseline.r710.prior.ResearchPreregistration.model_validate(payload).model_dump(mode="json")


def _run_main(args: argparse.Namespace) -> None:
    research_id = args.research_id
    factor_id = args.factor_id
    direction = args.direction
    variant = args.variant
    module = _base_module()
    module.RESEARCH_ID = research_id
    module.RESEARCH_TYPE = "diagnostic_simulation"
    module.PREFIX = f"{research_id.lower()}_{factor_id}"
    module.RUNNER = RUNNER
    module.TEST_FILE = TEST_FILE
    module.PLAN = args.plan
    module.RESEARCH_PREREGISTRATION = f"data/factor_research/research/{module.PREFIX}_preregistration.json"
    module.PREREG = ROOT / module.RESEARCH_PREREGISTRATION
    module.CONTROL = CONTROL
    module.FACTOR_ID = factor_id
    module.CANDIDATE = variant
    module.RAW_RANK_FIELD = f"_{research_id}_{factor_id}_{direction}_rank"
    module.LIMITS = LIMITS
    module._module = _module_direction(module, research_id, factor_id, variant, direction)
    module.build_scores = lambda: build_scores(factor_id, direction, variant)
    original_payload = module.preregistration_payload
    module.preregistration_payload = lambda loaded, diagnostics: preregistration_payload(
        module, loaded, diagnostics, factor_id, direction, original_payload
    )
    module.study = lambda loaded, diagnostics, frozen, digest: _study(
        module, loaded, diagnostics, frozen, digest, factor_id, direction
    )
    module.report = lambda metrics: _report(metrics, research_id, factor_id, direction)

    loaded, diagnostics = module.build_scores()
    if args.design_check:
        print(json.dumps({
            "research_id": research_id,
            "factor_id": factor_id,
            "direction": direction,
            "variant": variant,
            "runs": len(module.run_rows(module._module())),
            "score_fingerprint": baseline.canonical_sha256(loaded["score_binding"]),
            "coverage": diagnostics["factor_coverage_full"],
            "baseline_reconstruction_max_abs_diff": diagnostics["baseline_reconstruction_max_abs_diff"],
            "standard_validation": {
                "suite_version": "v1",
                "schema_version": 1,
                "status": "not_applicable",
                "reason": "固定 0.05 单因子研究，无参数选择。",
                "artifacts": [],
                "gbm": {"required": False, "status": "not_applicable", "reason": "无路径选择"},
                "parameter_mc": {"required": False, "status": "not_applicable", "reason": "不重采样"},
            },
            "candidate_fields": {
                "variant_fields": [CONTROL, variant],
                "all_present": variant in loaded["panel"].columns and CONTROL in loaded["panel"].columns,
            },
        }, ensure_ascii=False))
        return
    if args.freeze_preregistration:
        raw = (json.dumps(module.preregistration_payload(loaded, diagnostics), ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        baseline.r710.source.engine._write_immutable(module.PREREG, raw)
        print(research_id, module.PREREG)
        return
    frozen = json.loads(module.PREREG.read_bytes())
    digest = _verify_sidecar(module.PREREG)
    current = module.preregistration_payload(loaded, diagnostics)
    if {**current, "created_at": frozen["created_at"]} != frozen:
        raise ValueError(f"{research_id} binding drift")
    if args.preflight:
        print(research_id, digest, "preflight pass")
        return
    publication = module.study(loaded, diagnostics, frozen, digest)
    print(publication.ledger_record_id, publication.result_sha256)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    for action in ("design-check", "freeze-preregistration", "preflight", "run"):
        group.add_argument("--" + action, action="store_true")
    parser.add_argument("--research-id", default="R787")
    parser.add_argument("--factor-id", required=True)
    parser.add_argument("--direction", default="low")
    parser.add_argument("--variant", default="")
    parser.add_argument("--plan", default="")
    args = parser.parse_args(argv)
    if not args.variant:
        args.variant = f"static13_cq_{args.factor_id}_{args.direction}_w0p05"
    if not args.plan:
        args.plan = f"docs/research-audits/{date.today().isoformat()}-{args.research_id.lower()}-{args.factor_id}-plan.md"
    _run_main(args)


if __name__ == "__main__":
    main()
