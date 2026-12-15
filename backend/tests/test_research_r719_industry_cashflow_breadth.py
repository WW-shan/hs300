import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r719_industry_cashflow_breadth as r


def test_a4_uses_operating_cash_flow_and_r714_control():
    module = r._load_base()
    assert module.FACTOR_ID == "a4_industry_cashflow_breadth"
    assert module.CANDIDATE == "static13_cq_industry_cashflow_breadth_high_w0p05"
    assert "经营现金流" in module.FORMULA
    assert "剔除本股" in module.FORMULA


def test_run_grid_has_twenty_four_unique_paths():
    module = r._load_base()
    module.quarterly_flags = r.cash_quarterly_flags
    rows = module.run_rows(module._module())
    assert len(rows) == 24
    assert len({(row["variant"], row["window"], row["cost"]) for row in rows}) == 24
