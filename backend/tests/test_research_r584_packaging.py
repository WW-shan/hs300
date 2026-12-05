from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts/research_r584_financial_turnover_portfolio.py"
EXPECTED_RUNNER_SHA256 = "fa1fe81d4a74e750ceef1a33f3e14cba02bc8d49e280d0ce18979c81e5f874ab"
EXPECTED_CSV_SHA256 = "7723ea32b383462419aa18dab56fafb7b492c20cd71786c976cfec635683e42e"


def _load_module():
    spec = importlib.util.spec_from_file_location("research_r584_packaging_test", RUNNER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_research_r584_packaging_binding() -> None:
    import hashlib
    import json

    module = _load_module()
    result = json.loads((ROOT / "data/factor_research/research/r584_financial_turnover_portfolio_result.json").read_text(encoding="utf-8"))
    csv_bytes = module._summary_csv(
        result["metrics"]["baseline_windows"],
        result["metrics"]["variants"],
    )
    assert hashlib.sha256(csv_bytes).hexdigest() == EXPECTED_CSV_SHA256
    assert csv_bytes.endswith(b"\n\n")
    csv_attachment = module._summary_csv(
        result["metrics"]["baseline_windows"],
        result["metrics"]["variants"],
    )
    assert csv_attachment == csv_bytes
    assert csv_bytes.splitlines()[1].startswith(b"stable7,train,2x,")


def test_contract_audit_accepts_r584_published_amendment() -> None:
    import importlib.util as _importlib

    spec = _importlib.spec_from_file_location(
        "audit_research_contract_r584_test",
        ROOT / "scripts/audit_research_contract.py",
    )
    assert spec is not None and spec.loader is not None
    module = _importlib.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    payload = module.audit_repository(ROOT)
    assert "published_amendment_runner_hash_mismatch:data/factor_research/research/r584_attempt_results_published_cleanup_failed.json" not in payload["errors"]
    assert payload["errors"] == []
    by_path = {row["path"]: row["status"] for row in payload["runners"]}
    assert by_path["scripts/research_r584_financial_turnover_portfolio.py"] == "published_amendment"
    assert by_path["scripts/research_r584a_packaging_amendment.py"] == "contract_valid"
