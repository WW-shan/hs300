import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r717_industry_profit_breadth as r


def test_candidate_grid_has_one_control_and_one_a1_arm_over_twelve_paths():
    module = r._module()
    rows = r.run_rows(module)
    assert len(rows) == 24
    assert {row["variant"] for row in rows} == {module.CONTROL, r.CANDIDATE}
    assert module.engine.FACTOR_ID == r.FACTOR_ID
    assert module.engine.FACTOR_DIRECTION == "high"
    assert module.engine.SCORE_FIELD == r.CANDIDATE


def test_factor_definition_declares_common_deadline_and_peer_threshold():
    assert "共同披露期限" in r.FORMULA
    assert "剔除本股" in r.FORMULA
    source = Path(r.__file__).read_text(encoding="utf-8")
    assert "peers >= 5.0" in source
    assert "_effective\" ) <= pl.col(\"_common_deadline\")" not in source
