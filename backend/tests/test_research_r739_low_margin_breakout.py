import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r739_low_margin_breakout as r

def test_r739_f4_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='f4_low_margin_breakout'
    assert m.CANDIDATE=='static13_cq_low_margin_breakout_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '融资买入拥挤' in m.FORMULA and '价格突破' in m.FORMULA

def test_r739_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R737'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R737','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R739'
    assert '低融资拥挤' in p['question'] and '价格突破' in p['question']
    assert '短期回撤' not in p['question'] and 'F2' not in p['question']
