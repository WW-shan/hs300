import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r731_holder_distribution_change as r


def test_d2_uses_full_top_ten_distribution():
    module = r._base_module()
    assert module.FACTOR_ID == "d2_holder_distribution_change"
    assert module.CANDIDATE == "static13_cq_holder_distribution_change_high_w0p05"
    assert "前十名" in module.FORMULA
    assert "相邻完整季度" in module.FORMULA


def test_d2_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
