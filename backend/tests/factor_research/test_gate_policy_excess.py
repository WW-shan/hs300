"""Tests for the relative-return (excess) research gate policy."""
from __future__ import annotations

import math

import pytest

from app.research.gate_policy_excess import (
    POLICY,
    POLICY_VERSION,
    TARGET_TYPE,
    evaluate_gate_policy_excess,
    policy_document,
    policy_sha256,
)


def _candidate(**metric_overrides: float) -> dict:
    metrics: dict[str, float] = {
        "excess_hs300_annual": 0.09,
        "excess_hs300_recent": 0.04,
        "excess_sharpe": 0.45,
        "downside_capture": 0.85,
        "upside_capture": 1.15,
    }
    metrics.update(metric_overrides)
    return {"id": "fixture", "relative_metrics": metrics}


def test_policy_document_is_versioned_excess_policy() -> None:
    document = policy_document()

    assert document["version"] == 1
    assert document["policy_id"] == POLICY_VERSION == "excess-v1"
    assert document["target_type"] == TARGET_TYPE == "excess"
    assert document["benchmarks"] == {
        "primary": "hs300_index",
        "secondary": "hs300_equal_weight",
    }
    thresholds = document["thresholds"]
    assert thresholds["excess_hs300_annual_min"] == 0.08
    assert thresholds["excess_hs300_recent_strictly_positive"] is True
    assert thresholds["excess_sharpe_min"] == 0.4
    assert thresholds["downside_capture_max"] == 1.0
    assert thresholds["upside_capture_min"] == 1.0


def test_policy_document_is_a_deep_copy() -> None:
    first = policy_document()
    first["thresholds"]["excess_sharpe_min"] = 99.0

    assert policy_document()["thresholds"]["excess_sharpe_min"] == 0.4
    assert POLICY["thresholds"]["excess_sharpe_min"] == 0.4


def test_policy_sha256_is_deterministic_and_matches_document() -> None:
    import hashlib
    import json

    document = policy_document()
    canonical = json.dumps(
        document, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")

    assert policy_sha256() == policy_sha256()
    assert policy_sha256() == hashlib.sha256(canonical).hexdigest()


def test_excess_policy_passes_all_thresholds() -> None:
    result = evaluate_gate_policy_excess(_candidate())

    assert result["status"] == "qualified_for_excess_review"
    assert result["hard_gates_pass"] is True
    assert result["target_type"] == "excess"
    assert result["failed_reasons"] == []
    assert all(result["gates"].values())


def test_excess_policy_fails_low_annual() -> None:
    result = evaluate_gate_policy_excess(
        _candidate(excess_hs300_annual=0.079)
    )

    assert result["status"] == "rejected"
    assert result["gates"]["excess_hs300_annual"] is False
    assert "excess_hs300_annual" in result["failed_reasons"]


def test_excess_policy_fails_non_positive_recent() -> None:
    for value in (0.0, -0.01, -0.2):
        result = evaluate_gate_policy_excess(
            _candidate(excess_hs300_recent=value)
        )
        assert result["status"] == "rejected", value
        assert result["gates"]["excess_hs300_recent"] is False


def test_excess_policy_fails_low_sharpe() -> None:
    result = evaluate_gate_policy_excess(_candidate(excess_sharpe=0.399))

    assert result["gates"]["excess_sharpe"] is False
    assert "excess_sharpe" in result["failed_reasons"]


def test_excess_policy_fails_high_downside_capture() -> None:
    for value in (1.0, 1.01, 1.5):
        result = evaluate_gate_policy_excess(
            _candidate(downside_capture=value)
        )
        assert result["gates"]["downside_capture"] is False, value


def test_excess_policy_fails_low_upside_capture() -> None:
    for value in (1.0, 0.99, 0.5):
        result = evaluate_gate_policy_excess(
            _candidate(upside_capture=value)
        )
        assert result["gates"]["upside_capture"] is False, value


def test_excess_policy_fails_closed_on_missing_metrics() -> None:
    result = evaluate_gate_policy_excess({"id": "fixture"})

    assert result["status"] == "rejected"
    assert result["hard_gates_pass"] is False
    assert set(result["failed_reasons"]) == {
        "excess_hs300_annual",
        "excess_hs300_recent",
        "excess_sharpe",
        "downside_capture",
        "upside_capture",
    }
    assert not any(result["gates"].values())


def test_excess_policy_fails_closed_on_non_finite_values() -> None:
    for metric, bad_value in (
        ("excess_hs300_annual", math.nan),
        ("excess_hs300_annual", math.inf),
        ("excess_sharpe", math.nan),
        ("downside_capture", math.inf),
    ):
        result = evaluate_gate_policy_excess(_candidate(**{metric: bad_value}))
        assert result["status"] == "rejected", (metric, bad_value)


def test_excess_policy_rejects_non_excess_target_type() -> None:
    with pytest.raises(ValueError, match="target_type"):
        evaluate_gate_policy_excess(_candidate(), target_type="absolute")


def test_excess_policy_rejects_bool_metrics() -> None:
    result = evaluate_gate_policy_excess(
        {"id": "fixture", "relative_metrics": {"excess_hs300_annual": True}}
    )

    assert result["gates"]["excess_hs300_annual"] is False


def test_policy_sha256_is_frozen_for_published_evidence() -> None:
    assert policy_sha256() == (
        "9db2aa54d6245b46ea13b4fc9c15abc0f31ed997967c0eb6bbd21daf5313a7cf"
    )


def test_symmetric_capture_profile_is_the_default() -> None:
    result = evaluate_gate_policy_excess(_candidate(upside_capture=0.90))

    assert result["capture_profile"] == "symmetric"
    assert result["gates"]["upside_capture"] is False
    assert result["status"] == "rejected"


def test_defensive_profile_accepts_sub_unity_upside_capture() -> None:
    result = evaluate_gate_policy_excess(
        _candidate(upside_capture=0.50),
        capture_profile="defensive",
    )

    assert result["capture_profile"] == "defensive"
    assert result["hard_gates_pass"] is True
    assert result["status"] == "qualified_for_excess_review"
    assert result["gates"]["upside_capture"] is True
    assert result["diagnostics"]["upside_capture_min"] == 0.0


def test_defensive_profile_still_requires_positive_upside_capture() -> None:
    for value in (0.0, -0.01, -1.0, None, True):
        result = evaluate_gate_policy_excess(
            _candidate(upside_capture=value),
            capture_profile="defensive",
        )
        assert result["gates"]["upside_capture"] is False, value
        assert result["status"] == "rejected", value


def test_defensive_profile_still_requires_downside_capture() -> None:
    for value in (1.0, 1.01, 1.5):
        result = evaluate_gate_policy_excess(
            _candidate(upside_capture=0.50, downside_capture=value),
            capture_profile="defensive",
        )
        assert result["gates"]["downside_capture"] is False, value
        assert result["status"] == "rejected", value


def test_defensive_profile_still_requires_core_excess_gates() -> None:
    result = evaluate_gate_policy_excess(
        _candidate(upside_capture=0.50, excess_hs300_annual=0.01),
        capture_profile="defensive",
    )

    assert result["gates"]["excess_hs300_annual"] is False
    assert result["gates"]["upside_capture"] is True
    assert result["status"] == "rejected"


def test_invalid_capture_profile_raises() -> None:
    with pytest.raises(ValueError, match="capture_profile"):
        evaluate_gate_policy_excess(
            _candidate(),
            capture_profile="asymmetric",
        )
