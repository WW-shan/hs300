import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r727_analyst_price_lag as r


def test_c3_combines_research_change_and_lagging_relative_price():
    module = r._base_module()
    assert module.FACTOR_ID == "c3_analyst_price_lag"
    assert module.CANDIDATE == "static13_cq_analyst_price_lag_high_w0p05"
    assert "券商覆盖" in module.FORMULA
    assert "相对行业20日收益" in module.FORMULA
    assert "等权均值" in module.FORMULA


def test_c3_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
