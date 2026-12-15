import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r740_profit_activity_expansion as r
def test_r740_f5_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='f5_profit_activity_expansion'; assert m.CANDIDATE=='static13_cq_profit_activity_expansion_high_w0p05'; assert len(m.run_rows(m._module()))==24
 assert '成交额扩张' in m.FORMULA and '营业利润改善' in m.FORMULA
def test_r740_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R736A'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R736A','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R740'; assert '成交额扩张' in p['question']; assert '低成交拥挤' not in p['question']
