from datetime import date, datetime, timedelta

import polars as pl
import pytest

from app.repository.minute_mixin import _validate_minute_partition
from tests.minute_samples import minute_session

DAY = date(2026, 7, 1)


def _session_times(*, morning: bool = True, afternoon: bool = True, missing_afternoon: int = 0):
    times = []
    if morning:
        times.extend(datetime.combine(DAY, datetime.min.time()) + timedelta(minutes=571 + i) for i in range(120))
    if afternoon:
        times.extend(
            datetime.combine(DAY, datetime.min.time()) + timedelta(minutes=781 + i)
            for i in range(120 - missing_afternoon)
        )
    return times


def _write_partition(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(rows, schema={"symbol": pl.String, "datetime": pl.Datetime,
                               "open": pl.Float64, "high": pl.Float64, "low": pl.Float64,
                               "close": pl.Float64}).write_parquet(path)


def test_rejects_partition_with_one_minute_bar(tmp_path):
    part = tmp_path / "part.parquet"
    _write_partition(part, [{"symbol": "600000.SH", "datetime": datetime(2026, 7, 1, 9, 31),
                             "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0}])

    with pytest.raises(ValueError, match="分钟 K 分区缺失或无效"):
        _validate_minute_partition(part, DAY, full_session=True)


def test_rejects_partition_missing_the_afternoon_session(tmp_path):
    part = tmp_path / "part.parquet"
    _write_partition(part, [
        {"symbol": "600000.SH", "datetime": stamp, "open": 10.0, "high": 10.0,
         "low": 10.0, "close": 10.0}
        for stamp in _session_times(afternoon=False)
    ])

    with pytest.raises(ValueError, match="分钟 K 分区缺失或无效"):
        _validate_minute_partition(part, DAY, full_session=True)


def test_rejects_partition_with_afternoon_gap(tmp_path):
    part = tmp_path / "part.parquet"
    _write_partition(part, [
        {"symbol": "600000.SH", "datetime": stamp, "open": 10.0, "high": 10.0,
         "low": 10.0, "close": 10.0}
        for stamp in _session_times(missing_afternoon=20)
    ])

    with pytest.raises(ValueError, match="分钟 K 分区缺失或无效"):
        _validate_minute_partition(part, DAY, full_session=True)


def test_rejects_timestamps_that_are_not_minute_aligned(tmp_path):
    part = tmp_path / "part.parquet"
    _write_partition(part, [
        {"symbol": "600000.SH", "datetime": stamp + timedelta(seconds=30), "open": 10.0,
         "high": 10.0, "low": 10.0, "close": 10.0}
        for stamp in _session_times()
    ])

    with pytest.raises(ValueError, match="分钟 K 分区缺失或无效"):
        _validate_minute_partition(part, DAY, full_session=True)


def test_accepts_full_market_sessions_even_when_one_symbol_has_no_minutes(tmp_path):
    part = tmp_path / "part.parquet"
    rows = [
        {"symbol": "600000.SH", "datetime": stamp, "open": 10.0, "high": 10.0,
         "low": 10.0, "close": 10.0}
        for stamp in _session_times()
    ]
    # A suspended constituent need not have minute records when the market partition is intact.
    rows.append({"symbol": "000001.SZ", "datetime": datetime(2026, 7, 1, 9, 31),
                 "open": 10.0, "high": 10.0, "low": 10.0, "close": 10.0})
    _write_partition(part, rows)

    _validate_minute_partition(part, DAY, full_session=True)


@pytest.mark.parametrize("open_stamp", [False, True])
def test_full_session_scans_once_and_invalidates_on_atomic_replacement(tmp_path, monkeypatch, open_stamp):
    from app.repository import minute_mixin

    part = tmp_path / "part.parquet"
    bars = minute_session(DAY, "600000.SH")
    if open_stamp:
        bars = bars.with_columns(pl.col("datetime") - timedelta(minutes=1))
    bars.write_parquet(part, statistics=False)
    scans = []
    collect = minute_mixin.guarded_collect

    def observe(query, **kwargs):
        scans.append(query)
        return collect(query, **kwargs)

    monkeypatch.setattr(minute_mixin, "guarded_collect", observe)
    _validate_minute_partition(part, DAY, full_session=True)
    _validate_minute_partition(part, DAY, full_session=True)
    assert len(scans) == 1

    replacement = tmp_path / "next.parquet"
    # 保持行数和首尾时间相同，用重复分钟代替午后的一根。
    pl.concat([bars[:150], bars[149:150], bars[151:]]).write_parquet(replacement, statistics=False)
    replacement.replace(part)
    _validate_minute_partition(part, DAY)
    with pytest.raises(ValueError, match="分钟 K 分区缺失或无效"):
        _validate_minute_partition(part, DAY, full_session=True)
    assert len(scans) == 2
