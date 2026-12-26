import gc
import weakref
from concurrent.futures import ThreadPoolExecutor

import pytest

from app.api import backtest as api
from app.services.shared_work import WorkBusyError


@pytest.fixture(autouse=True)
def isolate(monkeypatch):
    monkeypatch.setattr(api, "_running_jobs", {})
    monkeypatch.setattr(api, "_daily_data_revisions", lambda data_dir=None: {})


def test_active_limit_keeps_reconnects_available(monkeypatch):
    monkeypatch.setattr(api, "_MAX_ACTIVE_JOBS", 1)
    job, new = api._acquire_or_evict_job("a", force=False)
    assert new
    assert api._acquire_or_evict_job("a", force=False) == (job, False)
    with pytest.raises(WorkBusyError):
        api._acquire_or_evict_job("b", force=False)


def test_only_one_connection_can_start_an_unstarted_job():
    job, _ = api._acquire_or_evict_job("a", force=False)
    with ThreadPoolExecutor(20) as pool:
        results = list(pool.map(lambda _: api._claim_job_start(job), range(50)))
    assert sum(results) == 1


def test_cancelled_job_does_not_prevent_identical_rerun():
    first, _ = api._acquire_or_evict_job("rerun", force=False)
    first.cancel_event.set()
    first.done = True
    second, created = api._acquire_or_evict_job("rerun", force=False)
    assert created and second is not first and not second.cancel_event.is_set()


def test_thread_exhaustion_does_not_leave_a_failed_task_in_the_queue(monkeypatch):
    def fail(_):
        raise RuntimeError("no thread")

    job, _ = api._acquire_or_evict_job("no-thread", force=False)
    monkeypatch.setattr(api.threading.Thread, "start", fail)
    api._start_job_thread(job, lambda: None)
    assert job.done and job.error
    assert api._acquire_or_evict_job("no-thread", force=False)[1]


def _stub_walkforward_market_days(monkeypatch):
    from app.services.etf_sync import trading_dates

    monkeypatch.setattr("app.repository.enriched_partition_dates", lambda root, asset, a, b: list(trading_dates(a, b)))


@pytest.mark.parametrize("path", ["strategy", "optimize-robust", "walkforward"])
def test_unread_response_cannot_hold_an_unstarted_job(monkeypatch, path):
    import asyncio
    from types import SimpleNamespace

    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    monkeypatch.setattr(api, "_start_job_thread", lambda job, _: api._finish_job(job, result={}))
    route = getattr(api, path.replace("-", "_") + "_stream")
    kwargs = {} if path == "strategy" else {"param_grid": '{"p":[1]}'}
    if path == "walkforward":
        _stub_walkforward_market_days(monkeypatch)

    async def disconnect():
        response = await route(
            SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())),
            strategy_id="demo", start="2023-01-01", end="2024-12-31", **kwargs,
        )
        await response.body_iterator.aclose()

    asyncio.run(disconnect())
    assert all(job.started or job.done for job in api._running_jobs.values())


def test_minute_fill_uses_the_same_coverage_check_before_post_or_stream_admission(monkeypatch):
    from datetime import date
    from types import SimpleNamespace

    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    def unexpected_admission(*args):
        raise HTTPException(409, "unexpected admission")

    monkeypatch.setattr(api, "admit_request", unexpected_admission)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    app = FastAPI()
    app.state.repo = SimpleNamespace(earliest_minute_date=lambda: date(2024, 4, 5),
                                     list_minute_dates=lambda *args: [date(2024, 1, 1)])
    app.include_router(api.router)
    client = TestClient(app)
    params = {"strategy_id": "demo", "start": "2024-03-01", "end": "2024-05-01", "minute_fill": True}
    for permitted, message in [(False, "分钟K精确回测"), (True, "2024-04-05")]:
        app.state.capabilities = SimpleNamespace(has=lambda _, enabled=permitted: enabled)
        post = client.post("/api/backtest/strategy/run", json=params)
        assert post.status_code in {400, 403} and message in post.json()["detail"]
        stream = client.get("/api/backtest/strategy/stream", params=params)
        assert "event: error" in stream.text and message in stream.text
        assert not api._running_jobs
    # ETF 按自身的分钟历史覆盖检查，不读取股票的起始日期。
    etf = dict(params, asset_type="etf")
    assert client.get("/api/backtest/strategy/stream", params=etf).status_code == 409


@pytest.mark.parametrize("asset", ["stock", "etf"])
@pytest.mark.parametrize("gap", [
    "middle", "tail", "incomplete", "empty", "compact", "corrupt", "zero_rows", "wrong_day", "missing_close", "none",
])
def test_precise_fill_requires_published_market_days_before_admission(
    tmp_path, monkeypatch, asset, gap,
):
    from datetime import date, datetime, time
    from types import SimpleNamespace

    import polars as pl
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    from app.repository import DataStore, KlineRepository, enriched_dirname

    def admitted(*args):
        raise HTTPException(409, "admitted")

    monkeypatch.setattr(api, "admit_request", admitted)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    app = FastAPI()
    app.state.capabilities = SimpleNamespace(has=lambda _: True)
    app.include_router(api.router)
    days = [date(2024, 1, day) for day in (8, 9, 10)]
    missing = None if gap == "none" else days[2] if gap == "tail" else days[1]
    minute = "kline_etf_minute" if asset == "etf" else "kline_minute"
    symbol = "159915.SZ" if asset == "etf" else "600000.SH"
    for day in days:
        daily = tmp_path / enriched_dirname(asset) / f"date={day}"
        daily.mkdir(parents=True)
        pl.DataFrame({"symbol": [symbol], "date": [day]}).write_parquet(daily / "part-0.parquet")
        bars = tmp_path / minute / f"date={day}"
        if day == missing and gap in {"middle", "tail", "incomplete", "empty", "compact"}:
            if gap == "incomplete":
                bars.mkdir(parents=True)
                (bars / "part.parquet.tmp").touch()
            elif gap == "empty":
                bars.mkdir(parents=True)
                (bars / "part.parquet").touch()
            elif gap == "compact":
                compact = tmp_path / minute / f"date={day:%Y%m%d}"
                compact.mkdir(parents=True)
                (compact / "part.parquet").write_bytes(b"nonempty")
            continue
        bars.mkdir(parents=True)
        part = bars / "part.parquet"
        stamp = days[0] if day == missing and gap == "wrong_day" else day
        frame = pl.DataFrame({
            "symbol": [symbol], "datetime": [datetime.combine(stamp, time(9, 31))],
            "open": [10.0], "high": [10.0], "low": [10.0], "close": [10.0],
            "volume": [100.0], "amount": [1000.0],
        })
        if day == missing and gap == "corrupt":
            part.write_bytes(b"truncated parquet")
        elif day == missing and gap == "zero_rows":
            frame.clear().write_parquet(part)
        elif day == missing and gap == "missing_close":
            frame.drop("close").write_parquet(part)
        else:
            frame.write_parquet(part)

    store = DataStore(tmp_path)
    try:
        app.state.repo = KlineRepository(store)
        client = TestClient(app)
        # A weekend before the first market session does not require minute data.
        params = {"strategy_id": "demo", "asset_type": asset, "minute_fill": True,
                  "start": "2024-01-06" if not missing else "2024-01-08", "end": "2024-01-10"}
        post = client.post("/api/backtest/strategy/run", json=params)
        stream = client.get("/api/backtest/strategy/stream", params=params)
        if missing:
            assert post.status_code == 400 and str(missing) in post.json()["detail"]
            assert "event: error" in stream.text and str(missing) in stream.text
        else:
            assert post.status_code == stream.status_code == 409
        assert not api._running_jobs
    finally:
        store.close()


@pytest.mark.parametrize("current_hs300", [False, True])
def test_minute_fill_checks_the_same_post_cutoff_dates_as_the_daily_matrix(tmp_path, monkeypatch, current_hs300):
    from datetime import date
    from types import SimpleNamespace

    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    def admitted(*args):
        raise HTTPException(409, "admitted")

    monkeypatch.setattr(api, "admit_request", admitted)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    app = FastAPI()
    app.state.capabilities = SimpleNamespace(has=lambda _: True)
    app.state.repo = SimpleNamespace(
        store=SimpleNamespace(data_dir=tmp_path), list_minute_dates=lambda *_: [date(2026, 12, 1)],
    )
    app.include_router(api.router)
    params = {"strategy_id": "demo", "start": "2026-12-01", "end": "2026-12-02",
              "minute_fill": True, "hs300": current_hs300}
    with TestClient(app) as client:
        post = client.post("/api/backtest/strategy/run", json=params)
        stream = client.get("/api/backtest/strategy/stream", params=params)
    if current_hs300:
        assert post.status_code == 400 and "2026-12-02" in post.json()["detail"]
        assert "event: error" in stream.text and "2026-12-02" in stream.text
    else:
        assert post.status_code == stream.status_code == 409
    assert not api._running_jobs


def test_stream_sanitizes_non_finite_strategy_results_and_honors_cancel(monkeypatch):
    import json

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    def finish(job, _):
        if cancelled:
            job.cancel_event.set()
        api._finish_job(job, result={"stats": {"score": float("inf"), "values": (float("nan"), 0)}})

    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api, "_start_job_thread", finish)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    for cancelled in (False, True):
        response = client.get("/api/backtest/strategy/stream", params={
            "strategy_id": "demo", "start": "2024-01-01", "end": "2024-05-01", "force": True,
        })
        if cancelled:
            assert "event: error" in response.text and "已取消" in response.text
        else:
            assert json.loads(response.text.split("data: ")[1])["stats"] == {"score": None, "values": [None, 0]}


def test_completed_cache_eviction_does_not_retain_results_via_timer(monkeypatch):
    timers = []

    class Timer:
        def __init__(self, delay, callback):
            self.callback = callback
            self.cancelled = False
            timers.append(self)

        def start(self):
            pass

        def cancel(self):
            self.cancelled = True

    monkeypatch.setattr(api.threading, "Timer", Timer)
    monkeypatch.setattr(api, "_MAX_FINISHED_JOBS", 1)
    first, _ = api._acquire_or_evict_job("a", force=False)
    reference = weakref.ref(first)
    api._finish_job(first, result={"large": [1] * 1000})
    second, _ = api._acquire_or_evict_job("b", force=False)
    api._finish_job(second, result={})
    api._cleanup_stale_jobs()
    assert set(api._running_jobs) == {"b"}
    assert sum(not timer.cancelled for timer in timers) == 1
    del first
    gc.collect()
    assert reference() is None


def test_completed_hs300_job_is_invalidated_by_membership_change(monkeypatch):
    from app.hs300 import current

    members = ["600001.SH"]
    monkeypatch.setattr(current, "read_cached_members", lambda path: current.CurrentMembers(
        as_of="2020-01-01", source="csindex", fetched_at=current._now_iso(),
        members=tuple({"symbol": s, "name": s} for s in members),
    ))
    first, _ = api._acquire_or_evict_job("test", force=False, hs300=True)
    first.done = True
    assert api._acquire_or_evict_job("test", force=False, hs300=True) == (first, False)
    members[:] = ["000001.SZ"]
    second, new = api._acquire_or_evict_job("test", force=False, hs300=True)
    assert new and second is not first
    second.done = True
    monkeypatch.setattr(current, "read_cached_members", lambda path: None)
    assert api._acquire_or_evict_job("test", force=False, hs300=True)[1]


@pytest.mark.parametrize(("path", "params"), [
    ("factor/run", {"factor_name": "momentum_5d"}),
    ("factor/batch", {"factor_names": ["momentum_5d"]}),
    ("strategy/run", {"strategy_id": "demo"}),
    ("strategy/stream", {"strategy_id": "demo"}),
    ("optimize-robust/stream", {"strategy_id": "demo", "param_grid": "{}"}),
    ("walkforward/stream", {"strategy_id": "demo", "param_grid": "{}"}),
])
def test_explicit_empty_hs300_pool_is_rejected_before_admission(monkeypatch, path, params):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    def unexpected_admission(*args):
        raise HTTPException(409, "unexpected admission")

    monkeypatch.setattr(api, "admit_request", unexpected_admission)
    monkeypatch.setattr(api, "_get_engine", lambda _: object())
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    url = f"/api/backtest/{path}"
    args = dict(params, start="2024-01-01", end="2024-12-31", hs300=True)
    if path.endswith("stream"):
        response = client.get(url, params={**args, "symbols": " , "})
    else:
        response = client.post(url, json={**args, "symbols": []})
    assert response.status_code == 422
    assert "股票池" in response.json()["detail"]
    assert not api._running_jobs


def test_stream_rejects_missing_position_policy_before_admission(monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    def unexpected_admission(*args):
        raise HTTPException(409, "unexpected admission")

    monkeypatch.setattr(api, "admit_request", unexpected_admission)
    app = FastAPI()
    app.include_router(api.router)
    response = TestClient(app).get("/api/backtest/strategy/stream", params={
        "strategy_id": "demo", "start": "2024-01-01", "position_sizing": "policy",
    })
    assert response.status_code == 400
    assert "仓位策略" in response.json()["detail"]
    assert not api._running_jobs


@pytest.mark.parametrize("path", ["strategy", "optimize-robust", "walkforward"])
def test_invalid_stream_options_never_admit_a_job(monkeypatch, path):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    def unexpected_admission(*args):
        raise HTTPException(409, "unexpected admission")

    monkeypatch.setattr(api, "admit_request", unexpected_admission)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app)
    options = {
        "strategy_id": "demo", "param_grid": '{"p":[1]}', "start": "2023-01-01", "end": "2024-12-31",
    }
    invalid = [
        ("params", "[]"), ("overrides", "{"), ("overrides", "null"), ("mode", "other"),
        ("position_sizing", "other"), ("matching", "other"), ("end", "2022-01-01"),
        ("params", '{"foo":[NaN]}'), ("overrides", '{"risk":1e999}'), ("commission_pct", "nan"),
        ("stamp_tax_pct", "-1"), ("fees_pct", "-0.01"), ("slippage_bps", "10000"),
        ("max_positions", "0"), ("max_exposure_pct", "1.001"), ("initial_capital", "0"),
        ("initial_capital", "inf"), ("holding_days", "0"),
    ]
    if path == "strategy":
        invalid += [("entry_fill", "x"), ("exit_fill", "x"), ("regime_filter", "false"),
                    ("position_policy_params", '{"rate":[]}')]
    else:
        invalid += [("param_grid", "[]"), ("param_grid", "{}"), ("position_sizing", "policy"), ("direction", "other"),
                    ("param_grid", '{"p":[Infinity]}'), ("matrix_cache_max_mb", "0")]
    if path == "walkforward":
        invalid += [("train_days", 0), ("test_days", 0), ("step_days", -1), ("test_days", 5000)]
    for key, value in invalid:
        response = client.get(f"/api/backtest/{path}/stream", params={**options, key: value})
        assert response.status_code in {400, 422}, (key, value, response.text)
        assert not api._running_jobs


@pytest.mark.parametrize("literal", ["NaN", "Infinity", "-Infinity", "1e999"])
def test_nonfinite_json_body_never_becomes_a_response_serialization_failure(literal):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(api.router)
    with TestClient(app, raise_server_exceptions=False) as client:
        for path, body in [
            ("run", '{"symbols":["600000.SH"],"fees_pct":VALUE}'),
            ("strategy/run", '{"strategy_id":"demo","initial_capital":VALUE}'),
            ("strategy/run", '{"strategy_id":"demo","max_new_positions_per_day":VALUE}'),
            ("strategy/run", '{"strategy_id":"demo","params":{"x":[VALUE]}}'),
            ("factor/run", '{"factor_name":"roe","commission_pct":VALUE}'),
            ("factor/batch", '{"factor_names":["roe"],"end":VALUE}'),
            ("candidates", '{"kind":"strategy","name":"demo","source_id":"demo","config":{"x":VALUE}}'),
        ]:
            response = client.post(f"/api/backtest/{path}", content=body.replace("VALUE", literal),
                                   headers={"Content-Type": "application/json"})
            assert response.status_code in {400, 422}, (path, body, response.text)
            assert response.json()["detail"]
    assert not api._running_jobs


def test_post_backtests_reject_invalid_rates_and_portfolio_inputs_before_admission(monkeypatch):
    from fastapi import FastAPI, HTTPException
    from fastapi.testclient import TestClient

    def unexpected_admission(*args):
        raise HTTPException(409, "unexpected admission")

    monkeypatch.setattr(api, "admit_request", unexpected_admission)
    monkeypatch.setattr(api, "_get_engine", lambda _: object())
    app = FastAPI()
    app.state.repo = object()
    app.include_router(api.router)
    client = TestClient(app, raise_server_exceptions=False)
    for path, body in [
        ("run", {"symbols": ["600001.SH"]}), ("strategy/run", {"strategy_id": "demo"}),
        ("factor/run", {"factor_name": "momentum_5d"}), ("factor/batch", {"factor_names": ["momentum_5d"]}),
    ]:
        url = f"/api/backtest/{path}"
        invalid = {"fees_pct": -0.01, "slippage_bps": "NaN"}
        if path != "run":
            invalid.update(commission_pct=-1, stamp_tax_pct=-0.1)
        else:
            invalid.update(stop_loss_pct="NaN")
        if path == "strategy/run":
            invalid.update(initial_capital=0, max_positions=-1, max_exposure_pct=1.5, holding_days=0)
        for key, value in invalid.items():
            response = client.post(url, json={**body, key: value})
            assert response.status_code == 422, (path, key, response.text)
        response = client.post(url, json={**body, "start": "2024-08-03", "end": "2024-08-01"})
        assert response.status_code == 400
    bad_params = '{"strategy_id":"demo","params":{"nested":[NaN]}}'
    assert client.post("/api/backtest/strategy/run", content=bad_params,
                       headers={"Content-Type": "application/json"}).status_code in {400, 422}


@pytest.mark.parametrize("path", ["optimize-robust", "walkforward"])
def test_disconnect_after_job_id_does_not_leave_an_unstarted_job(monkeypatch, path):
    import asyncio
    from types import SimpleNamespace

    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)
    monkeypatch.setattr(api, "_start_job_thread", lambda job, _: api._finish_job(job, result={}))
    route = api.walkforward_stream if path == "walkforward" else api.optimize_robust_stream
    if path == "walkforward":
        _stub_walkforward_market_days(monkeypatch)

    async def disconnect():
        response = await route(
            SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())),
            strategy_id="demo", param_grid='{"p":[1]}', start="2023-01-01", end="2024-12-31",
        )
        body = response.body_iterator
        assert "event: job" in await anext(body)
        await body.aclose()

    asyncio.run(disconnect())
    assert all(job.started or job.done for job in api._running_jobs.values())


@pytest.mark.parametrize("path", ["optimize-robust", "walkforward"])
def test_invalid_optimization_cancellation_is_a_client_error(path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    app = FastAPI()
    app.include_router(api.router)
    client = TestClient(app, raise_server_exceptions=False)
    for body in ([], {}, {"job_key": []}, {"job_key": ""}):
        assert client.post(f"/api/backtest/{path}/cancel", json=body).status_code == 422


def test_disconnect_during_stream_revision_read_never_reserves_a_slot(monkeypatch, tmp_path):
    import asyncio
    import threading
    from types import SimpleNamespace

    started = threading.Event()
    resume = threading.Event()

    def read(_):
        started.set()
        assert resume.wait(timeout=5)
        return {}, {}

    monkeypatch.setattr(api, "_capture_backtest_revisions", read)
    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api.settings, "data_dir", tmp_path)
    monkeypatch.setattr(api.settings, "backtest_range_guard", False)

    async def disconnect():
        task = asyncio.create_task(api.strategy_stream(
            SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace())),
            strategy_id="demo", start="2023-01-01", end="2024-12-31",
        ))
        try:
            assert await asyncio.to_thread(started.wait, 5)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            resume.set()

    asyncio.run(disconnect())
    assert not api._running_jobs
