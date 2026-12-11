#!/usr/bin/env python3
"""Register the immutable research-only R668 factor-set version v8.

The version is a branch artifact: it does not append a ResearchLedger record,
move the watch head, or activate a set.  It binds one fixed candidate
(``revenue_yoy_latest`` low, weight 0.05) to the R661A/R667C evidence chain and
keeps the two R668 variants as raw and core-residual alternatives only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any


def _project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def _ensure_backend_path() -> None:
    backend = str(_project_root() / "backend")
    if backend not in sys.path:
        sys.path.insert(0, backend)


_ensure_backend_path()

from app.factor_research.catalog import load_latest_catalog  # noqa: E402
from app.factor_research.fingerprints import content_hash, utc_now  # noqa: E402
from app.factor_research.locking import atomic_write_json, atomic_write_sidecar  # noqa: E402
from app.factor_research.models import FactorSetVersion, SetMember  # noqa: E402
from app.factor_research.sets import FactorSetStore, _version_hash_payload  # noqa: E402

SET_ID = "research_ep_gated_v1"
VERSION = 8
PARENT_VERSION = 4
FACTOR_ID = "revenue_yoy_latest"
DIRECTION = "low"
CANDIDATE_WEIGHT = 0.05
VARIANT_FAMILIES = ("raw_w0p05", "core_residual_w0p05")

V4_CONTENT_SHA256 = "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
CATALOG_SNAPSHOT_ID = "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
CATALOG_DEFINITION_FINGERPRINT = (
    "sha256:d9e80feca5408579aedcdc064cb9773beca6fab4689b5f707a332352ad12d6cc"
)
EXPECTED_RESOLVER_FINGERPRINT = (
    "sha256:ce7853bd232849c9f8a04cbb26234c24067b4cb470e26e33ac131de61b4a36cb"
)

MANIFEST_PATH = "factor_research/catalog/library_manifest_2026-12-03_v2.json"
MANIFEST_SHA256 = "sha256:3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc"
TAXONOMY_PATH = "factor_research/catalog/field_taxonomy.json"
TAXONOMY_SHA256 = "sha256:cef875a73d6303dfd78748d6cfe14acef79c33734c7fe70b497965ef021d6afb"

R661A_RESULT_PATH = "factor_research/research/r661a_full_library_incremental_screen_result.json"
R661A_RESULT_SHA256 = "sha256:972e2e54ec2e716f4f969a3545b63174a60f18cbf2adfaabbdc38438160b74b6"
R661A_PREREG_PATH = (
    "factor_research/research/r661a_full_library_incremental_screen_preregistration.json"
)
R661A_PREREG_SHA256 = "sha256:f89c6949a1e3ce2b5021373e642c980170e9c413beaa282578de16945235485a"
R661A_MARKDOWN_PATH = "factor_research/research/r661a_full_library_incremental_screen_result.md"
R661A_MARKDOWN_SHA256 = "sha256:04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5"
R661A_KLINE_TREE = "f2bdfb14cbd6e1e1a002d104b13717bd2ea84991acf197292d0ed28c806a7de3"
R661A_EXT_TREE = "fe414a92c5ed3aab806c46315bb27cfb6808e7266d963413869939c42d0ec59f"
R661A_BASELINE_SCORE = "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"

R667C_RESULT_PATH = "factor_research/research/r667c_financial_increment_recovery_result.json"
R667C_RESULT_SHA256 = "sha256:8b535e879b9c38f1a64ec1b6aad1ad4741c8726cbd658a5b243c2e62531824ec"
R667C_PREREG_PATH = (
    "factor_research/research/r667c_financial_increment_recovery_preregistration.json"
)
R667C_PREREG_SHA256 = "sha256:3f93ac30cad1a39988de485db69bf549c48712f6a6acb1a0de667f492a6ded2d"
R667C_MARKDOWN_PATH = "factor_research/research/r667c_financial_increment_recovery_result.md"
R667C_MARKDOWN_SHA256 = "sha256:4e2c82364a7dd19387dbb73aecf471f172da5d8ff43b44078ac1d11c89747542"
R667C_RUNNER_PATH = "scripts/research_r667c_financial_increment_recovery.py"
R667C_RUNNER_SHA256 = "ed1927c958686211f93532c86a3ea114be538d386952bf015a7a4cb4e3ceb010"

R667_LINEAGE_AUDIT_PATH = "docs/research-audits/2026-12-11-r667-prefreeze-review.md"
R667_LINEAGE_AUDIT_SHA256 = "sha256:42b75385d9f829a6af5d0c3ae7bc2ccde6dec0bcbc848480e0c3c81d0171a477"
R667C_RESULTS_AUDIT_PATH = "docs/research-audits/2026-12-11-r667c-results-and-recovery.md"
R667C_RESULTS_AUDIT_SHA256 = "sha256:c75234310c9b054d57d6e2966db73a1fa6178f32de62fb0da19589e88be137bc"

PRIOR_NEGATIVE_EVIDENCE: tuple[dict[str, str], ...] = (
    {
        "kind": "prior_negative_knowledge",
        "path": "factor_research/research/p8_financial_increment_2026-11-12.json",
        "sha256": "sha256:455f47d61e0e708b917d3fe44a28d11896f8b5568c145b469729b1498a82fa9a",
    },
    {
        "kind": "prior_negative_knowledge",
        "path": "factor_research/research/r412_financial_base_2026-11-22.json",
        "sha256": "sha256:d72b74c3e8c6830b1d6772e1526c24c3952e05fbfc0708817fb437b3887e90dd",
    },
    {
        "kind": "prior_negative_knowledge",
        "path": "factor_research/research/r422_financial_multihorizon_neutral_2026-11-22.json",
        "sha256": "sha256:71ef3aa048fcf4d85f28ffe2955303a3510e6a4c18272a6d578d06883bd02d20",
    },
    {
        "kind": "prior_negative_knowledge",
        "path": "factor_research/research/r547_incremental_factor_screen_result.json",
        "sha256": "sha256:16d8e02c680f8cd25d1d21cd701416d4dfd357f44172f7330ba1e4e138325195",
    },
    {
        "kind": "prior_negative_knowledge",
        "path": "factor_research/research/r548_multi_horizon_incremental_screen_result.json",
        "sha256": "sha256:e04c9007eceefc6f4a2f59b9491a40a9de95c7234eb93ee1e71a415c9d017154",
    },
)

FROZEN_VERSION_FILE_SHA256 = {
    1: "7403fc541694c25a0d86d7125438608a4ffabab95a891e6f6522297a31f8322d",
    2: "64492af059ecc31a2ad80756e888d41d937303286256d70d2ec19b3752e01501",
    3: "2df54b700153662fc624df0bb30b07aac651c2ea1b1afe703660b02cda5b3c82",
    4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
    7: "e9a219988878aadfc5bc3428cb2d10d2f76b64e861a1ac2e1ee1bf9c036045c1",
}

R661A_ROW_EXPECTED = {
    "disposition": "state_candidate",
    "declared_direction": "high",
    "selected_direction": "low",
    "coverage_full": 1.0,
    "train_partial_ic": 0.016925,
    "train_partial_nw_t": 1.664676,
}

R667C_EXPECTED_FACTOR_STATS = {
    "20": {
        "train_mean": 0.046702,
        "train_t": 2.925503,
        "validation_mean": -0.112898,
        "validation_t": -2.948732,
        "recent_mean": -0.001573,
        "recent_t": -0.02708,
    },
    "60": {
        "train_mean": 0.107561,
        "train_t": 4.576162,
        "validation_mean": -0.132391,
        "validation_t": -3.730809,
        "recent_mean": -0.039497,
        "recent_t": -0.491329,
    },
}


def _normalize_data_dir(data_dir: Path) -> Path:
    """Accept either the data root or its factor_research child as the input path."""
    candidate = Path(data_dir).expanduser().resolve()
    if (candidate / "factor_research").is_dir():
        return candidate
    if candidate.name == "factor_research" and (candidate.parent / "ext_data").is_dir():
        return candidate.parent
    return candidate


def _build_resolver(data_dir: Path) -> Any:
    """Build the primary resolver with extension specs explicitly registered."""
    data_dir = _normalize_data_dir(data_dir)
    from app.factor_research.references import ReferenceResolver
    from app.factors.ext_factors import ensure_synced, ext_factor_specs
    from app.factors.registry import get_factor, isolated_registry, register_factor

    ensure_synced(data_dir)
    with isolated_registry():
        for spec in ext_factor_specs(data_dir):
            if get_factor(spec.id) is None:
                register_factor(spec)
        return ReferenceResolver.from_current(data_dir)


def _direct_resolver(data_dir: Path) -> Any:
    """Build a second resolver independently for fingerprint cross-checking."""
    data_dir = _normalize_data_dir(data_dir)
    from app.factor_research.references import (
        ReferenceResolver,
        load_field_taxonomy,
        load_historical_aliases,
    )
    from app.factors import store
    from app.factors.ext_factors import ensure_synced, ext_factor_specs, ext_string_fields
    from app.factors.registry import (
        all_factors,
        get_factor,
        isolated_registry,
        register_factor,
        unregister_factor,
    )

    ensure_synced(data_dir)
    with isolated_registry():
        for spec in ext_factor_specs(data_dir):
            if get_factor(spec.id) is None:
                register_factor(spec)
        for spec in list(all_factors(asset_type=None)):
            if spec.kind in {"custom", "composite"}:
                unregister_factor(spec.id)
        store.load_into_registry(data_dir)
        return ReferenceResolver(
            specs=all_factors(asset_type=None),
            signal_fields=ext_string_fields(data_dir),
            historical_aliases=load_historical_aliases(data_dir),
            taxonomy=load_field_taxonomy(data_dir),
        )


def _resolver_fingerprint(resolver: Any, factor_id: str) -> str:
    resolved = resolver.resolve(factor_id)
    if resolved.reference_kind != "registered_factor" or not resolved.definition_fingerprint:
        raise RuntimeError(f"R668 resolver binding is dangling: {factor_id}")
    return str(resolved.definition_fingerprint)


def _independent_resolver_fingerprints(data_dir: Path) -> dict[str, str]:
    data_dir = _normalize_data_dir(data_dir)
    primary = _resolver_fingerprint(_build_resolver(data_dir), FACTOR_ID)
    independent = _resolver_fingerprint(_direct_resolver(data_dir), FACTOR_ID)
    if primary != independent:
        raise RuntimeError(
            "R668 resolver fingerprints disagree between independent bindings: "
            f"{primary} != {independent}"
        )
    return {FACTOR_ID: primary}


def _sha256_token(path: Path) -> str:
    return f"sha256:{hashlib.sha256(Path(path).read_bytes()).hexdigest()}"


def _verify_file(data_dir: Path, relative_path: str, expected: str) -> str:
    path = data_dir / relative_path
    if not path.is_file():
        raise FileNotFoundError(f"R668 evidence file is missing: {path}")
    actual = _sha256_token(path)
    if actual != expected:
        raise RuntimeError(f"R668 evidence hash changed: {relative_path}: {actual} != {expected}")
    return actual


def _evidence_path(path: Path, *, data_dir: Path) -> str:
    root = _project_root()
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(data_dir.resolve()))
    except ValueError:
        pass
    try:
        return f"../{resolved.relative_to(root)}"
    except ValueError as exc:
        raise ValueError("R668 evidence must live inside the project directory") from exc


def _materialize_data_evidence(data_dir: Path, item: Mapping[str, Any]) -> dict[str, Any]:
    actual = _verify_file(data_dir, str(item["path"]), str(item["sha256"]))
    return {**item, "sha256": actual}


def _materialize_project_evidence(
    data_dir: Path,
    *,
    relative_path: str,
    expected: str,
    kind: str,
) -> dict[str, Any]:
    path = (_project_root() / relative_path).resolve()
    actual = _sha256_token(path)
    if actual != expected:
        raise RuntimeError(f"R668 evidence hash changed: {relative_path}: {actual} != {expected}")
    return {
        "kind": kind,
        "path": _evidence_path(path, data_dir=data_dir),
        "sha256": actual,
    }


def _verify_project_file(relative_path: str, expected: str) -> None:
    path = (_project_root() / relative_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"R668 project evidence file is missing: {path}")
    actual = _sha256_token(path)
    if actual != expected:
        raise RuntimeError(f"R668 project evidence hash changed: {relative_path}: {actual} != {expected}")


def _verify_frozen_versions(data_dir: Path) -> None:
    versions = data_dir / "factor_research" / "sets" / SET_ID / "versions"
    for version, expected in FROZEN_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing frozen R668 factor-set version: {path}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError(
                f"R668 must not modify frozen factor-set v{version}: {actual} != {expected}"
            )


def _load_r661a_row(data_dir: Path) -> dict[str, Any]:
    _verify_file(data_dir, R661A_RESULT_PATH, R661A_RESULT_SHA256)
    payload = json.loads((data_dir / R661A_RESULT_PATH).read_text(encoding="utf-8"))
    if payload.get("research_id") != "R661A":
        raise RuntimeError("R668 source result is not R661A")
    rows = {
        str(row["factor_id"]): row
        for row in (payload.get("metrics") or {}).get("factor_table") or []
    }
    row = rows.get(FACTOR_ID)
    if row is None:
        raise RuntimeError(f"R661A factor table missing R668 candidate: {FACTOR_ID}")
    for key, expected in R661A_ROW_EXPECTED.items():
        actual = row.get(key)
        if isinstance(expected, float):
            if not isinstance(actual, (int, float)) or not math.isclose(
                float(actual), expected, rel_tol=0.0, abs_tol=1e-12
            ):
                raise RuntimeError(f"R661A candidate lineage changed: {key}: {actual!r}")
        elif actual != expected:
            raise RuntimeError(f"R661A candidate lineage changed: {key}: {actual!r}")

    factor = (payload.get("metrics") or {}).get("factors", {}).get(FACTOR_ID) or {}
    if factor.get("definition_fingerprint") != CATALOG_DEFINITION_FINGERPRINT:
        raise RuntimeError(
            "R661A catalog definition fingerprint changed: "
            f"{factor.get('definition_fingerprint')!r}"
        )
    if factor.get("pit_status") != "verified":
        raise RuntimeError(f"R661A candidate lacks verified PIT: {factor.get('pit_status')!r}")
    if factor.get("future_data_status") != "clear" or factor.get("lookahead_blocked") is not False:
        raise RuntimeError("R661A candidate is not clear of future-data blocking")
    return row


def _verify_r661a_input_binding(data_dir: Path) -> dict[str, str]:
    _verify_file(data_dir, R661A_PREREG_PATH, R661A_PREREG_SHA256)
    payload = json.loads((data_dir / R661A_PREREG_PATH).read_text(encoding="utf-8"))
    hashes = payload.get("input_hashes") or {}
    checks = {
        "kline_daily_enriched_through_2026_11_05": R661A_KLINE_TREE,
        "ext_v8_cutoff_timeseries_full": R661A_EXT_TREE,
        "baseline_score_full_sha256": R661A_BASELINE_SCORE,
    }
    for key, expected in checks.items():
        if hashes.get(key) != expected:
            raise RuntimeError(f"R661A input binding changed: {key}: {hashes.get(key)!r}")
    return {
        "r668_r661a_kline_daily_enriched_tree_sha256": f"sha256:{R661A_KLINE_TREE}",
        "r668_r661a_ext_v8_cutoff_tree_sha256": f"sha256:{R661A_EXT_TREE}",
        "r668_r661a_baseline_score_full_sha256": f"sha256:{R661A_BASELINE_SCORE}",
    }


def _load_r667c(data_dir: Path) -> dict[str, Any]:
    _verify_file(data_dir, R667C_PREREG_PATH, R667C_PREREG_SHA256)
    _verify_file(data_dir, R667C_RESULT_PATH, R667C_RESULT_SHA256)
    payload = json.loads((data_dir / R667C_RESULT_PATH).read_text(encoding="utf-8"))
    if payload.get("research_id") != "R667C":
        raise RuntimeError("R668 follow-up source is not R667C")
    if payload.get("preregistration_sha256") != R667C_PREREG_SHA256.removeprefix("sha256:"):
        raise RuntimeError("R667C result no longer binds its frozen preregistration")
    if payload.get("runner_sha256") != R667C_RUNNER_SHA256:
        raise RuntimeError("R667C result runner hash changed")
    if payload.get("conclusion") != "watch_only":
        raise RuntimeError("R667C conclusion is no longer watch_only")

    _verify_project_file(R667C_RUNNER_PATH, f"sha256:{R667C_RUNNER_SHA256}")
    gates = payload.get("gate_results") or {}
    if gates.get("new_formal_runs") != 0 or gates.get("portfolio_backtests") != 0:
        raise RuntimeError("R667C unexpectedly contains a formal portfolio run")
    if gates.get("active_version") is not None:
        raise RuntimeError("R667C unexpectedly published an active version")
    output = payload.get("output_policy") or {}
    if any(
        output.get(key) not in expected
        for key, expected in {
            "active_version": (None,),
            "orders_generated": (False,),
            "paper_target_generated": (False,),
            "production_enabled": (False,),
        }.items()
    ):
        raise RuntimeError("R667C output policy is not closed")

    watch = gates.get("watch_candidate") or {}
    watch_checks = (
        watch.get("factor_id") == FACTOR_ID,
        watch.get("direction") == DIRECTION,
        watch.get("sign") == -1,
        watch.get("train_partial_nw_t_directional_20d") == 2.925503,
        watch.get("train_partial_nw_t_directional_60d") == 4.576162,
    )
    if not all(watch_checks):
        raise RuntimeError(f"R667C direction or watch candidate changed: {watch_checks}")

    design = ((payload.get("metrics") or {}).get("design") or {}).get("candidates", {}).get(FACTOR_ID) or {}
    if design.get("definition_fingerprint") != CATALOG_DEFINITION_FINGERPRINT:
        raise RuntimeError(
            "R667C catalog definition fingerprint changed: "
            f"{design.get('definition_fingerprint')!r}"
        )
    if design.get("direction") != DIRECTION:
        raise RuntimeError(f"R667C candidate direction changed: {design.get('direction')!r}")
    if design.get("prior_negative") != ["P8", "R412", "R422", "R547", "R548"]:
        raise RuntimeError("R667C prior-negative disclosure changed")

    factor = ((payload.get("metrics") or {}).get("factors") or {}).get(FACTOR_ID) or {}
    if factor.get("direction") != DIRECTION:
        raise RuntimeError(f"R667C factor direction changed: {factor.get('direction')!r}")
    for horizon, expected in R667C_EXPECTED_FACTOR_STATS.items():
        windows = factor["horizons"][horizon]["partial_ic"]["windows"]
        for window, suffix in (("train", "train"), ("validation", "validation"), ("recent", "recent")):
            actual_mean = windows[window]["directional_mean"]
            actual_t = windows[window]["nw_t_directional"]
            if not math.isclose(actual_mean, expected[f"{suffix}_mean"], abs_tol=1e-12):
                raise RuntimeError(
                    f"R667C {horizon}d {window} directional mean changed: {actual_mean!r}"
                )
            if not math.isclose(actual_t, expected[f"{suffix}_t"], abs_tol=1e-12):
                raise RuntimeError(
                    f"R667C {horizon}d {window} NW t changed: {actual_t!r}"
                )

    source_hashes = set(payload.get("source_result_hashes") or [])
    required_hashes = {
        R661A_RESULT_SHA256.removeprefix("sha256:"),
        R661A_PREREG_SHA256.removeprefix("sha256:"),
    }
    if not required_hashes.issubset(source_hashes):
        raise RuntimeError("R667C source_result_hashes no longer include R661A")

    prereg = json.loads((data_dir / R667C_PREREG_PATH).read_text(encoding="utf-8"))
    input_hashes = prereg.get("input_hashes") or {}
    input_checks = {
        "kline_daily_enriched_through_2026_11_05": R661A_KLINE_TREE,
        "ext_v8_cutoff_timeseries_full": R661A_EXT_TREE,
        "baseline_score_full_sha256": R661A_BASELINE_SCORE,
    }
    for key, expected in input_checks.items():
        if input_hashes.get(key) != expected:
            raise RuntimeError(f"R667C input binding changed: {key}: {input_hashes.get(key)!r}")
    return payload


def _verify_manifest_definition(data_dir: Path) -> None:
    _verify_file(data_dir, MANIFEST_PATH, MANIFEST_SHA256)
    payload = json.loads((data_dir / MANIFEST_PATH).read_text(encoding="utf-8"))
    records = {str(row["factor_id"]): row for row in payload.get("records") or []}
    record = records.get(FACTOR_ID)
    if record is None:
        raise RuntimeError(f"R668 manifest missing candidate: {FACTOR_ID}")
    if record.get("definition_fingerprint") != CATALOG_DEFINITION_FINGERPRINT:
        raise RuntimeError(
            "R668 catalog definition fingerprint changed: "
            f"{record.get('definition_fingerprint')!r}"
        )


def _build_member(
    data_dir: Path,
    *,
    resolver: Any,
    resolver_fingerprint: str,
    candidate_audit: Path | None,
) -> SetMember:
    resolved = resolver.resolve(FACTOR_ID)
    if resolved.reference_kind != "registered_factor" or resolved.factor_version is None:
        raise RuntimeError(f"R668 candidate is not a registered factor: {FACTOR_ID}")
    if resolved.definition_fingerprint != resolver_fingerprint:
        raise RuntimeError("R668 resolver fingerprint changed between checks")
    if resolver_fingerprint != EXPECTED_RESOLVER_FINGERPRINT:
        raise RuntimeError(
            "R668 resolver fingerprint differs from the frozen registration audit: "
            f"{resolver_fingerprint} != {EXPECTED_RESOLVER_FINGERPRINT}"
        )

    evidence: list[dict[str, Any]] = [
        _materialize_data_evidence(
            data_dir,
            {
                "kind": "statistical_screen_result",
                "path": R661A_RESULT_PATH,
                "sha256": R661A_RESULT_SHA256,
            },
        ),
        _materialize_data_evidence(
            data_dir,
            {
                "kind": "statistical_screen_preregistration",
                "path": R661A_PREREG_PATH,
                "sha256": R661A_PREREG_SHA256,
            },
        ),
        _materialize_data_evidence(
            data_dir,
            {
                "kind": "statistical_screen_markdown",
                "path": R661A_MARKDOWN_PATH,
                "sha256": R661A_MARKDOWN_SHA256,
            },
        ),
        _materialize_data_evidence(
            data_dir,
            {
                "kind": "followup_statistical_screen_result",
                "path": R667C_RESULT_PATH,
                "sha256": R667C_RESULT_SHA256,
            },
        ),
        _materialize_data_evidence(
            data_dir,
            {
                "kind": "followup_statistical_screen_preregistration",
                "path": R667C_PREREG_PATH,
                "sha256": R667C_PREREG_SHA256,
            },
        ),
        _materialize_data_evidence(
            data_dir,
            {
                "kind": "followup_source_markdown",
                "path": R667C_MARKDOWN_PATH,
                "sha256": R667C_MARKDOWN_SHA256,
            },
        ),
        _materialize_project_evidence(
            data_dir,
            relative_path=R667C_RUNNER_PATH,
            expected=f"sha256:{R667C_RUNNER_SHA256}",
            kind="upstream_runner_source",
        ),
        _materialize_project_evidence(
            data_dir,
            relative_path=R667_LINEAGE_AUDIT_PATH,
            expected=R667_LINEAGE_AUDIT_SHA256,
            kind="candidate_lineage_audit",
        ),
        _materialize_project_evidence(
            data_dir,
            relative_path=R667C_RESULTS_AUDIT_PATH,
            expected=R667C_RESULTS_AUDIT_SHA256,
            kind="upstream_results_audit",
        ),
        {
            "kind": "manifest_definition",
            "path": MANIFEST_PATH,
            "sha256": MANIFEST_SHA256,
            "factor_id": FACTOR_ID,
            "definition_fingerprint": CATALOG_DEFINITION_FINGERPRINT,
        },
        {
            "kind": "resolver_taxonomy",
            "path": TAXONOMY_PATH,
            "sha256": TAXONOMY_SHA256,
        },
    ]
    for item in PRIOR_NEGATIVE_EVIDENCE:
        evidence.append(_materialize_data_evidence(data_dir, item))

    if candidate_audit is not None:
        audit_path = Path(candidate_audit)
        if not audit_path.is_file():
            raise FileNotFoundError(f"R668 candidate lineage audit is missing: {audit_path}")
        audit_sha = _sha256_token(audit_path)
        sidecar = audit_path.with_name(audit_path.name + ".sha256")
        if sidecar.is_file():
            parts = sidecar.read_text(encoding="ascii").split()
            if len(parts) < 2 or parts[0] != audit_sha.removeprefix("sha256:"):
                raise RuntimeError("R668 candidate lineage audit sidecar does not match its file")
        evidence.append(
            {
                "kind": "candidate_lineage_audit",
                "path": _evidence_path(audit_path, data_dir=data_dir),
                "sha256": audit_sha,
            }
        )

    return SetMember(
        factor_id=FACTOR_ID,
        factor_version=resolved.factor_version,
        definition_fingerprint=resolver_fingerprint,
        reference_kind="registered_factor",
        role="alpha",
        membership_status="watch",
        direction=DIRECTION,
        weight=CANDIDATE_WEIGHT,
        research_only=True,
        rationale=(
            "R668 revenue_yoy_latest low: R661A train-only state_candidate with "
            "catalog definition d9e80f... coverage 1.0 and 5-day partial IC 0.016925 / "
            "NW t 1.664676; R667C 20/60-day train partial IC 0.046702/0.107561 and "
            "NW t 2.925503/4.576162, validation -0.112898/-0.132391 and recent "
            "-0.001573/-0.039497 remain disclosed. P8/R412/R422/R547/R548 negative "
            "knowledge retained. Fixed 0.05 raw and core-residual variants; null/NaN "
            "no zero fill and source zeros preserved; research_only/watch, not active."
        ),
        evidence_refs=evidence,
    )


def _scope(resolver_fingerprint: str) -> dict[str, str]:
    return {
        "active_version": "null",
        "asset_type": "stock",
        "base_set_id": "core_v1",
        "base_set_version": "2",
        "historical_pit_claim": "false",
        "research_only": "true",
        "strategy_layer_rule": (
            "R659A p10/c3 execution; R657A K7 cash-quality 0.25 prepared base; "
            "R668 fixed raw and core-residual 0.05 variants; watch only"
        ),
        "survivorship_bias": "acknowledged",
        "universe": "hs300_current",
        "weight_semantics": "research_overlay_weight_1p5_not_normalized_active_portfolio",
        "r668_candidate_factor_id": FACTOR_ID,
        "r668_candidate_direction": DIRECTION,
        "r668_candidate_weight": "0.05",
        "r668_candidate_catalog_definition_fingerprint": CATALOG_DEFINITION_FINGERPRINT,
        "r668_candidate_resolver_fingerprint": resolver_fingerprint,
        "r668_variant_families": "raw_w0p05;core_residual_w0p05",
        "r668_missing_policy": "no_zero_fill",
        "r668_source_zero_policy": "preserve_source_zero_no_extra_fill",
        "r668_execution_budget": (
            "2 variants x 12 formal runs = 24; 12 base replay; "
            "top_rank=20 hold=60 stop=-0.12 equal open_t+1 p10/c3"
        ),
        "r668_validation_disclosure": (
            "h20/h60 validation=-0.112898/-0.132391 and recent=-0.001573/-0.039497; "
            "not used to reselect"
        ),
        "r668_novelty_disclosure": (
            "R661A train-only state_candidate capped by candidate limit; validation/recent "
            "negative; not new alpha or production evidence"
        ),
        "r668_prior_negative_knowledge": "P8,R412,R422,R547,R548",
        "r668_source_panel_sha256": R661A_RESULT_SHA256,
        "r668_followup_result_sha256": R667C_RESULT_SHA256,
        "r668_followup_preregistration_sha256": R667C_PREREG_SHA256,
        "r668_followup_runner_sha256": f"sha256:{R667C_RUNNER_SHA256}",
        "r668_resolver_taxonomy_sha256": TAXONOMY_SHA256,
        "r668_resolver_manifest_sha256": MANIFEST_SHA256,
    }


def _version_with_content_hash(payload: Mapping[str, Any]) -> FactorSetVersion:
    draft = FactorSetVersion.model_validate({**payload, "content_sha256": "sha256:" + "0" * 64})
    digest = content_hash(_version_hash_payload(draft.model_dump(mode="json")), "content_sha256")
    version = draft.model_copy(update={"content_sha256": digest})
    if (
        content_hash(_version_hash_payload(version.model_dump(mode="json")), "content_sha256")
        != digest
    ):
        raise RuntimeError("R668 factor-set content hash did not stabilize")
    return version


def build_version(
    data_dir: Path | None = None,
    *,
    created_at: str | None = None,
    candidate_audit: Path | None = None,
) -> FactorSetVersion:
    """Build v8 in memory without touching the set head or ResearchLedger."""
    data_dir = _normalize_data_dir(Path(data_dir or (_project_root() / "data")))
    _verify_frozen_versions(data_dir)
    resolver_fingerprints = _independent_resolver_fingerprints(data_dir)
    resolver_fingerprint = resolver_fingerprints[FACTOR_ID]
    resolver = _build_resolver(data_dir)
    store = FactorSetStore(data_dir, resolver=resolver)
    parent = store.load_version(SET_ID, PARENT_VERSION)
    if parent.content_sha256 != V4_CONTENT_SHA256 or parent.version != PARENT_VERSION:
        raise RuntimeError("R668 parent v4 content hash changed")

    catalog = load_latest_catalog(data_dir)
    if catalog is None or catalog.snapshot_id != CATALOG_SNAPSHOT_ID:
        raise RuntimeError("R668 catalog snapshot changed")
    _verify_manifest_definition(data_dir)
    _verify_file(data_dir, TAXONOMY_PATH, TAXONOMY_SHA256)
    _load_r661a_row(data_dir)
    _load_r667c(data_dir)

    member = _build_member(
        data_dir,
        resolver=resolver,
        resolver_fingerprint=resolver_fingerprint,
        candidate_audit=candidate_audit,
    )
    members = [*parent.members, member]
    scope = _scope(resolver_fingerprint)
    scope.update(_verify_r661a_input_binding(data_dir))

    payload = {
        "schema_version": 1,
        "set_id": SET_ID,
        "version": VERSION,
        "parent_version": PARENT_VERSION,
        "created_at": created_at or utc_now(),
        "created_by": "research",
        "change_reason": (
            "R668 登记营收增长 low 的 research-only watch v8；parent v4，"
            "固定 raw/core-residual 0.05，null/NaN 不填零；保留 R661A/R667C "
            "与 P8/R412/R422/R547/R548 负知识，不修改 v1-v7、head 与 ledger。"
        ),
        "catalog_snapshot_id": catalog.snapshot_id,
        "scope": scope,
        "members": [item.model_dump(mode="json") for item in members],
        "preflight": {
            "reference_status": "pass",
            "role_asset_scale_status": "pass",
            "weight_status": "pass",
            "catalog_snapshot_id": catalog.snapshot_id,
        },
    }
    version = _version_with_content_hash(payload)
    store._validate_members(version.members, active_head=False)
    stale = store.stale_reasons(version)
    if stale:
        raise RuntimeError(f"R668 factor-set members are stale: {stale}")
    return version


def write_version(
    version: FactorSetVersion,
    data_dir: Path | None = None,
) -> tuple[Path, str]:
    data_dir = _normalize_data_dir(Path(data_dir or (_project_root() / "data")))
    path = data_dir / "factor_research" / "sets" / SET_ID / "versions" / f"v{VERSION:04d}.json"
    if path.exists():
        raise FileExistsError(f"refusing to overwrite existing R668 factor-set version: {path}")
    atomic_write_json(path, version)
    digest = atomic_write_sidecar(path)
    return path, digest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--created-at", default=None)
    parser.add_argument("--candidate-audit", type=Path, default=None)
    parser.add_argument("--check", action="store_true", help="build and validate without writing")
    args = parser.parse_args(argv)
    data_dir = _normalize_data_dir(Path(args.data_dir or (_project_root() / "data")))
    version = build_version(
        data_dir,
        created_at=args.created_at,
        candidate_audit=args.candidate_audit,
    )
    if args.check:
        path = None
        digest = None
    else:
        path, digest = write_version(version, data_dir)
    print(
        json.dumps(
            {
                "path": str(path) if path is not None else None,
                "file_sha256": digest,
                "content_sha256": version.content_sha256,
                "version": version.version,
                "parent_version": version.parent_version,
                "members": [member.factor_id for member in version.members],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
