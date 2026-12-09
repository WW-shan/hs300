from __future__ import annotations

import importlib.util
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUNNER = ROOT / "scripts" / "research_r656a_state_conditioned_attribution.py"


def _runner():
    spec = importlib.util.spec_from_file_location(
        "research_r656a_state_conditioned_attribution", RUNNER
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_collects_exactly_thirty_six_r655g_orphan_manifests() -> None:
    module = _runner()
    rows = module.collect_orphan_manifests(ROOT)
    assert len(rows) == 36
    assert Counter(row["variant"] for row in rows) == {
        "liq_breadth_low": 12,
        "merton_qvix_high": 12,
        "liq_merton_combo": 12,
    }
    assert Counter(row["window"] for row in rows) == {
        "f1": 3, "f2": 3, "f3": 3, "full": 9,
        "train": 6, "validation": 6, "recent": 6,
    }
    assert Counter(row["cost"] for row in rows) == {"2x": 21, "3x": 12, "5x": 3}
    assert len({row["run_id"] for row in rows}) == 36
    assert all(row["formal_evidence_ok"] for row in rows)


def test_attribution_never_promotes_state_variants() -> None:
    module = _runner()
    payload = module.build_attribution(ROOT)
    assert payload["research_type"] == "derived_analysis_only"
    assert payload["source_result_count"] == 36
    assert payload["selection"]["selected_variant"] == "base_ref"
    assert payload["selection"]["reselect_performed"] is False
    assert payload["conclusion"] == "state_conditioned_variants_fail_to_improve_base"
    assert payload["factor_promotion"]["promoted"] is False
    assert payload["factor_promotion"]["deleted"] is False
