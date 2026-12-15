import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r723_cashflow_acceleration as r


def test_b2_uses_cash_flow_and_same_scaled_acceleration_formula():
    module = r._base_module()
    assert module.FACTOR_ID == "b2_cashflow_acceleration"
    assert module.CANDIDATE == "static13_cq_cashflow_acceleration_high_w0p05"
    assert "经营现金流" in module.FORMULA
    assert "上年同季正总资产" in module.FORMULA
    assert "再减上一季" in module.FORMULA


def test_b2_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
