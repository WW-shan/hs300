"""_write_lock 锁区间瘦身的回归测试。

背景: polars 并发执行存在死锁风险 (app.polars_guard), 若 polars 读/合并/排序
悬死在 _write_lock 内, 全局写锁被永久持有 → 所有写路径排队冻结 (2026-09-07
线上全站冻结事故的放大器)。乐观并发模式把重活移到锁外, 此处验证:
- 并发 upsert 不丢行 (乐观重试的正确性);
- 合并计算期间 _write_lock 可被其他线程获取 (重活确实不在锁内)。
"""
from __future__ import annotations

import threading
from datetime import date
from pathlib import Path

import polars as pl
import pytest

from app.tickflow.repository import DataStore, KlineRepository


def _frame(symbols: list[str], dt: date = date(2026, 9, 7)) -> pl.DataFrame:
    n = len(symbols)
    return pl.DataFrame({
        "symbol": symbols,
        "date": [dt] * n,
        "close": [10.0 + i for i in range(n)],
    })


@pytest.mark.parametrize("asset", ["stock", "etf", "index"])
@pytest.mark.parametrize("kind", ["daily", "enriched"])
@pytest.mark.parametrize("action", ["append", "merge", "flush"])
def test_sharded_day_has_no_stale_quotes_after_writing(tmp_path, asset, kind, action):
    from app.repository import daily_dirname, enriched_dirname

    repo = KlineRepository(DataStore(tmp_path))
    table = daily_dirname(asset) if kind == "daily" else enriched_dirname(asset)
    directory = tmp_path / table / "date=2026-09-07"
    directory.mkdir(parents=True, exist_ok=True)
    _frame(["000001.SZ", "000002.SZ"]).write_parquet(directory / "part-0.parquet")
    _frame(["000003.SZ"]).write_parquet(directory / "part.parquet")
    incoming = _frame(["000001.SZ"]).with_columns(close=12.0)
    method = f"append_{kind}_asset" if action == "append" else f"{action}_live_{kind}_asset"
    getattr(repo, method)(asset, incoming)
    result = pl.read_parquet(sorted(directory.glob("*.parquet")), glob=False).sort("symbol")
    expected = [("000001.SZ", 12.0)]
    if action != "flush":
        expected.extend([("000002.SZ", 11.0), ("000003.SZ", 10.0)])
    assert result.select("symbol", "close").rows() == expected


def test_upsert_retries_on_change_to_secondary_shard(tmp_path, monkeypatch):
    repo = KlineRepository(DataStore(tmp_path))
    directory = tmp_path / "kline_daily/date=2026-09-07"
    directory.mkdir(parents=True)
    shard = directory / "part-0.parquet"
    _frame(["000001.SZ"]).write_parquet(shard)
    read = pl.read_parquet
    changed = False

    def concurrent_write(*args, **kwargs):
        nonlocal changed
        frame = read(*args, **kwargs)
        if not changed:
            changed = True
            _frame(["000001.SZ", "000002.SZ"]).write_parquet(shard)
        return frame

    monkeypatch.setattr(pl, "read_parquet", concurrent_write)
    repo.append_daily(_frame(["000003.SZ"]))
    result = read(sorted(directory.glob("*.parquet")), glob=False)
    assert sorted(result["symbol"]) == ["000001.SZ", "000002.SZ", "000003.SZ"]


@pytest.mark.parametrize("kind", ["daily", "enriched"])
@pytest.mark.parametrize("canonical", [True, False])
def test_shard_replace_failure_restores_day(tmp_path, monkeypatch, kind, canonical):
    import os

    from app.enriched_generation import get_enriched_generation

    repo = KlineRepository(DataStore(tmp_path))
    directory = tmp_path / ("kline_daily" if kind == "daily" else "kline_daily_enriched") / "date=2026-09-07"
    directory.mkdir(parents=True)
    _frame(["000001.SZ"]).write_parquet(directory / "part-0.parquet")
    blocked = directory / "part-1.parquet"
    _frame(["000002.SZ"]).write_parquet(blocked)
    if canonical:
        _frame(["000003.SZ"]).write_parquet(directory / "part.parquet")
    before = {p.name: p.read_bytes() for p in directory.iterdir()}
    generation = get_enriched_generation(tmp_path)
    replace = os.replace

    def fail_second(path, destination, *args, **kwargs):
        if Path(path) == blocked:
            raise PermissionError("shard busy")
        return replace(path, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", fail_second)
    with pytest.raises(PermissionError, match="shard busy"):
        getattr(repo, f"append_{kind}")(_frame(["000004.SZ"]))
    assert {p.name: p.read_bytes() for p in directory.iterdir()} == before
    assert get_enriched_generation(tmp_path) == generation


@pytest.mark.parametrize("kind", ["daily", "enriched"])
@pytest.mark.parametrize("action", ["append", "merge", "flush"])
def test_first_write_keeps_last_quote_per_symbol(tmp_path, kind, action):
    from app.repository import daily_dirname, enriched_dirname

    repo = KlineRepository(DataStore(tmp_path))
    table = daily_dirname("stock") if kind == "daily" else enriched_dirname("stock")
    method = f"append_{kind}_asset" if action == "append" else f"{action}_live_{kind}_asset"
    incoming = _frame(["000001.SZ", "000002.SZ", "000001.SZ"])
    getattr(repo, method)("stock", incoming)
    expected = [("000001.SZ", 12.0), ("000002.SZ", 11.0)]
    actual = pl.read_parquet(tmp_path / table / "date=2026-09-07/part.parquet")
    assert actual.select("symbol", "close").rows() == expected
    if kind == "enriched" and action != "append":
        assert repo._enriched_cache.select("symbol", "close").rows() == expected


@pytest.mark.parametrize("blocked_restore", ["part-0.parquet", "part.parquet"])
def test_failed_shard_rollback_blocks_enriched_reads(tmp_path, monkeypatch, blocked_restore):
    import os

    from app.enriched_generation import (
        EnrichedGenerationUnavailableError,
        enriched_publication_incomplete,
        get_enriched_generation,
    )

    repo = KlineRepository(DataStore(tmp_path))
    directory = tmp_path / "kline_daily_enriched/date=2026-09-07"
    directory.mkdir(parents=True)
    for index, name in enumerate(["part.parquet", "part-0.parquet", "part-1.parquet"]):
        _frame([f"00000{index}.SZ"]).write_parquet(directory / name)
    get_enriched_generation(tmp_path)
    replace = os.replace

    def fail_twice(path, destination, *args, **kwargs):
        if Path(path) == directory / "part-1.parquet":
            raise PermissionError("shard busy")
        if Path(destination) == directory / blocked_restore and not Path(path).name.startswith("."):
            raise PermissionError("restore blocked")
        return replace(path, destination, *args, **kwargs)

    monkeypatch.setattr(os, "replace", fail_twice)
    with pytest.raises(OSError, match="restore blocked"):
        repo.append_enriched(_frame(["000004.SZ"]))
    assert enriched_publication_incomplete(tmp_path)
    with pytest.raises(EnrichedGenerationUnavailableError):
        get_enriched_generation(tmp_path)
    other = "part-0.parquet" if blocked_restore == "part.parquet" else "part.parquet"
    assert pl.read_parquet(directory / other).height == 1


def test_concurrent_upserts_do_not_lose_rows(tmp_path: Path) -> None:
    repo = KlineRepository(DataStore(tmp_path))

    groups = [[f"{i:03d}{j:04d}.SZ" for j in range(8)] for i in range(6)]
    errors: list[BaseException] = []

    def worker(symbols: list[str]) -> None:
        try:
            for _ in range(3):  # 每线程多轮写, 提高乐观重试路径命中
                repo.merge_live_daily_asset("stock", _frame(symbols))
        except BaseException as exc:  # noqa: BLE001 - thread exceptions must reach the assertion
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(g,), daemon=True) for g in groups]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not errors, errors
    assert all(not t.is_alive() for t in threads)

    out = tmp_path / "kline_daily" / "date=2026-09-07" / "part.parquet"
    final = pl.read_parquet(out)
    assert final["symbol"].n_unique() == sum(len(g) for g in groups)  # 无一丢失
    assert final["symbol"].to_list() == sorted(final["symbol"].to_list())


def test_heavy_merge_runs_outside_write_lock(tmp_path: Path, monkeypatch) -> None:
    repo = KlineRepository(DataStore(tmp_path))
    # 预置旧分区内容, 让 upsert 走「读旧 + concat 合并」路径。
    repo.merge_live_daily_asset("stock", _frame(["000001.SZ"]))

    merge_entered = threading.Event()
    original_concat = pl.concat

    def slow_concat(*args, **kwargs):
        merge_entered.set()
        import time

        time.sleep(0.4)  # 模拟重合并耗时; 期间 _write_lock 必须是空闲的
        return original_concat(*args, **kwargs)

    monkeypatch.setattr(pl, "concat", slow_concat)

    done = threading.Event()

    def upsert() -> None:
        repo.merge_live_daily_asset("stock", _frame(["000002.SZ"]))
        done.set()

    t = threading.Thread(target=upsert, daemon=True)
    t.start()
    assert merge_entered.wait(timeout=5), "合并路径未被触发"

    acquired = repo._write_lock.acquire(timeout=1.0)
    assert acquired, "合并计算期间 _write_lock 被占用 — 重活仍在锁内"
    repo._write_lock.release()

    assert done.wait(timeout=5)
    t.join(timeout=5)
    out = tmp_path / "kline_daily" / "date=2026-09-07" / "part.parquet"
    assert pl.read_parquet(out)["symbol"].to_list() == ["000001.SZ", "000002.SZ"]


def test_upsert_retries_when_partition_changes_during_read(tmp_path: Path, monkeypatch) -> None:
    """读旧快照期间发生的并发写入不能被后续合并覆盖。"""
    repo = KlineRepository(DataStore(tmp_path))
    repo.merge_live_daily_asset("stock", _frame(["000001.SZ"]))

    out = tmp_path / "kline_daily" / "date=2026-09-07" / "part.parquet"
    original_read = pl.read_parquet
    first_read_entered = threading.Event()
    release_first_read = threading.Event()
    read_count = 0

    def delayed_read(source, *args, **kwargs):
        nonlocal read_count
        read_count += 1
        frame = original_read(source, *args, **kwargs)
        if read_count == 1:
            first_read_entered.set()
            assert release_first_read.wait(timeout=5), "首次读取未放行"
        return frame

    monkeypatch.setattr(pl, "read_parquet", delayed_read)

    errors: list[BaseException] = []

    def upsert() -> None:
        try:
            repo.merge_live_daily_asset("stock", _frame(["000003.SZ"]))
        except BaseException as exc:  # noqa: BLE001 - 线程异常必须带出断言
            errors.append(exc)

    thread = threading.Thread(target=upsert, daemon=True)
    thread.start()
    assert first_read_entered.wait(timeout=5), "首次读取未发生"

    # 首次读取已经取得旧快照，但尚未返回；此时另一个写者先提交一行。
    repo.merge_live_daily_asset("stock", _frame(["000002.SZ"]))
    release_first_read.set()
    thread.join(timeout=5)

    assert not errors, errors
    assert not thread.is_alive()
    assert pl.read_parquet(out)["symbol"].to_list() == [
        "000001.SZ",
        "000002.SZ",
        "000003.SZ",
    ]


def test_live_enriched_merge_preserves_recalculation_during_parquet_staging(tmp_path, monkeypatch):
    from contextlib import closing

    from app.enriched_generation import EnrichedPublication
    from app.indicators.pipeline import _merge_enriched_symbols

    first, second = "000001.SZ", "000002.SZ"
    base = tmp_path / "kline_daily_enriched"
    path = base / "date=2026-09-07" / "part.parquet"
    write = pl.DataFrame.write_parquet
    recalculated = False

    def stage_then_recalculate(frame, *args, **kwargs):
        nonlocal recalculated
        write(frame, *args, **kwargs)
        if not recalculated:
            recalculated = True
            publication = EnrichedPublication(tmp_path, "stock")
            output = _frame([second]).with_columns(close=22.0)
            _merge_enriched_symbols(base, publication, output, raw=None)
            publication.commit()

    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        repo.append_enriched(_frame([first, second]))
        monkeypatch.setattr(pl.DataFrame, "write_parquet", stage_then_recalculate)
        repo.merge_live_enriched_asset("stock", _frame([first]).with_columns(close=15.0))

    assert recalculated
    assert pl.read_parquet(path).select("symbol", "close").sort("symbol").rows() == [
        (first, 15.0),
        (second, 22.0),
    ]


def test_enriched_parquet_staging_does_not_hold_repository_write_lock(tmp_path, monkeypatch):
    from contextlib import closing

    first = "000001.SZ"
    original_write = pl.DataFrame.write_parquet
    repo = None

    def check_lock_is_available(frame, file, *args, **kwargs):
        if Path(file).name.startswith(".part.parquet."):
            assert repo._write_lock.acquire(timeout=0.1), "Parquet 编码期间持有 repository 写锁"
            repo._write_lock.release()
        return original_write(frame, file, *args, **kwargs)

    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        repo.append_enriched(_frame([first]))
        monkeypatch.setattr(pl.DataFrame, "write_parquet", check_lock_is_available)
        repo.merge_live_enriched_asset("stock", _frame([first]).with_columns(close=15.0))

    actual = pl.read_parquet(
        tmp_path / "kline_daily_enriched/date=2026-09-07/part.parquet"
    ).select("symbol", "close").rows()
    assert actual == [(first, 15.0)]


@pytest.mark.parametrize("method", ["flush_live_daily_asset", "flush_live_enriched_asset"])
def test_overwrite_parquet_staging_does_not_hold_repository_write_lock(
    tmp_path, monkeypatch, method,
):
    """Full-day replacements must encode before taking the repository lock."""
    from contextlib import closing

    original_write = pl.DataFrame.write_parquet
    repo = None

    def check_lock_is_available(frame, file, *args, **kwargs):
        if Path(file).name.startswith(".part.parquet."):
            assert repo._write_lock.acquire(timeout=0.1), "覆盖写 parquet 编码期间持有 repository 写锁"
            repo._write_lock.release()
        return original_write(frame, file, *args, **kwargs)

    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        monkeypatch.setattr(pl.DataFrame, "write_parquet", check_lock_is_available)
        if method == "flush_live_daily_asset":
            repo.flush_live_daily_asset("stock", _frame(["000001.SZ"]))
        else:
            repo.flush_live_enriched_asset("stock", _frame(["000001.SZ"]))


@pytest.mark.parametrize("kind", ["daily", "enriched"])
def test_repair_parquet_staging_does_not_hold_repository_write_lock(
    tmp_path, monkeypatch, kind,
):
    """Repair replacements use the same short critical section as live writes."""
    from contextlib import closing

    from app.enriched_generation import EnrichedPublication

    original_write = pl.DataFrame.write_parquet
    repo = None

    def check_lock_is_available(frame, file, *args, **kwargs):
        if Path(file).name.startswith(".part.parquet."):
            assert repo._write_lock.acquire(timeout=0.1), "修补 parquet 编码期间持有 repository 写锁"
            repo._write_lock.release()
        return original_write(frame, file, *args, **kwargs)

    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        monkeypatch.setattr(pl.DataFrame, "write_parquet", check_lock_is_available)
        if kind == "daily":
            repo.replace_daily_rows(
                "stock", date(2026, 9, 7), _frame(["000001.SZ"]),
                symbols=["000001.SZ"], backup_dir=tmp_path / "backup",
            )
        else:
            publication = EnrichedPublication(tmp_path)
            repo.replace_enriched_rows(
                "stock", _frame(["000001.SZ"]),
                covered={date(2026, 9, 7): ["000001.SZ"]}, publication=publication,
            )
            publication.commit()


def test_enriched_repair_rechecks_partition_after_generation_claim(tmp_path, monkeypatch):
    from contextlib import closing

    from app.enriched_generation import EnrichedPublication

    with closing(DataStore(tmp_path)) as store:
        repo = KlineRepository(store)
        repo.append_enriched(_frame(["000001.SZ"]))
        output = _frame(["000001.SZ"]).with_columns(close=15.0)
        target_publication = EnrichedPublication(tmp_path)
        original_publish = EnrichedPublication.publish_prepared_parquet
        competitor_ran = False

        def publish_after_competitor(self, temporary, out, data, **kwargs):
            nonlocal competitor_ran
            if self is target_publication and not competitor_ran:
                competitor_ran = True
                competitor = EnrichedPublication(tmp_path)
                competitor.write_parquet(
                    _frame(["000001.SZ"]).with_columns(close=30.0), out,
                )
                competitor.commit()
            return original_publish(self, temporary, out, data, **kwargs)

        monkeypatch.setattr(
            EnrichedPublication, "publish_prepared_parquet", publish_after_competitor,
        )
        with pytest.raises(ValueError, match="指标数据在修补期间发生变化"):
            repo.replace_enriched_rows(
                "stock", output, covered={date(2026, 9, 7): ["000001.SZ"]},
                publication=target_publication,
            )
        final = pl.read_parquet(
            tmp_path / "kline_daily_enriched/date=2026-09-07/part.parquet"
        )
        assert final["close"].to_list() == [30.0]


def test_upsert_pins_partition_before_parquet_read(tmp_path: Path, monkeypatch) -> None:
    """路径式读取跨 os.replace 会混读两个 inode，必须固定文件快照。"""
    repo = KlineRepository(DataStore(tmp_path))
    repo.merge_live_daily_asset("stock", _frame(["000001.SZ"]))

    out = tmp_path / "kline_daily" / "date=2026-09-07" / "part.parquet"
    original_read = pl.read_parquet

    def pinned_read(source, *args, **kwargs):
        assert not isinstance(source, (str, Path)), (
            "upsert 必须从已打开的 parquet 文件句柄读取，不能用可能被 os.replace 切换的路径"
        )
        return original_read(source, *args, **kwargs)

    monkeypatch.setattr(pl, "read_parquet", pinned_read)
    repo.merge_live_daily_asset("stock", _frame(["000002.SZ"]))

    assert original_read(out)["symbol"].to_list() == ["000001.SZ", "000002.SZ"]


def test_upsert_retry_fallback_pins_partition_before_parquet_read(
    tmp_path: Path, monkeypatch
) -> None:
    """乐观重试耗尽后的锁内回退也必须固定读取快照。"""
    repo = KlineRepository(DataStore(tmp_path))
    repo.merge_live_daily_asset("stock", _frame(["000001.SZ"]))

    out = tmp_path / "kline_daily" / "date=2026-09-07" / "part.parquet"
    original_read = pl.read_parquet

    def pinned_read(source, *args, **kwargs):
        assert not isinstance(source, (str, Path)), "回退路径不能按路径读取 parquet"
        return original_read(source, *args, **kwargs)

    monkeypatch.setattr(pl, "read_parquet", pinned_read)
    repo._optimistic_upsert_partition(out, _frame(["000002.SZ"]), None, retries=0)

    assert original_read(out)["symbol"].to_list() == ["000001.SZ", "000002.SZ"]


def test_upsert_retry_fallback_stages_parquet_outside_write_lock(tmp_path, monkeypatch):
    repo = KlineRepository(DataStore(tmp_path))
    repo.merge_live_daily_asset("stock", _frame(["000001.SZ"]))
    original_write = pl.DataFrame.write_parquet

    def check_lock_is_available(frame, file, *args, **kwargs):
        if Path(file).name.startswith(".part.parquet."):
            assert repo._write_lock.acquire(timeout=0.1), "回退路径 parquet 编码期间持有 repository 写锁"
            repo._write_lock.release()
        return original_write(frame, file, *args, **kwargs)

    monkeypatch.setattr(pl.DataFrame, "write_parquet", check_lock_is_available)
    out = tmp_path / "kline_daily/date=2026-09-07/part.parquet"
    repo._optimistic_upsert_partition(out, _frame(["000002.SZ"]), None, retries=0)
    assert pl.read_parquet(out)["symbol"].to_list() == ["000001.SZ", "000002.SZ"]


def test_upsert_retry_fallback_reads_partition_outside_write_lock(tmp_path, monkeypatch):
    import app.repository.writer_mixin as writer

    repo = KlineRepository(DataStore(tmp_path))
    repo.merge_live_daily_asset("stock", _frame(["000001.SZ"]))
    original_read = writer.read_parquet_partition
    read_entered = threading.Event()
    release_read = threading.Event()

    def delayed_read(*args, **kwargs):
        result = original_read(*args, **kwargs)
        read_entered.set()
        assert release_read.wait(timeout=5)
        return result

    monkeypatch.setattr(writer, "read_parquet_partition", delayed_read)
    error = []
    thread = threading.Thread(
        target=lambda: _capture_error(
            error, lambda: repo._optimistic_upsert_partition(
                tmp_path / "kline_daily/date=2026-09-07/part.parquet",
                _frame(["000002.SZ"]), None, retries=0,
            ),
        ),
        daemon=True,
    )
    thread.start()
    assert read_entered.wait(timeout=5)
    try:
        assert repo._write_lock.acquire(timeout=0.2), "回退路径读取分区期间持有 repository 写锁"
        repo._write_lock.release()
    finally:
        release_read.set()
    thread.join(timeout=5)
    assert not thread.is_alive() and not error, error


def _capture_error(errors, action):
    try:
        action()
    except BaseException as exc:  # noqa: BLE001 - surface worker failures to the test
        errors.append(exc)


@pytest.mark.parametrize("kind", ["daily", "enriched"])
def test_overwrite_refuses_to_publish_stale_staged_snapshot(tmp_path, monkeypatch, kind):
    from app.repository.writer_mixin import _PartitionChangedError

    repo = KlineRepository(DataStore(tmp_path))
    merge = repo.merge_live_daily_asset if kind == "daily" else repo.merge_live_enriched_asset
    merge("stock", _frame(["000001.SZ"]))
    original_write = pl.DataFrame.write_parquet
    concurrent_write = False

    def write_then_update(frame, file, *args, **kwargs):
        nonlocal concurrent_write
        original_write(frame, file, *args, **kwargs)
        if Path(file).name.startswith(".part.parquet.") and not concurrent_write:
            concurrent_write = True
            merge("stock", _frame(["000002.SZ"]))

    monkeypatch.setattr(pl.DataFrame, "write_parquet", write_then_update)
    with pytest.raises(_PartitionChangedError):
        if kind == "daily":
            repo.flush_live_daily_asset("stock", _frame(["000001.SZ"]).with_columns(close=99.0))
        else:
            repo.flush_live_enriched_asset("stock", _frame(["000001.SZ"]).with_columns(close=99.0))
    table = "kline_daily" if kind == "daily" else "kline_daily_enriched"
    rows = pl.read_parquet(tmp_path / table / "date=2026-09-07/part.parquet").sort("symbol")
    assert rows.select("symbol", "close").rows() == [("000001.SZ", 10.0), ("000002.SZ", 10.0)]


def test_flush_enriched_pins_partition_before_parquet_read(tmp_path: Path, monkeypatch) -> None:
    """盘后/实时覆写前的旧内容探测也不能按可变路径读取。"""
    repo = KlineRepository(DataStore(tmp_path))
    out = tmp_path / "kline_index_enriched" / "date=2026-09-07" / "part.parquet"
    out.parent.mkdir(parents=True)
    repo._atomic_write_parquet(_frame(["000001.SH"]), out)

    original_read = pl.read_parquet

    def pinned_read(source, *args, **kwargs):
        assert not isinstance(source, (str, Path)), "覆写路径不能按路径读取 parquet"
        return original_read(source, *args, **kwargs)

    monkeypatch.setattr(pl, "read_parquet", pinned_read)
    repo.flush_live_enriched_asset("index", _frame(["000002.SH"]))

    assert original_read(out)["symbol"].to_list() == ["000002.SH"]
