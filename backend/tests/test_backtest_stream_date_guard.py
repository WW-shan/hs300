"""回测 SSE 端点的 start/end 入参校验 — 非法日期返回 400 而不是 500。

signals.py 的 `/intraday/replay` 与 mining.py 的 `MiningRunRequest` 都把
`date.fromisoformat` 包在校验里, 非法日期给出 400/422; backtest 的三个 SSE
端点直接裸调 `date.fromisoformat`, 同样的入参会抛未捕获 ValueError。
"""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import backtest as api
from app.api.backtest import router
from app.config import settings

# (路径, 该端点的必填参数)
STREAMS = [
    ("/api/backtest/strategy/stream", {"strategy_id": "ma_cross"}),
    # 旧 /optimize/stream 单窗样本内路径已于 P4 移除, 由稳健优化接替
    ("/api/backtest/optimize-robust/stream", {"strategy_id": "ma_cross", "param_grid": '{"n": [5]}'}),
    ("/api/backtest/walkforward/stream", {"strategy_id": "ma_cross", "param_grid": '{"n": [5]}'}),
]
STREAM_IDS = [path.rsplit("/", 2)[1] for path, _ in STREAMS]

BAD_DATES = ["not-a-date", "2026-13-01", "2026/09/04"]


@pytest.fixture()
def client(monkeypatch) -> TestClient:
    from app.services.etf_sync import trading_dates

    # 这些用例只模拟任务执行，提供滚动检验预检所需的完整市场交易日。
    monkeypatch.setattr("app.repository.enriched_partition_dates", lambda root, asset, a, b: list(trading_dates(a, b)))
    app = FastAPI()
    app.state.repo = SimpleNamespace(earliest_daily_date=lambda: date(2020, 1, 1))
    app.include_router(router)
    # raise_server_exceptions=False: 未捕获异常表现为 500 响应, 与线上行为一致
    return TestClient(app, raise_server_exceptions=False)


@pytest.mark.parametrize("path,extra", STREAMS, ids=STREAM_IDS)
@pytest.mark.parametrize("bad", BAD_DATES)
def test_malformed_end_returns_400(client, path, extra, bad):
    resp = client.get(path, params={**extra, "end": bad})
    assert resp.status_code == 400, resp.text
    assert "日期" in resp.json()["detail"]


@pytest.mark.parametrize("path,extra", STREAMS, ids=STREAM_IDS)
@pytest.mark.parametrize("bad", BAD_DATES)
def test_malformed_start_returns_400(client, path, extra, bad):
    resp = client.get(path, params={**extra, "start": bad, "end": "2026-09-04"})
    assert resp.status_code == 400, resp.text
    assert "日期" in resp.json()["detail"]


@pytest.mark.parametrize("path,extra", STREAMS, ids=STREAM_IDS)
def test_valid_dates_still_accepted(client, monkeypatch, path, extra):
    """合法日期必须照旧进入事件流, 证明这不是把入口收窄成"什么都不收"。

    打开服务端范围保护并给一个超阈值的窗口, 事件流会立刻以 error 事件收尾,
    既不触发真实回测, 又能证明日期解析已经放行。
    """
    monkeypatch.setattr(settings, "backtest_range_guard", True)
    params = {**extra, "start": "2020-01-01", "end": "2026-09-04"}
    if "walkforward" in path:
        # walkforward 的 guard 作用于单折窗口, 不是总区间
        params.update({"train_days": 400, "test_days": 400})
    resp = client.get(path, params=params)
    assert resp.status_code == 200, resp.text
    assert "event: error" in resp.text
    if "param_grid" in extra:
        diagnostic = client.get(path, params={**params, "validate_only": True})
        assert diagnostic.status_code == 400
        assert diagnostic.json()["detail"] in resp.text


@pytest.mark.parametrize("path,extra", STREAMS, ids=STREAM_IDS)
@pytest.mark.parametrize("blank", ["start", "end"])
def test_empty_dates_use_defaults_and_enter_stream(client, monkeypatch, path, extra, blank):
    from app.backtest import worker

    dates = []
    monkeypatch.setattr(api, "cn_today", lambda: date(2026, 9, 4))
    monkeypatch.setattr(settings, "backtest_range_guard", False)
    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api, "_running_jobs", {})
    monkeypatch.setattr(api, "_daily_data_revisions", lambda data_dir=None: {})
    monkeypatch.setattr(api, "_release_low_memory_parent_caches", lambda *a, **kw: None)
    monkeypatch.setattr(api, "_start_job_thread", lambda job, run: run())
    monkeypatch.setattr(worker, "make_worker_task", lambda _, data_dir, cfg: dates.append((cfg.start, cfg.end)))
    monkeypatch.setattr(worker, "run_worker_task", lambda *a: {})
    params = {**extra, "start": "2020-01-01", "end": "2026-09-04", blank: ""}
    resp = client.get(path, params=params)
    assert resp.status_code == 200 and "event: done" in resp.text, resp.text
    assert dates == [(date(2020, 1, 1), date(2026, 9, 4))]
    assert len(api._running_jobs) == 1
    for job in api._running_jobs.values():
        if job.expiry_timer is not None:
            job.expiry_timer.cancel()


@pytest.mark.parametrize("guard,days", [(False, api.STRATEGY_DEFAULT_DAYS), (True, api.FACTOR_DEFAULT_DAYS)])
def test_default_signal_window_fits_server_limit_without_changing_requested_ranges(client, monkeypatch, guard, days):
    monkeypatch.setattr(settings, "backtest_range_guard", guard)
    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api, "_daily_data_revisions", lambda data_dir=None: {})
    monkeypatch.setattr(api, "_release_low_memory_parent_caches", lambda *a, **kw: None)
    monkeypatch.setattr(api.BacktestService, "run", lambda _, cfg: {"days": (cfg.end - cfg.start).days})
    body = {"symbols": ["600000.SH"], "end": "2026-09-04"}
    response = client.post("/api/backtest/run", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["days"] == days
    explicit = client.post("/api/backtest/run", json={**body, "start": "2020-01-01"})
    assert explicit.status_code == (400 if guard else 200)


def test_strategy_stream_reconnects_with_blank_query_fields(client, monkeypatch):
    monkeypatch.setattr(api, "_running_jobs", {})
    monkeypatch.setattr(api, "_daily_data_revisions", lambda data_dir=None: {})
    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(settings, "backtest_range_guard", False)
    monkeypatch.setattr(api, "_start_job_thread", lambda job, _: api._finish_job(job, result={"run": job.key}))
    params = {"strategy_id": "demo", "request_id": "reconnect", "force": 1}
    path = "/api/backtest/strategy/stream"
    try:
        first = client.get(path, params=params)
        assert first.status_code == 200 and "event: done" in first.text
        resumed = client.get(path, params={
            **params, "symbols": " ", "start": " ", "end": "", "params": "   ",
            "overrides": "", "regime_filter": " ", "entry_filters": "",
        })
        assert resumed.status_code == 200 and resumed.text == first.text
        assert len(api._running_jobs) == 1
        assert api._strategy_cancel_job_key(resumed.request.url.query.decode()) in api._running_jobs
        rejected = client.get(path, params={**params, "hs300": 1, "symbols": " "})
        assert rejected.status_code == 422 and "股票池" in rejected.json()["detail"]
    finally:
        for job in api._running_jobs.values():
            if job.expiry_timer is not None:
                job.expiry_timer.cancel()


@pytest.fixture
def stream_runs(client, monkeypatch, tmp_path):
    from app.backtest import worker

    runs = []

    def run(task, *_):
        runs.append(task["data_dir"])
        return {"run": len(runs)}

    client.app.state.repo.store = SimpleNamespace(data_dir=tmp_path)
    monkeypatch.setattr(settings, "data_dir", tmp_path / "other")
    monkeypatch.setattr(settings, "backtest_range_guard", False)
    monkeypatch.setattr(api, "_running_jobs", {})
    monkeypatch.setattr(api, "admit_request", lambda *_: None)
    monkeypatch.setattr(api, "_release_low_memory_parent_caches", lambda *a, **kw: None)
    monkeypatch.setattr(api, "_start_job_thread", lambda job, run: run())
    monkeypatch.setattr(worker, "run_worker_task", run)
    yield runs
    for job in api._running_jobs.values():
        if job.expiry_timer is not None:
            job.expiry_timer.cancel()


_STREAM_DATES = {"start": "2022-01-01", "end": "2025-01-01"}


def _done(client, path, **params):
    resp = client.get(path, params={**_STREAM_DATES, **params})
    assert resp.status_code == 200 and "event: done" in resp.text, resp.text
    return json.loads(resp.text.strip().splitlines()[-1].removeprefix("data: "))


@pytest.mark.parametrize("path,extra", STREAMS[1:], ids=STREAM_IDS[1:])
def test_optimization_default_start_keeps_database_reads_off_event_loop(
    client, path, extra, stream_runs, monkeypatch,
):
    import asyncio

    reads = []

    def earliest():
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            reads.append("worker")
        else:
            reads.append("event-loop")
        return date(2022, 1, 1)

    monkeypatch.setattr(client.app.state.repo, "earliest_daily_date", earliest)
    assert _done(client, path, **extra, start="")["run"] == 1
    assert reads == ["worker"]


@pytest.mark.parametrize("guard,end,allowed", [
    (True, "2024-07-04", True),   # 186 日，含首尾
    (True, "2024-07-05", False),  # 187 日，即使每个验证段都很短，整体仍超限
    (False, "2024-07-05", True),
])
def test_robust_preview_matches_server_range_guard(client, stream_runs, monkeypatch, guard, end, allowed):
    monkeypatch.setattr(settings, "backtest_range_guard", guard)
    path, extra = STREAMS[1]
    dates = {"start": "2024-01-01", "end": end, "k_segments": 4}
    preview = client.get("/api/backtest/optimize-robust/preview", params=dates)
    diagnostic = client.get(path, params={**extra, **dates, "validate_only": True})
    assert not stream_runs and not api._running_jobs
    if allowed:
        assert preview.status_code == 200 and diagnostic.status_code == 204
        assert preview.json()["windows"][-1]["end"] == end
        assert _done(client, path, **extra, **dates)["run"] == 1
    else:
        assert preview.status_code == diagnostic.status_code == 400
        assert preview.json()["detail"] == diagnostic.json()["detail"]
        refused = client.get(path, params={**extra, **dates})
        assert "event: error" in refused.text and preview.json()["detail"] in refused.text
        assert not stream_runs and not api._running_jobs


@pytest.mark.parametrize("field", ["start", "end"])
def test_robust_result_cache_uses_resolved_dates(client, stream_runs, monkeypatch, field):
    path, extra = STREAMS[1]
    first_day, last_day = date(2022, 1, 1), date(2025, 1, 1)
    monkeypatch.setattr(client.app.state.repo, "earliest_daily_date", lambda: first_day)
    monkeypatch.setattr(api, "cn_today", lambda: last_day)
    params = {**extra, field: ""}
    assert _done(client, path, **params)["run"] == 1
    assert _done(client, path, **params)["run"] == 1
    if field == "start":
        first_day = date(2021, 12, 31)
    else:
        last_day = date(2025, 1, 2)
    assert _done(client, path, **params)["run"] == 2


@pytest.mark.parametrize("path,extra", STREAMS[1:], ids=STREAM_IDS[1:])
def test_diagnostic_probe_can_validate_but_never_admit_an_optimization(
    client, path, extra, stream_runs, monkeypatch,
):
    admissions = []
    monkeypatch.setattr(api, "admit_request", lambda *_: admissions.append(True))
    params = {**_STREAM_DATES, **extra, "validate_only": True}
    invalid = client.get(path, params={**params, "param_grid": "[]"})
    assert invalid.status_code == 400 and "param_grid" in invalid.json()["detail"]
    # The initial connection may have failed during a temporary outage. A later
    # diagnostic request with valid parameters must not leave a worker running.
    valid = client.get(path, params=params)
    assert not admissions and not stream_runs and not api._running_jobs
    assert valid.status_code == 204 and not valid.content
    assert _done(client, path, **extra)["run"] == 1
    assert len(admissions) == 1


@pytest.mark.parametrize("path,extra", STREAMS, ids=STREAM_IDS)
def test_stream_rechecks_enriched_generation_before_reusing_results(client, path, extra, tmp_path, stream_runs):
    from app.enriched_generation import bump_enriched_generation

    before = bump_enriched_generation(tmp_path)
    first = _done(client, path, **extra)
    assert _done(client, path, **extra) == first
    after = bump_enriched_generation(tmp_path)
    second = _done(client, path, **extra)
    assert second["run"] == 2 and first["run"] == 1
    assert stream_runs == [str(tmp_path.resolve())] * 2
    assert first["enriched_data_revisions"]["stock"] == before
    assert second["enriched_data_revisions"]["stock"] == after


def test_strategy_request_id_replays_original_result_during_new_publication(client, tmp_path, stream_runs):
    from app.enriched_generation import EnrichedPublication

    path, extra = STREAMS[0]
    first = _done(client, path, **extra, request_id="one")
    publication = EnrichedPublication(tmp_path)
    publication.begin()
    try:
        assert _done(client, path, **extra, request_id="one") == first
        new = client.get(path, params={**_STREAM_DATES, **extra, "request_id": "two"})
        assert new.status_code == 409 and len(stream_runs) == 1
        publication.mark_changed()
    finally:
        publication.commit()
    assert _done(client, path, **extra, request_id="one") == first
    assert _done(client, path, **extra, request_id="two")["run"] == 2


def test_strategy_snapshot_does_not_consult_live_revisions(client, stream_runs, monkeypatch):
    def unexpected(*_):
        raise AssertionError("快照回测不得读取实时行情版本")

    path, extra = STREAMS[0]
    monkeypatch.setattr(api, "_daily_data_revisions", unexpected)
    snapshot = json.dumps({"job_id": "1" * 64, "node_id": "prices", "snapshot_id": "2" * 64})
    result = _done(client, path, **extra, snapshot=snapshot)
    assert result["daily_data_revisions"] == {} and "enriched_data_revisions" not in result
    assert _done(client, path, **extra, snapshot=snapshot) == result and len(stream_runs) == 1


@pytest.mark.parametrize("publishing", [False, True])
def test_stream_fails_closed_on_enriched_change_during_run(client, tmp_path, stream_runs, monkeypatch, publishing):
    from app.backtest import worker
    from app.enriched_generation import EnrichedPublication, bump_enriched_generation

    publication = EnrichedPublication(tmp_path)

    def run(*_):
        if publishing:
            publication.begin()
        else:
            bump_enriched_generation(tmp_path)
        return {"run": "mixed"}

    path, extra = STREAMS[0]
    with monkeypatch.context() as patch:
        patch.setattr(worker, "run_worker_task", run)
        try:
            resp = client.get(path, params={**_STREAM_DATES, **extra})
            assert "event: error" in resp.text and "mixed" not in resp.text, resp.text
        finally:
            if publishing:
                publication.commit()
    assert _done(client, path, **extra)["run"] == 1
