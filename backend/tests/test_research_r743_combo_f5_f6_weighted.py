import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r743_combo_f5_f6_weighted as r
def test_r743_weighted_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='combo_f5_f6_weighted_profit_industry'; assert m.CANDIDATE=='static13_cq_combo_f5_f6_weighted_profit_industry_w0p10'; assert len(m.run_rows(m._module()))==24
 assert '3:1' in m.FORMULA or '训练期增量' in m.FORMULA
def test_r743_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R742'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R742','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R743'; assert '训练期增量' in p['question']
