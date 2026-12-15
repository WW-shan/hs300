import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r737_profit_short_drawdown as r

def test_r737_f2_definition_and_budget():
    m=r._base_module()
    assert m.FACTOR_ID=='f2_profit_short_drawdown'
    assert m.CANDIDATE=='static13_cq_profit_short_drawdown_high_w0p05'
    assert len(m.run_rows(m._module()))==24
    assert '短期价格回撤' in m.FORMULA and '营业利润改善' in m.FORMULA

def test_r737_research_semantics(monkeypatch):
    class FakeBase:
        RESEARCH_ID='R736A'
        @staticmethod
        def preregistration_payload(loaded, diagnostics): return {'research_id':'R736A','input_hashes':{}}
    monkeypatch.setattr(r,'_base_module',lambda:FakeBase())
    p=r.preregistration_payload({}, {})
    assert p['research_id']=='R737'
    assert '短期价格回撤' in p['question'] and '价格回撤' in p['hypothesis']
    assert '成交拥挤' not in p['question'] and 'F1' not in p['question']
