import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r733_holder_new_ownership as r

def test_r733_d4_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='d4_holder_new_ownership_share'
    assert m.CANDIDATE=='static13_cq_holder_new_ownership_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '新进入' in m.FORMULA and '合计持股' in m.FORMULA

def test_r733_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R732B'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R732B','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R733'
    assert '新进入' in p['question'] and '新进入' in p['hypothesis']
    assert '同行' not in p['question'] and '同行' not in p['hypothesis']
