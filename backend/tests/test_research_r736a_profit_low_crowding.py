import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r736a_profit_low_crowding as r
def test_recovery_preserves_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='f1_profit_low_crowding'; assert len(m.run_rows(m._module()))==24
 assert '低成交拥挤' in m.FORMULA and '营业利润改善' in m.FORMULA
