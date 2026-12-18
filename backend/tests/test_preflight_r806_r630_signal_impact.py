from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/preflight_r806_r630_signal_impact.py"


def _module() -> Any:
    spec = importlib.util.spec_from_file_location("r806_r630_signal_impact_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _r630_payload(module: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    coverage = [
        {"symbol": f"{index:06d}.SZ", "selected": index < 283}
        for index in range(300)
    ]
    selected = sorted(row["symbol"] for row in coverage if row["selected"])
    excluded = [row for row in coverage if not row["selected"]]
    prereg = {
        "research_id": "R630",
        "input_hashes": {
            "fixed_pool_symbols": module.text_list_sha256(selected),
            "fixed_pool_coverage_table": module.canonical_sha256(coverage),
            "fixed_pool_exclusion_table": module.canonical_sha256(excluded),
        },
    }
    result = {
        "research_id": "R630",
        "preregistration_sha256": "frozen-prereg-hash",
        "metrics": {
            "universe": {
                "coverage_table": coverage,
                "selected_symbols": selected,
                "excluded": excluded,
                "selected_symbols_sha256": prereg["input_hashes"]["fixed_pool_symbols"],
                "coverage_table_sha256": prereg["input_hashes"]["fixed_pool_coverage_table"],
                "exclusion_table_sha256": prereg["input_hashes"]["fixed_pool_exclusion_table"],
            }
        },
    }
    return prereg, result


def test_r630_snapshot_reconstructs_frozen_300_and_283_axes() -> None:
    module = _module()
    prereg, result = _r630_payload(module)
    report = module.validate_r630_snapshot(prereg, result)
    assert report["current_member_count"] == 300
    assert report["selected_member_count"] == 283


def test_r630_snapshot_rejects_table_hash_drift() -> None:
    module = _module()
    prereg, result = _r630_payload(module)
    prereg["input_hashes"]["fixed_pool_symbols"] = "0" * 64
    with pytest.raises(ValueError, match="fixed_pool_symbols"):
        module.validate_r630_snapshot(prereg, result)


def test_legacy_filter_only_removes_market_cap_bounds() -> None:
    result = _module().legacy_filter(
        {"enabled": True, "market_cap_min": 1e9, "market_cap_max": 5e11, "turnover_min": 0.01}
    )
    assert result == {
        "enabled": True,
        "market_cap_min": None,
        "market_cap_max": None,
        "turnover_min": 0.01,
    }


def test_output_must_be_new_direct_tmp_file(tmp_path: Path) -> None:
    module = _module()
    with pytest.raises(ValueError, match="direct /tmp"):
        module.output_path(tmp_path / "out.json")
