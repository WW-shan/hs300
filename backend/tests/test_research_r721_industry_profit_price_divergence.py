import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r721_industry_profit_price_divergence as r


def test_a6_combines_a1_and_industry_price_rank():
    module = r._base_module()
    assert module.FACTOR_ID == "a6_industry_profit_price_divergence"
    assert module.CANDIDATE == "static13_cq_industry_profit_price_divergence_high_w0p05"
    assert "行业20日价格动量" in module.FORMULA
    assert "高向 0.05" in module.FORMULA


def test_a6_declares_24_paths_without_parameter_grid():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
