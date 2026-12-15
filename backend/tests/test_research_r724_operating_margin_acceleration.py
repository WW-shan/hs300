import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r724_operating_margin_acceleration as r


def test_b3_uses_operating_margin_and_acceleration_formula():
    module = r._base_module()
    assert module.FACTOR_ID == "b3_operating_margin_acceleration"
    assert module.CANDIDATE == "static13_cq_operating_margin_acceleration_high_w0p05"
    assert "营业利润率" in module.FORMULA
    assert "再减上一季" in module.FORMULA


def test_b3_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
