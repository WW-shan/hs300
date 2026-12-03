"""Relative-return (excess) research promotion gates.

This module is the excess-return counterpart to :mod:`app.research.gate_policy_v2`.
It is intentionally separate because the v2 module, policy JSON, audit script and
audit test bytes are bound by the R369 gate-policy reconciliation evidence and must
stay immutable under the project's research-evidence rules.

The policy is embedded as a frozen constant so the module has no runtime JSON
dependency. Callers that need to publish evidence bind :func:`policy_sha256`;
callers that need a serializable document use :func:`policy_document`.

Boundaries:
- This policy evaluates *relative* excess return versus HS300, not absolute
  portfolio return.
- Data integrity, formal evidence and the no-leverage rule remain enforced by
  the research contract and ``require_formal_evidence()`` layers.
- A qualified result permits continued research review only. It never activates
  a factor set, generates orders or enables production.
- The frozen ``POLICY`` document and its fingerprint stay unchanged for
  already-published evidence. Evaluation profiles are an evaluator-level
  extension: ``symmetric`` requires upside capture above 1, while
  ``defensive`` only requires positive upside capture and still requires
  downside capture below 1.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping
from copy import deepcopy
from typing import Any

POLICY_VERSION = "excess-v1"
TARGET_TYPE = "excess"
EVALUATION_PROFILE_VERSION = "excess-v1-profiles-1"
CAPTURE_PROFILES: tuple[str, ...] = ("symmetric", "defensive")
DEFENSIVE_UPSIDE_CAPTURE_MIN_EXCLUSIVE = 0.0

POLICY: dict[str, Any] = {
    "version": 1,
    "policy_id": POLICY_VERSION,
    "effective_date": "2026-12-03",
    "status": "relative-return-research-policy",
    "target_type": TARGET_TYPE,
    "purpose": (
        "Evaluate long-only HS300 candidates against relative excess-return "
        "gates instead of absolute-return gates."
    ),
    "benchmarks": {
        "primary": "hs300_index",
        "secondary": "hs300_equal_weight",
    },
    "thresholds": {
        "excess_hs300_annual_min": 0.08,
        "excess_hs300_recent_strictly_positive": True,
        "excess_sharpe_min": 0.4,
        "downside_capture_max": 1.0,
        "upside_capture_min": 1.0,
    },
    "known_limits": [
        "Excess-return evidence is relative to the declared benchmark; absolute return is disclosed but not a hard gate here.",
        "The recent window may already have been observed by earlier research; a qualified result still requires forward out-of-sample confirmation before activation.",
        "Data integrity, formal evidence and no-leverage checks remain outside this policy and must pass their own gates.",
    ],
    "output_policy": {
        "active_version": None,
        "orders_generated": False,
        "paper_target_generated": False,
        "production_enabled": False,
    },
}


def policy_document() -> dict[str, Any]:
    """Return a deep copy of the frozen excess-gate policy document."""
    return deepcopy(POLICY)


def policy_sha256() -> str:
    """Return the canonical SHA-256 fingerprint of the frozen policy document."""
    canonical = json.dumps(
        POLICY,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def evaluate_gate_policy_excess(
    candidate: Mapping[str, Any],
    *,
    target_type: str = TARGET_TYPE,
    capture_profile: str = "symmetric",
) -> dict[str, Any]:
    """Evaluate one candidate against the relative excess-return gates.

    ``candidate`` must provide a ``relative_metrics`` mapping with:

    - ``excess_hs300_annual``: annualized excess return versus HS300 index
    - ``excess_hs300_recent``: recent-window excess return versus HS300 index
    - ``excess_sharpe``: annualized excess return divided by tracking error
    - ``downside_capture``: strategy down-day return / HS300 down-day return
    - ``upside_capture``: strategy up-day return / HS300 up-day return

    ``capture_profile`` selects the upside-capture requirement:

    - ``symmetric`` (default): upside capture must exceed the frozen policy
      threshold (1.0). This preserves the original ``excess-v1`` behavior.
    - ``defensive``: upside capture only must be positive; downside capture
      must still be below 1.0. This recognizes defensive low-volatility
      candidates that protect down markets and lag in up markets.

    The frozen ``POLICY`` document and ``policy_sha256()`` are intentionally
    unchanged by profile selection so already-published evidence keeps its
    policy fingerprint. The selected profile is reported in the result and
    diagnostics.

    Missing, boolean or non-finite metrics fail closed.
    """
    if target_type != TARGET_TYPE:
        raise ValueError(
            "evaluate_gate_policy_excess only supports "
            f"target_type={TARGET_TYPE!r}, got {target_type!r}"
        )
    if capture_profile not in CAPTURE_PROFILES:
        raise ValueError(
            "capture_profile must be one of "
            f"{CAPTURE_PROFILES}, got {capture_profile!r}"
        )

    metrics = _mapping(candidate.get("relative_metrics"))
    thresholds = POLICY["thresholds"]
    upside_capture_min = (
        thresholds["upside_capture_min"]
        if capture_profile == "symmetric"
        else DEFENSIVE_UPSIDE_CAPTURE_MIN_EXCLUSIVE
    )
    gates: dict[str, bool] = {
        "excess_hs300_annual": _at_least(
            metrics.get("excess_hs300_annual"),
            thresholds["excess_hs300_annual_min"],
        ),
        "excess_hs300_recent": _greater_than(
            metrics.get("excess_hs300_recent"),
            0.0,
        ),
        "excess_sharpe": _at_least(
            metrics.get("excess_sharpe"),
            thresholds["excess_sharpe_min"],
        ),
        "downside_capture": _less_than(
            metrics.get("downside_capture"),
            thresholds["downside_capture_max"],
        ),
        "upside_capture": _greater_than(
            metrics.get("upside_capture"),
            upside_capture_min,
        ),
    }
    failed_reasons = [name for name, passed in gates.items() if not passed]
    passed = not failed_reasons
    return {
        "id": candidate.get("id"),
        "policy_version": POLICY["version"],
        "policy_id": POLICY["policy_id"],
        "policy_sha256": policy_sha256(),
        "target_type": TARGET_TYPE,
        "capture_profile": capture_profile,
        "evaluation_profile_version": EVALUATION_PROFILE_VERSION,
        "status": "qualified_for_excess_review" if passed else "rejected",
        "hard_gates_pass": passed,
        "gates": gates,
        "failed_reasons": failed_reasons,
        "metrics": dict(metrics),
        "diagnostics": {
            "benchmark_primary": POLICY["benchmarks"]["primary"],
            "benchmark_secondary": POLICY["benchmarks"]["secondary"],
            "capture_profile": capture_profile,
            "upside_capture_min": upside_capture_min,
            "output_policy": deepcopy(POLICY["output_policy"]),
            "known_limits": list(POLICY["known_limits"]),
        },
    }


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _at_least(value: Any, threshold: Any) -> bool:
    number = _number(value)
    return number is not None and number >= float(threshold)


def _greater_than(value: Any, threshold: Any) -> bool:
    number = _number(value)
    return number is not None and number > float(threshold)


def _less_than(value: Any, threshold: Any) -> bool:
    number = _number(value)
    return number is not None and number < float(threshold)


__all__ = [
    "CAPTURE_PROFILES",
    "DEFENSIVE_UPSIDE_CAPTURE_MIN_EXCLUSIVE",
    "EVALUATION_PROFILE_VERSION",
    "POLICY",
    "POLICY_VERSION",
    "TARGET_TYPE",
    "evaluate_gate_policy_excess",
    "policy_document",
    "policy_sha256",
]
