from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
STRATEGY = ROOT / "data" / "strategies" / "paper_ready" / "paper_ready_hs300_liquidity_anchor_v1.py"
CONFIG = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / "paper_ready_hs300_liquidity_anchor_v1_config.json"
)
STRATEGY_ID = "paper_ready_hs300_liquidity_anchor_v1"
AS_OF = date(2026, 12, 7)
VALID_UNTIL = date(2027, 1, 6)
REQUIRED_COLUMNS = {
    "date",
    "symbol",
    "name",
    "open",
    "close",
    "raw_close",
    "amount",
    "volume",
    "ma20",
}


def _load_strategy_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "paper_ready_hs300_liquidity_anchor_v1_test", STRATEGY
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _frame(rows: list[dict[str, Any]]) -> pl.DataFrame:
    return pl.DataFrame(rows).with_columns(pl.col("date").cast(pl.Date))


def _row(
    day: date,
    symbol: str,
    name: str | None = "正常",
    *,
    open_: float | None = 10.0,
    close: float | None = 10.0,
    raw_close: float | None = 10.0,
    amount: float | None = 100_000_000.0,
    volume: float | None = 10_000_000.0,
    ma20: float | None = 9.8,
) -> dict[str, Any]:
    return {
        "date": day,
        "symbol": symbol,
        "name": name,
        "open": open_,
        "close": close,
        "raw_close": raw_close,
        "amount": amount,
        "volume": volume,
        "ma20": ma20,
    }


def test_strategy_imports_respect_safety_whitelist() -> None:
    tree = ast.parse(STRATEGY.read_text(encoding="utf-8"))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module or "")
    assert imported <= {"__future__", "datetime", "polars"}


def test_strategy_loads_as_non_research_and_paper_snapshot_previews() -> None:
    from app.custom.paper_execution.snapshot import make_snapshot
    from app.strategy.engine import StrategyEngine

    engine = StrategyEngine(strategy_dirs=[ROOT / "data" / "strategies" / "paper_ready"])
    assert not [item for item in engine.load_errors() if Path(item["file"]).name == STRATEGY.name]
    assert engine.has(STRATEGY_ID)
    strategy = engine.get(STRATEGY_ID)
    assert strategy.meta["research_only"] is False
    assert strategy.meta["asset_types"] == ["stock"]
    assert strategy.meta["timeframes"] == ["1d"]
    assert strategy.execution_backend == "python_history_legacy"
    assert strategy.entry_signals == []
    assert strategy.exit_signals == []
    assert strategy.stop_loss == -0.12
    assert strategy.max_hold_days == 60
    assert strategy.lookback_days == 20
    assert REQUIRED_COLUMNS.issubset(strategy.required_features)

    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    preview = make_snapshot(ROOT / "data", engine, {"config": config})
    snapshot = preview["snapshot"]
    assert snapshot["strategy_id"] == STRATEGY_ID
    assert snapshot["max_positions"] == 10
    assert snapshot["entry_fill"] == "open_t+1"
    assert snapshot["exit_fill"] == "open_t+1"
    assert snapshot["position_sizing"] == "equal"
    assert snapshot["overrides"]["stop_loss"] == -0.12
    assert snapshot["overrides"]["max_hold_days"] == 60
    assert snapshot["overrides"]["entry_signals"] == []
    assert snapshot["overrides"]["exit_signals"] == []
    assert preview["revision"]
    assert hashlib.sha256(STRATEGY.read_bytes()).hexdigest() in snapshot["dependencies"].values()


def test_embedded_fallback_snapshot_is_stable_and_runtime_cache_is_not_its_identity() -> None:
    module = _load_strategy_module()
    assert len(module.MEMBERS) == 300
    assert module.MEMBERSHIP_AS_OF == AS_OF
    expected_valid_until = AS_OF + timedelta(days=module.MAX_MEMBERSHIP_AGE_DAYS)
    assert expected_valid_until == module.MEMBERSHIP_VALID_UNTIL
    # Current-members is a mutable runtime cache, not the frozen research input.
    assert module.MEMBERSHIP_SNAPSHOT_SHA256 == (
        "10249d5ed94ffd03fb2802013bf22da35ff2bb2300d478c3da606fa285403139"
    )
    assert hashlib.sha256("\n".join(sorted(module.MEMBERS)).encode()).hexdigest() == (
        "5b8799d6abe45516e717bb3094b3ff01fd018f5173153c4e41553ffd4e057ca4"
    )
    assert module.MEMBERSHIP_VALID_UNTIL == VALID_UNTIL


def test_filter_history_uses_current_members_only_on_visible_dates() -> None:
    module = _load_strategy_module()
    frame = _frame(
        [
            _row(date(2026, 12, 4), "000001.SZ", "平安银行"),  # before snapshot as_of
            _row(date(2026, 12, 7), "000001.SZ", "平安银行"),  # snapshot visible
            _row(date(2026, 12, 18), "000002.SZ", "万科A"),
            _row(date(2026, 12, 18), "999999.SZ", "非成员"),
        ]
    )
    result = module.filter_history(frame, {})
    assert result.columns == frame.columns
    assert [(row["date"], row["symbol"]) for row in result.select("date", "symbol").to_dicts()] == [
        (date(2026, 12, 7), "000001.SZ"),
        (date(2026, 12, 18), "000002.SZ"),
    ]


def test_filter_history_excludes_st_suspended_and_invalid_rows() -> None:
    module = _load_strategy_module()
    day = date(2026, 12, 18)
    rows = [
        _row(day, "000001.SZ", "平安银行"),
        _row(day, "000002.SZ", "ST万科"),
        _row(day, "000063.SZ", "*ST中兴"),
        _row(day, "000100.SZ", None),
        _row(day, "000157.SZ", "中联重科", volume=0.0),
        _row(day, "000166.SZ", "申万宏源", volume=None),
        _row(day, "000301.SZ", "东方盛虹", amount=0.0),
        _row(day, "000333.SZ", "美的集团", raw_close=0.0),
        _row(day, "000338.SZ", "潍柴动力", raw_close=None),
        _row(day, "000408.SZ", "藏格矿业", open_=0.0),
        _row(day, "000425.SZ", "徐工机械", close=float("nan")),
        _row(day, "000538.SZ", "云南白药", ma20=None),
        _row(day, "000568.SZ", "泸州老窖", ma20=float("nan")),
        _row(day, "000596.SZ", "古井贡酒", volume=float("inf")),
        _row(day, "000625.SZ", "长安汽车", amount=float("inf")),
        _row(day, "999999.SZ", "非成员"),
    ]
    result = module.filter_history(_frame(rows), {})
    assert result.height == 1
    assert result.row(0, named=True)["symbol"] == "000001.SZ"


def test_filter_history_validates_inputs_and_fails_closed_outside_snapshot_window() -> None:
    module = _load_strategy_module()
    with pytest.raises(ValueError, match="DataFrame"):
        module.filter_history([], {})
    missing = _frame([_row(date(2026, 12, 18), "000001.SZ")]).drop("ma20")
    with pytest.raises(ValueError, match="missing columns"):
        module.filter_history(missing, {})

    valid = _frame([_row(date(2026, 12, 18), "000001.SZ")])
    assert module.filter_history(valid.head(0), {}).is_empty()

    future = _frame([_row(date(2026, 12, 4), "000001.SZ")])
    with pytest.raises(ValueError, match="future membership"):
        module.filter_history(future, {})
    stale = _frame([_row(date(2027, 1, 7), "000001.SZ")])
    with pytest.raises(ValueError, match="freshness limit"):
        module.filter_history(stale, {})
    assert module.filter_history(_frame([_row(AS_OF, "000001.SZ")]), {}).height == 1
    assert module.filter_history(_frame([_row(VALID_UNTIL, "000001.SZ")]), {}).height == 1

    # A pre-snapshot row in the same window is dropped row-wise, never filled
    # with later membership, and does not contaminate later visible dates.
    mixed = _frame(
        [
            _row(date(2026, 12, 4), "000001.SZ"),
            _row(date(2026, 12, 18), "000001.SZ"),
        ]
    )
    assert module.filter_history(mixed, {})["date"].to_list() == [date(2026, 12, 18)]


def test_filter_history_accepts_injected_current_members_and_rejects_stale_snapshot() -> None:
    module = _load_strategy_module()
    members = [{"symbol": f"{i:06d}.SZ"} for i in range(2, 302)]
    params = {
        "current_members_snapshot": {
            "as_of": "2026-12-18",
            "source": "csindex",
            "count": 300,
            "members": members,
        }
    }
    frame = _frame(
        [
            _row(date(2026, 12, 18), "000001.SZ"),
            _row(date(2026, 12, 18), "000002.SZ"),
            _row(date(2026, 12, 18), "000003.SZ"),
        ]
    )
    assert module.filter_history(frame, params)["symbol"].to_list() == ["000002.SZ", "000003.SZ"]
    params["current_members_snapshot"]["as_of"] = "2026-11-01"
    with pytest.raises(ValueError, match="freshness limit"):
        module.filter_history(frame, params)


def _current_members_payload(now: datetime) -> dict:
    return {
        "as_of": now.date().isoformat(),
        "source": "csindex",
        "fetched_at": now.isoformat(),
        "count": 300,
        "members": [{"symbol": f"{i:06d}.SZ"} for i in range(2, 302)],
    }


@pytest.mark.parametrize("invalid", ["null", "count", "duplicate", "symbol", "future", "source"])
def test_injected_membership_fails_closed_instead_of_using_embedded_fallback(invalid: str) -> None:
    from app.market_time import CN_TZ

    module = _load_strategy_module()
    now = datetime(2026, 12, 18, 16, tzinfo=CN_TZ)
    payload = _current_members_payload(now)
    if invalid == "count":
        payload["count"] = 299
    elif invalid == "duplicate":
        payload["members"][-1] = payload["members"][0]
    elif invalid == "symbol":
        payload["members"][-1] = {"symbol": "000301"}
    elif invalid == "future":
        payload["as_of"] = "2026-12-19"
    elif invalid == "source":
        payload["source"] = "snapshot"
    frame = _frame([_row(now.date(), "000001.SZ")])
    with pytest.raises(ValueError):
        module.filter_history(frame, {"current_members_snapshot": None if invalid == "null" else payload})


def _write_membership(data_dir: Path, payload: dict) -> Path:
    path = data_dir / "hs300" / "current_members.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


@pytest.mark.parametrize("source", ["csindex", "em"])
def test_execution_membership_uses_local_fresh_cache_without_mutating_snapshot(
    tmp_path: Path, source: str
) -> None:
    from app.custom.paper_execution.service import ExecutionService
    from app.market_time import CN_TZ

    now = datetime(2027, 1, 8, 16, tzinfo=CN_TZ)
    payload = _current_members_payload(now)
    payload["source"] = source
    payload["fetched_at"] = (now - timedelta(hours=5, minutes=59)).isoformat()
    path = _write_membership(tmp_path, payload)
    original = path.read_bytes()
    snapshot = {"strategy_id": STRATEGY_ID, "params": {}}
    service = ExecutionService(tmp_path, None, None)
    params = service._execution_params(snapshot, now)
    assert params["current_members_snapshot"]["members"] == [
        {**member, "name": ""} for member in payload["members"]
    ]
    assert snapshot["params"] == {}
    assert path.read_bytes() == original


@pytest.mark.parametrize(
    "field,value",
    [
        ("fetched_at", "2027-01-08T10:00:00+08:00"),  # exactly six hours old
        ("fetched_at", "2027-01-08T16:00:01+08:00"),
        ("fetched_at", "2027-01-08T15:00:00"),
        ("fetched_at", "invalid"),
        ("source", "snapshot"),
        ("source", "untrusted"),
    ],
)
def test_execution_rejects_stale_future_naive_or_untrusted_cache(
    tmp_path: Path, field: str, value: str
) -> None:
    from app.custom.paper_execution.service import ExecutionService
    from app.market_time import CN_TZ

    now = datetime(2027, 1, 8, 16, tzinfo=CN_TZ)
    payload = _current_members_payload(now)
    payload[field] = value
    _write_membership(tmp_path, payload)
    service = ExecutionService(tmp_path, None, None)
    with pytest.raises(ValueError, match="当前沪深300成分不可用"):
        service._execution_params({"strategy_id": STRATEGY_ID, "params": {}}, now)


def test_execution_with_missing_cache_fails_closed_and_other_strategies_skip_lookup(
    tmp_path: Path,
) -> None:
    from app.custom.paper_execution.service import ExecutionService
    from app.market_time import CN_TZ

    now = datetime(2027, 1, 8, 16, tzinfo=CN_TZ)
    service = ExecutionService(tmp_path, None, None)
    with pytest.raises(ValueError, match="当前沪深300成分不可用"):
        service._execution_params({"strategy_id": STRATEGY_ID, "params": {}}, now)
    assert service._execution_params({"strategy_id": "other", "params": {"x": 3}}, now) == {
        "x": 3
    }
    assert not list(tmp_path.iterdir())


def test_execution_rejects_frozen_pool_that_differs_from_current_members(tmp_path: Path) -> None:
    from app.custom.paper_execution.service import ExecutionService
    from app.market_time import CN_TZ

    now = datetime(2027, 1, 8, 16, tzinfo=CN_TZ)
    payload = _current_members_payload(now)
    _write_membership(tmp_path, payload)
    service = ExecutionService(tmp_path, None, None)
    snapshot = {
        "strategy_id": STRATEGY_ID, "params": {},
        "symbols": sorted(_load_strategy_module().MEMBERS),
    }
    with pytest.raises(ValueError, match="固定股票池与当前成分不一致，请用策略来源重新预览"):
        service._execution_params(snapshot, now)
    snapshot["symbols"] = [member["symbol"] for member in payload["members"]]
    assert "current_members_snapshot" in service._execution_params(snapshot, now)


@pytest.mark.parametrize("cache_present", [False, True])
def test_execution_tick_injects_current_members_or_blocks_without_orders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, cache_present: bool
) -> None:
    from app.custom.paper_execution import service as service_module
    from app.market_time import CN_TZ
    from app.strategy.engine import StrategyDataContext, StrategyEngine

    now = datetime(2027, 1, 8, 16, tzinfo=CN_TZ)
    day = now.date()
    if cache_present:
        _write_membership(tmp_path, _current_members_payload(now))
    engine = StrategyEngine(strategy_dirs=[STRATEGY.parent])
    frame = _frame([_row(day, "000001.SZ"), _row(day, "000003.SZ")])
    context = StrategyDataContext("stock", "1d", day, current=frame, history=frame)
    screener = SimpleNamespace(
        latest_date=lambda: day,
        build_strategy_context=lambda *args, **kwargs: context,
    )
    service = service_module.ExecutionService(
        tmp_path, engine, screener,
        quotes=SimpleNamespace(status=lambda: {"final_sync_done": True}),
    )
    monkeypatch.setattr(service_module, "check_revision", lambda *args: None)
    monkeypatch.setattr(service, "_check_account", lambda state: ({}, {}, []))
    monkeypatch.setattr(service, "_risk_tick", lambda *args: None)
    monkeypatch.setattr(service, "_save", lambda state: None)
    candidates = []
    monkeypatch.setattr(
        service, "_daily_orders",
        lambda state, result, frame, day: candidates.extend(row["symbol"] for row in result.rows),
    )
    snapshot = {
        "strategy_id": STRATEGY_ID, "params": {}, "symbols": None,
        "overrides": {"entry_signals": [], "exit_signals": [], "basic_filter": {"enabled": False}},
    }
    state = {"snapshot": snapshot, "revision": "test", "account": "unused", "exits": {}}
    service._tick_account(state, now, {})
    assert snapshot["params"] == {}
    if cache_present:
        assert candidates == ["000003.SZ"]
        assert state["last_bar"] == day.isoformat()
    else:
        assert candidates == []
        assert state["status"] == "blocked"
        assert state["enabled"] is False
        assert "当前沪深300成分不可用" in state["message"]


def test_strategy_engine_run_returns_current_day_candidates_for_paper() -> None:
    from app.strategy.engine import StrategyDataContext, StrategyEngine

    engine = StrategyEngine(strategy_dirs=[ROOT / "data" / "strategies" / "paper_ready"])
    day = date(2026, 12, 18)
    history = _frame(
        [
            _row(date(2026, 12, 17), "000001.SZ", "平安银行", amount=50_000_000.0),
            _row(day, "000001.SZ", "平安银行", amount=200_000_000.0),
            _row(day, "000002.SZ", "ST万科"),
            _row(day, "000063.SZ", "中兴通讯", amount=100_000_000.0),
            _row(day, "999999.SZ", "非成员"),
        ]
    )
    current = history.filter(pl.col("date") == day)
    result = engine.run(
        STRATEGY_ID,
        StrategyDataContext(
            asset_type="stock",
            timeframe="1d",
            as_of=day,
            current=current,
            history=history,
        ),
        params={},
        overrides={"basic_filter": {"enabled": False}},
    )
    assert [row["symbol"] for row in result.rows] == ["000001.SZ", "000063.SZ"]
    assert {hit["symbol"] for hit in result.entry_signal_hits} == {"000001.SZ", "000063.SZ"}
    assert result.exit_signal_hits == []
    assert all(row["date"] == day for row in result.rows)


def test_config_sidecar_matches() -> None:
    expected = (CONFIG.with_name(CONFIG.name + ".sha256")).read_text(encoding="ascii").split()[0]
    assert expected == hashlib.sha256(CONFIG.read_bytes()).hexdigest()
