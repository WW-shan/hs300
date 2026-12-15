import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r747_combo_r711_f5 as r
def test_r747_definition_and_budget():
 m=r._base_module(); assert m.FACTOR_ID=='combo_r711_f5_profit_holder'; assert m.CANDIDATE=='static13_cq_combo_r711_f5_w0p15'; assert len(m.run_rows(m._module()))==24; assert '风险互补' in m.FORMULA
def test_r747_semantics(monkeypatch):
 class FakeBase:
  RESEARCH_ID='R742'
  @staticmethod
  def preregistration_payload(loaded, diagnostics): return {'research_id':'R742','input_hashes':{}}
 monkeypatch.setattr(r,'_base_module',lambda:FakeBase()); p=r.preregistration_payload({},{}); assert p['research_id']=='R747'; assert '风险互补' in p['question']
