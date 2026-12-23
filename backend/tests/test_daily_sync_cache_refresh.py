from __future__ import annotations

from datetime import date, datetime
from types import SimpleNamespace

import pytest

from app.services import extend_history, preferences, repair_daily
from app.services.pipeline_jobs import JobCancelledError


class _CacheSpy:
    def __init__(self, data_dir):
        self.store = SimpleNamespace(data_dir=data_dir)
        self.calls: list[str] = []

    def earliest_daily_date(self):
        return date(2025, 9, 17)

    def clear_cache(self):
        self.calls.append("clear")

    def refresh_cache(self):
        self.calls.append("refresh")


def test_extend_history_rebuilds_repository_cache_after_enriched_write(monkeypatch, tmp_path):
    repo = _CacheSpy(tmp_path / "data")
    monkeypatch.setattr(extend_history, "_resolve_universe", lambda _capset, repo=None: ["000001.SZ"])
    monkeypatch.setattr(extend_history.kline_sync, "sync_and_persist_daily_batch", lambda *a, **k: 5)
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "tickflow")
    monkeypatch.setattr(extend_history, "_refresh_single_view", lambda *_args: None)
    monkeypatch.setattr(extend_history, "_invalidate", lambda *_args: None)
    monkeypatch.setattr("app.indicators.pipeline.run_pipeline", lambda **kw: 5)

    result = extend_history.run_extend_history(
        repo,
        SimpleNamespace(has=lambda _cap: False),
        value=1,
        unit="year",
    )

    assert result["daily_rows"] == 5
    assert result["earliest_after"] == "2025-09-17"
    assert result["history_unchanged"] is True
    assert result["requested_start"] == "2024-09-17"
    assert repo.calls == ["clear", "refresh"]


@pytest.mark.parametrize("cancel_at", ["日K", "除权因子"])
def test_extend_history_empty_progress_can_still_cancel(monkeypatch, tmp_path, cancel_at):
    repo = _CacheSpy(tmp_path)
    monkeypatch.setattr(extend_history, "_resolve_universe", lambda *a: ["000001.SZ"])
    monkeypatch.setattr(extend_history, "_refresh_single_view", lambda *_: None)
    monkeypatch.setattr(extend_history, "_invalidate", lambda *_: None)
    monkeypatch.setattr(preferences, "get_adj_factor_provider", lambda: "akshare")

    def sync(*args, on_chunk_done, **kwargs):
        on_chunk_done(0, 0)
        return 1

    def progress(stage, pct, msg, **kwargs):
        if msg.startswith(cancel_at) and "0/0" in msg:
            assert kwargs["stage_pct"] == 100
            raise JobCancelledError("test")

    monkeypatch.setattr(extend_history.kline_sync, "sync_and_persist_daily_batch", sync)
    monkeypatch.setattr(extend_history.kline_sync, "sync_adj_factor", sync)
    with pytest.raises(JobCancelledError):
        extend_history.run_extend_history(repo, SimpleNamespace(has=lambda _: True), 1, "day", progress)


@pytest.mark.parametrize("written", [0, 5])
def test_extend_history_failed_symbols_and_real_storage_bounds(monkeypatch, tmp_path, written):
    repo = _CacheSpy(tmp_path)
    symbols = ["000001.SZ", "600000.SH", "920002.BJ"]
    views = []
    actions = []

    def daily(*args, start_date, end_date, failed_out, zero_row_out, **kwargs):
        assert (start_date, end_date) == (datetime(2025, 8, 18), datetime(2025, 9, 17))
        failed_out.append(symbols[1])
        zero_row_out.extend([symbols[2]] if written else [symbols[0], symbols[2]])
        if written:
            repo.earliest_daily_date = lambda: date(2025, 8, 20)
        return written

    def factors(requested, *args, **kwargs):
        assert requested == [symbols[0]]
        actions.append("factors")
        return 1, requested

    def rebuild(*, data_dir, **kwargs):
        assert data_dir == tmp_path
        actions.append("rebuild")
        return written

    monkeypatch.setattr(extend_history, "_resolve_universe", lambda *a: symbols)
    monkeypatch.setattr(extend_history, "_refresh_single_view", lambda repo, name: views.append(name))
    monkeypatch.setattr(extend_history, "_invalidate", lambda *_: None)
    monkeypatch.setattr(extend_history.kline_sync, "sync_and_persist_daily_batch", daily)
    monkeypatch.setattr(extend_history.kline_sync, "sync_adj_factor", factors)
    monkeypatch.setattr("app.indicators.pipeline.run_pipeline", rebuild)
    result = extend_history.run_extend_history(repo, SimpleNamespace(has=lambda _: True), 1, "month")
    assert "600000.SH" in result["error"]
    assert result["requested_start"] == "2025-08-18"
    assert result["earliest_after"] == ("2025-08-20" if written else "2025-09-17")
    assert result["history_unchanged"] is (not written)
    assert result["symbols_covered"] == int(bool(written))
    assert result["symbols_failed"] == 1
    assert result["symbols_missing"] == 3 - int(bool(written))
    if written:
        assert actions == ["factors", "rebuild"]
        assert {"kline_daily", "adj_factor", "kline_enriched"} <= set(views)
        assert repo.calls == ["clear", "refresh"]
    else:
        assert not actions
        assert not repo.calls


def test_repair_daily_rebuilds_repository_cache_after_pipeline(monkeypatch, tmp_path):
    repo = _CacheSpy(tmp_path / "data")
    expected = {"universe_size": 1}
    monkeypatch.setattr("app.jobs.daily_pipeline.run_now", lambda *_a, **_k: expected)

    result = repair_daily.run_repair_daily(
        repo,
        SimpleNamespace(has=lambda _cap: True),
        start_date=date(2025, 1, 1),
    )

    assert result is expected
    assert repo.calls == ["clear", "refresh"]
