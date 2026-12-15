import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r730_holder_concentration_change as r


def test_d1_uses_second_through_tenth_holders_only():
    module = r._base_module()
    assert module.FACTOR_ID == "d1_holder_concentration_change"
    assert module.CANDIDATE == "static13_cq_holder_concentration_change_high_w0p05"
    assert "排名2至10名" in module.FORMULA
    assert "相邻完整季度" in module.FORMULA


def test_d1_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
