import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r732_holder_retained_quantity as r


def test_d3_uses_retained_holder_quantity_change():
    module = r._base_module()
    assert module.FACTOR_ID == "d3_holder_retained_quantity"
    assert module.CANDIDATE == "static13_cq_holder_retained_quantity_high_w0p05"
    assert "留存股东" in module.FORMULA
    assert "持股数量" in module.FORMULA


def test_d3_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
