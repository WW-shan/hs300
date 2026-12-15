import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r725_profit_cashflow_sync as r


def test_b4_is_binary_profit_and_cashflow_sync():
    module = r._base_module()
    assert module.FACTOR_ID == "b4_profit_cashflow_sync"
    assert module.CANDIDATE == "static13_cq_profit_cashflow_sync_high_w0p05"
    assert "同时同比改善" in module.FORMULA
    assert "高向 0.05" in module.FORMULA


def test_b4_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
