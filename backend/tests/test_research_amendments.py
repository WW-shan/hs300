from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RESEARCH = ROOT / "data" / "factor_research" / "research"


def _sidecar_ok(path: Path) -> bool:
    sidecar = path.with_name(path.name + ".sha256")
    return sidecar.is_file() and sidecar.read_text().split()[0] == hashlib.sha256(
        path.read_bytes()
    ).hexdigest()


def test_r572_r574_labels_have_immutable_amendment() -> None:
    path = RESEARCH / "r572_r574_label_amendment_2026-11-30.json"
    assert _sidecar_ok(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert {row["factor_id"] for row in payload["rows"]} == {
        "cf_r572_roa_ttm",
        "cf_r573_ep_latest",
        "cf_r574_operating_margin_ttm",
    }
    for row in payload["rows"]:
        result = ROOT / row["result"]
        candidate = ROOT / row["candidate_definition"]
        assert hashlib.sha256(result.read_bytes()).hexdigest() == row["result_sha256"]
        assert hashlib.sha256(candidate.read_bytes()).hexdigest() == row[
            "candidate_definition_sha256"
        ]
        candidate_label = json.loads(candidate.read_text())["label"]
        assert row["corrected_label"] == candidate_label
        assert row["rendered_label"] != row["corrected_label"]


def test_r526_metadata_amendment_matches_actual_bundle_files() -> None:
    path = RESEARCH / "r526_manifest_metadata_amendment_2026-11-30.json"
    assert _sidecar_ok(path)
    payload = json.loads(path.read_text(encoding="utf-8"))
    bundle = RESEARCH / "r526_unified_pit_bundle_window"
    files = payload["after"]["files"]
    assert payload["after"]["file_count"] == len(files) == 4
    assert payload["after"]["total_bytes"] == sum(
        (bundle / row["name"]).stat().st_size for row in files
    )
    assert payload["after"]["membership_rows"] == 424200
    assert payload["after"]["membership_sessions"] == 1414
    for row in files:
        assert row["hash_matches"] is True
        assert hashlib.sha256((bundle / row["name"]).read_bytes()).hexdigest() == row[
            "sha256"
        ]


def test_stable7_negative_result_and_event_parity_reports_are_bound() -> None:
    stable7 = RESEARCH / "stable7_minimum_5d_rerun_v4_result.json"
    assert _sidecar_ok(stable7)
    payload = json.loads(stable7.read_text(encoding="utf-8"))
    assert payload["conclusion"] == "rejected"
    assert payload["metrics"]["gate"]["selection_pass"] is False
    assert "raw_validation_ic_positive" in payload["metrics"]["gate"]["failed_checks"]
    assert payload["output_policy"]["active_version"] is None

    parity = RESEARCH / "alt_hs300_event_parity_correction_2026-11-30.json"
    assert _sidecar_ok(parity)
    report = json.loads(parity.read_text(encoding="utf-8"))
    assert report["before"]["pass"] is False
    assert report["after"]["pass"] is True
    assert set(report["field_disposition"].values()) == {"retained_and_recomputed"}

    full = RESEARCH / "alt_hs300_full_parity_rebuild_2026-11-30.json"
    assert _sidecar_ok(full)
    rebuilt = json.loads(full.read_text(encoding="utf-8"))
    assert rebuilt["full_p3_parity"]["status"] == "pass"
    assert rebuilt["full_p3_parity"]["variant_count"] == 25
    assert rebuilt["versioned_partition_count"] == 2155
    assert set(row["status"] for row in rebuilt["variants"]) == {"pass"}
