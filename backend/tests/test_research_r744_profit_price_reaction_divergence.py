import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r744_profit_price_reaction_divergence as r
def test_r744_e1_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='e1_profit_price_reaction_divergence'; assert m.CANDIDATE=='static13_cq_profit_price_reaction_divergence_high_w0p05'; assert len(m.run_rows(m._module()))==24
 assert '价格收益' in m.FORMULA and '营业利润改善' in m.FORMULA
def test_r744_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R736A'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R736A','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R744'; assert '价格反应' in p['question']; assert '成交拥挤' not in p['question']
