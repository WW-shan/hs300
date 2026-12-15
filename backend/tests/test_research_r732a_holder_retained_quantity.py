import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
import research_r732a_holder_retained_quantity as r


def test_r732a_preserves_d3_definition_and_budget():
    module = r._base_module()
    assert module.FACTOR_ID == "d3_holder_retained_quantity"
    assert module.CANDIDATE == "static13_cq_holder_retained_quantity_high_w0p05"
    assert len(module.run_rows(module._module())) == 24
    assert "留存股东" in module.FORMULA and "持股数量" in module.FORMULA


def test_r732a_uses_d3_specific_research_semantics(monkeypatch):
    captured = {}

    class FakeBase:
        RESEARCH_ID = "R732"

        @staticmethod
        def preregistration_payload(loaded, diagnostics):
            return {"research_id": "R732", "input_hashes": {}}

    def fake_module():
        captured["called"] = True
        return FakeBase()

    monkeypatch.setattr(r, "_base_module", fake_module)
    payload = r.preregistration_payload({}, {})
    assert captured["called"]
    assert payload["research_id"] == "R732A"
    assert "留存股东" in payload["question"]
    assert "留存股东" in payload["hypothesis"]
    assert "同行" not in payload["question"]
    assert "同行" not in payload["hypothesis"]
