"""滚动检验与分钟回测共用的沪深市场交易日。"""
from collections.abc import Iterable
from datetime import date


def market_sessions(
    start: date, end: date, published: Iterable[date], asset_type: str = "stock",
    *, current_hs300: bool = False,
) -> tuple[date, ...]:
    """与日线矩阵共用沪深休市公告。公告覆盖外只使用本地已发布的市场日期。"""
    from app.data_quality.kline_partitions import (
        NON_TRADING_DAY_PARTITIONS,
        POST_CUTOFF_UNIVERSE_PARTITIONS,
    )
    from app.services.etf_calendar import HISTORICAL_CLOSURES
    from app.services.trading_day import announced_weekday_closures

    closed = HISTORICAL_CLOSURES | announced_weekday_closures()
    covered = {d.year for d in closed}
    sessions = {d for d in published if start <= d <= end and d.year not in covered and d.weekday() < 5}
    for year in covered.intersection(range(start.year, end.year + 1)):
        first = max(start, date(year, 1, 1))
        last = min(end, date(year, 12, 31))
        for ordinal in range(first.toordinal(), last.toordinal() + 1):
            day = date.fromordinal(ordinal)
            if day.weekday() < 5 and day not in closed:
                sessions.add(day)
    if asset_type == "stock":
        quarantined = [*NON_TRADING_DAY_PARTITIONS]
        if not current_hs300:
            quarantined.extend(POST_CUTOFF_UNIVERSE_PARTITIONS)
        sessions.difference_update(p.date for p in quarantined)
    return tuple(sorted(sessions))
