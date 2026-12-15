import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r738_profit_quality_industry_leadership as r

def test_r738_f3_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='f3_profit_quality_industry_leadership'
    assert m.CANDIDATE=='static13_cq_profit_quality_industry_leadership_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '行业领涨' in m.FORMULA and '盈利质量' in m.FORMULA

def test_r738_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R725'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R725','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R738'
    assert '行业领涨' in p['question'] and ('行业领涨' in p['hypothesis'] or '行业相对领涨' in p['hypothesis'])
    assert 'B4' not in p['question'] and '同步改善' in p['question']
