import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r728a_c_group_overlap as r


def test_r728a_declares_c_group_overlap():
    assert r.WINDOWS == ("train", "validation", "recent", "full")
    source = Path(r.__file__).read_text(encoding="utf-8")
    assert "static13_cq_analyst_margin_divergence_high_w0p05" in source
    assert "static13_cq_analyst_price_lag_high_w0p05" in source
