"""完整的 A 股交易时段样本，使用北京时间的分钟收盘标记。"""
from datetime import date, datetime, time, timedelta

import polars as pl


def minute_session(day: date, symbol: str, price: float = 10.0, *, before_0935: float | None = None) -> pl.DataFrame:
    stamps = [
        datetime.combine(day, start) + timedelta(minutes=i)
        for start in (time(9, 30), time(13))
        for i in range(1, 121)
    ]
    prices = [before_0935 if before_0935 is not None and t.time() < time(9, 35) else price for t in stamps]
    return pl.DataFrame({
        "symbol": symbol, "datetime": stamps,
        "open": prices, "high": prices, "low": prices, "close": prices,
        "volume": 1000.0, "amount": [p * 1000.0 for p in prices],
    })
