"""本地模拟盘入口隔离检查；只使用临时策略与临时数据目录。"""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import SimpleNamespace

import polars as pl
from fastapi import FastAPI
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
R805_SCRIPT = ROOT / "scripts/preflight_r805_shadow_signals.py"


def _load_r805_shadow_signals():
    spec = importlib.util.spec_from_file_location("r805_shadow_signals_readiness", R805_SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_preview_api_is_snapshot_only_and_leaves_no_account_or_orders(tmp_path: Path, monkeypatch):
    from app.custom.paper_execution import routes
    from app.strategy import paper
    from app.strategy.engine import StrategyEngine

    data_dir = tmp_path / "runtime"
    strategy_dir = data_dir / "strategies" / "ai"
    strategy_dir.mkdir(parents=True)
    (strategy_dir / "readiness_demo.py").write_text(
        """META = {"id": "readiness_demo", "name": "readiness demo", "asset_types": ["stock"], "timeframes": ["1d"]}
BASIC_FILTER = {"enabled": False}
ENTRY_SIGNALS = []
EXIT_SIGNALS = []
def filter(df, params):
    return True
""",
        encoding="utf-8",
    )
    engine = StrategyEngine(strategy_dirs=[strategy_dir])

    def forbidden(*_args, **_kwargs):
        raise AssertionError("preview must not evaluate a strategy or create an order")

    class FakeLease:
        def execute(self, statement):
            assert statement == "BEGIN EXCLUSIVE"

        def close(self):
            pass

    class FakeThread:
        def __init__(self, *, target, **_kwargs):
            self.target = target

        def start(self):
            # Keep the route's real lifespan setup but never launch its polling loop.
            pass

        def join(self, timeout=None):
            assert timeout == 3

    execution_root = data_dir / "user_data" / "extensions" / "paper_execution"
    original_mkdir = Path.mkdir

    def isolated_mkdir(path, *args, **kwargs):
        if path == execution_root:
            return None
        return original_mkdir(path, *args, **kwargs)

    monkeypatch.setattr(engine, "run", forbidden)
    monkeypatch.setattr(paper, "create_order", forbidden)
    monkeypatch.setattr(routes, "ScreenerService", lambda _repo: None)
    monkeypatch.setattr(
        routes, "sqlite3", SimpleNamespace(connect=lambda *_args, **_kwargs: FakeLease())
    )
    monkeypatch.setattr(routes, "threading", SimpleNamespace(Thread=FakeThread))
    monkeypatch.setattr(Path, "mkdir", isolated_mkdir)

    def forbidden_quote_access(*_args, **_kwargs):
        raise AssertionError("preview must not access live quotes")

    class ForbiddenQuotes:
        def __getattr__(self, name):
            return forbidden_quote_access(name)

    quote_service = ForbiddenQuotes()

    app = FastAPI()
    app.state.repo = SimpleNamespace(store=SimpleNamespace(data_dir=data_dir))
    app.state.strategy_engine = engine
    app.state.quote_service = quote_service
    app.include_router(routes.build_router())

    with TestClient(app) as client:
        response = client.post(
            "/api/custom/paper-execution/preview",
            json={"config": {"strategy_id": "readiness_demo"}},
        )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["snapshot"]["strategy_id"] == "readiness_demo"
    assert body["revision"]
    assert not list((data_dir / "paper").rglob("account.json"))
    assert not list((data_dir / "paper").rglob("order_*.json"))
    assert not list((data_dir / "paper").rglob("fills.jsonl"))
    assert not list((data_dir / "user_data" / "extensions" / "paper_execution").glob("*.json"))
    assert not execution_root.exists()


def test_strategy_engine_generates_shadow_signals_from_synthetic_context(tmp_path: Path):
    from datetime import date

    from app.strategy.engine import StrategyDataContext, StrategyEngine

    strategy_dir = tmp_path / "strategies"
    strategy_dir.mkdir()
    (strategy_dir / "shadow_demo.py").write_text(
        """import polars as pl
META = {"id": "shadow_demo", "name": "shadow demo", "asset_types": ["stock"], "timeframes": ["1d"], "limit": 10, "scoring": {}}
BASIC_FILTER = {"enabled": False}
ENTRY_SIGNALS = ["entry"]
EXIT_SIGNALS = ["exit"]
def filter(df, params):
    return pl.col("eligible")
""",
        encoding="utf-8",
    )
    engine = StrategyEngine(strategy_dirs=[strategy_dir])
    as_of = date(2026, 12, 18)
    frame = pl.DataFrame(
        {
            "symbol": ["000001.SZ", "000002.SZ", "000003.SZ"],
            "date": [as_of] * 3,
            "close": [10.0, 20.0, 30.0],
            "eligible": [True, False, True],
            "signal_entry": [True, True, False],
            "signal_exit": [False, True, True],
        }
    )

    result = engine.run(
        "shadow_demo",
        StrategyDataContext(asset_type="stock", timeframe="1d", as_of=as_of, current=frame),
    )

    assert [row["symbol"] for row in result.rows] == ["000001.SZ", "000003.SZ"]
    assert [hit["symbol"] for hit in result.entry_signal_hits] == ["000001.SZ"]
    assert [hit["symbol"] for hit in result.exit_signal_hits] == ["000002.SZ", "000003.SZ"]
    # 引擎给出信号结果，但没有 paper account、binding、order 或 fill 副作用。
    assert not (tmp_path / "paper").exists()
    assert not list(tmp_path.rglob("order_*.json"))
    assert not list(tmp_path.rglob("fills.jsonl"))
    assert not list(tmp_path.rglob("paper_execution"))


def test_shadow_signal_conversion_stays_conditional_and_handles_unresolved_next_open():
    """信号只能生成待核验意图，不得隐式变成撮合、收益或账户状态。"""
    from datetime import date

    module = _load_r805_shadow_signals()
    result = SimpleNamespace(
        as_of=date(2026, 12, 18),
        strategy_id="synthetic_shadow",
        rows=[
            {"symbol": "000001.SZ", "score": 2.5},
            {"symbol": "000002.SZ", "score": None},
        ],
        entry_signal_hits=[{"symbol": "000002.SZ", "signals": ["entry_confirmed"]}],
        exit_signal_hits=[{"symbol": "000003.SZ", "signals": ["exit_risk"]}],
    )

    observation = module.observation_from_result(result, next_open_session=None)

    assert observation["as_of"] == "2026-12-18"
    assert observation["ordered_candidates"] == [
        {"rank": 1, "symbol": "000001.SZ", "score": 2.5, "entry_reasons": []},
        {"rank": 2, "symbol": "000002.SZ", "score": None, "entry_reasons": ["entry_confirmed"]},
    ]
    assert observation["next_open_intents"] == [
        {
            "symbol": "000002.SZ",
            "side": "buy",
            "order_type": "next_open",
            "target_session": None,
            "reasons": ["entry_confirmed"],
            "quantity": None,
            "account_bound": False,
            "conditional": True,
            "preconditions_unchecked": ["not_already_held", "cash", "position_slots"],
        },
        {
            "symbol": "000003.SZ",
            "side": "sell",
            "order_type": "next_open",
            "target_session": None,
            "reasons": ["exit_risk"],
            "quantity": None,
            "account_bound": False,
            "conditional": True,
            "preconditions_unchecked": ["position_exists", "T_plus_1_sellable_quantity"],
        },
    ]
    assert observation["intent_status"] == "conditional_signal_only_pending_no_portfolio_state"
    assert "returns" not in observation
    assert "fills" not in observation
    assert "portfolio" not in observation


def test_frozen_research_strategy_cannot_be_bound_as_paper(tmp_path):
    import pytest

    from app.custom.paper_execution.snapshot import make_snapshot
    from app.strategy.engine import StrategyEngine

    engine = StrategyEngine([ROOT / "backend/app/strategy/research"])
    with pytest.raises(ValueError, match="研究模板"):
        make_snapshot(tmp_path, engine, {"strategy_id": "factor_rank_research"})
    assert not list(tmp_path.iterdir())
