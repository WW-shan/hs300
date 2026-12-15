import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r728_c_group_overlap as r


def test_c_group_overlap_declares_windows_and_targets():
    assert r.WINDOWS == ("train", "validation", "recent", "full")
    source = Path(r.__file__).read_text(encoding="utf-8")
    for token in ("c1", "c3", "_r657_rank_cash_quality_residual", "industry_mom_20d"):
        assert token in source


def test_c_group_overlap_uses_derived_standard_validation():
    from app.factor_research.standard_validation import check_standard_validation_constraints

    receipt = r.preregistration_payload()["parameters"]["standard_validation"]
    assert check_standard_validation_constraints(receipt, research_type="derived_analysis_only")["pass"]
