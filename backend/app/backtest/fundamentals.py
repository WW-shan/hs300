"""财务因子: 基于本地财务快照的点时 (point-in-time) 无未来函数接入。

数据契约:
- 输入为 data/financials/{metrics,income,balance_sheet,cash_flow}/part.parquet;
- ``metrics`` 是基础快照; ``income`` / ``balance_sheet`` / ``cash_flow`` 用于
  TTM 派生 (``ocf_ni`` / ``accrual`` / ``ocf_debt`` / ``core_earnings_ratio``),
  缺失时派生因子保持 null;
- 原始 ``announce_date`` 保留用于审计, 但历史源字段常是"最后更新日"而非首次
  披露日 (实测 2021~2025H1 中位滞后约 412 天)。引擎优先使用可信首次公告日,
  否则按 ``financial_pit_date`` 归一: 法定截止日前及截止日后 180 天内保留实际日;
  比较报告覆盖、缺失或早于报告期时回退至"截止日 + 3 个自然日"。
  同股票、同报告期存在多次公告时，后续修订只按本次公告日生效。
  法定截止日: Q1=4/30, H1=8/31, Q3=10/31, FY=次年 4/30。
- 派生因子按各自依赖表的最晚 PIT 日生效:
  * ocf_ni = max(metrics, cash_flow);
  * accrual = max(metrics, cash_flow, balance_sheet);
  * ocf_debt = max(cash_flow, balance_sheet);
  * debt_ratio_latest = balance_sheet (缺失时退回 metrics);
  * core_earnings_ratio = TTM 营业利润 / TTM 利润总额, 利润总额<=0 或季度不完整时为空;
  * inventory_turnover_ttm / receivable_turnover_ttm = TTM 流量 / 当前与
    一年前资产负债项目的平均值, 依赖四个连续利润表季度以及两期资产负债表。
- 因子只在 **严格晚于生效日的交易日** 才有值 (公告多在盘后发布, 保守取 T+1),
  此前保持 null; 无财务数据一律 null, 绝不填 0。
- TTM: 累计值(YTD)按同财年连续季度差分还原单季, 再滚动 4 季求和;
  季度缺口时不使用累计值硬凑, 该窗口保持 null。

性能:
- 财务表约 12 万行/表, 读取与窗口计算为毫秒级; 矩阵路径仅在请求该因子时
  物化一张 float32 TxN 矩阵。
"""
from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path
from types import MappingProxyType
from typing import Any

import numpy as np
import polars as pl

from app.data_quality.report_dates import report_day, with_announcement_date
from app.services.financial_versions import ReportConflictError

logger = logging.getLogger(__name__)

PIT_FALLBACK_BUFFER_DAYS = 3
COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE = 180
_FIRST_ANNOUNCEMENT_COLUMNS = ("first_announce_date", "initial_announce_date")

# 单表基础财务因子: 因子名 -> (快照列名, 是否除以收盘价, 生效日列)
# price_ratio=True 使用面板中的原始收盘价; 没有 raw_close 时兼容回退 close。
BASE_FUNDAMENTAL_FACTORS: dict[str, dict[str, Any]] = {
    "pb_latest": {"column": "bps", "price_ratio": True, "announce_column": "_announce_metrics"},
    "ep_latest": {
        "column": "eps_basic",
        "price_ratio": False,
        "inverse_price_ratio": True,
        "announce_column": "_announce_metrics",
    },
    "roe_latest": {"column": "roe", "price_ratio": False, "announce_column": "_announce_metrics"},
    "gross_margin_latest": {"column": "gross_margin", "price_ratio": False, "announce_column": "_announce_metrics"},
    "net_margin_latest": {"column": "net_margin", "price_ratio": False, "announce_column": "_announce_metrics"},
    "revenue_yoy_latest": {"column": "revenue_yoy", "price_ratio": False, "announce_column": "_announce_metrics"},
    "net_income_yoy_latest": {"column": "net_income_yoy", "price_ratio": False, "announce_column": "_announce_metrics"},
    "debt_ratio_latest": {"column": "debt_to_asset_ratio", "price_ratio": False, "announce_column": "_announce_debt_ratio"},
}

# 多表 TTM 派生因子
DERIVED_FUNDAMENTAL_FACTORS: dict[str, dict[str, Any]] = {
    "ocf_ni": {"column": "ocf_ni", "price_ratio": False, "announce_column": "_announce_ocf_ni"},
    "accrual": {"column": "accrual", "price_ratio": False, "announce_column": "_announce_accrual"},
    "roa_ttm": {"column": "roa_ttm", "price_ratio": False, "announce_column": "_announce_roa_ttm"},
    "operating_margin_ttm": {
        "column": "operating_margin_ttm",
        "price_ratio": False,
        "announce_column": "_announce_operating_margin_ttm",
    },
    "ocf_debt": {"column": "ocf_debt", "price_ratio": False, "announce_column": "_announce_ocf_debt"},
    "core_earnings_ratio": {
        "column": "core_earnings_ratio",
        "price_ratio": False,
        "announce_column": "_announce_core_earnings",
    },
    "inventory_turnover_ttm": {
        "column": "inventory_turnover_ttm",
        "price_ratio": False,
        "announce_column": "_announce_inventory_turnover_ttm",
    },
    "receivable_turnover_ttm": {
        "column": "receivable_turnover_ttm",
        "price_ratio": False,
        "announce_column": "_announce_receivable_turnover_ttm",
    },
    "inventory_turnover_improvement_yoy": {
        "column": "inventory_turnover_improvement_yoy",
        "price_ratio": False,
        "announce_column": "_announce_inventory_turnover_improvement_yoy",
    },
    "receivable_turnover_improvement_yoy": {
        "column": "receivable_turnover_improvement_yoy",
        "price_ratio": False,
        "announce_column": "_announce_receivable_turnover_improvement_yoy",
    },
    "receivable_growth_minus_revenue_growth": {
        "column": "receivable_growth_minus_revenue_growth",
        "price_ratio": False,
        "announce_column": "_announce_receivable_growth_minus_revenue_growth",
    },
    "inventory_growth_minus_cogs_growth": {
        "column": "inventory_growth_minus_cogs_growth",
        "price_ratio": False,
        "announce_column": "_announce_inventory_growth_minus_cogs_growth",
    },
    "sales_expense_ratio_ttm_low": {
        "column": "sales_expense_ratio_ttm_low",
        "price_ratio": False,
        "announce_column": "_announce_sales_expense_ratio_ttm_low",
    },
    "management_expense_ratio_ttm_low": {
        "column": "management_expense_ratio_ttm_low",
        "price_ratio": False,
        "announce_column": "_announce_management_expense_ratio_ttm_low",
    },
    "ocf_to_revenue_ttm": {
        "column": "ocf_to_revenue_ttm",
        "price_ratio": False,
        "announce_column": "_announce_ocf_to_revenue_ttm",
    },
    "fcf_proxy_to_revenue_ttm": {
        "column": "fcf_proxy_to_revenue_ttm",
        "price_ratio": False,
        "announce_column": "_announce_fcf_proxy_to_revenue_ttm",
    },
    "cash_to_assets_latest": {
        "column": "cash_to_assets_latest",
        "price_ratio": False,
        "announce_column": "_announce_cash_to_assets_latest",
    },
    "cash_to_liabilities_latest": {
        "column": "cash_to_liabilities_latest",
        "price_ratio": False,
        "announce_column": "_announce_cash_to_liabilities_latest",
    },
    "payables_to_cogs_ttm": {
        "column": "payables_to_cogs_ttm",
        "price_ratio": False,
        "announce_column": "_announce_payables_to_cogs_ttm",
    },
    "net_margin_stability_8q_low": {
        "column": "net_margin_stability_8q_low",
        "price_ratio": False,
        "announce_column": "_announce_net_margin_stability_8q_low",
    },
    "cash_buffer_improvement_yoy": {
        "column": "cash_buffer_improvement_yoy",
        "price_ratio": False,
        "announce_column": "_announce_cash_buffer_improvement_yoy",
    },
    "net_debt_to_equity_improvement_yoy": {
        "column": "net_debt_to_equity_improvement_yoy",
        "price_ratio": False,
        "announce_column": "_announce_net_debt_to_equity_improvement_yoy",
    },
    "asset_turnover_ttm": {
        "column": "asset_turnover_ttm",
        "price_ratio": False,
        "announce_column": "_announce_asset_turnover_ttm",
    },
}

FUNDAMENTAL_FACTORS: dict[str, dict[str, Any]] = {
    **BASE_FUNDAMENTAL_FACTORS,
    **DERIVED_FUNDAMENTAL_FACTORS,
}
FUNDAMENTAL_FACTOR_NAMES = frozenset(FUNDAMENTAL_FACTORS)
DERIVED_FUNDAMENTAL_FACTOR_NAMES = frozenset(DERIVED_FUNDAMENTAL_FACTORS)


def _statutory_deadline(period_end: date) -> date:
    """A 股定期报告法定披露截止日 (保守口径)。"""
    if period_end.month == 3:
        return date(period_end.year, 4, 30)
    if period_end.month == 6:
        return date(period_end.year, 8, 31)
    if period_end.month == 9:
        return date(period_end.year, 10, 31)
    if period_end.month == 12:
        return date(period_end.year + 1, 4, 30)
    # 非标准报告期: 给 120 天缓冲, 仍保持确定性
    return period_end + timedelta(days=120)


def financial_pit_date(
    period_end: date,
    announce_date: date | None,
    first_announce_date: date | None = None,
) -> date:
    """把原始公告日归一为可用于回测的 PIT 生效日。

    原始源在历史期会把 "最新公告日期" 写成后续更新的日期 (实测晚约一年)。
    有可信首次公告日时优先使用它；否则保留法定截止日前或截止日后 180 天内的
    真实公告，只有疑似比较报告覆盖、缺失或早于报告期的日期才回退。
    """
    deadline = _statutory_deadline(period_end)
    fallback = deadline + timedelta(days=PIT_FALLBACK_BUFFER_DAYS)
    if first_announce_date is not None and first_announce_date > period_end:
        return first_announce_date
    if (
        announce_date is not None
        and announce_date > period_end
        and announce_date <= deadline + timedelta(days=COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE)
    ):
        return announce_date
    return fallback


def _deadline_expr() -> pl.Expr:
    year = pl.col("period_end").dt.year()
    month = pl.col("period_end").dt.month()
    return (
        pl.when(month == 3).then(pl.date(year, 4, 30))
        .when(month == 6).then(pl.date(year, 8, 31))
        .when(month == 9).then(pl.date(year, 10, 31))
        .when(month == 12).then(pl.date(year + 1, 4, 30))
        .otherwise(pl.col("period_end") + pl.duration(days=120))
    )


def _pit_expr(announce_column: str, first_announce_column: str | None = None) -> pl.Expr:
    deadline = _deadline_expr()
    raw = pl.col(announce_column)
    fallback = deadline + pl.duration(days=PIT_FALLBACK_BUFFER_DAYS)
    cutoff = deadline + pl.duration(days=COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE)
    valid_first = None
    if first_announce_column is not None:
        first = pl.col(first_announce_column)
        valid_first = first.is_not_null() & (first > pl.col("period_end"))
    valid_raw = (
        raw.is_not_null()
        & (raw > pl.col("period_end"))
        & (raw <= cutoff)
    )
    expression = pl.when(valid_raw).then(raw).otherwise(fallback)
    if valid_first is not None:
        expression = pl.when(valid_first).then(first).otherwise(expression)
    return (
        expression
    )


def _first_announcement(frame: pl.DataFrame) -> pl.Expr:
    # 切换数据源后，历史与新增记录可分别使用不同列名，必须逐行选择。
    return pl.coalesce(
        *(report_day(name) for name in _FIRST_ANNOUNCEMENT_COLUMNS if name in frame.columns),
        pl.lit(None, dtype=pl.Date),
    )


def _finite_report_values(columns: set[str]) -> pl.Expr:
    """先剔除非有限数，避免无穷大的资产等分母在计算比率时产生虚假的零值。"""
    values = pl.col(sorted(columns)).cast(pl.Float64, strict=False)
    return pl.when(values.is_finite()).then(values)


def _observed_announcement() -> pl.Expr:
    raw = pl.col("_raw_announce")
    first = pl.col("_raw_first_announce")
    return (
        pl.when(raw > pl.col("period_end")).then(raw)
        .when(first > pl.col("period_end")).then(first)
    )


def _first_version() -> pl.Expr:
    return _observed_announcement().min().over("symbol", "period_end")


def summarize_financial_pit_vintage(
    df: pl.DataFrame,
    *,
    reject_clamped_restatements: bool = False,
) -> dict[str, int | float]:
    """分类财务公告日期，量化真实晚报与比较报告覆盖污染。

    ``first_announce_date`` 和 ``initial_announce_date`` 都被视为可信首次公告。
    缺失或非法报告期无法证明 PIT 时归入 ``missing_or_invalid_clamped``。
    """
    categories = {
        "exact_within_deadline": 0,
        "genuine_late_filing": 0,
        "comparative_overwrite_clamped": 0,
        "missing_or_invalid_clamped": 0,
    }
    if df.is_empty():
        return {**categories, "total": 0}
    df = with_announcement_date(df)

    def day(name: str) -> pl.Expr:
        return report_day(name) if name in df.columns else pl.lit(None, dtype=pl.Date)

    dates = df.with_columns(
        day("period_end").alias("period_end"),
        day("announce_date").alias("_raw_announce"),
        _first_announcement(df).alias("_raw_first_announce"),
    )
    revision = pl.lit(False)
    if "symbol" in df.columns:
        revision = pl.col("symbol").is_not_null() & (_observed_announcement() > _first_version())
    deadline = _deadline_expr()
    cutoff = deadline + pl.duration(days=COMPARATIVE_OVERWRITE_MIN_DAYS_AFTER_DEADLINE)
    first = pl.col("_raw_first_announce")
    observed = pl.when(first > pl.col("period_end")).then(first).otherwise(_observed_announcement())
    counts = dates.select(
        pl.when(revision).then(pl.lit("revision"))
        .when(observed.is_null()).then(pl.lit("missing_or_invalid_clamped"))
        .when(observed <= deadline).then(pl.lit("exact_within_deadline"))
        .when((first > pl.col("period_end")) | (observed <= cutoff)).then(pl.lit("genuine_late_filing"))
        .otherwise(pl.lit("comparative_overwrite_clamped")).alias("category")
    ).group_by("category").len()
    categories.update(dict(counts.iter_rows()))

    if reject_clamped_restatements and categories["comparative_overwrite_clamped"]:
        raise ValueError(
            "financial PIT contains comparative-overwrite rows: "
            f"{categories['comparative_overwrite_clamped']}"
        )
    return {**categories, "total": sum(categories.values())}


def _rowwise_max_dates(*columns: str, prior: tuple[str, ...] = ()) -> pl.Expr:
    """本期依赖表全部披露后才发布。历史修订可推迟生效，缺基期时仍发布本期空值。"""
    published = pl.all_horizontal(pl.col(list(columns)).is_not_null())
    return pl.when(published).then(pl.max_horizontal(*columns, *prior))


def _version_gate() -> pl.Expr:
    """仅首份记录允许按法定日估算。修订使用本次公告日，即便记录共用首次公告日。"""
    observed = _observed_announcement()
    first = _first_version()
    return (
        pl.when(pl.col("period_end").is_null()).then(pl.coalesce("_raw_first_announce", "_raw_announce"))
        .when(observed > first).then(observed)
        # 有有效公告的报告期，异常日期不能借估算日覆盖真实版本。
        .when(observed.is_null() & first.is_not_null()).then(None)
        .otherwise(_pit_expr("_raw_announce", "_raw_first_announce"))
    )


def _sorted_versions(frame: pl.DataFrame, source: str) -> pl.DataFrame:
    gate = f"_announce_{source}"
    keys = ["symbol", "period_end", gate]
    frame = frame.filter(pl.col(gate).is_not_null()).unique(maintain_order=True).sort(keys)
    conflicts = frame.filter(
        pl.col("period_end").is_not_null() & pl.struct(keys).is_duplicated()
    )
    if not conflicts.is_empty():
        row = conflicts.row(0, named=True)
        raise ReportConflictError(
            f"{row['symbol']} {source} {row['period_end']} 在 {row[gate]} 的公告版本冲突，请核对原始财报"
        )
    return frame


def _coalesce_full_join_keys(frame: pl.DataFrame, suffix: str) -> pl.DataFrame:
    """合并 full join 两侧的 key 列 (Polars 对未匹配右行会放 *_suffix)。"""
    right_symbol = f"symbol{suffix}"
    right_period = f"period_end{suffix}"
    expressions = []
    if right_symbol in frame.columns:
        expressions.append(pl.coalesce([pl.col("symbol"), pl.col(right_symbol)]).alias("symbol"))
    if right_period in frame.columns:
        expressions.append(pl.coalesce([pl.col("period_end"), pl.col(right_period)]).alias("period_end"))
    drop_columns = [column for column in (right_symbol, right_period) if column in frame.columns]
    return frame.with_columns(expressions).drop(drop_columns) if expressions else frame


def _read_parquet(path: Path, table: str) -> pl.DataFrame | None:
    if not path.exists():
        return None
    try:
        return with_announcement_date(pl.read_parquet(path, glob=False))
    except Exception as exc:  # noqa: BLE001 - 数据源文件损坏时按缺失处理
        logger.warning("读取财务表 %s 失败: %s", table, exc)
        return None


def _load_optional_table(
    data_dir: Path,
    table: str,
    short_name: str,
    value_columns: list[str],
    *,
    optional_columns: list[str] | None = None,
) -> pl.DataFrame | None:
    """读取可选侧表并计算该表自己的 PIT 生效日。

    新资产项目以可选列加载: 旧 Parquet 缺少这些列时只让依赖它们的新因子
    保持 null, 不能让同一张表上的既有财务因子整体失效。
    """
    frame = _read_parquet(data_dir / "financials" / table / "part.parquet", table)
    if frame is None:
        return None
    dates = {"announce_date", *_FIRST_ANNOUNCEMENT_COLUMNS}.intersection(frame.columns)
    required = {"symbol", "period_end"}
    optional = set(value_columns) | set(optional_columns or ())
    if not required.issubset(frame.columns) or not optional.intersection(frame.columns):
        logger.debug("财务侧表 %s 缺少列: %s", table, sorted(required - set(frame.columns)))
        return None
    if not dates:
        logger.debug("财务侧表 %s 缺少公告日期列", table)
        return None
    selected = required | dates | (optional & set(frame.columns))
    loaded = frame.select(sorted(selected))
    missing_optional = optional - set(frame.columns)
    if missing_optional:
        loaded = loaded.with_columns([
            pl.lit(None, dtype=pl.Float64).alias(column)
            for column in sorted(missing_optional)
        ])
    date_expressions = [
        report_day("period_end").alias("period_end"),
        _first_announcement(loaded).alias("_raw_first_announce"),
    ]
    if "announce_date" in loaded.columns:
        date_expressions.append(
            report_day("announce_date").alias("_raw_announce")
        )
    else:
        date_expressions.append(pl.lit(None, dtype=pl.Date).alias("_raw_announce"))
    loaded = (
        loaded
        .filter(
            pl.col("symbol").is_not_null()
            & pl.col("period_end").is_not_null()
            & pl.any_horizontal(pl.col(sorted(dates)).is_not_null())
        )
        .with_columns(date_expressions)
        .filter(pl.col("period_end").is_not_null() & pl.coalesce("_raw_announce", "_raw_first_announce").is_not_null())
        .with_columns([
            _finite_report_values(optional),
            _version_gate().alias(f"_announce_{short_name}"),
            pl.col("_raw_first_announce").alias("first_announce_date"),
        ])
    )
    drop_columns = [
        column
        for column in ("_raw_announce", "_raw_first_announce", "announce_date", "initial_announce_date")
        if column in loaded.columns
    ]
    return loaded.drop(drop_columns).sort(["symbol", "period_end", f"_announce_{short_name}"])


def _load_metrics_snapshot(data_dir: Path) -> pl.DataFrame | None:
    frame = _read_parquet(data_dir / "financials" / "metrics" / "part.parquet", "metrics")
    if frame is None:
        return None
    base_columns = {spec["column"] for spec in BASE_FUNDAMENTAL_FACTORS.values()}
    derived_inputs = {"revenue", "net_income"}
    dates = {"announce_date", *_FIRST_ANNOUNCEMENT_COLUMNS}.intersection(frame.columns)
    values = base_columns | derived_inputs
    if "symbol" not in frame.columns or not values.intersection(frame.columns):
        logger.warning("财务指标快照缺少标的或可用的指标列")
        return None
    if not dates:
        logger.warning("财务指标快照缺少公告日期列")
        return None
    has_period_end = "period_end" in frame.columns
    # 自定义源可以只映射部分指标。只把缺列对应的因子置空，其他列继续按本表公告日生效。
    selected = {"symbol", "period_end"} | dates | values
    metrics = frame.select(sorted(selected.intersection(frame.columns))).with_columns(
        pl.lit(None, dtype=pl.Float64).alias(column) for column in sorted(values - set(frame.columns))
    )
    if "announce_date" not in metrics.columns:
        metrics = metrics.with_columns(pl.lit(None, dtype=pl.Utf8).alias("announce_date"))
    metrics = (
        metrics
        .filter(pl.col("symbol").is_not_null() & pl.any_horizontal(pl.col(sorted(dates)).is_not_null()))
        .with_columns([
            report_day("announce_date").alias("_raw_announce"),
            _first_announcement(metrics).alias("first_announce_date"),
        ])
        .with_columns(
            pl.when(pl.col("_raw_announce").is_not_null())
            .then(pl.col("_raw_announce").cast(pl.Utf8))
            .otherwise(pl.col("announce_date").cast(pl.Utf8).str.slice(0, 10))
            .alias("announce_date")
        )
    )
    metrics = metrics.drop("initial_announce_date", strict=False).with_columns(
        pl.col("first_announce_date").alias("_raw_first_announce")
    )
    if has_period_end:
        metrics = metrics.with_columns(
            report_day("period_end").alias("period_end")
        )
        metrics = metrics.with_columns(
            _version_gate().alias("_announce_metrics")
        )
    else:
        # 兼容旧快照: 没有报告期时无法做截止日回退, 沿用原始公告日。
        metrics = metrics.with_columns(
            pl.lit(None, dtype=pl.Date).alias("period_end"),
            pl.coalesce([pl.col("_raw_first_announce"), pl.col("_raw_announce")]).alias("_announce_metrics"),
        )
    metrics = (
        metrics.filter(pl.coalesce("_raw_announce", "_raw_first_announce").is_not_null())
        .drop("_raw_announce", "_raw_first_announce")
        .with_columns(_finite_report_values(values))
    )
    if has_period_end:
        metrics = metrics.filter(pl.col("period_end").is_null() | (pl.col("period_end") <= pl.col("_announce_metrics")))
    return metrics.with_columns(
        pl.when(pl.col("bps") <= 0).then(None).otherwise(pl.col("roe")).alias("roe")
    )


def _quarterly_flow(column: str) -> pl.Expr:
    """累计值(YTD)差分为单季值; 只用连续季度, 缺口保持 null。"""
    period_index = pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()
    previous_index = period_index.shift(1).over("symbol")
    consecutive = (period_index - previous_index) == 1
    previous = pl.col(column).shift(1).over("symbol")
    return (
        pl.when(pl.col("period_end").dt.quarter() == 1)
        .then(pl.col(column))
        .when(consecutive)
        .then(pl.col(column) - previous)
        .otherwise(None)
    )


def _flow_announcement(source: str, quarters: int = 4) -> pl.Expr:
    """连续单季流量所用的最晚公告，包括窗口首季差分所需的前期累计值。"""
    announced = pl.col(f"_announce_{source}")
    first_quarter = pl.col("period_end").dt.quarter().shift(quarters - 1).over("symbol")
    prior = pl.when(first_quarter != 1).then(announced.shift(quarters).over("symbol"))
    # 窗口未满时没有可修订的 TTM，沿用本期公告清空旧值。
    latest = pl.max_horizontal(
        announced, prior, *[announced.shift(lag).over("symbol") for lag in range(1, quarters)]
    )
    return pl.when(announced.is_not_null() & first_quarter.is_not_null()).then(latest).otherwise(announced)


def _derive_ttm_factors(snapshot: pl.DataFrame) -> pl.DataFrame:
    """在四表并集上计算 TTM 与营运效率水平和改善因子。"""
    optional_inputs = (
        "selling_expenses",
        "management_expenses",
        "accounts_payable",
        "cash_and_equivalents",
        "total_equity",
        "net_investing_cash_flow",
    )
    missing_inputs = [column for column in optional_inputs if column not in snapshot.columns]
    if missing_inputs:
        snapshot = snapshot.with_columns([
            pl.lit(None, dtype=pl.Float64).alias(column)
            for column in missing_inputs
        ])
    period_index = pl.col("period_end").dt.year() * 4 + pl.col("period_end").dt.quarter()
    four_quarters = (period_index - period_index.shift(3).over("symbol")) == 3
    lag_four_consecutive = (period_index - period_index.shift(4).over("symbol")) == 4
    lag_seven_consecutive = (period_index - period_index.shift(7).over("symbol")) == 7
    lag_eight_consecutive = (period_index - period_index.shift(8).over("symbol")) == 8
    flows = {
        "net_income": "net_income",
        "ocf": "net_operating_cash_flow",
        "investing": "net_investing_cash_flow",
        "operating_profit": "operating_profit",
        "total_profit": "total_profit",
        "income_revenue": "income_revenue",
        "income_operating_costs": "income_operating_costs",
        "selling_expenses": "selling_expenses",
        "management_expenses": "management_expenses",
    }
    enriched = snapshot.with_columns([
        _quarterly_flow("revenue").alias("_q_revenue"),
        *[_quarterly_flow(source).alias(f"_q_{key}") for key, source in flows.items()],
    ]).with_columns([
        pl.when(pl.col("_q_revenue") > 0)
        .then(pl.col("_q_net_income") / pl.col("_q_revenue"))
        .otherwise(None)
        .alias("_q_net_margin"),
    ]).with_columns([
        *[
            pl.when(four_quarters)
            .then(pl.col(f"_q_{key}").rolling_sum(window_size=4, min_samples=4).over("symbol"))
            .alias(f"_ttm_{key}")
            for key in flows
        ],
        _flow_announcement("metrics").alias("_metrics4"),
        _flow_announcement("cash").alias("_cash4"),
        _flow_announcement("income").alias("_income4"),
        _flow_announcement("income", 8).alias("_income8"),
        pl.when(lag_seven_consecutive)
        .then(
            -pl.col("_q_net_margin")
            .rolling_std(window_size=8, min_samples=8, ddof=0)
            .over("symbol")
        )
        .otherwise(None)
        .alias("net_margin_stability_8q_low"),
        pl.when(lag_four_consecutive)
        .then(pl.col("inventory").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_inventory_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("accounts_receivable").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_receivable_lag4"),
        pl.when(lag_eight_consecutive)
        .then(pl.col("_announce_balance").shift(8).over("symbol"))
        .otherwise(None)
        .alias("_announce_balance_lag8"),
        pl.when(lag_four_consecutive)
        .then(pl.col("_announce_balance").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_announce_balance_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("total_assets").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_total_assets_lag4"),
        pl.when(pl.col("total_assets") > 0)
        .then(pl.col("cash_and_equivalents") / pl.col("total_assets"))
        .otherwise(None)
        .alias("_cash_to_assets"),
    ]).with_columns([
        pl.when(lag_four_consecutive)
        .then(pl.col("_cash_to_assets").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_cash_to_assets_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("total_equity").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_total_equity_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("total_liabilities").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_total_liabilities_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("cash_and_equivalents").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_cash_and_equivalents_lag4"),
        ((pl.col("inventory") + pl.col("_inventory_lag4")) / 2.0).alias("_inventory_avg4"),
        ((pl.col("accounts_receivable") + pl.col("_receivable_lag4")) / 2.0).alias("_receivable_avg4"),
        ((pl.col("total_assets") + pl.col("_total_assets_lag4")) / 2.0).alias("_total_assets_avg4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("_ttm_income_revenue").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_ttm_income_revenue_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("_ttm_income_operating_costs").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_ttm_income_operating_costs_lag4"),
    ])
    last_year = ("_announce_balance_lag4",)
    balance_yoy = _rowwise_max_dates("_announce_balance", prior=last_year)
    turnover = _rowwise_max_dates("_announce_balance", "_income4", prior=last_year)
    growth = _rowwise_max_dates("_announce_balance", "_income8", prior=last_year)
    turnover_yoy = _rowwise_max_dates("_announce_balance", "_income8", prior=(*last_year, "_announce_balance_lag8"))
    enriched = enriched.with_columns([
        (pl.col("_ttm_net_income").is_not_null() & pl.col("_ttm_ocf").is_not_null()).alias("_ttm_complete"),
        pl.when(pl.col("_ttm_net_income") > 0)
        .then(pl.col("_ttm_ocf") / pl.col("_ttm_net_income"))
        .otherwise(None)
        .alias("ocf_ni"),
        pl.when(pl.col("total_assets") > 0)
        .then((pl.col("_ttm_net_income") - pl.col("_ttm_ocf")) / pl.col("total_assets"))
        .otherwise(None)
        .alias("accrual"),
        pl.when(
            (pl.col("total_assets") > 0)
            & pl.col("_ttm_net_income").is_not_null()
        )
        .then(pl.col("_ttm_net_income") / pl.col("total_assets"))
        .otherwise(None)
        .alias("roa_ttm"),
        pl.when(pl.col("_ttm_income_revenue") > 0)
        .then(pl.col("_ttm_operating_profit") / pl.col("_ttm_income_revenue"))
        .otherwise(None)
        .alias("operating_margin_ttm"),
        pl.when(pl.col("total_liabilities") > 0)
        .then(pl.col("_ttm_ocf") / pl.col("total_liabilities"))
        .otherwise(None)
        .alias("ocf_debt"),
        pl.when(pl.col("_ttm_total_profit") > 0)
        .then(pl.col("_ttm_operating_profit") / pl.col("_ttm_total_profit"))
        .otherwise(None)
        .alias("core_earnings_ratio"),
        pl.when(
            (pl.col("_ttm_income_operating_costs") > 0)
            & (pl.col("inventory") > 0)
            & (pl.col("_inventory_lag4") > 0)
        )
        .then(pl.col("_ttm_income_operating_costs") / pl.col("_inventory_avg4"))
        .otherwise(None)
        .alias("inventory_turnover_ttm"),
        pl.when(
            (pl.col("_ttm_income_revenue") > 0)
            & (pl.col("accounts_receivable") > 0)
            & (pl.col("_receivable_lag4") > 0)
        )
        .then(pl.col("_ttm_income_revenue") / pl.col("_receivable_avg4"))
        .otherwise(None)
        .alias("receivable_turnover_ttm"),
        pl.when(
            (pl.col("_ttm_income_revenue") > 0)
            & (pl.col("total_assets") > 0)
            & (pl.col("_total_assets_lag4") > 0)
        )
        .then(pl.col("_ttm_income_revenue") / pl.col("_total_assets_avg4"))
        .otherwise(None)
        .alias("asset_turnover_ttm"),
        pl.when(pl.col("_ttm_income_revenue") > 0)
        .then(pl.col("_ttm_selling_expenses") / pl.col("_ttm_income_revenue"))
        .otherwise(None)
        .alias("sales_expense_ratio_ttm_low"),
        pl.when(pl.col("_ttm_income_revenue") > 0)
        .then(pl.col("_ttm_management_expenses") / pl.col("_ttm_income_revenue"))
        .otherwise(None)
        .alias("management_expense_ratio_ttm_low"),
        pl.when(pl.col("_ttm_income_revenue") > 0)
        .then(pl.col("_ttm_ocf") / pl.col("_ttm_income_revenue"))
        .otherwise(None)
        .alias("ocf_to_revenue_ttm"),
        pl.when((pl.col("_ttm_income_revenue") > 0) & (pl.col("_ttm_ocf").is_not_null()) & (pl.col("_ttm_investing").is_not_null()))
        .then((pl.col("_ttm_ocf") + pl.col("_ttm_investing")) / pl.col("_ttm_income_revenue"))
        .otherwise(None)
        .alias("fcf_proxy_to_revenue_ttm"),
        pl.when(pl.col("total_assets") > 0)
        .then(pl.col("cash_and_equivalents") / pl.col("total_assets"))
        .otherwise(None)
        .alias("cash_to_assets_latest"),
        pl.when(
            (pl.col("total_liabilities") > 0)
            & pl.col("cash_and_equivalents").is_not_null()
        )
        .then(pl.col("cash_and_equivalents") / pl.col("total_liabilities"))
        .otherwise(None)
        .alias("cash_to_liabilities_latest"),
        pl.when(pl.col("_ttm_income_operating_costs") > 0)
        .then(pl.col("accounts_payable") / pl.col("_ttm_income_operating_costs"))
        .otherwise(None)
        .alias("payables_to_cogs_ttm"),
        pl.when(
            (pl.col("total_assets") > 0)
            & (pl.col("cash_and_equivalents").is_not_null())
            & pl.col("_cash_to_assets_lag4").is_not_null()
        )
        .then(
            pl.col("cash_and_equivalents") / pl.col("total_assets")
            - pl.col("_cash_to_assets_lag4")
        )
        .otherwise(None)
        .alias("cash_buffer_improvement_yoy"),
        pl.when(
            (pl.col("total_equity") > 0)
            & (pl.col("_total_equity_lag4") > 0)
            & pl.col("total_liabilities").is_not_null()
            & pl.col("cash_and_equivalents").is_not_null()
            & pl.col("_total_liabilities_lag4").is_not_null()
            & pl.col("_cash_and_equivalents_lag4").is_not_null()
        )
        .then(
            (
                (pl.col("_total_liabilities_lag4") - pl.col("_cash_and_equivalents_lag4"))
                / pl.col("_total_equity_lag4")
            )
            - (
                (pl.col("total_liabilities") - pl.col("cash_and_equivalents"))
                / pl.col("total_equity")
            )
        )
        .otherwise(None)
        .alias("net_debt_to_equity_improvement_yoy"),
    ]).with_columns([
        pl.when(lag_four_consecutive)
        .then(pl.col("inventory_turnover_ttm").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_inventory_turnover_lag4"),
        pl.when(lag_four_consecutive)
        .then(pl.col("receivable_turnover_ttm").shift(4).over("symbol"))
        .otherwise(None)
        .alias("_receivable_turnover_lag4"),
    ]).with_columns([
        pl.when(
            (pl.col("inventory_turnover_ttm") > 0)
            & (pl.col("_inventory_turnover_lag4") > 0)
        )
        .then((pl.col("inventory_turnover_ttm") / pl.col("_inventory_turnover_lag4")).log())
        .otherwise(None)
        .alias("inventory_turnover_improvement_yoy"),
        pl.when(
            (pl.col("receivable_turnover_ttm") > 0)
            & (pl.col("_receivable_turnover_lag4") > 0)
        )
        .then((pl.col("receivable_turnover_ttm") / pl.col("_receivable_turnover_lag4")).log())
        .otherwise(None)
        .alias("receivable_turnover_improvement_yoy"),
        pl.when(
            (pl.col("accounts_receivable") > 0)
            & (pl.col("_receivable_lag4") > 0)
            & (pl.col("_ttm_income_revenue") > 0)
            & (pl.col("_ttm_income_revenue_lag4") > 0)
        )
        .then(
            (pl.col("accounts_receivable") / pl.col("_receivable_lag4")).log()
            - (pl.col("_ttm_income_revenue") / pl.col("_ttm_income_revenue_lag4")).log()
        )
        .otherwise(None)
        .alias("receivable_growth_minus_revenue_growth"),
        pl.when(
            (pl.col("inventory") > 0)
            & (pl.col("_inventory_lag4") > 0)
            & (pl.col("_ttm_income_operating_costs") > 0)
            & (pl.col("_ttm_income_operating_costs_lag4") > 0)
        )
        .then(
            (pl.col("inventory") / pl.col("_inventory_lag4")).log()
            - (
                pl.col("_ttm_income_operating_costs")
                / pl.col("_ttm_income_operating_costs_lag4")
            ).log()
        )
        .otherwise(None)
        .alias("inventory_growth_minus_cogs_growth"),
        _rowwise_max_dates("_metrics4", "_cash4").alias("_announce_ocf_ni"),
        _rowwise_max_dates("_metrics4", "_cash4", "_announce_balance").alias("_announce_accrual"),
        _rowwise_max_dates("_metrics4", "_announce_balance").alias("_announce_roa_ttm"),
        pl.col("_income4").alias("_announce_operating_margin_ttm"),
        _rowwise_max_dates("_cash4", "_announce_balance").alias("_announce_ocf_debt"),
        pl.col("_income4").alias("_announce_sales_expense_ratio_ttm_low"),
        pl.col("_income4").alias("_announce_management_expense_ratio_ttm_low"),
        _rowwise_max_dates("_income4", "_cash4").alias("_announce_ocf_to_revenue_ttm"),
        _rowwise_max_dates("_income4", "_cash4").alias("_announce_fcf_proxy_to_revenue_ttm"),
        pl.col("_announce_balance").alias("_announce_cash_to_assets_latest"),
        pl.col("_announce_balance").alias("_announce_cash_to_liabilities_latest"),
        _rowwise_max_dates("_announce_balance", "_income4").alias("_announce_payables_to_cogs_ttm"),
        balance_yoy.alias("_announce_cash_buffer_improvement_yoy"),
        balance_yoy.alias("_announce_net_debt_to_equity_improvement_yoy"),
        _flow_announcement("metrics", 8).alias("_announce_net_margin_stability_8q_low"),
        pl.col("_income4").alias("_announce_core_earnings"),
        turnover.alias("_announce_inventory_turnover_ttm"),
        turnover.alias("_announce_receivable_turnover_ttm"),
        turnover.alias("_announce_asset_turnover_ttm"),
        turnover_yoy.alias("_announce_inventory_turnover_improvement_yoy"),
        turnover_yoy.alias("_announce_receivable_turnover_improvement_yoy"),
        growth.alias("_announce_receivable_growth_minus_revenue_growth"),
        growth.alias("_announce_inventory_growth_minus_cogs_growth"),
    ])
    return enriched.drop([
        "_q_net_income", "_q_revenue", "_q_ocf", "_q_operating_profit", "_q_total_profit",
        "_q_income_revenue", "_q_income_operating_costs", "_q_net_margin",
        "_ttm_net_income", "_ttm_ocf", "_ttm_operating_profit", "_ttm_total_profit",
        "_ttm_income_revenue", "_ttm_income_operating_costs",
        "_ttm_income_revenue_lag4", "_ttm_income_operating_costs_lag4",
        "_inventory_lag4", "_receivable_lag4", "_inventory_avg4", "_receivable_avg4",
        "_total_assets_lag4", "_total_assets_avg4",
        "_cash_to_assets", "_cash_to_assets_lag4",
        "_inventory_turnover_lag4", "_receivable_turnover_lag4",
        "_announce_balance_lag4", "_announce_balance_lag8",
        "_metrics4", "_cash4", "_income4", "_income8", "_q_investing", "_ttm_investing",
    ])

def _version_windows(
    tables: dict[str, pl.DataFrame | None],
) -> pl.DataFrame | None:
    """每次修订开启独立的计算区间，单版本数据直接走原四表管线。"""
    revisions = []
    for source, frame in tables.items():
        if frame is None:
            continue
        gate = f"_announce_{source}"
        # 输入已按股票、报告期、本次公告日排序。首报沿用因子各自的门控。
        revisions.append(frame.filter(
            pl.col("period_end").is_not_null() & ~pl.struct("symbol", "period_end").is_first_distinct()
        ).select("symbol", pl.col(gate).alias("_from")))
    if not any(frame.height for frame in revisions):
        return None
    initial = pl.concat([t.select("symbol") for t in tables.values() if t is not None]).unique()
    windows = (
        pl.concat([initial.with_columns(pl.lit(date.min).alias("_from")), *revisions])
        .unique().sort(["symbol", "_from"]).with_row_index("_series")
        .with_columns(pl.col("_from").shift(-1).over("symbol").alias("_until"))
    )
    for source, frame in tables.items():
        if frame is None:
            continue
        gate = f"_announce_{source}"
        # 隔离同一股票不同版本的窗口，避免在四表合并时产生版本笛卡尔积。
        tables[source] = (
            frame.with_columns((
                pl.col("period_end").is_null() | pl.struct("symbol", "period_end").is_first_distinct()
            ).alias("_initial"))
            .join(windows, on="symbol", how="inner")
            .filter(pl.col("_initial") | (pl.col(gate) <= pl.col("_from")))
            .sort(["_series", "period_end", gate])
            # 无报告期的旧指标只能按各自公告日筛选，不属于同一期的多个修订。
            .filter(pl.col("period_end").is_null() | pl.struct("_series", "period_end").is_last_distinct())
            .drop("symbol", "_from", "_until", "_initial").rename({"_series": "symbol"})
        )
    return windows


def _published_events(snapshot: pl.DataFrame, windows: pl.DataFrame) -> pl.DataFrame:
    """每个因子仅保留其公告所在区间，新版本重算的历史值不得回填到旧区间。"""
    gates = [name for name in snapshot.columns if name.startswith("_announce")]
    snapshot = (
        snapshot.rename({"symbol": "_series"}).join(windows, on="_series", how="left")
        .with_columns([
            pl.when((pl.col(gate) >= pl.col("_from"))
                    & (pl.col("_until").is_null() | (pl.col(gate) < pl.col("_until"))))
            .then(pl.col(gate)).alias(gate) for gate in gates
        ])
        .filter(pl.any_horizontal(pl.col(gates).is_not_null()))
        .sort(["symbol", "period_end", "_from"])
    )
    # 旧期修订可能改变新一期 TTM，但不能让旧期本身取代已披露的更新报告。
    versioned = pl.col("period_end").is_not_null() & (
        pl.col("_until").is_not_null() | (pl.col("_from") > date.min)
    )
    active = snapshot.filter(versioned)
    events = (
        active.select("_series", "symbol", "period_end", *gates)
        .unpivot(on=gates, index=["_series", "symbol", "period_end"], variable_name="_gate", value_name="_day")
        .drop_nulls("_day").sort(["symbol", "_gate", "_day", "period_end"], descending=[False, False, False, True])
        .filter(pl.col("period_end") == pl.col("period_end").cum_max().over("symbol", "_gate"))
        .select("_series", "period_end").unique()
    )
    return pl.concat([
        snapshot.filter(~versioned),
        active.join(events, on=["_series", "period_end"], how="semi"),
    ]).drop("_series", "_from", "_until")


def load_fundamental_snapshot(
    data_dir: Path | None,
    *,
    symbols: Any = None,
) -> pl.DataFrame | None:
    """读取财务指标快照, 并附加多表 TTM 派生列。

    返回列: symbol, period_end, announce_date (原始), 各 PIT 生效日列, 基础
    metrics 列, 以及 TTM 现金流、应计、核心利润和营运效率派生列
    (无法计算时为 null)。当 ``symbols`` 非空且规模 <= 1500 时, 在四表合并与
    64 列 TTM 窗口计算前按标的过滤, 数值逐位一致且内存降至 1/18。
    """
    if data_dir is None:
        return None
    sym_set: frozenset[str] | None = None
    if symbols is not None:
        collected = frozenset(str(s) for s in symbols if s)
        if 0 < len(collected) <= 1500:
            sym_set = collected
    metrics = _load_metrics_snapshot(data_dir)
    if metrics is None or metrics.is_empty():
        return None
    if sym_set is not None:
        metrics = metrics.filter(pl.col("symbol").is_in(sym_set))

    balance = _load_optional_table(
        data_dir,
        "balance_sheet",
        "balance",
        ["total_assets", "total_liabilities"],
        optional_columns=[
            "inventory",
            "accounts_receivable",
            "accounts_payable",
            "cash_and_equivalents",
            "total_equity",
            "debt_to_asset_ratio",
        ],
    )
    if balance is not None:
        balance = balance.rename({"debt_to_asset_ratio": "_balance_debt"})
    cash = _load_optional_table(
        data_dir,
        "cash_flow",
        "cash",
        ["net_operating_cash_flow"],
        optional_columns=["net_investing_cash_flow"],
    )
    income = _load_optional_table(
        data_dir,
        "income",
        "income",
        ["operating_profit", "total_profit"],
        optional_columns=["revenue", "operating_costs", "selling_expenses", "management_expenses"],
    )
    if income is not None:
        # metrics 也有 revenue 列；营运效率只允许使用同表 income 版本。
        income = income.rename({
            "revenue": "income_revenue",
            "operating_costs": "income_operating_costs",
        })
    if sym_set is not None:
        if balance is not None:
            balance = balance.filter(pl.col("symbol").is_in(sym_set))
        if cash is not None:
            cash = cash.filter(pl.col("symbol").is_in(sym_set))
        if income is not None:
            income = income.filter(pl.col("symbol").is_in(sym_set))

    tables = {"metrics": metrics, "balance": balance, "cash": cash, "income": income}
    # 只检查本次选池的公告版本，单独读取原始侧表的审计程序仍可识别重复输入。
    for source, table in tables.items():
        if table is not None:
            tables[source] = _sorted_versions(table, source)
    windows = _version_windows(tables)
    snapshot, balance, cash, income = tables.values()
    del tables, metrics
    # Older metrics-only files may hold a ratio copied from a later balance-sheet
    # disclosure. Without the source disclosure date it cannot be PIT-gated.
    balance_loaded = balance is not None
    if balance is None:
        snapshot = snapshot.with_columns([
            pl.lit(None, dtype=pl.Date).alias("_announce_balance"),
            pl.lit(None, dtype=pl.Float64).alias("_balance_debt"),
            pl.lit(None, dtype=pl.Float64).alias("total_assets"),
            pl.lit(None, dtype=pl.Float64).alias("total_liabilities"),
            pl.lit(None, dtype=pl.Float64).alias("inventory"),
            pl.lit(None, dtype=pl.Float64).alias("accounts_receivable"),
            pl.lit(None, dtype=pl.Float64).alias("accounts_payable"),
            pl.lit(None, dtype=pl.Float64).alias("cash_and_equivalents"),
            pl.lit(None, dtype=pl.Float64).alias("total_equity"),
        ])
    else:
        snapshot = _coalesce_full_join_keys(
            snapshot.join(balance, on=["symbol", "period_end"], how="full", suffix="_bs"),
            "_bs",
        )
    del balance
    if cash is None:
        snapshot = snapshot.with_columns([
            pl.lit(None, dtype=pl.Date).alias("_announce_cash"),
            pl.lit(None, dtype=pl.Float64).alias("net_operating_cash_flow"),
        ])
    else:
        snapshot = _coalesce_full_join_keys(
            snapshot.join(cash, on=["symbol", "period_end"], how="full", suffix="_cf"),
            "_cf",
        )
    del cash
    if income is None:
        snapshot = snapshot.with_columns([
            pl.lit(None, dtype=pl.Date).alias("_announce_income"),
            pl.lit(None, dtype=pl.Float64).alias("operating_profit"),
            pl.lit(None, dtype=pl.Float64).alias("total_profit"),
            pl.lit(None, dtype=pl.Float64).alias("income_revenue"),
            pl.lit(None, dtype=pl.Float64).alias("income_operating_costs"),
        ])
    else:
        snapshot = _coalesce_full_join_keys(
            snapshot.join(income, on=["symbol", "period_end"], how="full", suffix="_inc"),
            "_inc",
        )
    del income

    if balance_loaded:
        # 资产负债表存在时只读取该表可见版本。无日期的资产数据不能借用业绩表公告日。
        snapshot = snapshot.with_columns(
            pl.coalesce(
                "_balance_debt",
                pl.when(pl.col("total_assets") > 0).then(100 * pl.col("total_liabilities") / pl.col("total_assets")),
            ).alias("debt_to_asset_ratio")
        )
    else:
        # Legacy metrics snapshots have no independent date for this copied field.
        snapshot = snapshot.with_columns(
            pl.lit(None, dtype=pl.Float64).alias("debt_to_asset_ratio")
        )
    snapshot = snapshot.with_columns(
        pl.col("_announce_balance").alias("_announce_debt_ratio"),
        pl.col("_announce_metrics").alias("_announce"),
    ).sort(["symbol", "period_end", "_announce_metrics"])
    snapshot = _derive_ttm_factors(snapshot)
    # 负权益只在资产负债表可见后生效。迟到的披露或更正仅更新 ROE，不能重发其他指标。
    insolvent = pl.col("total_equity") <= 0
    later = pl.col("_announce_balance") > pl.col("_announce_metrics")
    updates = snapshot.filter(later & (insolvent | pl.lit(windows is not None))).select(
        "symbol", "period_end", pl.col("_announce_balance").alias("_announce_roe"),
        pl.when(insolvent).then(None).otherwise(pl.col("roe")).alias("roe"),
    )
    snapshot = snapshot.with_columns(
        pl.when(insolvent & ~later).then(None).otherwise(pl.col("roe")).alias("roe")
    )
    if not updates.is_empty():
        snapshot = pl.concat([
            snapshot.with_columns(pl.col("_announce_metrics").alias("_announce_roe")), updates,
        ], how="diagonal")
    if windows is not None:
        snapshot = _published_events(snapshot, windows)
    try:
        from app.services.industry_map import load_industry_l1

        financial_symbols = set(
            load_industry_l1(data_dir)
            .filter(pl.col("industry_l1").is_in(["银行", "非银金融", "48", "49", "480000", "490000"]))
            .get_column("symbol")
            .to_list()
        )
    except Exception:  # noqa: BLE001 — 无行业表时保留一般制造业/全样本资产周转率计算
        financial_symbols = set()
    if financial_symbols:
        snapshot = snapshot.with_columns(
            pl.when(pl.col("symbol").is_in(sorted(financial_symbols)))
            .then(pl.lit(None, dtype=pl.Float64))
            .otherwise(pl.col("asset_turnover_ttm"))
            .alias("asset_turnover_ttm")
        )
    keep = [
        "symbol", "period_end", "announce_date",
        "_announce", "_announce_metrics", "_announce_balance", "_announce_cash", "_announce_income",
        "_announce_debt_ratio", "_announce_ocf_ni", "_announce_accrual", "_announce_roa_ttm",
        "_announce_operating_margin_ttm", "_announce_ocf_debt",
        "_announce_core_earnings",
        "_announce_inventory_turnover_ttm", "_announce_receivable_turnover_ttm",
        "_announce_asset_turnover_ttm",
        "_announce_inventory_turnover_improvement_yoy",
        "_announce_receivable_turnover_improvement_yoy",
        "_announce_receivable_growth_minus_revenue_growth",
        "_announce_inventory_growth_minus_cogs_growth",
        "_announce_sales_expense_ratio_ttm_low",
        "_announce_management_expense_ratio_ttm_low",
        "_announce_ocf_to_revenue_ttm",
        "_announce_fcf_proxy_to_revenue_ttm",
        "_announce_cash_to_assets_latest",
        "_announce_cash_to_liabilities_latest",
        "_announce_payables_to_cogs_ttm",
        "_announce_cash_buffer_improvement_yoy",
        "_announce_net_debt_to_equity_improvement_yoy",
        "_announce_net_margin_stability_8q_low",
        *sorted({spec["column"] for spec in BASE_FUNDAMENTAL_FACTORS.values()}),
        "ocf_ni", "accrual", "roa_ttm", "operating_margin_ttm", "ocf_debt", "core_earnings_ratio",
        "inventory_turnover_ttm", "receivable_turnover_ttm", "asset_turnover_ttm",
        "inventory_turnover_improvement_yoy", "receivable_turnover_improvement_yoy",
        "receivable_growth_minus_revenue_growth", "inventory_growth_minus_cogs_growth",
        "sales_expense_ratio_ttm_low", "management_expense_ratio_ttm_low",
        "ocf_to_revenue_ttm", "fcf_proxy_to_revenue_ttm",
        "cash_to_assets_latest", "cash_to_liabilities_latest", "payables_to_cogs_ttm",
        "cash_buffer_improvement_yoy",
        "net_debt_to_equity_improvement_yoy",
        "net_margin_stability_8q_low",
        "_ttm_complete",
    ]
    if "_announce_roe" in snapshot.columns:
        keep.append("_announce_roe")
    return snapshot.select(keep).sort(["symbol", "period_end"], maintain_order=True)


def _fundamental_groups(
    snapshot: pl.DataFrame, names: list[str],
) -> tuple[dict[str, list[str]], list[str]]:
    unavailable: list[str] = []
    groups: dict[str, list[str]] = {}
    for name in names:
        spec = FUNDAMENTAL_FACTORS[name]
        announce_column = str(spec.get("announce_column", "_announce"))
        if name == "roe_latest" and "_announce_roe" in snapshot.columns:
            announce_column = "_announce_roe"
        if announce_column not in snapshot.columns:
            announce_column = "_announce" if "_announce" in snapshot.columns else ""
        if not announce_column or spec["column"] not in snapshot.columns:
            unavailable.append(name)
            continue
        groups.setdefault(announce_column, []).append(name)
    return groups, unavailable


def attach_fundamental_factors(
    panel: pl.DataFrame,
    snapshot: pl.DataFrame | None,
    names: Any,
) -> pl.DataFrame:
    """把财务因子列按公告日门控地并入日频面板。

    - snapshot 为 None (本地无财务数据): 产出全 null 列, 保持面板形状;
    - 同一因子的源列缺失/依赖表缺失: 该因子保持 null;
    - 不同因子可使用不同的 PIT 生效日列 (基础/派生因子依赖不同表)。
    """
    requested = [str(name) for name in names if str(name) in FUNDAMENTAL_FACTOR_NAMES]
    missing_columns = [name for name in requested if name not in panel.columns]
    if not missing_columns:
        return panel

    if snapshot is None or panel.is_empty():
        return panel.with_columns([
            pl.lit(None, dtype=pl.Float64).alias(name)
            for name in missing_columns
        ])

    groups, unavailable = _fundamental_groups(snapshot, missing_columns)
    quote_col = "raw_close" if "raw_close" in panel.columns else "close"
    for announce_column, group_names in groups.items():
        columns = sorted({FUNDAMENTAL_FACTORS[name]["column"] for name in group_names})
        right = (
            _latest_effective_snapshot(snapshot, announce_column, columns)
            .select(["symbol", announce_column, *columns, "_effective"])
        )
        need_quote = any(
            FUNDAMENTAL_FACTORS[name]["price_ratio"]
            or FUNDAMENTAL_FACTORS[name].get("inverse_price_ratio")
            for name in group_names
        )
        left_cols = ["symbol", "date"]
        if need_quote and quote_col in panel.columns:
            left_cols.append(quote_col)
        joined = panel.select(left_cols).join_asof(
            right,
            left_on="date",
            right_on="_effective",
            by="symbol",
            strategy="backward",
            check_sortedness=False,
        )
        del right
        announced = pl.col(announce_column).is_not_null() & (pl.col("date") > pl.col(announce_column))
        quote = pl.col(quote_col)
        expressions = []
        for name in group_names:
            spec = FUNDAMENTAL_FACTORS[name]
            source = pl.col(spec["column"])
            if spec["price_ratio"]:
                value = (
                    pl.when(source > 0)
                    .then(quote / source)
                    .otherwise(None)
                )
            elif spec.get("inverse_price_ratio"):
                value = (
                    pl.when(quote > 0)
                    .then(source / quote)
                    .otherwise(None)
                )
            else:
                value = source
            expressions.append(pl.when(announced).then(value).otherwise(None).alias(name))
        side = joined.select(expressions)
        del joined
        panel = panel.hstack(side)
        del side

    if unavailable:
        panel = panel.with_columns([
            pl.lit(None, dtype=pl.Float64).alias(name) for name in unavailable
        ])
    return panel


def _latest_effective_snapshot(
    snapshot: pl.DataFrame,
    announce_column: str,
    columns: list[str],
) -> pl.DataFrame:
    """Keep one report per symbol/effective date, preferring the latest period.

    The source can map both Q4 and Q1 of the next year to the same statutory
    fallback date.  ``join_asof`` does not define which duplicate row wins, so
    normalizing here prevents the Polars and matrix paths from disagreeing.
    """
    # 允许同报告期修订，但晚到的旧报告不能覆盖更新期，即使新值为空。
    period = pl.col("period_end")
    if snapshot.schema["period_end"] == pl.String:
        period = period.str.to_date("%Y-%m-%d")
    # 旧快照可能仅有公告日，已知报告期后不再回退到未知期。
    period = period.fill_null(date.min)
    return (
        snapshot.select(["symbol", "period_end", announce_column, *columns])
        .filter(pl.col(announce_column).is_not_null())
        .with_columns(
            pl.col(announce_column).dt.offset_by("1d").alias("_effective")
        )
        .sort(["symbol", "_effective", "period_end"], maintain_order=True)
        .unique(
            subset=["symbol", "_effective"],
            keep="last",
            maintain_order=True,
        )
        .filter(period == period.cum_max().over("symbol"))
    )


def build_fundamental_matrices(
    market: Any,
    snapshot: pl.DataFrame | None,
    names: Any,
) -> dict[str, np.ndarray]:
    """为 MarketDataMatrix 构建财务因子 TxN float32 字段。

    与 attach_fundamental_factors 同一口径: 按各因子自己的 PIT 生效日,
    公告日次一交易日起前向填充, 无数据为 NaN。PB 使用原始收盘价，
    兼容没有原价列的历史输入。
    """
    requested = [str(name) for name in names if str(name) in FUNDAMENTAL_FACTOR_NAMES]
    if not requested:
        return {}

    shape = market.shape
    result: dict[str, np.ndarray] = {}
    if snapshot is None:
        for name in requested:
            result[name] = np.full(shape, np.nan, dtype=np.float32)
        return result

    asset_index = {symbol: index for index, symbol in enumerate(market.symbols)}
    labels = market.timestamp_labels
    label_dates = np.array([label[:10] for label in labels], dtype="datetime64[D]")
    groups, unavailable = _fundamental_groups(snapshot, requested)
    for name in unavailable:
        result[name] = np.full(shape, np.nan, dtype=np.float32)
    for announce_column, group_names in groups.items():
        columns = sorted({FUNDAMENTAL_FACTORS[name]["column"] for name in group_names})
        events = _latest_effective_snapshot(snapshot, announce_column, columns)
        starts = np.searchsorted(label_dates, events["_effective"].to_numpy(), side="left")
        indices = [asset_index.get(symbol) for symbol in events["symbol"].to_list()]
        for name in group_names:
            spec = FUNDAMENTAL_FACTORS[name]
            raw = np.full(shape, np.nan, dtype=np.float32)
            values = events[spec["column"]].cast(pl.Float32).to_numpy()
            for start, column_index, value in zip(starts, indices, values, strict=True):
                if column_index is not None and start < shape[0]:
                    # 最新期缺值也要覆盖旧值。
                    raw[start:, column_index] = value if np.isfinite(value) else np.nan

            if spec["price_ratio"]:
                quote = market.fields.get("raw_close", market.close)
                with np.errstate(divide="ignore", invalid="ignore"):
                    matrix = (quote / raw).astype(np.float32)
                matrix[~(raw > 0)] = np.nan
                matrix[np.isinf(matrix)] = np.nan
            elif spec.get("inverse_price_ratio"):
                quote = market.fields.get("raw_close", market.close)
                with np.errstate(divide="ignore", invalid="ignore"):
                    matrix = (raw / quote).astype(np.float32)
                matrix[~(quote > 0)] = np.nan
                matrix[np.isinf(matrix)] = np.nan
            else:
                matrix = raw
            result[name] = matrix
    return result


def attach_matrix_fundamental_fields(market: Any, data_dir: Path | None, names: Any, *, evidence=None) -> Any:
    """把财务因子作为 matrix fields 附加到 (frozen) MarketDataMatrix 副本。"""
    import dataclasses

    requested = [str(name) for name in names if str(name) in FUNDAMENTAL_FACTOR_NAMES]
    if not requested:
        return market
    try:
        snapshot = (
            load_fundamental_snapshot(data_dir, symbols=market.symbols)
            if market.symbols
            else load_fundamental_snapshot(data_dir)
        )
    except TypeError:
        snapshot = load_fundamental_snapshot(data_dir)
    if evidence is not None and snapshot is not None:
        evidence.record_frame("financial_announcements", snapshot)
    extra = build_fundamental_matrices(market, snapshot, requested)
    if not extra:
        return market
    merged = {**dict(market.fields), **extra}
    for array in extra.values():
        array.flags.writeable = False
    return dataclasses.replace(market, fields=MappingProxyType(merged))
