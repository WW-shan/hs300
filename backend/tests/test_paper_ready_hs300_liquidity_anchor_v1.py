from __future__ import annotations

import ast
import hashlib
import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import polars as pl
import pytest

ROOT = Path(__file__).resolve().parents[2]
STRATEGY = ROOT / "data" / "strategies" / "paper_ready" / "paper_ready_hs300_liquidity_anchor_v1.py"
SNAPSHOT = ROOT / "data" / "hs300" / "current_members.json"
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


@pytest.mark.skipif(
    not SNAPSHOT.is_file(),
    reason="data/hs300/current_members.json 是本地运行时缓存，clean checkout 不入库",
)
def test_embedded_snapshot_matches_local_current_members_file() -> None:
    module = _load_strategy_module()
    raw = SNAPSHOT.read_bytes()
    payload = json.loads(raw)
    assert hashlib.sha256(raw).hexdigest() == module.MEMBERSHIP_SNAPSHOT_SHA256
    assert {member["symbol"] for member in payload["members"]} == set(module.MEMBERS)
    assert len(module.MEMBERS) == 300
    assert module.MEMBERSHIP_AS_OF == date.fromisoformat(payload["as_of"]) == AS_OF
    expected_valid_until = AS_OF + timedelta(days=module.MAX_MEMBERSHIP_AGE_DAYS)
    assert expected_valid_until == module.MEMBERSHIP_VALID_UNTIL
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
