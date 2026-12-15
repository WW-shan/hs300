import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r738a_profit_quality_industry_leadership as r
def test_recovery_preserves_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='f3_profit_quality_industry_leadership'; assert len(m.run_rows(m._module()))==24
 assert '行业领涨' in m.FORMULA and '盈利质量' in m.FORMULA
