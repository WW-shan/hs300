"""HS300 当前成分获取的失败边界测试。"""
from __future__ import annotations

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import polars as pl
import pytest

from app.hs300 import current


class _FakeResponse:
    def __init__(self, payload: bytes) -> None:
        self._payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self) -> bytes:
        return self._payload


def _member_frame(count: int) -> pl.DataFrame:
    return pl.DataFrame({
        "品种代码": [f"{i:06d}" for i in range(count)],
        "品种名称": [f"name-{i}" for i in range(count)],
    })


def test_fetch_current_members_rejects_partial_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    """降级源返回 288 只时不能把残缺名单当成 HS300。"""
    monkeypatch.setattr(current, "_fetch_csindex_frame", lambda: (_ for _ in ()).throw(RuntimeError("csindex down")))
    monkeypatch.setattr(current, "_fetch_em_frame", lambda: _member_frame(288))

    with pytest.raises(current.CurrentMembersError, match="288"):
        current.fetch_current_members()


def test_em_fallback_paginates_with_explicit_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """东方财富降级必须分页取满 300, 且网络调用必须带显式 timeout。"""
    calls: list[tuple[str, float]] = []

    def fake_urlopen(url: str, timeout: float):
        calls.append((url, timeout))
        page = int(url.split("pn=", 1)[1].split("&", 1)[0])
        start = (page - 1) * 100
        rows = [
            {"f12": f"{i:06d}", "f14": f"name-{i}"}
            for i in range(start, min(start + 100, 300))
        ]
        return _FakeResponse(json.dumps({"data": {"total": 300, "diff": rows}}).encode())

    import akshare as ak

    monkeypatch.setattr(
        ak,
        "index_stock_cons",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("不应再调用无超时的 AkShare 降级接口")),
    )
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    frame = current._fetch_em_frame()
    assert frame.height == 300
    assert [call[1] for call in calls] == [current.HS300_HTTP_TIMEOUT] * 3
    assert all("fid=f12" in url for url, _ in calls)


@pytest.mark.parametrize("totals", [(301, 301, 301, 301), (301, 300, 300), (300, 300, 299), (None,) * 3])
def test_fallback_rejects_incomplete_or_changing_page_totals(monkeypatch, totals):
    pages = iter(totals)

    def fake_urlopen(url, timeout):
        start = (int(url.split("pn=")[1].split("&")[0]) - 1) * 100
        rows = [{"f12": f"{i:06d}", "f14": str(i)} for i in range(start, min(start + 100, 300))]
        return _FakeResponse(json.dumps({"data": {"total": next(pages), "diff": rows}}).encode())

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(current.CurrentMembersError):
        current._fetch_em_frame()


def test_official_uses_named_columns_and_checks_exchange(monkeypatch):
    import pandas as pd

    raw = pd.DataFrame({
        "日期Date": [20240920], "指数代码 Index Code": [300],
        "指数名称 Index Name": ["沪深300"], "指数英文名称Index Name(Eng)": ["CSI 300"],
        "成份券代码Constituent Code": [920001], "成份券英文名称Constituent Name(Eng)": ["company"],
        "成份券名称Constituent Name": ["测试公司"], "交易所英文名称Exchange(Eng)": ["BSE"],
        "交易所Exchange": ["北京证券交易所"],
    })
    monkeypatch.setattr("urllib.request.urlopen", lambda *a, **k: _FakeResponse(b""))
    monkeypatch.setattr(pd, "read_excel", lambda _: raw.copy())
    members = current._members_from_frame(current._fetch_csindex_frame(), "csindex")
    assert members.members == ({"symbol": "920001.BJ", "name": "测试公司"},)
    assert current.normalize_symbol("920001") == "920001.BJ"
    raw = raw.rename(columns={"日期Date": "其他"})
    with pytest.raises(current.CurrentMembersError):
        current._fetch_csindex_frame()


@pytest.mark.parametrize("code", ["600001", "600001.SH"])
def test_conflicting_exchange_cannot_be_ignored(monkeypatch, code):
    frame = _member_frame(300).rename({"品种代码": "成分券代码", "品种名称": "成分券名称"})
    frame[0, "成分券代码"] = code
    frame = frame.with_columns(pl.lit("深圳证券交易所").alias("交易所"))
    monkeypatch.setattr(current, "_fetch_csindex_frame", lambda: frame)
    monkeypatch.setattr(current, "_fetch_em_frame", lambda: _member_frame(300))
    assert current.fetch_current_members().source == "em"


def test_csindex_fetch_uses_explicit_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    """官方源网络调用必须有显式 timeout, 不能无限等待。"""
    import akshare as ak

    monkeypatch.setattr(
        ak,
        "index_stock_cons_csindex",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("不应再调用无超时的 AkShare 官方接口")),
    )

    def fake_urlopen(_url: str, timeout: float):
        assert timeout == current.HS300_HTTP_TIMEOUT
        raise TimeoutError("slow csindex")

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    with pytest.raises(TimeoutError, match="slow csindex"):
        current._fetch_csindex_frame()


def test_load_current_members_falls_back_to_fresh_cache_on_timeout(tmp_path: Path) -> None:
    cache = tmp_path / "current_members.json"
    cache.write_text(json.dumps(_valid_payload()), encoding="utf-8")

    def timeout():
        raise TimeoutError("network down")

    result = current.load_current_members(
        refresh=True,
        cache_path=cache,
        fetcher=timeout,
        background_refresh=False,
    )
    assert result.source == "csindex"
    assert len(result.members) == 300


def test_background_refresh_is_per_cache_path(tmp_path: Path) -> None:
    """不同缓存路径的后台刷新不能互相阻塞 (测试隔离/多数据目录)。"""
    cache_one = tmp_path / "one.json"
    cache_two = tmp_path / "two.json"
    payload = _valid_payload()
    payload["fetched_at"] = (datetime.now(UTC) - timedelta(hours=5, minutes=59)).isoformat()
    for path in (cache_one, cache_two):
        path.write_text(json.dumps(payload), encoding="utf-8")

    first_started = threading.Event()
    release_first = threading.Event()
    second_called = threading.Event()
    members = tuple(_valid_payload()["members"])

    def first_fetcher() -> current.CurrentMembers:
        first_started.set()
        release_first.wait(timeout=5.0)
        return current.CurrentMembers(
            as_of=payload["as_of"], source="csindex",
            fetched_at=current._now_iso(), members=members,
        )

    def second_fetcher() -> current.CurrentMembers:
        second_called.set()
        return current.CurrentMembers(
            as_of=payload["as_of"], source="csindex",
            fetched_at=current._now_iso(), members=members,
        )

    try:
        assert current.load_current_members(cache_path=cache_one, fetcher=first_fetcher).as_of == payload["as_of"]
        assert first_started.wait(timeout=2.0)
        assert current.load_current_members(cache_path=cache_two, fetcher=second_fetcher).as_of == payload["as_of"]
        assert second_called.wait(timeout=2.0)
    finally:
        release_first.set()


def test_synchronous_cache_miss_does_not_block_other_paths(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()
    other_started = threading.Event()

    def offline():
        started.set()
        release.wait(timeout=5)
        raise TimeoutError("slow source")

    def independent():
        other_started.set()
        return current.CurrentMembers(
            as_of="2020-01-02", source="em", fetched_at=current._now_iso(),
            members=tuple(_valid_payload()["members"]),
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(current.load_current_members, cache_path=tmp_path / "one.json", fetcher=offline)
        try:
            assert started.wait(timeout=2)
            second = pool.submit(current.load_current_members, cache_path=tmp_path / "two.json", fetcher=independent)
            assert other_started.wait(timeout=2)
            assert len(second.result(timeout=2).symbols) == 300
        finally:
            release.set()
        with pytest.raises(current.CurrentMembersError, match="slow source"):
            first.result(timeout=2)


def _watch_waiter(cache, monkeypatch):
    joined = threading.Event()
    pending = current._REFRESHING_PATHS[cache.resolve()]
    wait = pending.result

    def observe(*args, **kwargs):
        joined.set()
        return wait(*args, **kwargs)

    monkeypatch.setattr(pending, "result", observe)
    return joined


@pytest.mark.parametrize("offline", [False, True])
def test_concurrent_explicit_refresh_shares_background_result(tmp_path: Path, monkeypatch, offline) -> None:
    cache = tmp_path / "members.json"
    payload = _valid_payload()
    payload["fetched_at"] = (datetime.now(UTC) - timedelta(hours=5, minutes=59)).isoformat()
    cache.write_text(json.dumps(payload))
    started = threading.Event()
    release = threading.Event()
    calls = []

    def fetcher():
        calls.append(1)
        started.set()
        release.wait(timeout=5)
        if offline:
            raise TimeoutError("offline")
        return current.CurrentMembers(
            as_of="2020-01-02", source="csindex", fetched_at=current._now_iso(),
            members=tuple(payload["members"]),
        )

    try:
        assert current.load_current_members(cache_path=cache, fetcher=fetcher).to_dict() == payload
        assert started.wait(timeout=2)
        joined = _watch_waiter(cache, monkeypatch)
        with ThreadPoolExecutor(max_workers=1) as pool:
            other = pool.submit(current.load_current_members, refresh=True, cache_path=cache, fetcher=fetcher)
            try:
                assert joined.wait(timeout=2)
            finally:
                release.set()
            assert other.result(timeout=2).as_of == (payload["as_of"] if offline else "2020-01-02")
    finally:
        release.set()
    assert len(calls) == 1
    assert current.load_current_members(cache_path=cache, refresh=True, fetcher=fetcher).symbols
    assert len(calls) == 2


@pytest.mark.parametrize("cache_age", [None, 2, 7])
def test_joined_failed_refresh_rechecks_ttl_per_caller_and_allows_retry(tmp_path, monkeypatch, cache_age):
    cache = tmp_path / "members.json"
    payload = _valid_payload()
    if cache_age is not None:
        payload["fetched_at"] = (datetime.now(UTC) - timedelta(hours=cache_age)).isoformat()
        cache.write_text(json.dumps(payload))
    started = threading.Event()
    release = threading.Event()
    calls = []

    def offline():
        calls.append(1)
        started.set()
        release.wait(timeout=5)
        raise TimeoutError("offline")

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(current.load_current_members, refresh=True, cache_path=cache, fetcher=offline)
        try:
            assert started.wait(timeout=2)
            joined = _watch_waiter(cache, monkeypatch)
            second = pool.submit(current.load_current_members, cache_path=cache, fetcher=offline, ttl_seconds=300)
            assert joined.wait(timeout=2)
        finally:
            release.set()
        if cache_age == 2:
            assert first.result(timeout=2).to_dict() == payload
        else:
            with pytest.raises(current.CurrentMembersError, match="offline"):
                first.result(timeout=2)
        with pytest.raises(current.CurrentMembersError, match="offline"):
            second.result(timeout=2)
    assert len(calls) == 1
    updated = current.CurrentMembers("2020-01-02", "csindex", current._now_iso(), tuple(payload["members"]))
    assert current.load_current_members(refresh=True, cache_path=cache, fetcher=lambda: updated) == updated


@pytest.mark.parametrize("same_second", [False, True])
def test_refresh_does_not_roll_back_a_newer_cache(tmp_path, same_second):
    cache = tmp_path / "members.json"
    payload = _valid_payload()
    stamp = datetime.now(UTC) - timedelta(minutes=2)
    payload["fetched_at"] = (stamp if same_second else stamp + timedelta(minutes=1)).isoformat()

    def refresh():
        cache.write_text(json.dumps(payload))  # 抓取期间另一进程已发布
        return current.CurrentMembers("2020-01-02", "csindex", stamp.isoformat(), tuple(payload["members"]))

    result = current.load_current_members(refresh=True, cache_path=cache, fetcher=refresh)
    assert result.as_of == ("2020-01-02" if same_second else payload["as_of"])
    assert current.read_cached_members(cache) == result


def test_joining_refresh_does_not_inherit_another_callers_cache_policy(tmp_path, monkeypatch):
    cache = tmp_path / "members.json"
    payload = _valid_payload()
    payload["fetched_at"] = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    fresh = current.CurrentMembers("2020-01-02", "csindex", current._now_iso(), tuple(payload["members"]))
    started = threading.Event()
    release = threading.Event()
    original = current.read_cached_members

    def observe(*args, **kwargs):
        # 首次未命中到任务登记之间，其他进程填入了 2 小时前的缓存。
        if cache.resolve() in current._REFRESHING_PATHS and not started.is_set():
            cache.write_text(json.dumps(payload))
            started.set()
            release.wait(timeout=5)
        return original(*args, **kwargs)

    monkeypatch.setattr(current, "read_cached_members", observe)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(current.load_current_members, cache_path=cache, fetcher=lambda: fresh)
        try:
            assert started.wait(timeout=2)
            joined = _watch_waiter(cache, monkeypatch)
            forced = pool.submit(current.load_current_members, cache_path=cache, fetcher=lambda: fresh, refresh=True)
            assert joined.wait(timeout=2)
        finally:
            release.set()
        assert first.result(timeout=2).as_of in (payload["as_of"], fresh.as_of)
        assert forced.result(timeout=2) == fresh
    assert original(cache) == fresh


def test_background_thread_start_failure_does_not_block_pre_expiry_cache(tmp_path, monkeypatch):
    cache = tmp_path / "members.json"
    payload = _valid_payload()
    payload["fetched_at"] = (datetime.now(UTC) - timedelta(hours=5, minutes=59)).isoformat()
    cache.write_text(json.dumps(payload))
    attempts = []

    def fail(_):
        attempts.append(1)
        raise RuntimeError("could not start thread")

    monkeypatch.setattr(threading.Thread, "start", fail)
    for _ in range(2):
        assert current.load_current_members(cache_path=cache).to_dict() == payload
    assert len(attempts) == 2
    assert cache.resolve() not in current._REFRESHING_PATHS


def test_load_current_members_refreshes_before_expiration(tmp_path: Path) -> None:
    """即将过期的合法缓存可在后台刷新，过期后不能继续使用。"""
    cache = tmp_path / "current_members.json"
    old_members = [{"symbol": f"{i:06d}.SZ", "name": f"old-{i}"} for i in range(300)]
    cache.write_text(json.dumps({
        "as_of": "2020-01-01",
        "source": "csindex",
        "fetched_at": (datetime.now(UTC) - timedelta(hours=5, minutes=59)).isoformat(),
        "count": 300,
        "members": old_members,
    }), encoding="utf-8")

    fetched = threading.Event()
    new_members = tuple(
        {"symbol": f"{i:06d}.SZ", "name": f"new-{i}"}
        for i in range(300)
    )

    def fetcher() -> current.CurrentMembers:
        fetched.set()
        return current.CurrentMembers(
            as_of="2020-01-02",
            source="csindex",
            fetched_at=current._now_iso(),
            members=new_members,
        )

    started = time.perf_counter()
    result = current.load_current_members(cache_path=cache, fetcher=fetcher)
    elapsed = time.perf_counter() - started
    assert elapsed < 0.5
    assert result.as_of == "2020-01-01"
    assert fetched.wait(timeout=2.0)

    deadline = time.time() + 2.0
    while time.time() < deadline:
        stored = json.loads(cache.read_text(encoding="utf-8"))
        if stored["as_of"] == "2020-01-02":
            break
        time.sleep(0.02)
    assert json.loads(cache.read_text(encoding="utf-8"))["as_of"] == "2020-01-02"


def _valid_payload():
    return {
        "as_of": "2020-01-01", "source": "csindex", "fetched_at": current._now_iso(),
        "count": 300,
        "members": [{"symbol": f"{600000 + i}.SH", "name": f"n{i}"} for i in range(300)],
    }


@pytest.mark.parametrize("case", ["array", "manual", "short", "count", "duplicates", "bad_code", "market",
                                 "future", "old", "naive", "undated", "as_of", "invalid_time", "index"])
def test_corrupt_or_expired_membership_fails_closed_when_offline(tmp_path, case):
    cache = tmp_path / "members.json"
    payload = _valid_payload()
    if case == "array":
        payload = []
    elif case == "manual":
        payload["source"] = "manual"
    elif case == "short":
        payload["members"] = payload["members"][:288]
        payload["count"] = 288
    elif case == "count":
        payload["count"] = 299
    elif case == "duplicates":
        payload["members"][0] = payload["members"][1]
    elif case == "bad_code":
        payload["members"][0]["symbol"] = "abc123456.SH"
    elif case == "market":
        payload["members"][0]["symbol"] = "600001.SZ"
    elif case == "old":
        payload["fetched_at"] = (datetime.now(UTC) - timedelta(hours=6)).isoformat()
    elif case == "future":
        payload["fetched_at"] = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    elif case == "naive":
        payload["fetched_at"] = datetime.now().isoformat()
    elif case == "invalid_time":
        payload["fetched_at"] = []
    elif case == "undated":
        del payload["fetched_at"]
    elif case == "as_of":
        payload["as_of"] = "2099-12-01"
    elif case == "index":
        payload["index_code"] = "000905"
    cache.write_text(json.dumps(payload))
    before = cache.read_bytes()

    def offline():
        raise TimeoutError("offline")

    with pytest.raises(current.CurrentMembersError):
        current.load_current_members(cache_path=cache, fetcher=offline)
    assert cache.read_bytes() == before


def test_invalid_network_code_falls_back_to_complete_list(monkeypatch):
    data = _member_frame(300).to_dict(as_series=False)
    data["品种代码"][0] = "broken600999"
    monkeypatch.setattr(current, "_fetch_csindex_frame", lambda: pl.DataFrame(data))
    monkeypatch.setattr(current, "_fetch_em_frame", lambda: _member_frame(300))
    assert current.fetch_current_members().source == "em"


def test_malformed_cache_api_reports_service_unavailable(tmp_path, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import hs300

    cache = tmp_path / "members.json"
    cache.write_text("[]")
    monkeypatch.setattr(current, "default_cache_path", lambda: cache)
    for name in ("_fetch_csindex_frame", "_fetch_em_frame"):
        monkeypatch.setattr(current, name, lambda: _member_frame(288))
    app = FastAPI()
    app.include_router(hs300.router)
    with TestClient(app) as client:
        assert client.get("/api/hs300/current").status_code == 503


def test_scoped_strategy_context_restricts_all_frames_without_reusing_global_market():
    from datetime import date

    from app.strategy.engine import StrategyDataContext, scope_strategy_context

    frame = pl.DataFrame({"symbol": ["600001.SH", "600002.SH"], "amount": [1, 999]})
    ctx = StrategyDataContext("stock", "1d", date(2026, 6, 1), frame, frame, frame, object(), "full")
    scoped = scope_strategy_context(ctx, ["600001.SH"])
    assert scoped.market is None and scoped.cache_key != ctx.cache_key
    for df in (scoped.current, scoped.history, scoped.daily_history):
        assert df["symbol"].to_list() == ["600001.SH"]
    assert ctx.current.height == 2 and ctx.market is not None
    assert scope_strategy_context(ctx, []).history.is_empty()
    assert scope_strategy_context(ctx, None) is ctx


@pytest.mark.parametrize("bad_day", ["2024-05-02", None, "broken"])
def test_official_members_cannot_mix_different_effective_dates(monkeypatch, bad_day):
    frame = _member_frame(300).rename({"品种代码": "成分券代码", "品种名称": "成分券名称"})
    frame = frame.with_columns(pl.Series("日期", ["2024-05-01"] * 299 + [bad_day]))
    monkeypatch.setattr(current, "_fetch_csindex_frame", lambda: frame)
    monkeypatch.setattr(current, "_fetch_em_frame", lambda: _member_frame(300))
    assert current.fetch_current_members().source == "em"
