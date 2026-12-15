import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r735_holder_stability_concentration as r

def test_r735_d6_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='d6_holder_stability_concentration'
    assert m.CANDIDATE=='static13_cq_holder_stability_concentration_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '留存' in m.FORMULA and '集中度' in m.FORMULA

def test_r735_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R734'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R734','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R735'
    assert '留存' in p['question'] and '集中度' in p['question']
    assert '同行' not in p['question'] and '同行' not in p['hypothesis']
