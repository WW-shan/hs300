import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r726_analyst_margin_divergence as r


def test_c1_combines_analyst_change_and_margin_buy_rank():
    module = r._base_module()
    assert module.FACTOR_ID == "c1_analyst_margin_divergence"
    assert module.CANDIDATE == "static13_cq_analyst_margin_divergence_high_w0p05"
    assert "券商覆盖" in module.FORMULA
    assert "融资买盘" in module.FORMULA
    assert "等权均值" in module.FORMULA


def test_c1_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
