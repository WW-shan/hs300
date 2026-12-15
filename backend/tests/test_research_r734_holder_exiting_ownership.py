import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r734_holder_exiting_ownership as r

def test_r734_d5_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='d5_holder_exiting_ownership_share'
    assert m.CANDIDATE=='static13_cq_holder_exiting_ownership_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '退出' in m.FORMULA and '上季' in m.FORMULA

def test_r734_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R733'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R733','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R734'
    assert '退出' in p['question'] and '退出' in p['hypothesis']
    assert '同行' not in p['question'] and '同行' not in p['hypothesis']
