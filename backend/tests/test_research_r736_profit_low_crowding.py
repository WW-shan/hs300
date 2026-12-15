import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r736_profit_low_crowding as r

def test_r736_f1_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='f1_profit_low_crowding'
    assert m.CANDIDATE=='static13_cq_profit_low_crowding_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '低成交拥挤' in m.FORMULA and '营业利润改善' in m.FORMULA

def test_r736_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R722'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R722','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R736'
    assert '低成交拥挤' in p['question'] and ('低成交拥挤' in p['hypothesis'] or '成交不拥挤' in p['hypothesis'])
    assert 'B1' not in p['question'] and '营业利润' not in p['question']
