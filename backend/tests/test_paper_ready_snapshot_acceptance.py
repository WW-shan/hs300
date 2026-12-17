"""独立验收：HS300 流动性锚定 paper 配置与快照入口。

覆盖 paper 快照可接受候选 config 的独立审查：CandidateStore 配置契约、
StrategyEngine 加载、make_snapshot/ExecutionService preview、paper 入口对
research_only 的拒绝对照、T+1/费用与绑定状态字段一致性。全程只使用仓库内
已跟踪文件和 pytest tmp_path，不创建账户、订单、服务或网络连接。
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
import json
import re
import shutil
from copy import deepcopy
from datetime import date
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
STRATEGY_ID = "paper_ready_hs300_liquidity_anchor_v1"
STRATEGY_PATH = ROOT / "data" / "strategies" / "paper_ready" / f"{STRATEGY_ID}.py"
CONFIG_PATH = (
    ROOT
    / "data"
    / "factor_research"
    / "research"
    / f"{STRATEGY_ID}_config.json"
)
SIDECAR_PATH = CONFIG_PATH.with_name(CONFIG_PATH.name + ".sha256")
MEMBERS_PATH = ROOT / "data" / "hs300" / "current_members.json"
SYMBOL_RE = re.compile(r"^\d{6}\.(?:SZ|SH|BJ)$")


def _load_config() -> dict[str, Any]:
    return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))


def _load_strategy_module() -> Any:
    spec = importlib.util.spec_from_file_location("paper_ready_acceptance_module", STRATEGY_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _copy_strategy_data_dir(tmp_path: Path, *, research_only: bool | None = None):
    data_dir = tmp_path / "data"
    target = data_dir / "strategies" / "ai" / STRATEGY_PATH.name
    target.parent.mkdir(parents=True, exist_ok=True)
    if research_only is None:
        shutil.copyfile(STRATEGY_PATH, target)
    else:
        source = STRATEGY_PATH.read_text(encoding="utf-8")
        assert '"research_only": False' in source
        target.write_text(
            source.replace('"research_only": False', f'"research_only": {research_only}', 1),
            encoding="utf-8",
        )
    return data_dir, target


def test_config_matches_candidate_contract_and_sidecar(tmp_path: Path) -> None:
    raw = CONFIG_PATH.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    assert SIDECAR_PATH.read_text(encoding="ascii") == f"{digest}  {CONFIG_PATH.name}\n"

    config = json.loads(raw)
    assert config["strategy_id"] == STRATEGY_ID
    assert config["matching"] == config["entry_fill"] == config["exit_fill"] == "open_t+1"
    assert config["asset_type"] == "stock"
    assert config["mode"] == "position"
    assert config["position_sizing"] == "equal"
    assert config.get("position_policy") is None
    assert config["holding_days"] == 60
    assert config["max_positions"] == 10
    assert config["max_exposure_pct"] == 1.0
    assert config["initial_capital"] == 1_000_000.0
    # 2x 研究成本档：与 scripts/research_factor_set_portfolio.py COST_SCENARIOS 一致。
    assert config["fees_pct"] == config["commission_pct"] == 0.0004
    assert config["stamp_tax_pct"] == 0.0005
    assert config["slippage_bps"] == 10.0
    assert config["minute_fill"] is False
    assert config["params"] == {}
    assert config["overrides"] == {}
    # 禁止研究模板或自定义仓位字段混入候选配置。
    assert "research_only" not in config
    assert "position_policy_params" not in config
    assert "position_policy" not in config

    symbols = config["symbols"]
    module = _load_strategy_module()
    assert symbols
    assert len(symbols) == len(set(symbols)) == len(module.MEMBERS) == 300
    assert set(symbols) == set(module.MEMBERS)
    assert all(isinstance(symbol, str) and SYMBOL_RE.match(symbol) for symbol in symbols)
    start = date.fromisoformat(config["start"])
    end = date.fromisoformat(config["end"])
    assert start <= end
    if MEMBERS_PATH.is_file():
        payload = json.loads(MEMBERS_PATH.read_bytes())
        assert symbols == [member["symbol"] for member in payload["members"]]
        assert hashlib.sha256(MEMBERS_PATH.read_bytes()).hexdigest() == (
            module.MEMBERSHIP_SNAPSHOT_SHA256
        )

    from app.backtest.candidates import CandidateStore

    candidate = CandidateStore(tmp_path).create(
        kind="strategy",
        name="HS300流动性锚定模拟盘执行基准",
        source_id=CONFIG_PATH.name,
        config=config,
        metrics={},
        data_as_of=None,
    )
    assert candidate["kind"] == "strategy"
    assert candidate["config"] == config
    assert candidate["status"] == "pending"
    assert (tmp_path / "user_data" / "research_candidates.json").is_file()


def test_engine_loads_strategy_with_paper_metadata() -> None:
    from app.strategy.engine import StrategyEngine

    engine = StrategyEngine(strategy_dirs=[STRATEGY_PATH.parent])
    assert engine.has(STRATEGY_ID)
    assert not [
        item for item in engine.load_errors() if Path(item["file"]).name == STRATEGY_PATH.name
    ]
    strategy = engine.get(STRATEGY_ID)
    assert strategy.meta["research_only"] is False
    assert strategy.meta["asset_types"] == ["stock"]
    assert strategy.meta["timeframes"] == ["1d"]
    assert strategy.execution_backend == "python_history_legacy"
    assert strategy.entry_signals == [] and strategy.exit_signals == []
    assert strategy.stop_loss == -0.12
    assert strategy.max_hold_days == 60
    assert strategy.lookback_days == 20
    default_ids = {item["id"] for item in engine.list_strategies()}
    research_ids = {item["id"] for item in engine.list_strategies(include_research=True)}
    assert STRATEGY_ID in default_ids and STRATEGY_ID in research_ids


def test_make_snapshot_preview_matches_config_and_is_reproducible() -> None:
    from app.custom.paper_execution.snapshot import (
        DIFFERENCES,
        check_revision,
        definition_revision,
        digest,
        make_snapshot,
    )
    from app.strategy.engine import StrategyEngine

    config = _load_config()
    engine = StrategyEngine(strategy_dirs=[STRATEGY_PATH.parent])
    source = {"config": config, "label": CONFIG_PATH.name}
    preview = make_snapshot(ROOT / "data", engine, source)
    snapshot = preview["snapshot"]

    assert snapshot["strategy_id"] == STRATEGY_ID
    assert snapshot["symbols"] == config["symbols"]
    assert snapshot["params"] == {}
    assert snapshot["asset_type"] == "stock"
    assert snapshot["timeframe"] == "1d"
    assert snapshot["entry_fill"] == snapshot["exit_fill"] == "open_t+1"
    assert snapshot["source"] == CONFIG_PATH.name
    assert snapshot["fees"] == {
        "commission_pct": config["commission_pct"],
        "stamp_tax_pct": config["stamp_tax_pct"],
        "slippage_bps": config["slippage_bps"],
    }
    assert snapshot["max_positions"] == config["max_positions"] == 10
    assert snapshot["max_exposure_pct"] == config["max_exposure_pct"] == 1.0
    assert snapshot["initial_capital"] == config["initial_capital"] == 1_000_000.0
    assert snapshot["position_sizing"] == config["position_sizing"] == "equal"

    overrides = snapshot["overrides"]
    assert overrides["entry_signals"] == [] and overrides["exit_signals"] == []
    assert overrides["stop_loss"] == -0.12
    assert overrides["max_hold_days"] == config["holding_days"] == 60
    assert overrides["params"] == {}
    assert overrides["scoring"] == {"amount": 1.0}
    assert overrides["score_min"] is None and overrides["score_max"] is None

    rel = f"strategies/paper_ready/{STRATEGY_PATH.name}"
    assert rel in snapshot["dependencies"]
    assert snapshot["dependencies"][rel] == hashlib.sha256(STRATEGY_PATH.read_bytes()).hexdigest()
    assert not any(
        key.startswith("user_data/strategy_overrides/") for key in snapshot["dependencies"]
    )
    assert len(snapshot["definition_revision"]) == 64
    assert preview["revision"] == digest(snapshot)
    assert preview["differences"] == DIFFERENCES
    assert snapshot["definition_revision"] == definition_revision(engine.get(STRATEGY_ID))
    check_revision(ROOT / "data", engine, snapshot)

    assert make_snapshot(ROOT / "data", engine, source) == preview
    fresh_engine = StrategyEngine(strategy_dirs=[STRATEGY_PATH.parent])
    assert make_snapshot(ROOT / "data", fresh_engine, source) == preview

    altered = deepcopy(source)
    altered["config"]["max_positions"] = 9
    changed = make_snapshot(ROOT / "data", engine, altered)
    assert changed["revision"] != preview["revision"]
    assert changed["snapshot"]["max_positions"] == 9


def test_preview_entry_points_accept_config_and_candidate(tmp_path: Path) -> None:
    from app.backtest.candidates import CandidateStore
    from app.custom.paper_execution.routes import Source
    from app.custom.paper_execution.service import ExecutionService
    from app.custom.paper_execution.snapshot import make_snapshot
    from app.strategy.engine import StrategyEngine

    data_dir, strategy_file = _copy_strategy_data_dir(tmp_path)
    engine = StrategyEngine(strategy_dirs=[strategy_file.parent])
    config = _load_config()
    service = ExecutionService(data_dir, engine, screener=None, quotes=None)

    config_source = Source(config=config).model_dump(exclude_none=True)
    assert config_source == {"config": config}
    via_config = service.preview(config_source)
    assert via_config == make_snapshot(data_dir, engine, config_source)
    assert via_config["snapshot"]["strategy_id"] == STRATEGY_ID

    candidate = CandidateStore(data_dir).create(
        kind="strategy",
        name="HS300流动性锚定模拟盘执行基准",
        source_id=CONFIG_PATH.name,
        config=config,
        metrics={},
        data_as_of=None,
    )
    candidate_source = Source(candidate_id=candidate["id"]).model_dump(exclude_none=True)
    assert candidate_source == {"candidate_id": candidate["id"]}
    via_candidate = service.preview(candidate_source)
    assert via_candidate["snapshot"]["strategy_id"] == STRATEGY_ID
    assert via_candidate["snapshot"]["source"] == candidate["name"]
    assert via_candidate["snapshot"]["fees"] == via_config["snapshot"]["fees"]
    assert via_candidate["snapshot"]["entry_fill"] == "open_t+1"
    assert via_candidate["snapshot"]["dependencies"] == via_config["snapshot"]["dependencies"]
    assert via_candidate["revision"] != via_config["revision"]

    # 预览只读冻结快照，不得落地任何模拟账户或委托。
    assert not list((data_dir / "paper").rglob("account.json"))
    assert not list((data_dir / "paper").rglob("order_*.json"))
    assert not list((data_dir / "paper").rglob("fills.jsonl"))


def test_paper_entry_rejects_research_only_control(tmp_path: Path) -> None:
    from app.custom.paper_execution.service import ExecutionService
    from app.custom.paper_execution.snapshot import make_snapshot
    from app.strategy.engine import StrategyEngine

    data_dir, strategy_file = _copy_strategy_data_dir(tmp_path, research_only=True)
    engine = StrategyEngine(strategy_dirs=[strategy_file.parent])
    config = _load_config()

    default_ids = {item["id"] for item in engine.list_strategies()}
    research_ids = {item["id"] for item in engine.list_strategies(include_research=True)}
    assert STRATEGY_ID not in default_ids
    assert STRATEGY_ID in research_ids

    with pytest.raises(ValueError, match="研究模板"):
        make_snapshot(data_dir, engine, {"config": config})
    service = ExecutionService(data_dir, engine, screener=None, quotes=None)
    with pytest.raises(ValueError, match="研究模板"):
        service.preview({"config": config})


@pytest.mark.parametrize(
    ("mutation", "expected"),
    [
        ({"entry_fill": "close_t"}, "次日开盘"),
        ({"exit_fill": "open_t"}, "次日开盘"),
        ({"mode": "full"}, "独立全样本"),
        ({"minute_fill": True}, "分钟成交"),
        ({"asset_type": "etf"}, "A 股日线"),
        ({"position_sizing": "policy"}, "自定义仓位"),
        ({"position_policy": "custom"}, "自定义仓位"),
        ({"max_positions": 0}, "最大持仓数"),
        ({"max_positions": 51}, "最大持仓数"),
        ({"max_exposure_pct": 1.01}, "最大敞口"),
        ({"initial_capital": 0}, "初始资金"),
        ({"commission_pct": 0.02}, "commission_pct"),
        ({"stamp_tax_pct": 0.06}, "stamp_tax_pct"),
        ({"slippage_bps": 201}, "slippage_bps"),
        ({"params": {"unknown": 1}}, "未知策略参数"),
        ({"research_only": True}, "不支持的回测配置字段"),
    ],
)
def test_snapshot_boundaries_reject_unsupported_config(tmp_path: Path, mutation, expected) -> None:
    from app.custom.paper_execution.snapshot import make_snapshot
    from app.strategy.engine import StrategyEngine

    data_dir, strategy_file = _copy_strategy_data_dir(tmp_path)
    engine = StrategyEngine(strategy_dirs=[strategy_file.parent])
    config = _load_config()
    config.update(mutation)
    with pytest.raises(ValueError, match=expected):
        make_snapshot(data_dir, engine, {"config": config})


def test_boundary_fees_and_sizing_stay_acceptable(tmp_path: Path) -> None:
    from app.custom.paper_execution.snapshot import make_snapshot
    from app.strategy.engine import StrategyEngine

    data_dir, strategy_file = _copy_strategy_data_dir(tmp_path)
    engine = StrategyEngine(strategy_dirs=[strategy_file.parent])
    config = _load_config()
    config.update(
        {
            "max_positions": 50,
            "max_exposure_pct": 1.0,
            "initial_capital": 1.0,
            "commission_pct": 0.01,
            "stamp_tax_pct": 0.05,
            "slippage_bps": 200.0,
        }
    )
    snapshot = make_snapshot(data_dir, engine, {"config": config})["snapshot"]
    assert snapshot["max_positions"] == 50
    assert snapshot["initial_capital"] == 1.0
    assert snapshot["fees"] == {
        "commission_pct": 0.01,
        "stamp_tax_pct": 0.05,
        "slippage_bps": 200.0,
    }


def test_t1_fees_and_binding_journal_fields_are_consistent(tmp_path: Path) -> None:
    from app.custom.paper_execution.service import ExecutionService
    from app.custom.paper_execution.snapshot import DIFFERENCES
    from app.strategy.engine import StrategyEngine

    data_dir, strategy_file = _copy_strategy_data_dir(tmp_path)
    engine = StrategyEngine(strategy_dirs=[strategy_file.parent])
    service = ExecutionService(data_dir, engine, screener=None, quotes=None)
    config = _load_config()
    preview = service.preview({"config": config})
    snapshot = preview["snapshot"]

    # T+1：确认日成交冻结为次日开盘，绑定服务买入/卖出意向默认下一交易日开盘。
    assert config["matching"] == config["entry_fill"] == config["exit_fill"] == "open_t+1"
    assert snapshot["entry_fill"] == snapshot["exit_fill"] == "open_t+1"
    submit_order_type = inspect.signature(ExecutionService._submit).parameters["order_type"].default
    assert submit_order_type == "next_open"

    # 费用：快照三参数与 paper 账户设置字段、绑定服务写入字段一致。
    assert set(snapshot["fees"]) == {"commission_pct", "stamp_tax_pct", "slippage_bps"}
    assert snapshot["fees"] == {
        "commission_pct": config["commission_pct"],
        "stamp_tax_pct": config["stamp_tax_pct"],
        "slippage_bps": config["slippage_bps"],
    }

    # 绑定状态（journal）可承载冻结快照与修订；篡改后 fail-closed。
    journal_dir = data_dir / "user_data" / "extensions" / "paper_execution"
    journal_dir.mkdir(parents=True, exist_ok=True)
    state = {
        "version": 1,
        "account": "acceptance",
        "snapshot": snapshot,
        "revision": preview["revision"],
        "enabled": False,
        "status": "paused",
        "message": "验收状态记录，不创建账户或订单",
    }
    journal_path = journal_dir / "acceptance.json"
    journal_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    loaded = service.get("acceptance")
    assert loaded is not None
    assert loaded["snapshot"] == snapshot
    assert loaded["revision"] == preview["revision"]
    assert loaded["enabled"] is False
    assert loaded["status"] == "paused"
    assert loaded["events"] == [] and loaded["risk"] == {} and loaded["exits"] == {}
    assert loaded["differences"] == DIFFERENCES

    tampered = deepcopy(state)
    tampered["snapshot"]["fees"]["commission_pct"] = 0.0
    journal_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
    with pytest.raises(ValueError, match="快照校验失败"):
        service.get("acceptance")
