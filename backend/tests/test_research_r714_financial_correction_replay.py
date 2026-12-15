import sys
from datetime import date
from pathlib import Path

import polars as pl

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r714_financial_correction_replay as r


def test_run_grid_contains_one_shared_control_and_four_candidate_sets():
    rows = r.formal_rows()
    assert len(rows) == 60
    assert len({(key, row["variant"], row["window"], row["cost"]) for key, row in rows}) == 60
    assert sum(key == "control" for key, _ in rows) == 12
    for candidate in r.CANDIDATES:
        assert sum(key == candidate for key, _ in rows) == 12
    assert {row["variant"] for key, row in rows if key == "control"} == {r.CONTROL}


def test_candidate_modules_share_control_and_keep_four_score_fields():
    modules = r.modules()
    assert {module.CONTROL for module in modules.values()} == {r.CONTROL}
    assert len({module.CANDIDATE for module in modules.values()}) == 4
    assert r.sha256(r.ROOT / "backend/app/backtest/fundamentals.py") == r.NEW_SHA256


def test_score_impact_reports_values_and_actual_top20_membership_changes():
    symbols = [f"S{i:02d}" for i in range(25)]
    dates = [date(2024, 9, 2)] * 25
    fields = [r.CONTROL, *[module.CANDIDATE for module in r.modules().values()]]
    old = pl.DataFrame({"date": dates, "symbol": symbols})
    new = old.clone()
    base = [float(100 - i) for i in range(25)]
    changed = base.copy()
    changed[19], changed[20] = changed[20], changed[19]
    for field in fields:
        old = old.with_columns(pl.Series(field, base))
        new = new.with_columns(pl.Series(field, changed))
    impact = r.score_impact(old, new)
    for field in fields:
        assert impact[field]["changed_rows"] == 2
        assert impact[field]["top20_threshold_membership_changes"] == 2
        assert impact[field]["top20_threshold_change_dates"] == 1


def test_combined_standard_validation_keeps_all_receipts_and_remains_valid():
    from app.factor_research.standard_validation import (
        check_standard_validation_constraints,
    )

    receipt = {
        "schema_version": 1,
        "suite_version": "v1",
        "gbm": {"status": "not_applicable", "required": False},
        "parameter_mc": {"status": "fixed_frozen", "reason": "fixed historical design"},
        "artifacts": [],
    }
    combined = r._combine_standard_validation({"a": receipt, "b": receipt})
    assert combined["candidate_receipts"].keys() == {"a", "b"}
    assert check_standard_validation_constraints(
        combined, research_type="diagnostic_simulation"
    )["pass"]
