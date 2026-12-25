"""扩展的信号/参数/订单契约，使用真实策略引擎与模拟仓账务。"""

import json
from datetime import date, datetime, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from app.custom.paper_execution.service import ExecutionService
from app.market_time import CN_TZ
from app.strategy import config, paper, paper_auto
from app.strategy.engine import StrategyDataContext, StrategyEngine

DAY = date(2026, 10, 26)
NOW = datetime(2026, 10, 26, 16, tzinfo=CN_TZ)


@pytest.fixture
def env(tmp_path, monkeypatch):
    directory = tmp_path / "strategies" / "custom"
    directory.mkdir(parents=True)
    path = directory / "demo.py"
    path.write_text("""import polars as pl
META = {"id": "demo", "name": "示例", "params": [{"id": "threshold", "type": "float", "default": 8., "min": 0., "max": 20.}], "scoring": {}, "limit": 1}
BASIC_FILTER = {"enabled": False}
ENTRY_SIGNALS = ["entry"]
EXIT_SIGNALS = ["exit"]
def filter(df, params):
    return pl.col("close") > params["threshold"]
""")
    engine = StrategyEngine([directory])
    frame = pl.DataFrame(
        {
            "symbol": [f"{i:06d}.SZ" for i in range(6)],
            "date": [DAY] * 6,
            "close": [10.0] * 6,
            "raw_close": [10.0] * 6,
            "signal_entry": [True] * 6,
            "signal_exit": [False] * 6,
        }
    )

    class Screener:
        def latest_date(self):
            return DAY

        def build_strategy_context(self, *_args, **_kwargs):
            return StrategyDataContext("stock", "1d", DAY, current=self.frame)

    screener = Screener()
    screener.frame = frame
    quotes = SimpleNamespace(status=lambda: {"final_sync_done": True, "final_sync_failed": None})
    monkeypatch.setattr(paper, "cn_today", lambda: DAY)
    monkeypatch.setattr(paper, "cn_now", lambda: NOW)
    paper.create_account(tmp_path, 100_000)
    service = ExecutionService(tmp_path, engine, screener, quotes)
    return SimpleNamespace(
        root=tmp_path, engine=engine, service=service, screener=screener, path=path
    )


def bind(env, **config_values):
    source = {
        "config": {
            "strategy_id": "demo",
            "initial_capital": 100_000,
            "max_positions": 10,
            **config_values,
        }
    }
    preview = env.service.preview(source)
    return env.service.bind("default", source, preview["revision"], now=NOW)


def write_members(env, *symbols, at=NOW):
    path = env.root / "hs300" / "current_members.json"
    path.parent.mkdir(exist_ok=True)
    members = [*symbols, *(f"{600001 + i}.SH" for i in range(300 - len(symbols)))]
    path.write_text(json.dumps({
        "as_of": at.date().isoformat(), "source": "csindex", "fetched_at": at.isoformat(),
        "members": [{"symbol": symbol} for symbol in members],
    }))


def test_real_report_round_trip_freezes_hs300_scope_and_distinguishes_revisions(env):
    from app.backtest.strategy import StrategyBacktestConfig, StrategyBacktestService

    previews = []
    for enabled in (False, True):
        config = StrategyBacktestConfig(
            strategy_id="demo", symbols=None, start=DAY, end=DAY,
            initial_capital=100_000, hs300=enabled,
        )
        report = StrategyBacktestService._config_to_dict(config)
        source = {"config": report, "strategy_info": {"id": "demo"}}
        preview = env.service.preview(source)
        assert preview["snapshot"]["hs300"] is enabled
        assert preview["snapshot"]["hs300_scope"] == ("current_official" if enabled else None)
        assert preview["snapshot"]["symbols"] is None
        report.pop("hs300_scope")
        assert env.service.preview(source) == preview
        previews.append(preview)
    assert previews[0]["revision"] != previews[1]["revision"]
    with pytest.raises(ValueError, match="重新预览"):
        env.service.bind("default", source, previews[0]["revision"], now=NOW)


@pytest.mark.parametrize("extra", [
    {"hs300": "false"}, {"hs300": 1}, {"hs300": None},
    {"hs300": False, "hs300_scope": "current_official"},
    {"hs300": True, "hs300_scope": None},
    {"hs300": True, "hs300_scope": "archived"},
])
def test_invalid_or_inconsistent_hs300_settings_are_not_bound(env, extra):
    with pytest.raises(ValueError, match="hs300"):
        bind(env, **extra)


@pytest.mark.parametrize("symbols", [[], "", "  ", [""], ["  "], [","], ["000001.SZ", " "]])
def test_empty_symbols_rejected_for_reports_and_saved_legacy_candidates(env, symbols):
    from app.backtest.candidates import CandidateStore

    raw = {"strategy_id": "demo", "hs300": True, "symbols": symbols, "initial_capital": 100_000}
    store = CandidateStore(env.root)
    store.path.parent.mkdir(parents=True, exist_ok=True)
    store.path.write_text(json.dumps([{"id": "legacy", "kind": "strategy", "config": raw}]))
    for source in ({"config": raw}, {"candidate_id": "legacy"}):
        with pytest.raises(ValueError, match=r"股票池|候选不存在"):
            env.service.preview(source)
    assert env.service.get("default") is None
    assert not paper.load_orders(env.root)


@pytest.mark.parametrize("symbols, expected", [
    (None, {"000001.SZ", "000003.SZ"}),
    (["000001.SZ", "000004.SZ"], {"000001.SZ"}),
    ([" 000001.SZ ", "000004.SZ"], {"000001.SZ"}),
    (["000004.SZ"], set()),
])
def test_candidate_entry_pool_is_the_current_intersection_after_restart(env, symbols, expected):
    from app.backtest.candidates import CandidateStore

    item = CandidateStore(env.root).create(
        kind="strategy", name="候选", source_id="demo", metrics={}, data_as_of=DAY.isoformat(),
        config={"strategy_id": "demo", "initial_capital": 100_000, "symbols": symbols, "hs300": True},
    )
    source = {"candidate_id": item["id"]}
    write_members(env, "000004.SZ")
    revision = env.service.preview(source)["revision"]
    env.service.bind("default", source, revision, now=NOW)
    write_members(env, "000001.SZ", "000003.SZ")
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(NOW)
    assert {order["symbol"] for order in paper.load_orders(env.root)} == expected
    assert restarted.get("default")["last_bar"] == DAY.isoformat()
    assert restarted.get("default")["revision"] == revision


@pytest.mark.parametrize("age", [None, timedelta(hours=6), timedelta(seconds=-1)])
def test_unavailable_membership_blocks_entries_and_retries_after_refresh(env, age):
    if age is not None:
        write_members(env, "000001.SZ", at=NOW - age)
    bind(env, hs300=True)
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []
    state = env.service.get("default")
    assert state["enabled"] and state["last_bar"] is None
    assert "沪深300" in state["message"]
    write_members(env, "000003.SZ")
    env.service.tick(NOW)
    assert [o["symbol"] for o in paper.load_orders(env.root)] == ["000003.SZ"]


@pytest.mark.parametrize("mode", ["live_paper", "shadow"])
def test_changed_membership_during_ranking_discards_stale_results(env, monkeypatch, mode):
    write_members(env, "000001.SZ")
    source = {"config": {"strategy_id": "demo", "initial_capital": 100_000, "hs300": True}}
    revision = env.service.preview(source)["revision"]
    env.service.bind("default", source, revision, now=NOW, execution_mode=mode)
    run = env.engine.run

    def refresh(*args, **kwargs):
        result = run(*args, **kwargs)
        write_members(env, "000004.SZ")
        return result

    monkeypatch.setattr(env.engine, "run", refresh)
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["status"] == "waiting" and state["last_bar"] is None
    assert not state["shadow_observations"] and not paper.load_orders(env.root)
    env.service.tick(NOW)
    if mode == "shadow":
        assert env.service.get("default")["shadow_observations"][0]["entry_symbols"] == ["000004.SZ"]
        assert not paper.load_orders(env.root)
    else:
        assert [o["symbol"] for o in paper.load_orders(env.root)] == ["000004.SZ"]


def test_engine_cannot_expand_the_allowed_entry_pool(env, monkeypatch):
    write_members(env, "000001.SZ")
    bind(env, hs300=True)
    run = env.engine.run

    def expand(*args, **kwargs):
        result = run(*args, **kwargs)
        result.rows.append({"symbol": "000005.SZ"})
        result.entry_signal_hits.append({"symbol": "000005.SZ"})
        return result

    monkeypatch.setattr(env.engine, "run", expand)
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "blocked"
    assert not paper.load_orders(env.root)


def test_membership_ttl_is_checked_again_after_strategy_computation(env, monkeypatch):
    from app.custom.paper_execution import service

    write_members(env, "000001.SZ", at=NOW - timedelta(hours=6) + timedelta(seconds=1))
    bind(env, hs300=True)
    times = iter([100.0, 102.0])
    monkeypatch.setattr(service, "monotonic", lambda: next(times))
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "waiting"
    assert not paper.load_orders(env.root)


def test_special_strategy_reports_mandatory_membership_even_when_optional_filter_is_off(env):
    env.path.write_text(env.path.read_text() + '\nMETA["accepts_current_members_snapshot"] = True\n')
    env.engine.reload()
    write_members(env, "000001.SZ")
    snapshot = bind(env)["snapshot"]
    assert snapshot["requires_current_members"] is True and snapshot["hs300"] is False
    env.service.tick(NOW)
    assert [o["symbol"] for o in paper.load_orders(env.root)] == ["000001.SZ"]


def test_history_strategy_ranks_only_inside_intersection_and_records_shadow_pool(env):
    env.path.write_text('''import polars as pl
META = {"id": "demo", "name": "横截面第一", "lookback_days": 2}
BASIC_FILTER = {"enabled": False}
def filter_history(df, params):
    return df.sort("symbol", descending=True).head(1)
''')
    env.engine.reload()
    frame = env.screener.frame
    env.screener.build_strategy_context = lambda *_a, **_kw: StrategyDataContext(
        "stock", "1d", DAY, current=frame, history=frame,
    )
    write_members(env, "000001.SZ", "000002.SZ", "000004.SZ")
    source = {"config": {
        "strategy_id": "demo", "initial_capital": 100_000, "hs300": True,
        "symbols": ["000001.SZ", "000002.SZ", "000003.SZ"],
    }}
    revision = env.service.preview(source)["revision"]
    env.service.bind("default", source, revision, execution_mode="shadow", now=NOW)
    env.service.tick(NOW)
    observation = env.service.get("default")["shadow_observations"][0]
    assert observation["pool_count"] == 2
    assert observation["entry_symbols"] == ["000002.SZ"]
    assert paper.load_orders(env.root) == []


@pytest.mark.parametrize("cap", [0, 2])
def test_daily_entry_cap_survives_cancellation_and_restart_before_checkpoint(env, cap):
    bind(env, max_new_positions_per_day=cap)
    env.service.tick(NOW)
    orders = paper.load_orders(env.root)
    assert len(orders) == cap
    for order in orders:
        assert paper.cancel_order(env.root, order["id"])[0]
    state = env.service._load("default")
    state["last_bar"] = None
    env.service._save(state)
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(NOW)
    assert restarted.get("default")["status"] == "running"
    assert len(paper.load_orders(env.root)) == cap


def test_daily_cap_counts_cancelled_orders_by_beijing_creation_date(env):
    write_members(env, "000001.SZ")
    bind(env, hs300=True, max_new_positions_per_day=1)
    env.service.tick(NOW)
    order, = paper.load_orders(env.root)
    order["created_at"] = "2026-10-25T23:45:00+00:00"  # 10/26 07:45 Beijing
    paper.save_order(env.root, order)
    assert paper.cancel_order(env.root, order["id"])[0]
    state = env.service._load("default")
    state["last_bar"] = None
    env.service._save(state)
    write_members(env, "000003.SZ")
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "running"
    assert len(paper.load_orders(env.root)) == 1


def test_daily_cap_survives_rotation_and_releases_slots_only_next_signal_day(env, monkeypatch):
    write_members(env, "000001.SZ")
    bind(env, hs300=True, max_new_positions_per_day=1)
    env.service.tick(NOW)
    order, = paper.load_orders(env.root)
    assert paper.cancel_order(env.root, order["id"])[0]
    state = env.service._load("default")
    state["last_bar"] = None  # 模拟落盘前退出，恢复时当前名单已更新。
    env.service._save(state)
    write_members(env, "000003.SZ")
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(NOW)
    assert [(o["symbol"], o["status"]) for o in paper.load_orders(env.root)] == [("000001.SZ", "cancelled")]
    tomorrow = NOW.replace(day=27)
    monkeypatch.setattr(paper, "cn_now", lambda: tomorrow)
    monkeypatch.setattr(paper, "cn_today", tomorrow.date)
    set_bar(env, 27, entry=True, exit=False)
    write_members(env, "000003.SZ", at=tomorrow)
    restarted.tick(tomorrow)
    assert {o["symbol"]: o["status"] for o in paper.load_orders(env.root)} == {
        "000001.SZ": "cancelled", "000003.SZ": "pending",
    }


def test_partial_checkpoint_resume_skips_cancelled_signal_before_counting_free_slot(env):
    write_members(env, "000001.SZ")
    bind(env, hs300=True, max_new_positions_per_day=2)
    env.service.tick(NOW)
    order, = paper.load_orders(env.root)
    assert paper.cancel_order(env.root, order["id"])[0]
    state = env.service._load("default")
    state["last_bar"] = None
    env.service._save(state)
    write_members(env, "000001.SZ", "000003.SZ", "000004.SZ")
    env.service.tick(NOW)
    assert {o["symbol"]: o["status"] for o in paper.load_orders(env.root)} == {
        "000001.SZ": "cancelled", "000003.SZ": "pending",
    }


def test_rebind_after_missed_expiry_keeps_todays_entry_cap(env, monkeypatch):
    source = {"config": {
        "strategy_id": "demo", "initial_capital": 100_000, "hs300": True,
        "max_new_positions_per_day": 1,
    }}
    revision = env.service.preview(source)["revision"]
    morning = NOW.replace(hour=10)
    env.service.bind("default", source, revision, now=morning)
    monkeypatch.setattr(paper, "cn_now", lambda: morning)
    deadline = int(morning.timestamp() * 1000) + 60_000
    order, error = paper.create_order(
        env.root, "000001.SZ", "buy", qty=100, order_type="market", valid_before_ms=deadline,
        source="strategy-exec:old:signal", ref_price=10.0,
    )
    assert order and not error
    with pytest.raises(ValueError, match="待成交"):
        env.service.bind("default", source, revision, now=morning + timedelta(seconds=59))
    assert paper.get_order(env.root, order["id"])["status"] == "pending"
    monkeypatch.setattr(paper, "cn_now", lambda: NOW)
    write_members(env, "000003.SZ")
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.bind("default", source, revision, now=NOW)
    restarted.tick(NOW)
    assert [(o["symbol"], o["status"]) for o in paper.load_orders(env.root)] == [("000001.SZ", "expired")]
    assert not paper.load_fills(env.root)


def test_live_expiry_does_not_change_open_ended_or_still_valid_orders(env, monkeypatch):
    bind(env, hs300=True)
    morning = NOW.replace(hour=10)
    monkeypatch.setattr(paper, "cn_now", lambda: morning)
    deadline = int(morning.timestamp() * 1000) + 60_000
    for symbol, kind, expiry in [
        ("000001.SZ", "market", deadline), ("000002.SZ", "next_open", None),
        ("000003.SZ", "market", None), ("000004.SZ", "market", deadline + 1),
    ]:
        assert paper.create_order(
            env.root, symbol, "buy", qty=100, order_type=kind, valid_before_ms=expiry,
            source="strategy-exec:existing:signal", ref_price=10.0,
        )[0]
    env.service.tick(morning + timedelta(seconds=60))
    assert {o["symbol"]: o["status"] for o in paper.load_orders(env.root)} == {
        "000001.SZ": "expired", "000002.SZ": "pending", "000003.SZ": "pending", "000004.SZ": "pending",
    }
    assert not paper.load_fills(env.root)


@pytest.mark.parametrize("source", ["回测配置", "当前策略配置", "候选自定义名称"])
def test_legacy_daily_binding_without_scope_preserves_exits_regardless_of_label(env, monkeypatch, source):
    from app.custom.paper_execution.snapshot import digest

    bind(env, hs300=True)
    write_members(env, "000001.SZ")
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28, expected=1)
    set_bar(env, 28, entry=True)
    env.screener.frame = env.screener.frame.with_columns(
        (pl.col("symbol") == "000001.SZ").alias("signal_exit")
    )
    state = env.service._load("default")
    for key in ("hs300", "hs300_scope", "requires_current_members", "max_new_positions_per_day"):
        state["snapshot"].pop(key, None)
    state["snapshot"]["source"] = source
    state["revision"] = digest(state["snapshot"])
    env.service._save(state)
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(NOW.replace(day=28))
    assert "重新预览" in restarted.get("default")["message"]
    assert restarted.get("default")["revision"] == state["revision"]
    orders = paper.load_orders(env.root)
    assert [o["symbol"] for o in orders if o["side"] == "buy"] == ["000001.SZ"]
    assert [o["symbol"] for o in orders if o["side"] == "sell"] == ["000001.SZ"]


def test_six_signals_are_not_truncated_or_merged_and_restart_does_not_duplicate(env):
    bind(env)
    env.service.tick(NOW)
    orders = paper.load_orders(env.root)
    assert len(orders) == 6
    assert all(o["side"] == "buy" and o["order_type"] == "next_open" for o in orders)
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6


def test_candidate_without_entry_signal_does_not_buy(env):
    env.screener.frame = env.screener.frame.with_columns(pl.lit(False).alias("signal_entry"))
    bind(env)
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []


def test_snapshot_freezes_saved_params_and_backtest_explicit_params_win(env):
    config.save_override(env.root, "demo", {"params": {"threshold": 19.0}, "entry_signals": []})
    bind(env, params={"threshold": 9.0})
    config.save_override(env.root, "demo", {"params": {"threshold": 20.0}})
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6
    snapshot = env.service.get("default")["snapshot"]
    assert snapshot["params"]["threshold"] == 9.0
    assert snapshot["overrides"]["entry_signals"] == ["entry"]


def test_wait_for_confirmed_current_bar_and_do_not_replay_past_signal(env):
    bind(env)
    env.service.tick(NOW.replace(hour=14))
    assert paper.load_orders(env.root) == []
    env.service.quotes.status = lambda: {
        "final_sync_done": True,
        "final_sync_failed": "unconfirmed_snapshot",
    }
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []
    env.service.quotes.status = lambda: {"final_sync_done": True, "final_sync_failed": None}
    env.service.tick(NOW.replace(day=27))
    assert paper.load_orders(env.root) == []


def _daily_batch(env):
    return env.screener.frame.select("date", "symbol", "close").with_columns(
        high=pl.lit(11.0), low=pl.lit(9.0),
        open=pl.lit(10.0), volume=pl.lit(1000.0), amount=pl.lit(10000.0),
    )


def _publish_batch(env, batch, directory="kline_daily"):
    path = env.root / directory / f"date={DAY}" / "part.parquet"
    path.parent.mkdir(parents=True, exist_ok=True)
    batch.write_parquet(path)


@pytest.mark.parametrize("restart", [False, True])
def test_authoritative_batch_recovers_after_unconfirmed_close_once(env, restart):
    bind(env)
    env.service.quotes.status = lambda: {"final_sync_done": True, "final_sync_failed": "unconfirmed_snapshot"}
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "waiting"
    batch = _daily_batch(env)
    if restart:
        env.service = ExecutionService(env.root, env.engine, env.screener)
        batch = batch.with_columns(quote_ts=pl.lit(None, dtype=pl.Int64))
    _publish_batch(env, batch)
    env.service.tick(NOW.replace(hour=15, minute=4))
    assert not paper.load_orders(env.root)
    env.service.tick(NOW)
    env.service.tick(NOW)
    assert env.service.get("default")["last_bar"] == DAY.isoformat()
    assert len(paper.load_orders(env.root)) == 6


@pytest.mark.parametrize("defect", [
    "missing", "duplicate", "other_day", "mismatch", "zero_volume", "intraday", "etf_only", "paused", "stale_context",
    "bad_ohlc", "missing_field", "missing_context", "duplicate_context",
])
def test_daily_recovery_waits_for_consistent_stock_batch(env, defect):
    bind(env)
    env.service.quotes.status = lambda: {
        "final_sync_done": False, "final_sync_failed": "fetch_failed", "paused": defect == "paused",
    }
    batch = _daily_batch(env)
    stamp = int(NOW.replace(hour=14, minute=59).timestamp() * 1000)
    if defect == "missing":
        batch = batch.slice(1)
    elif defect == "duplicate":
        batch = pl.concat([batch, batch.head(1)])
    elif defect == "other_day":
        batch = batch.with_columns(date=pl.lit(DAY - timedelta(days=1)))
    elif defect == "mismatch":
        batch = batch.with_columns(close=pl.lit(11.0))
    elif defect == "zero_volume":
        batch = batch.with_columns(volume=pl.lit(0.0))
    elif defect == "bad_ohlc":
        batch = batch.with_columns(high=pl.lit(9.9))
    elif defect == "missing_field":
        batch = batch.drop("low")
    elif defect == "missing_context":
        env.screener.frame = env.screener.frame.slice(1)
    elif defect == "duplicate_context":
        env.screener.frame = pl.concat([env.screener.frame, env.screener.frame.head(1)])
    elif defect == "intraday":
        batch = batch.with_columns(quote_ts=pl.Series([stamp, None, None, None, None, None]))
    elif defect == "stale_context":
        env.screener.frame = env.screener.frame.with_columns(quote_ts=pl.lit(stamp))
    _publish_batch(env, batch, "kline_etf_daily" if defect == "etf_only" else "kline_daily")
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["enabled"] and state["status"] == "waiting" and state["last_bar"] is None
    assert not paper.load_orders(env.root)


def test_recovery_waits_during_indicator_publication_and_retries(env, monkeypatch):
    from app.services.shared_work import WorkBusyError

    bind(env)
    env.service.quotes = None
    _publish_batch(env, _daily_batch(env))
    original = env.screener.build_strategy_context

    def publishing(*args, **kwargs):
        raise WorkBusyError("正在更新")

    monkeypatch.setattr(env.screener, "build_strategy_context", publishing)
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["enabled"] and state["status"] == "waiting" and state["last_bar"] is None
    assert not paper.load_orders(env.root)
    monkeypatch.setattr(env.screener, "build_strategy_context", original)
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6


@pytest.mark.parametrize("mode", ["live_paper", "shadow"])
def test_recovery_discards_results_if_raw_batch_changes_during_ranking(env, monkeypatch, mode):
    source = {"config": {"strategy_id": "demo", "initial_capital": 100_000}}
    revision = env.service.preview(source)["revision"]
    env.service.bind("default", source, revision, now=NOW, execution_mode=mode)
    env.service.quotes = None
    _publish_batch(env, _daily_batch(env))
    run = env.engine.run

    def update_batch(*args, **kwargs):
        result = run(*args, **kwargs)
        _publish_batch(env, _daily_batch(env).with_columns(close=pl.lit(10.5)))
        return result

    monkeypatch.setattr(env.engine, "run", update_batch)
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["enabled"] and state["status"] == "waiting" and state["last_bar"] is None
    assert not paper.load_orders(env.root) and not state["shadow_observations"]
    monkeypatch.setattr(env.engine, "run", run)
    env.screener.frame = env.screener.frame.with_columns(close=pl.lit(10.5), raw_close=pl.lit(10.5))
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["last_bar"] == DAY.isoformat()
    if mode == "shadow":
        assert len(state["shadow_observations"]) == 1 and not paper.load_orders(env.root)
    else:
        assert len(paper.load_orders(env.root)) == 6


def test_daily_recovery_ignores_only_halted_intraday_residue(env):
    bind(env)
    env.service.quotes = None
    batch = _daily_batch(env)
    suspended = batch.head(1).with_columns(
        symbol=pl.lit("000123.SZ"), volume=pl.lit(0.0), amount=pl.lit(0.0),
        quote_ts=pl.lit(int(NOW.replace(hour=9).timestamp() * 1000)),
    )
    _publish_batch(env, pl.concat([batch, suspended], how="diagonal"))
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6


def test_etf_finalization_waits_for_stock_batch(env):
    bind(env)
    env.service.quotes.status = lambda: {
        "final_sync_done": True, "final_sync_failed": None, "final_stock_confirmed": False,
    }
    _publish_batch(env, _daily_batch(env), "kline_etf_daily")
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["enabled"] and state["status"] == "waiting" and state["last_bar"] is None
    assert not paper.load_orders(env.root)
    _publish_batch(env, _daily_batch(env))
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6


def test_stock_ready_accepts_confirmed_current_quotes(env):
    bind(env)
    env.service.quotes.status = lambda: {
        "final_sync_done": True, "final_sync_failed": None, "final_stock_confirmed": True,
    }
    env.screener.frame = env.screener.frame.with_columns(quote_ts=pl.lit(int(NOW.replace(hour=15).timestamp() * 1000)))
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6


@pytest.mark.parametrize("hour", [0, 14, 17])
def test_successful_final_sync_cannot_confirm_stale_or_future_strategy_rows(env, hour):
    bind(env)
    stamp = int(NOW.replace(hour=hour).timestamp() * 1000)
    env.screener.frame = env.screener.frame.with_columns(quote_ts=pl.Series([stamp, None, None, None, None, None]))
    env.service.tick(NOW)
    state = env.service.get("default")
    assert state["status"] == "waiting" and state["last_bar"] is None and state["enabled"]
    assert not paper.load_orders(env.root)


def test_changed_strategy_pauses_instead_of_using_new_code(env):
    bind(env)
    env.path.write_text(env.path.read_text() + "\n# changed\n")
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []
    assert env.service.get("default")["status"] == "blocked"


@pytest.mark.parametrize(
    "extra",
    [
        {"entry_fill": "close_t"},
        {"entry_execution": "post_auction"},
        {"overrides": {"hold_limit_up": True}},
        {"overrides": {"take_profit_mode": "close", "take_profit": 0.08}},
        {"minute_fill": True},
        {"position_sizing": "policy"},
        {"asset_type": "etf"},
        {"params": {"threshold": 99}},
        {"max_positions": 0},
        {"max_new_positions_per_day": -1},
        {"max_new_positions_per_day": True},
        {"max_new_positions_per_day": 1.5},
        {"price_basis": "hfq"},
        {"price_basis": "dynamic"},
        {"stamp_tax_schedule": "unknown"},
        {"stamp_tax_schedule": ""},
        {"stamp_tax_schedule": False},
        {"snapshot": {"id": "archived"}},
        {"entry_filters": {"stocks": [
            {"table_id": "risk", "field": "score", "op": ">", "value": "5"},
        ]}},
    ],
)
def test_unsupported_or_silently_normalized_parameters_are_rejected(env, extra):
    with pytest.raises(ValueError):
        bind(env, **extra)


def test_inactive_exit_options_do_not_prevent_binding(env):
    bind(env, overrides={"hold_limit_up": False, "take_profit_mode": "close", "take_profit": None})
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6


@pytest.mark.parametrize("info, reason", [
    ({"hold_limit_up": True}, "涨停锁仓"),
    ({"take_profit_mode": "close", "take_profit": 0.08}, "收盘时触发止盈"),
])
def test_report_effective_risk_options_are_checked(env, info, reason):
    source = {"config": {"strategy_id": "demo"}, "strategy_info": info}
    with pytest.raises(ValueError, match=reason):
        env.service.preview(source)


def test_existing_rules_require_explicit_takeover_and_new_conflict_blocks(env):
    paper_auto.create_auto_rule(
        env.root,
        {
            "name": "旧规则",
            "match_kind": "strategy",
            "match_id": "demo",
            "side": "auto",
            "size_mode": "fixed_amount",
            "size_value": 1000,
        },
    )
    with pytest.raises(ValueError, match="旧跟单"):
        bind(env)
    source = {"strategy_id": "demo"}
    preview = env.service.preview(source)
    env.service.bind("default", source, preview["revision"], disable_legacy=True, now=NOW)
    assert not paper_auto.load_auto_rules(env.root, enabled_only=True)
    rule = paper_auto.load_auto_rules(env.root)[0]
    paper_auto.set_enabled(env.root, rule["id"], True)
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "blocked"
    assert paper.load_orders(env.root) == []


def test_preview_revision_prevents_stale_binding(env):
    source = {"strategy_id": "demo"}
    preview = env.service.preview(source)
    env.path.write_text(env.path.read_text() + "\n# edit\n")
    with pytest.raises(ValueError, match="预览"):
        env.service.bind("default", source, preview["revision"], now=NOW)


def fill_buys(env, monkeypatch, day=27, expected=6):
    from app.tickflow.repository import DataStore, KlineRepository

    repo = KlineRepository(DataStore(env.root))
    symbols = env.screener.frame["symbol"].to_list()
    for d in (26, 27, 28, 29):
        bars = pl.DataFrame({
            "symbol": symbols,
            "date": [DAY.replace(day=d)] * len(symbols),
            "open": [10.0] * len(symbols),
            "high": [10.0] * len(symbols),
            "low": [10.0] * len(symbols),
            "close": [10.0] * len(symbols),
            "volume": [10000.0] * len(symbols),
            "amount": [100000.0] * len(symbols),
        })
        repo.append_daily(bars)
        repo.append_enriched(bars)
    monkeypatch.setattr(paper, "cn_today", lambda: DAY.replace(day=day))
    monkeypatch.setattr(paper, "cn_now", lambda: NOW.replace(day=day))
    summary = paper.settle_day(env.root, DAY.replace(day=27).isoformat())
    assert summary["filled"] == expected
    return repo


def set_bar(env, day, *, entry=False, exit=True):
    env.screener.frame = env.screener.frame.with_columns(
        pl.lit(DAY.replace(day=day)).alias("date"),
        pl.lit(entry).alias("signal_entry"),
        pl.lit(exit).alias("signal_exit"),
    )
    env.screener.latest_date = lambda: DAY.replace(day=day)
    env.screener.build_strategy_context = lambda *_a, **_kw: StrategyDataContext(
        "stock", "1d", DAY.replace(day=day), current=env.screener.frame
    )


def test_statutory_tax_is_frozen_on_strategy_sell_orders_without_changing_fixed_tax(env, monkeypatch):
    original = paper.get_account(env.root)["stamp_tax_pct"]
    config = {"stamp_tax_pct": 0.003, "slippage_bps": 0, "symbols": ["000001.SZ"]}
    flat = env.service.preview({"config": {"strategy_id": "demo", "initial_capital": 100_000, **config}})
    bound = bind(env, stamp_tax_schedule="ashare_statutory", **config)
    assert bound["revision"] != flat["revision"]
    assert bound["snapshot"]["stamp_tax_schedule"] == "ashare_statutory"
    assert paper.get_account(env.root)["stamp_tax_pct"] == original
    env.service.tick(NOW)
    assert "stamp_tax_schedule" not in paper.load_orders(env.root)[0]
    fill_buys(env, monkeypatch, day=28, expected=1)
    set_bar(env, 28)
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(NOW.replace(day=28))
    sell, = [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert sell["stamp_tax_schedule"] == "ashare_statutory"
    assert paper.settle_day(env.root, DAY.replace(day=29).isoformat())["filled"] == 1
    fill = paper.load_fills(env.root)[-1]
    assert fill["fee"] == paper.sell_fee(fill["qty"], 10.0, 0.0002, 0.0005)


@pytest.mark.parametrize("fresh", [True, False])
def test_removed_holding_can_exit_without_contaminating_new_entry_pool(env, monkeypatch, fresh):
    write_members(env, "000001.SZ")
    bind(env, hs300=True)
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28, expected=1)
    today = NOW.replace(day=28)
    if fresh:
        write_members(env, "000004.SZ", at=today)
    set_bar(env, 28, entry=True)
    env.screener.frame = env.screener.frame.with_columns(
        (pl.col("symbol") == "000001.SZ").alias("signal_exit")
    )
    env.service.tick(today)
    orders = paper.load_orders(env.root)
    assert [o["symbol"] for o in orders if o["side"] == "sell"] == ["000001.SZ"]
    buys = {o["symbol"] for o in orders if o["side"] == "buy"}
    assert buys == ({"000001.SZ", "000004.SZ"} if fresh else {"000001.SZ"})
    assert env.service.get("default")["enabled"]


def test_stale_membership_preserves_max_hold_and_does_not_duplicate_exit(env, monkeypatch):
    write_members(env, "000001.SZ")
    bind(env, hs300=True, overrides={"max_hold_days": 1})
    env.service.tick(NOW)
    env.screener.repo = fill_buys(env, monkeypatch, day=28, expected=1)
    set_bar(env, 28, entry=True, exit=False)
    env.service.tick(NOW.replace(day=28))
    env.service.tick(NOW.replace(day=28))
    orders = paper.load_orders(env.root)
    assert len(orders) == 2
    assert any(o["side"] == "sell" and o["source"].endswith(":max_hold") for o in orders)
    assert env.service.get("default")["enabled"]


@pytest.mark.parametrize("signal", [True, False])
def test_mandatory_membership_loss_keeps_existing_exits_and_max_hold(env, monkeypatch, signal):
    env.path.write_text(env.path.read_text() + '\nMETA["accepts_current_members_snapshot"] = True\n')
    env.engine.reload()
    write_members(env, "000001.SZ")
    bind(env, overrides={"max_hold_days": 1})
    env.service.tick(NOW)
    env.screener.repo = fill_buys(env, monkeypatch, day=28, expected=1)
    set_bar(env, 28, entry=True, exit=signal)
    (env.root / "hs300/current_members.json").unlink()
    monkeypatch.setattr(env.engine, "run", lambda *_a, **_kw: pytest.fail("不能在缺少名单时调用专用策略"))
    env.service.tick(NOW.replace(day=28))
    env.service.tick(NOW.replace(day=28))
    state = env.service.get("default")
    assert state["enabled"] and state["status"] == "waiting" and "沪深300" in state["message"]
    assert state["last_bar"] == DAY.isoformat()
    sell, = [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert sell["source"].endswith(":signal" if signal else ":max_hold")
    assert sell["symbol"] == "000001.SZ" and sell["status"] == "pending"


def test_mandatory_membership_loss_keeps_pending_buy_and_later_protection(env, monkeypatch):
    env.path.write_text(env.path.read_text() + '\nMETA["accepts_current_members_snapshot"] = True\n')
    env.engine.reload()
    write_members(env, "000001.SZ")
    bind(env, overrides={"stop_loss": 0.05})
    env.service.tick(NOW)
    set_bar(env, 27, entry=True, exit=False)
    env.service.tick(NOW.replace(day=27))
    assert env.service.get("default")["enabled"]
    buy, = paper.load_orders(env.root)
    assert buy["status"] == "pending" and buy["order_type"] == "next_open"
    fill_buys(env, monkeypatch, day=28, expected=1)
    live = NOW.replace(day=28, hour=10)
    monkeypatch.setattr(paper, "cn_now", lambda: live)
    frame = env.screener.frame.with_columns(
        pl.lit(9.4).alias("raw_close"), pl.lit(live.timestamp() * 1000).alias("quote_ts"),
    )
    env.service.quotes.status = lambda: {"quote_age_ms": 1}
    env.service.quotes.get_enriched_today = lambda: (frame, live.date())
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(live)
    sell, = [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert sell["source"].endswith(":stop_loss")
    assert len(paper.evaluate_intraday(env.root, {"000001.SZ": 9.4})) == 1
    assert paper.load_positions(env.root)["000001.SZ"]["qty"] == 0


def test_mandatory_matrix_without_members_still_checks_holding_period(env, monkeypatch):
    env.path.write_text('''import numpy as np
from app.backtest.matrix import make_signal_matrix
META = {"id": "demo", "name": "专用矩阵", "hs300_paper_ready": True}
EXECUTION_BACKEND = "matrix_native"
BASIC_FILTER = {"enabled": False}
MAX_HOLD_DAYS = 1
class Native:
    def required_fields(self):
        return frozenset({"close"})
    def required_warmup_bars(self, params):
        return 1
    def compute_signals(self, market, params):
        return make_signal_matrix(market.shape, entry=np.ones(market.shape, dtype=np.uint8))
MATRIX_STRATEGY = Native()
''')
    env.engine.reload()
    write_members(env, "000001.SZ")
    bind(env)
    env.screener.frame = env.screener.frame.with_columns(
        pl.lit(10.).alias("open"), pl.lit(10.).alias("high"), pl.lit(10.).alias("low"),
        pl.lit(10000.).alias("volume"),
    )
    env.screener.build_strategy_context = lambda *_a, **_kw: StrategyDataContext(
        "stock", "1d", DAY, current=env.screener.frame, history=env.screener.frame,
    )
    env.service.tick(NOW)
    env.screener.repo = fill_buys(env, monkeypatch, day=28, expected=1)
    set_bar(env, 28, entry=True)
    monkeypatch.setattr(env.engine, "run", lambda *_a, **_kw: pytest.fail("不得在缺少名单时重新排名"))
    env.service.tick(NOW.replace(day=28))
    assert env.service.get("default")["enabled"]
    sell, = [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert sell["source"].endswith(":max_hold")


@pytest.mark.parametrize("kind", ["market", "limit"])
def test_expired_sells_after_downtime_release_capacity_for_exit(env, monkeypatch, kind):
    write_members(env, "000001.SZ")
    bind(env, hs300=True)
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28, expected=1)
    yesterday = NOW.replace(day=28, hour=10)
    monkeypatch.setattr(paper, "cn_now", lambda: yesterday)
    position = paper.load_positions(env.root)["000001.SZ"]
    fields = {"valid_before_ms": int(yesterday.timestamp() * 1000) + 60_000} if kind == "market" else {"limit_price": 12.0}
    order, error = paper.create_order(
        env.root, "000001.SZ", "sell", qty=position["qty"], order_type=kind,
        source="strategy-exec:old:signal", ref_price=10.0, **fields,
    )
    assert order and not error
    today = NOW.replace(day=29)
    monkeypatch.setattr(paper, "cn_now", lambda: today)
    monkeypatch.setattr(paper, "cn_today", today.date)
    set_bar(env, 29)
    env.service.tick(today)
    assert paper.get_order(env.root, order["id"])["status"] == "expired"
    pending, = [o for o in paper.load_orders(env.root) if o["status"] == "pending"]
    assert pending["side"] == "sell" and pending["order_type"] == "next_open"
    assert pending["qty"] == position["qty"] and len(paper.load_fills(env.root)) == 1


def test_stale_membership_can_check_exit_without_entry_columns_or_ranking(env, monkeypatch):
    write_members(env, "000001.SZ")
    bind(env, hs300=True)
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28, expected=1)
    set_bar(env, 28)
    env.screener.frame = env.screener.frame.drop("signal_entry")
    monkeypatch.setattr(env.engine, "run", lambda *_a, **_kw: pytest.fail("不应运行买入筛选"))
    env.service.tick(NOW.replace(day=28))
    assert [o["symbol"] for o in paper.load_orders(env.root) if o["side"] == "sell"] == ["000001.SZ"]
    assert env.service.get("default")["status"] == "waiting"


def test_account_exit_signals_do_not_leak_into_shared_shadow_observations(env, monkeypatch):
    write_members(env, "000001.SZ")
    live = bind(env, hs300=True)
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28, expected=1)
    paper.create_account(env.root, 100_000, account_id="shadow")
    source = {"config": {"strategy_id": "demo", "initial_capital": 100_000, "hs300": True}}
    today = NOW.replace(day=28)
    env.service.bind("shadow", source, live["revision"], execution_mode="shadow", now=today)
    write_members(env, "000004.SZ", at=today)
    set_bar(env, 28, entry=True)
    env.screener.frame = env.screener.frame.with_columns(
        (pl.col("symbol") == "000001.SZ").alias("signal_exit")
    )
    env.service.tick(today)
    observation = env.service.get("shadow")["shadow_observations"][0]
    assert observation["entry_symbols"] == ["000004.SZ"]
    assert not observation["exit_symbols"]
    assert not paper.load_orders(env.root, "shadow")
    assert any(o["side"] == "sell" for o in paper.load_orders(env.root))


def test_sell_signals_do_not_wait_for_buy_cooldown_and_no_repeated_orders(env, monkeypatch):
    bind(env)
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28)
    set_bar(env, 28)
    env.service.tick(NOW.replace(day=28))
    orders = paper.load_orders(env.root)
    assert len([o for o in orders if o["side"] == "sell"]) == 6
    assert all(o["qty"] > 0 for o in orders)
    env.service.tick(NOW.replace(day=28))
    assert len(paper.load_orders(env.root)) == 12


def test_entry_day_sell_intent_survives_restart_and_queues_before_next_open(env, monkeypatch):
    bind(env)
    env.service.tick(NOW)
    fill_buys(env, monkeypatch)
    set_bar(env, 27)
    env.service.tick(NOW.replace(day=27))
    assert not [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    monkeypatch.setattr(paper, "cn_today", lambda: DAY.replace(day=28))
    morning = NOW.replace(day=28, hour=9, minute=10)
    monkeypatch.setattr(paper, "cn_now", lambda: morning)
    restarted = ExecutionService(env.root, env.engine, env.screener, env.service.quotes)
    restarted.tick(morning)
    sells = [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert len(sells) == 6
    assert all(o["order_type"] == "next_open" for o in sells)
    assert paper.settle_day(env.root, "2026-10-28")["filled"] == 6


def test_reserved_buys_are_counted_in_cash_and_position_limit(env):
    bind(env, max_positions=2, max_exposure_pct=0.5)
    env.service.tick(NOW)
    orders = paper.load_orders(env.root)
    assert len(orders) == 2
    assert sum(o["qty"] * o["ref_price"] for o in orders) <= 50_000
    # 模拟进程在写检查点前退出；订单来源本身仍能去重。
    state = env.service._load("default")
    state["last_bar"] = None
    env.service._save(state)
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 2


def test_risk_uses_raw_prices_and_fresh_per_symbol_timestamp(env, monkeypatch):
    bind(env, overrides={"stop_loss": 0.05})
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28)
    live_now = NOW.replace(day=28, hour=10)
    monkeypatch.setattr(paper, "cn_now", lambda: live_now)
    frame = env.screener.frame.with_columns(
        pl.lit(100.0).alias("close"),
        pl.lit(9.4).alias("raw_close"),
        pl.lit(live_now.timestamp() * 1000).alias("quote_ts"),
    )
    env.service.quotes.status = lambda: {"quote_age_ms": 1}
    env.service.quotes.get_enriched_today = lambda: (frame, live_now.date())
    env.service.tick(live_now)
    sells = [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert len(sells) == 6
    assert all(
        o["order_type"] == "market" and o["ref_price"] == 9.4 and o["source"].endswith(":stop_loss")
        for o in sells
    )
    # 原账务照常撮合、记录真实费用；扩展没有创建第二份成交。
    assert len(paper.evaluate_intraday(env.root, {o["symbol"]: 9.4 for o in sells})) == 6
    assert all(p["qty"] == 0 for p in paper.load_positions(env.root).values())


def test_stale_symbol_quote_does_not_trigger_protection(env, monkeypatch):
    bind(env, overrides={"stop_loss": 0.05})
    env.service.tick(NOW)
    fill_buys(env, monkeypatch, day=28)
    live_now = NOW.replace(day=28, hour=10)
    frame = env.screener.frame.with_columns(
        pl.lit(1.0).alias("raw_close"), pl.lit(1).alias("quote_ts")
    )
    env.service.quotes.status = lambda: {"quote_age_ms": 1}
    env.service.quotes.get_enriched_today = lambda: (frame, live_now.date())
    env.service.tick(live_now)
    assert not [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert "过期" in env.service.get("default")["risk_message"]


def test_max_hold_uses_trading_bars_not_calendar_days(env, monkeypatch):
    bind(env, overrides={"max_hold_days": 2})
    env.service.tick(NOW)
    repo = fill_buys(env, monkeypatch, day=28)
    env.screener.repo = repo
    set_bar(env, 28, exit=False)
    env.service.tick(NOW.replace(day=28))
    assert not [o for o in paper.load_orders(env.root) if o["side"] == "sell"]
    assert env.service.get("default")["status"] == "running"


def test_fee_drift_and_manual_orders_pause_only_managed_account(env):
    bind(env)
    paper.update_settings(env.root, "default", commission_pct=0.0009)
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "blocked"
    assert paper.load_orders(env.root) == []
    paper.create_account(env.root, 100_000, account_id="manual")
    _, error = paper.create_order(
        env.root, "000001.SZ", "buy", account_id="manual", qty=100, ref_price=10.0
    )
    assert error is None


def test_newer_or_corrupt_state_is_not_executed(env):
    bind(env)
    state = env.service._load("default")
    state["version"] = 999
    env.service._save(state)
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []
    with pytest.raises(ValueError, match="版本"):
        env.service.get("default")


def test_concurrent_ticks_submit_once(env):
    from concurrent.futures import ThreadPoolExecutor

    bind(env)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda _i: env.service.tick(NOW), range(4)))
    assert len(paper.load_orders(env.root)) == 6


def test_disabled_binding_does_not_evaluate_strategy(env, monkeypatch):
    bind(env)
    env.service.set_enabled("default", False)
    monkeypatch.setattr(
        env.engine, "run", lambda *_a, **_k: pytest.fail("disabled strategy evaluated")
    )
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []


def test_extension_api_and_lifecycle(env, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.custom.paper_execution import routes

    monkeypatch.setattr(routes, "ScreenerService", lambda _repo: env.screener)
    app = FastAPI()
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=env.root))
    app.state.strategy_engine = env.engine
    app.state.quote_service = env.service.quotes
    app.include_router(routes.build_router())
    with TestClient(app) as client:
        assert client.get("/api/custom/paper-execution/state").json() == {"binding": None}
        report = {"config": {"strategy_id": "demo", "hs300": True, "hs300_scope": "current_official"}}
        endpoint = "/api/custom/paper-execution/preview"
        assert client.post(endpoint, json=report).json()["snapshot"]["hs300"] is True
        report["config"]["hs300"] = False
        assert client.post(endpoint, json=report).status_code == 409
        source = {"strategy_id": "demo"}
        preview = client.post("/api/custom/paper-execution/preview", json=source).json()
        response = client.put(
            "/api/custom/paper-execution/binding",
            json={"source": source, "revision": preview["revision"]},
        )
        assert response.status_code == 200
        assert response.json()["binding"]["snapshot"]["params"]["threshold"] == 8.0
        assert client.get("/api/custom/paper-execution/state?account=../bad").status_code == 409
        assert (
            client.post(
                "/api/custom/paper-execution/preview",
                json={"strategy_id": "demo", "candidate_id": "x"},
            ).status_code
            == 422
        )
        assert (
            client.post("/api/custom/paper-execution/enabled", json={"enabled": False}).json()[
                "binding"
            ]["enabled"]
            is False
        )
        # 第二个进程/实例拿不到执行租约时仅禁用自身。
        other = FastAPI()
        other.state.repo = app.state.repo
        other.state.strategy_engine = env.engine
        other.include_router(routes.build_router())
        with TestClient(other) as second:
            assert second.get("/api/custom/paper-execution/state").status_code == 503
    assert not any(
        t.name == "paper-execution" and t.is_alive() for t in __import__("threading").enumerate()
    )


def test_signal_mask_and_effective_params_match_backtest(env):
    from app.backtest.strategy import StrategyBacktestService

    source = {
        "config": {
            "strategy_id": "demo",
            "params": {"threshold": 9.0},
            "overrides": {"params": {"threshold": 18.0}},
            "initial_capital": 100_000,
        }
    }
    preview = env.service.preview(source)
    snapshot = preview["snapshot"]
    strategy = env.engine.get("demo")
    backtest = StrategyBacktestService.__new__(StrategyBacktestService)
    backtest_params = backtest._normalize_params(source["config"]["params"], strategy)
    assert snapshot["params"] == backtest_params
    frame = env.screener.frame.with_columns(
        pl.Series("signal_entry", [True, False, True, False, True, True]),
        pl.Series("close", [10.0, 10.0, 8.0, 8.0, 11.0, 12.0]),
    )
    expected = backtest._build_entry_mask(frame, strategy, backtest_params, ["entry"])
    result = env.engine.run(
        "demo",
        StrategyDataContext("stock", "1d", DAY, current=frame),
        params=snapshot["params"],
        overrides=snapshot["overrides"],
    )
    assert {r["symbol"] for r in result.entry_signal_hits} == set(
        frame.filter(expected)["symbol"].to_list()
    )
    assert len(result.entry_signal_hits) == 3


def test_missing_signal_blocks_account_instead_of_silently_ignoring_it(env):
    bind(env)
    env.screener.frame = env.screener.frame.drop("signal_exit")
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []
    assert "依赖尚不可用" in env.service.get("default")["message"]


@pytest.mark.parametrize(
    "risk,entry,peak,price,expected",
    [
        ({"stop_loss": 0.05}, 10, 10, 9.5, "stop_loss"),
        ({"take_profit": 0.1}, 10, 11, 11, "take_profit"),
        ({"stop_loss": 0.05, "trailing_stop": 0.05}, 10, 12, 11, "trailing_stop"),
        (
            {"trailing_take_profit_activate": 0.1, "trailing_take_profit_drawdown": 0.05},
            10,
            12,
            11,
            "trailing_take_profit",
        ),
        (
            {"trailing_take_profit_activate": 0.2, "trailing_take_profit_drawdown": 0.05},
            10,
            11,
            10,
            None,
        ),
    ],
)
def test_risk_thresholds(risk, entry, peak, price, expected):
    from app.custom.paper_execution.service import risk_reason

    assert risk_reason(risk, entry, peak, price) == expected


def test_missing_optional_runtime_fields_default_to_paused(env):
    bind(env)
    state = env.service._load("default")
    for key in ("enabled", "status", "message", "events", "risk", "exits", "last_bar"):
        state.pop(key)
    env.service._save(state)
    env.service.tick(NOW)
    assert not env.service.get("default")["enabled"]
    assert env.service.get("default")["events"] == []
    assert paper.load_orders(env.root) == []


def test_definition_change_during_evaluation_prevents_orders(env, monkeypatch):
    bind(env)
    original_run = env.engine.run

    def changed(*args, **kwargs):
        result = original_run(*args, **kwargs)
        env.path.write_text(env.path.read_text() + "\n# changed while evaluating\n")
        return result

    monkeypatch.setattr(env.engine, "run", changed)
    env.service.tick(NOW)
    assert paper.load_orders(env.root) == []
    assert env.service.get("default")["status"] == "blocked"


def test_dependency_fingerprint_uses_original_files_not_export_serialization(env):
    import json

    signal_dir = env.root / "user_data/custom_signals"
    signal_dir.mkdir(parents=True)
    definition = {
        "id": "qa_entry",
        "name": "自定义买点",
        "kind": "entry",
        "enabled": True,
        "conditions": [{"left": "close", "op": ">", "right": 0}],
    }
    path = signal_dir / "qa_entry.json"
    path.write_text(json.dumps(definition, separators=(",", ":")))
    env.path.write_text(
        env.path.read_text().replace(
            'ENTRY_SIGNALS = ["entry"]', 'ENTRY_SIGNALS = ["csg_qa_entry"]'
        )
    )
    env.engine.reload()
    env.screener.frame = env.screener.frame.with_columns(pl.lit(True).alias("csg_qa_entry"))
    bind(env)
    env.service.tick(NOW)
    assert len(paper.load_orders(env.root)) == 6
    assert env.service.get("default")["enabled"] is True
    definition["conditions"][0]["right"] = 100
    path.write_text(json.dumps(definition))
    env.service.tick(NOW)
    assert env.service.get("default")["status"] == "blocked"
    assert "依赖已变更" in env.service.get("default")["message"]


def test_definition_revision_is_stable_across_processes_and_reload(env):
    import os
    import subprocess
    import sys

    from app.custom.paper_execution.snapshot import definition_revision

    expected = definition_revision(env.engine.get("demo"))
    script = """from pathlib import Path
import sys
from app.strategy.engine import StrategyEngine
from app.custom.paper_execution.snapshot import definition_revision
print(definition_revision(StrategyEngine([Path(sys.argv[1])]).get('demo')))
"""
    for seed in ("1", "50"):
        actual = subprocess.check_output(
            [sys.executable, "-c", script, str(env.path.parent)],
            env={**os.environ, "PYTHONHASHSEED": seed},
            text=True,
        ).strip()
        assert actual == expected
    env.engine.reload()
    assert definition_revision(env.engine.get("demo")) == expected


@pytest.mark.parametrize("hs300", [True, False])
def test_matrix_native_and_legacy_negative_stop_loss_are_supported(env, hs300):
    env.path.write_text("""import numpy as np
from app.backtest.matrix import make_signal_matrix
META = {"id": "demo", "name": "矩阵策略", "limit": 1, "params": [{"id": "threshold", "type": "float", "default": 8., "min": 0., "max": 20.}]}
EXECUTION_BACKEND = "matrix_native"
BASIC_FILTER = {"enabled": False}
STOP_LOSS = -0.06
class Native:
    def required_fields(self):
        return frozenset({"close"})
    def required_warmup_bars(self, params):
        return 1
    def compute_signals(self, market, params):
        entry = (market.close > params["threshold"]) & (market.close == market.close.max())
        return make_signal_matrix(market.shape, entry=entry.astype(np.uint8), exit=np.zeros(market.shape, dtype=np.uint8))
MATRIX_STRATEGY = Native()
""")
    env.engine.reload()
    if hs300:
        write_members(env, "000001.SZ", "000004.SZ")
        env.screener.frame = env.screener.frame.with_columns(pl.Series("close", [10., 11., 12., 13., 14., 15.]))
    env.screener.frame = env.screener.frame.with_columns(
        pl.lit(10.0).alias("open"),
        pl.lit(10.0).alias("high"),
        pl.lit(10.0).alias("low"),
        pl.lit(10000.0).alias("volume"),
    )
    history = pl.concat(
        [
            env.screener.frame.with_columns(pl.lit(DAY.replace(day=23)).alias("date")),
            env.screener.frame,
        ]
    )
    env.screener.build_strategy_context = lambda *_a, **_kw: StrategyDataContext(
        "stock", "1d", DAY, current=env.screener.frame, history=history
    )
    bind(env, hs300=hs300)
    env.service.tick(NOW)
    if hs300:
        assert [order["symbol"] for order in paper.load_orders(env.root)] == ["000004.SZ"]
    else:
        assert len(paper.load_orders(env.root)) == 6
    assert env.service.get("default")["snapshot"]["overrides"]["stop_loss"] == -0.06


def test_negative_trailing_thresholds_normalize_like_backtest(env):
    from app.backtest.strategy import StrategyBacktestService

    preview = env.service.preview(
        {"config": {"strategy_id": "demo", "overrides": {"trailing_stop": -0.05}}}
    )
    assert preview["snapshot"]["overrides"][
        "trailing_stop"
    ] == StrategyBacktestService._normalize_pct(-0.05, 0.005, 0.5)
