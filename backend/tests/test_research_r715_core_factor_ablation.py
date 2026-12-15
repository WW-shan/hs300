import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r715_core_factor_ablation as r


def test_variant_grid_has_baseline_thirteen_drops_and_three_cash_checks():
    specs = r._variant_specs()
    assert len(specs) == 17
    assert sum(row["kind"] == "drop_core" for row in specs) == 13
    assert sum(row["kind"] == "cash_component" for row in specs) == 2
    assert next(row for row in specs if row["kind"] == "baseline")["field"] == r.BASELINE_FIELD


def test_run_grid_has_twelve_paths_for_each_variant():
    rows = r.run_rows()
    assert len(rows) == 204
    assert len({(row["variant"], row["window"], row["cost"]) for row in rows}) == 204
    for spec in r._variant_specs():
        selected = [row for row in rows if row["variant"] == spec["variant"]]
        assert len(selected) == 12
        assert {row["cost"] for row in selected} == {"2x", "3x", "5x"}


def test_fixed_design_receipt_passes_standard_validation():
    from app.factor_research.standard_validation import check_standard_validation_constraints

    assert check_standard_validation_constraints(
        r.standard_validation(), research_type="diagnostic_simulation"
    )["pass"]
