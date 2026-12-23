"""财报与股本使用披露地的日历日。数据源和本地读端共享同一套格式。"""

import re
from datetime import date

import polars as pl

_DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_TIME = (
    r"[T ](?:[01][0-9]|2[0-3]):[0-5][0-9]"
    r"(?::[0-5][0-9](?:\.[0-9]+)?)?(?:Z|[+-](?:[01][0-9]|2[0-3]):?[0-5][0-9])?"
)
_DATE_TEXT = rf"^(?:[0-9]{{8}}|{_DAY}(?:{_TIME})?)$"


def iso_day(value: object) -> str | None:
    text = str(value).strip()
    if not re.fullmatch(_DATE_TEXT, text):
        return None
    try:
        return date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return None


def report_day(column: str) -> pl.Expr:
    """限制格式后再转日期，避免把七位数字猜成某天或将脏时间戳截成有效日期。"""
    text = pl.col(column).cast(pl.String).str.strip_chars()
    day = pl.when(text.str.contains(_DATE_TEXT) & ~text.str.starts_with("0000")).then(text.str.slice(0, 10))
    return pl.coalesce(day.str.to_date("%Y-%m-%d", strict=False), day.str.to_date("%Y%m%d", strict=False))


def with_announcement_date(frame: pl.DataFrame, *, json_safe: bool = False) -> pl.DataFrame:
    """旧源用 ann_date。逐行补齐缺失的正式列，保留别名供核对，非空的无效日期仍须拒绝。"""
    if "ann_date" not in frame.columns:
        return frame
    if "announce_date" not in frame.columns:
        return frame.with_columns(pl.col("ann_date").alias("announce_date"))
    if not frame["announce_date"].null_count():
        return frame

    def text(name: str) -> pl.Expr:
        value = pl.col(name)
        if json_safe and frame.schema[name].is_float():
            value = pl.when(value.is_finite()).then(value)
        return value.cast(pl.String)

    # 必须按原始空值选择来源，不能将解析失败或为 JSON 清洗的非有限数当作空值回退。
    return frame.with_columns(
        pl.when(pl.col("announce_date").is_null()).then(text("ann_date"))
        .otherwise(text("announce_date")).alias("announce_date")
    )
