from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_research_trials as audit  # noqa: E402


def test_r809_uses_the_price_excess_profile_without_mutating_original() -> None:
    file = ROOT / "data/factor_research/research/r809_strict_past_asset_turnover_result.json"
    payload = json.loads(file.read_bytes())
    runs = payload["metrics"]["runs"]
    rows = audit.trial_rows(runs)
    assert isinstance(runs, dict) and len(rows) == len(runs)
    full = {
        r["variant"]: r["profile"]["sharpe"]
        for r in rows
        if r["window"] == "full" and r["cost"] == "2x"
    }
    assert full == {
        "strict_past_r775_plus_asset_turnover_ttm_high_w0p05": 1.26562632,
        "strict_past_r775": 1.12839012,
    }
    assert all("profile" not in row for row in runs.values())
    assert audit.trial_rows(rows) == rows
    assert audit.trial_rows(None) == []


@pytest.mark.parametrize(
    "bad",
    [
        False,
        "",
        3,
        [None],
        {"label": 1},
        [{"profile": "bad"}],
        [{"profile": {"sharpe": float("nan")}}],
        [{"profile": {"sharpe": True}}],
    ],
)
def test_invalid_runs_do_not_silently_shrink_the_trial_family(bad) -> None:
    with pytest.raises((TypeError, ValueError), match="runs"):
        audit.trial_rows(bad)


@pytest.mark.parametrize(
    "change", [{"label": "bad"}, {"cost": "1x"}, {"profiles": {}}, {"profile": {"sharpe": 0}}]
)
def test_bad_mapping_keys_or_ambiguous_profiles_fail_closed(change) -> None:
    row = {
        "label": "v|full|2x",
        "variant": "v",
        "window": "full",
        "cost": "2x",
        "profiles": {"price_index_excess": {"sharpe": 1.0}},
    }
    with pytest.raises((TypeError, ValueError), match="runs"):
        audit.trial_rows({row["label"]: {**row, **change}})


def test_audit_preserves_frozen_family_and_keeps_new_rows_separate() -> None:
    report = audit.audit()
    assert report["r791"] == "process_invalidation"
    frozen = report["r792_post_hoc"]
    assert frozen["ledger_sequence"] == 483
    assert frozen["trial_registry_records"] == 159
    assert frozen["distinct_factor_ids"] == 79
    assert frozen["distinct_candidate_variants"] == 305
    assert frozen["trial_family_size"] == 82
    assert (
        frozen["trial_family_sha256"]
        == "f2e46a3e789e7feca57a50a0ab8a91124bed5fdc79768b86bacd3e63fc07ac82"
    )
    assert report["current"]["trial_family_size"] > 82
    assert math.isfinite(report["current"]["sigma_daily_sharpe"])


def test_prefix_hash_checks_the_record_boundary_and_raw_bytes(tmp_path: Path) -> None:
    records = tmp_path / "test.jsonl"
    records.write_bytes(b"{}\n{}\n")
    assert audit.prefix_sha256([records], 1) != audit.prefix_sha256([records], 2)
    with pytest.raises(ValueError, match="prefix"):
        audit.prefix_sha256([records], 3)


def test_missing_new_result_cannot_silently_shrink_the_current_family(tmp_path: Path) -> None:
    name = "factor_research/research/r809_strict_past_asset_turnover_result.json"
    bindings = {name: {"0" * 64}, "some/frozen_note.md": {"1" * 64}}
    with pytest.raises(ValueError, match=r"missing.*r809"):
        audit._result_paths(tmp_path, bindings)
    target = tmp_path / name
    target.parent.mkdir(parents=True)
    target.touch()
    assert audit._result_paths(tmp_path, bindings) == [target]
