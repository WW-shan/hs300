from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import research_r665a_credit_state_screen as runner  # noqa: E402


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_recovery_preserves_frozen_statistics_and_binds_failed_attempt() -> None:
    lineage = runner._recovery_lineage()
    payload = runner._preregistration_payload()
    assert lineage["predecessor_research_id"] == "R665"
    assert lineage["result_published"] is False
    assert lineage["conditional_statistics_computed_by_predecessor"] is False
    assert lineage["new_formal_runs"] == 0
    assert payload["parameters"]["bound_research_helpers"][runner.base.STATS_RUNNER][
        "sha256"
    ] == runner.base.sha256(ROOT / runner.base.STATS_RUNNER)
    assert payload["parameters"]["state"] == runner.base.scientific_design()["state"]
    assert payload["parameters"]["labels"] == runner.base.scientific_design()["labels"]
    assert payload["parameters"]["controls"] == runner.base.scientific_design()["controls"]
    assert payload["parameters"]["selection"] == runner.base.scientific_design()["selection"]
    assert payload["output_policy"]["active_version"] is None


@pytest.mark.skipif(
    not (ROOT / "data/backtest_runs/24ac4ccc15.json").is_file(),
    reason="requires local frozen R659A manifest absent from CI",
)
def test_recovery_fingerprint_only_binds_metadata_not_new_research_outputs() -> None:
    payload = runner._preregistration_payload()
    assert payload["parameters"]["new_formal_runs"] == 0
    assert payload["parameters"]["followup"]["unsupported"].startswith("retain_negative_knowledge")
    assert payload["parameters"]["source"]["expected_curve_sha256"] == (
        runner.base.EXPECTED_CURVE_SHA256
    )
