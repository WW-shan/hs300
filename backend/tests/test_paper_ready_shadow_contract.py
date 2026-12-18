from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "data/factor_research/research/paper_ready_hs300_liquidity_anchor_v1_config.json"
STRATEGY = ROOT / "data/strategies/paper_ready/paper_ready_hs300_liquidity_anchor_v1.py"


def test_paper_ready_anchor_is_offline_execution_contract_only() -> None:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    assert config["strategy_id"] == "paper_ready_hs300_liquidity_anchor_v1"
    assert config["start"] == "2026-12-07"
    assert config["end"] == "2026-12-18"
    assert config["matching"] == "open_t+1"
    assert config["max_positions"] == 10
    source = STRATEGY.read_text(encoding="utf-8")
    assert "not an alpha research conclusion" in source
    assert "network or filesystem I/O" in source
    assert "active_version" not in config or config["active_version"] is None
