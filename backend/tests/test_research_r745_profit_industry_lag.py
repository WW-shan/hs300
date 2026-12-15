import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r745_profit_industry_lag as r
def test_r745_e4_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='e4_profit_industry_lag'; assert m.CANDIDATE=='static13_cq_profit_industry_lag_high_w0p05'; assert len(m.run_rows(m._module()))==24
 assert '营业利润改善' in m.FORMULA and '相对行业' in m.FORMULA
def test_r745_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R740'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R740','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R745'; assert '相对行业' in p['question']; assert '成交' not in p['question']
