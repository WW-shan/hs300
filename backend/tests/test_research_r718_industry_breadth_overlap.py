import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r718_industry_breadth_overlap as r


def test_overlap_declares_all_windows_and_targets():
    assert r.WINDOWS == ("train", "validation", "recent", "full")
    source = Path(r.__file__).read_text(encoding="utf-8")
    for token in (
        "_r657_rank_cash_quality_residual",
        "industry_mom_20d",
        "industry_mom_60d",
        "industry_rps_20d",
        "top20_overlap",
    ):
        assert token in source


def test_derived_receipt_is_valid_without_new_backtests():
    from app.factor_research.standard_validation import check_standard_validation_constraints

    receipt = r.preregistration_payload()["parameters"]["standard_validation"]
    assert check_standard_validation_constraints(
        receipt, research_type="derived_analysis_only"
    )["pass"]
