import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r722_profit_acceleration as r


def test_b1_uses_scaled_yoy_increment_and_previous_quarter_difference():
    module = r._base_module()
    assert module.FACTOR_ID == "b1_profit_acceleration"
    assert module.CANDIDATE == "static13_cq_profit_acceleration_high_w0p05"
    assert "上年同季正总资产" in module.FORMULA
    assert "再减上一季" in module.FORMULA


def test_b1_declares_twelve_paths_per_arm():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
