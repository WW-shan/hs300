import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r742_combo_f5_f6 as r
def test_r742_combo_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='combo_f5_f6_profit_industry'; assert m.CANDIDATE=='static13_cq_combo_f5_f6_profit_industry_w0p10'; assert len(m.run_rows(m._module()))==24
 assert '组合暴露' in m.FORMULA or '等权' in m.FORMULA
def test_r742_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R740'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R740','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R742'; assert 'F5' in p['question'] and 'F6' in p['question']
