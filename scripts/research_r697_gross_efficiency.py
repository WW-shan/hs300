#!/usr/bin/env python3
"""R697: quarterly gross profit efficiency, one fixed high raw tilt on K7."""

import importlib.util
from pathlib import Path

import polars as pl
from research_r696_gap_recovery import _run_candidate

ROOT = Path(__file__).resolve().parents[1]
RESEARCH_ID = "R697"
RESEARCH_TYPE = "diagnostic_simulation"
PREFIX = "r697_gross_efficiency"
RUNNER = "scripts/research_r697_gross_efficiency.py"
RESEARCH_PREREGISTRATION = (
    "data/factor_research/research/r697_gross_efficiency_preregistration.json"
)
PLAN = "docs/research-audits/2026-12-14-r696-r697-plan.md"
CANDIDATE_VARIANT = "gross_efficiency_high_raw_w0p05"
SOURCES = (
    "r575_untapped_incremental_screen",
    "r594_new_financial_conditioner_ic_prescreen",
    "r630_fixed_current_universe_evaluation",
    "r662r5_recovery",
    "r668_revenue_growth_increment",
    "r673a_runtime_score_weight_recovery",
    "r695_window_reset",
)
TITLE = "毛利对存货与应收占用的效率改善"
FORMULA = "单季营业收入减营业成本，除以期末存货与应收账款之和，再减上年同季比率。"
HYPOTHESIS = "单位经营资金创造的毛利同比增加，可能表明增长效率提高。加入 K7 后两项训练增量均为正。"
LIMITS = [
    "固定当前 283 只，历史至 2026-11-05，有幸存者、重复选择和行业回填偏差。",
    "2021–2024 年收入表全部触发公告日期回退。存在修订和可见日重建偏差，不是严格历史时点数据。",
    "新收入表生效后等待对应报表齐备。整期收入表缺报可能沿用旧报告。排除金融与未知行业，小分母和占用收缩也能推高比率。",
    "仅本地历史诊断，不采集、同步、定时运行、激活或生成订单与纸面目标。",
]


def _private_round():
    # R691 owns a private R690 CLI and R686/R675 scoring chain. Never edit shared imports.
    spec = importlib.util.spec_from_file_location(
        "_r697_round", ROOT / "scripts/research_r691_peer_amount_resilience.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.RESEARCH_ID, module.RUNNER, module.PREFIX = RESEARCH_ID, RUNNER, PREFIX
    module.RESEARCH_PREREGISTRATION, module.PLAN = RESEARCH_PREREGISTRATION, PLAN
    module.SOURCES, module.HYPOTHESIS, module.LIMITS = SOURCES, HYPOTHESIS, LIMITS
    module.CANDIDATE_VARIANT = CANDIDATE_VARIANT
    module.base = module._private_round()
    module.adapter, module.engine = module.base.round_adapter, module.base.engine
    module.engine.FACTOR_ID = "r697_raw"
    return module


prior = _private_round()
base, adapter, engine, runtime = prior.base, prior.adapter, prior.engine, prior.runtime


def selection_protocol():
    return {
        **base.selection_protocol(),
        "version": "r697_gross_efficiency_return_first_v1",
    }


prior.selection_protocol = adapter.selection_protocol = engine.selection_protocol = (
    selection_protocol
)


def _r697_reports(symbols: list[str]) -> pl.DataFrame:
    from app.backtest import fundamentals as financial

    def load(table, short, columns):
        frame = financial._load_optional_table(ROOT / "data", table, short, columns)
        if frame is None:
            raise RuntimeError(f"R697 missing {table} or required fields")
        return frame.filter(pl.col("symbol").is_in(symbols))

    income = load("income", "income", ["revenue", "operating_costs"])
    balance = load("balance_sheet", "balance", ["inventory", "accounts_receivable"])
    period = pl.col("period_end")
    quarter = period.dt.year() * 4 + period.dt.quarter()
    announced = pl.col("_announce_income")
    # Only the two income flows require the preceding YTD filing outside Q1.
    flow_date = (
        pl.when(period.dt.quarter() == 1)
        .then(announced)
        .otherwise(pl.max_horizontal(announced, announced.shift().over("symbol")))
    )
    reports = income.with_columns(
        quarter.alias("q"),
        financial._quarterly_flow("revenue").alias("sales"),
        financial._quarterly_flow("operating_costs").alias("cost"),
        flow_date.alias("flow_date"),
    ).join(balance, on=["symbol", "period_end"], how="left", validate="1:1")
    sales, cost = pl.col("sales"), pl.col("cost")
    capital = pl.col("inventory") + pl.col("accounts_receivable")
    valid = (
        pl.all_horizontal(
            [
                pl.col(k).is_finite() & (pl.col(k) > 0)
                for k in ("sales", "cost", "inventory", "accounts_receivable")
            ]
        )
        & capital.is_finite()
    )
    gross = sales - cost
    reports = reports.select(
        "symbol",
        "period_end",
        "q",
        "_announce_income",
        sales,
        (gross / sales).alias("margin"),
        pl.when(valid).then(gross / capital).alias("efficiency"),
        pl.max_horizontal("flow_date", "_announce_balance").alias("required"),
    )
    # Pair exact fiscal quarters before collapsing FY and Q1 published on the same day.
    paired = reports.join(
        reports.select(
            "symbol", pl.col("q") + 4, "sales", "margin", "efficiency", "required"
        ),
        on=["symbol", "q"],
        how="left",
        suffix="_ly",
        validate="1:1",
    ).with_columns(
        pl.max_horizontal("required", "required_ly").alias("_r697_required"),
        (pl.col("efficiency") - pl.col("efficiency_ly")).alias("r697_raw"),
        (sales / pl.col("sales_ly") - 1).alias("_r697_sales_growth"),
        (pl.col("margin") - pl.col("margin_ly")).alias("_r697_margin_change"),
    )
    # A new income report supersedes the old score even if its balance is still pending.
    events = financial._latest_effective_snapshot(
        paired,
        "_announce_income",
        ["_r697_required", "r697_raw", "_r697_sales_growth", "_r697_margin_change"],
    )
    return events.filter(period == period.cum_max().over("symbol"))


def r697_feature_panel(quotes: pl.DataFrame) -> pl.DataFrame:
    events = _r697_reports(quotes["symbol"].unique().to_list())
    daily = (
        quotes.select("date", "symbol", "industry_l1")
        .sort("symbol", "date")
        .join_asof(
            events,
            left_on="date",
            right_on="_effective",
            by="symbol",
            strategy="backward",
            check_sortedness=False,
        )
    )
    industry = (
        pl.col("industry_l1").cast(pl.String).str.strip_chars().str.to_lowercase()
    )
    fields = ["r697_raw", "_r697_sales_growth", "_r697_margin_change"]
    valid = (
        ~industry.is_in(["", "48", "49", "unknown"])
        & (pl.col("date") > pl.col("_r697_required"))
        & pl.all_horizontal(pl.col(fields).is_finite())
    )
    return daily.select("date", "symbol", pl.when(valid).then(pl.col(fields))).sort(
        "date", "symbol"
    )


def _load_candidate_prepared():
    loaded = runtime._load_prepared(ROOT)
    quotes = loaded["candidate_panel"]
    features = r697_feature_panel(quotes)
    panel = loaded["panel"].join(
        features, on=["date", "symbol"], how="left", validate="1:1"
    )
    scored, diag = engine._materialize_candidate_scores(panel)
    if any(
        row["candidate_coverage"] <= 0 or row["score_coverage"] != 1
        for row in diag["windows"].values()
    ):
        raise RuntimeError("R697 missing candidate window or incomplete score")
    prepared, matrix, binding = engine._extend_prepared(loaded, scored)
    train = engine._window_rows(scored, *runtime.OUTER_WINDOWS["train"])
    references = {
        "K7": runtime.SCORE_FIELD,
        "单季毛利率同比变化": "_r697_margin_change",
        "单季销售同比": "_r697_sales_growth",
    }
    correlations = {
        k: adapter._daily_correlation(train, engine.FACTOR_ID, v)
        for k, v in references.items()
    }
    return {
        **loaded,
        "panel": scored,
        "prepared_by_window": prepared,
        "prepared_matrix": matrix,
        "score_binding": binding,
        "score_fingerprint": runtime.canonical_sha256(binding),
        "score_diagnostics": diag,
        "train_daily_rank_correlations": correlations,
    }


def _preregistration_payload(loaded=None):
    payload = prior._preregistration_payload(loaded or _load_candidate_prepared())
    hashes = payload["input_hashes"]
    for item in ("runner", "test", "plan"):
        hashes[f"r697_{item}_sha256"] = hashes.pop(f"r691_{item}_sha256")
    parameters = payload["parameters"]
    path = Path(prior.__file__).relative_to(ROOT).as_posix()
    parameters["bound_research_helpers"][path] = {
        "owner_research_id": RESEARCH_ID,
        "role": "K7 preregistration",
        "sha256": runtime.sha256(ROOT / path),
    }
    helper = "scripts/research_r696_gap_recovery.py"
    parameters["bound_research_helpers"][helper] = {
        "owner_research_id": RESEARCH_ID,
        "role": "K7 execution and reporting",
        "sha256": runtime.sha256(ROOT / helper),
    }
    for key, file in {
        "fundamentals": "backend/app/backtest/fundamentals.py",
        "income": "data/financials/income/part.parquet",
        "balance_sheet": "data/financials/balance_sheet/part.parquet",
        "industry": "data/factor_research/research/r526_unified_pit_bundle_window/industry_history.parquet",
    }.items():
        hashes[f"r697_{key}_sha256"] = runtime.sha256(ROOT / file)
    history = {
        k: base.RESEARCH_DIR / f"{k}.json"
        for k in (
            "r383_financial_operating_efficiency_2026-11-21",
            "r384_financial_operating_efficiency_improvement_2026-11-21",
            "r468_operating_efficiency_sleeve_2026-11-22",
        )
    }
    for key, file in history.items():
        hashes[key] = parameters["source_results"][key] = runtime.verify_sidecar(file)
    payload["question"] = TITLE + "能否提高 K7 的成本后训练收益？"
    parameters["candidate_binding"] = {
        **engine.candidate_spec(),
        "formula": FORMULA,
        "excluded_industries": ["48", "49", "unknown"],
        "required_lag_quarters": 4,
        "cross_section_min": 30,
        "pit_status": "reconstruction_proxy",
        "direction_source": "economic hypothesis without IC selection",
    }
    return engine.ResearchPreregistration.model_validate(payload).model_dump(
        mode="json"
    )


def _run():
    return _run_candidate(
        base, adapter, _load_candidate_prepared, TITLE, FORMULA, HYPOTHESIS, LIMITS
    )


base._preregistration_payload = _preregistration_payload
base._run = _run

if __name__ == "__main__":
    raise SystemExit(base.main())
