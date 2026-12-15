import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r741_industry_strength_stock_weakness as r
def test_r741_f6_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='f6_industry_strength_stock_weakness'; assert m.CANDIDATE=='static13_cq_industry_strength_stock_weakness_high_w0p05'; assert len(m.run_rows(m._module()))==24
 assert '行业相对领涨' in m.FORMULA and '个股相对弱势' in m.FORMULA
def test_r741_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R738A'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R738A','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R741'; assert '行业相对领涨' in p['question']; assert '盈利质量' not in p['question']
