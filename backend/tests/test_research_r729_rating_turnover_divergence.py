import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r729_rating_turnover_divergence as r


def test_c4_uses_rating_change_score_and_turnover_change():
    module = r._base_module()
    assert module.FACTOR_ID == "c4_rating_turnover_divergence"
    assert module.CANDIDATE == "static13_cq_rating_turnover_divergence_high_w0p05"
    assert "评级变化均值" in module.FORMULA
    assert "成交额变化" in module.FORMULA
    assert "等权平均" in module.FORMULA


def test_c4_declares_twenty_four_paths():
    module = r._base_module()
    assert len(module.run_rows(module._module())) == 24
