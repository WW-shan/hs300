#!/usr/bin/env python3
"""Register the immutable research-only R664 factor-set version v7.

This script only writes ``v0007.json`` and its sidecar.  It deliberately does
not use :meth:`FactorSetStore.create_version`, because that operation appends
a ResearchLedger record; R664 keeps the set head at v4 and treats v7 as a
branch-only historical artifact.  All resolver fingerprints are computed from
the current registry/taxonomy and cross-checked against the frozen R664
candidate-binding audit values before anything is written.
"""

from __future__ import annotations

import argparse
import hashlib
import json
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
VERSION = 7
PARENT_VERSION = 4
CANDIDATE_WEIGHT = 0.05
BLEND_CANDIDATE_WEIGHT = 0.10

V4_CONTENT_SHA256 = "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
CATALOG_SNAPSHOT_ID = "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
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
R661A_KLINE_TREE = "f2bdfb14cbd6e1e1a002d104b13717bd2ea84991acf197292d0ed28c806a7de3"
R661A_EXT_TREE = "fe414a92c5ed3aab806c46315bb27cfb6808e7266d963413869939c42d0ec59f"
R661A_BASELINE_SCORE = "1ae2e09dd346f3a54fc42553d7a5f3abc3d522c8fea4a1384b59666ba9b57a06"
EXT_CONFIG_PATH = "ext_data/alt_hs300_v8_cutoff_2026_11_05/config.json"
EXT_CONFIG_SHA256 = "sha256:6886dd09e3832c01709242087142cb374f3208507832e319785367c26c5db23f"

FROZEN_VERSION_FILE_SHA256 = {
    1: "7403fc541694c25a0d86d7125438608a4ffabab95a891e6f6522297a31f8322d",
    2: "64492af059ecc31a2ad80756e888d41d937303286256d70d2ec19b3752e01501",
    3: "2df54b700153662fc624df0bb30b07aac651c2ea1b1afe703660b02cda5b3c82",
    4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
}

_GLOBAL_EVIDENCE: tuple[dict[str, Any], ...] = (
    {
        "kind": "statistical_screen_result",
        "path": R661A_RESULT_PATH,
        "sha256": R661A_RESULT_SHA256,
    },
    {
        "kind": "statistical_screen_preregistration",
        "path": R661A_PREREG_PATH,
        "sha256": R661A_PREREG_SHA256,
    },
    {
        "kind": "source_markdown",
        "path": "factor_research/research/r661a_full_library_incremental_screen_result.md",
        "sha256": "sha256:04a941925596fb2422f92d7573bf613f1724b65a4088bf4ecdaced7b4764afe5",
    },
    {
        "kind": "prior_negative_result",
        "path": "factor_research/research/r662r5_recovery_result.json",
        "sha256": "sha256:5deb3391190203df57fa8158e04b22ad1aac9ec8639c829ccb9094d2a05ebee3",
    },
    {
        "kind": "same_axis_negative_registry_source",
        "path": "factor_research/research/r663c_factor_reuse_result.json",
        "sha256": "sha256:0910eff51a8b1c5ced08ec113437921915ccb3b368cc9938a4fc25ea1944c297",
    },
)

CANDIDATES: tuple[dict[str, Any], ...] = (
    {
        "key": "price_delay",
        "factor_id": "ext_alt_hs300_price_delay_60d",
        "label": "HS300另类因子·HS300市场信息60日价格延迟",
        "direction": "low",
        "weight": CANDIDATE_WEIGHT,
        "r661a_disposition": "state_candidate",
        "coverage_full": 1.0,
        "train_partial_ic": 0.016911,
        "train_partial_nw_t": 1.409806,
        "manifest_definition_fingerprint": (
            "sha256:be4e23486c6c32d3233c210411cac1254c81c07d09ebf66563393093a68e1497"
        ),
        "expected_resolver_fingerprint": (
            "sha256:516b5b34f0bc1d9e6ca5f9c3965fc4c5d172ec0c78cb1c9abb83008ddf190ab1"
        ),
        "rationale": (
            "R664 price_delay: R661A state_candidate；train partial IC 0.016911 / NW t 1.409806，"
            "full coverage 1.000000。low 是 R209 高 delay 执行失败方向的反向复用，R634A weak "
            "负知识保留；不是新 alpha 声明。null/NaN 保持 null，源零值保留；固定 0.05 raw/residual "
            "研究预算，research_only/watch，不激活。"
        ),
        "evidence": (
            {
                "kind": "prior_execution_failure_high_direction",
                "path": (
                    "strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/"
                    "r209_price_delay_quality.json"
                ),
                "sha256": "sha256:f851d961bd9482f5314eb6219b409002b4d7fa7af63fb2ea6ec3474a51faad1d",
                "direction_scope": "high",
            },
            {
                "kind": "prior_execution_preregistration",
                "path": (
                    "strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/"
                    "r209_preregistration.json"
                ),
                "sha256": "sha256:1ae4abeb056241cae71bcaa99d307c196aa480900b5f786acae6ffe0ba606d1f",
                "direction_scope": "high",
            },
            {
                "kind": "prior_weak_diagnostic",
                "path": "factor_research/research/r634a_core_orthogonality_screen_result.json",
                "sha256": "sha256:c24c2d2e989fed1bd63ebc6ad55085f5bf216eaa6a7bfbf5eb93aa82b90d9056",
            },
            {
                "kind": "extension_config",
                "path": EXT_CONFIG_PATH,
                "sha256": EXT_CONFIG_SHA256,
                "field": "price_delay_60d",
                "mode": "timeseries",
            },
        ),
    },
    {
        "key": "core_earnings",
        "factor_id": "core_earnings_ratio",
        "label": "核心利润占比(TTM)",
        "direction": "high",
        "weight": CANDIDATE_WEIGHT,
        "r661a_disposition": "weak_diagnostic",
        "coverage_full": 0.934143,
        "train_partial_ic": 0.003652,
        "train_partial_nw_t": 0.641408,
        "manifest_definition_fingerprint": (
            "sha256:e3d45a6151c2485e684f7a8b233f18d15c01f003951d3d5ed7ba5e48c4fb2074"
        ),
        "expected_resolver_fingerprint": (
            "sha256:7f33109b6b10a05c0e6bf12f921add5c200e80b43b00a9623df291ef43350df5"
        ),
        "rationale": (
            "R664 core_earnings: R661A weak_diagnostic；coverage 0.934143，train partial IC "
            "0.003652 / NW t 0.641408。same_axis_as=uf_core_earnings_quality（底层公式同为 "
            "core_earnings_ratio；R632B weak；R661A 将该 custom 组件标为 already_tested_component），"
            "因此只作同轴弱因子再次检验，不是独立新轴、不是首次检验。null/NaN 保持 null，源零值保留；"
            "固定 0.05 raw/residual 研究预算，research_only/watch，不激活。"
        ),
        "evidence": (
            {
                "kind": "same_axis_disclosure",
                "path": "user_data/custom_factors/uf_core_earnings_quality.json",
                "sha256": "sha256:5e0ce085d0a6d9150c151bfea45566e7ed9d8dfe8cf0dac545a234a2bb68ffd0",
                "same_axis_as": "uf_core_earnings_quality",
                "formula": "core_earnings_ratio",
                "prior_component": "R632B:weak",
                "r661a_disposition": "already_tested_component",
            },
            {
                "kind": "prior_weak_component",
                "path": "factor_research/research/r632b_untested_factor_screen_result.json",
                "sha256": "sha256:2c1ac95c4b1ae6fa097a7b869763d676b7f3aabcf14c0f7bf8fe2df5f3d4e66a",
            },
            {
                "kind": "r661a_prior_component_label_amendment",
                "path": (
                    "factor_research/research/r661a_prior_component_label_amendment_2026-12-10.json"
                ),
                "sha256": "sha256:85bfb757aa2a2dc4a438559e84e0b414210e293c3487c83ffd1d6a10f1fad7ff",
            },
            {
                "kind": "prior_statistical_negative",
                "path": "factor_research/research/r429_financial_quality_gap_2026-11-22.json",
                "sha256": "sha256:c754f7eaa53fcc8e6e6e5018135df43bf63082546b4d0561d61381f77d80c672",
            },
            {
                "kind": "prior_statistical_negative",
                "path": "factor_research/research/r431_financial_marginal_ic_2026-11-22.json",
                "sha256": "sha256:79914be594d66dc985a946a39f3bcfcf3c812a5fe1991f432d8c82776f622e15",
            },
        ),
    },
    {
        "key": "payables",
        "factor_id": "payables_to_cogs_ttm",
        "label": "应付款/营业成本(TTM)",
        "direction": "low",
        "weight": CANDIDATE_WEIGHT,
        "r661a_disposition": "weak_diagnostic",
        "coverage_full": 0.836766,
        "train_partial_ic": 0.005023,
        "train_partial_nw_t": 0.571544,
        "manifest_definition_fingerprint": (
            "sha256:5a177e82fb03a234529d629503987d53d522875f60cde82211fdddde19cc03f4"
        ),
        "expected_resolver_fingerprint": (
            "sha256:2fac641ba2bab922b479ccf74c7ab236d9de6417352bb94654b8e125929c0757"
        ),
        "rationale": (
            "R664 payables: R661A weak_diagnostic；coverage 0.836766，train partial IC 0.005023 / "
            "NW t 0.571544。R393 旧 300 股票样本 coverage 50.61% 且 statistical_rejected，"
            "R429/R431 无合格边际 IC；本轮为 K7 基线复验，不是首次发现。null/NaN 保持 null，"
            "源零值保留；固定 0.05 raw/residual 研究预算，research_only/watch，不激活。"
        ),
        "evidence": (
            {
                "kind": "prior_statistical_rejection",
                "path": "factor_research/research/r393_financial_structure_2026-11-22.json",
                "sha256": "sha256:310b8815949f1a9db0fe568c1035a2a148dc48eba1802c3c2a6419674d0a7f2b",
                "old_sample_coverage": "0.506053",
                "status": "statistical_rejected",
            },
            {
                "kind": "prior_statistical_negative",
                "path": "factor_research/research/r429_financial_quality_gap_2026-11-22.json",
                "sha256": "sha256:c754f7eaa53fcc8e6e6e5018135df43bf63082546b4d0561d61381f77d80c672",
            },
            {
                "kind": "prior_statistical_negative",
                "path": "factor_research/research/r431_financial_marginal_ic_2026-11-22.json",
                "sha256": "sha256:79914be594d66dc985a946a39f3bcfcf3c812a5fe1991f432d8c82776f622e15",
            },
        ),
    },
)


def _normalize_data_dir(data_dir: Path) -> Path:
    """Accept either the data root or its factor_research child as the input path."""
    candidate = Path(data_dir).expanduser().resolve()
    if (candidate / "factor_research").is_dir():
        return candidate
    if candidate.name == "factor_research" and (candidate.parent / "ext_data").is_dir():
        return candidate.parent
    return candidate


def _build_resolver(data_dir: Path) -> Any:
    """Build a resolver with ext specs explicitly present in the isolated registry.

    ``ReferenceResolver.from_current`` already calls ``ensure_synced`` before it
    opens its own ``isolated_registry``.  In a clean process, however, a nested
    caller that opens ``isolated_registry`` first blocks the lazy ext sync inside
    ``all_factors``.  Registering ``ext_factor_specs`` explicitly here makes the
    binding independent of that process-global lazy-sync state.
    """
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
    """Independent resolver construction used only to cross-check the binding."""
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


def _resolver_fingerprints(resolver: Any, factor_ids: Sequence[str]) -> dict[str, str]:
    out: dict[str, str] = {}
    for factor_id in factor_ids:
        resolved = resolver.resolve(factor_id)
        if resolved.reference_kind != "registered_factor" or not resolved.definition_fingerprint:
            raise RuntimeError(f"R664 resolver binding is dangling: {factor_id}")
        out[factor_id] = str(resolved.definition_fingerprint)
    return out


def _independent_resolver_fingerprints(data_dir: Path) -> dict[str, str]:
    data_dir = _normalize_data_dir(data_dir)
    factor_ids = [str(candidate["factor_id"]) for candidate in CANDIDATES]
    primary = _resolver_fingerprints(_build_resolver(data_dir), factor_ids)
    independent = _resolver_fingerprints(_direct_resolver(data_dir), factor_ids)
    if primary != independent:
        raise RuntimeError(
            "R664 resolver fingerprints disagree between independent bindings: "
            f"{primary} != {independent}"
        )
    return primary


def _sha256_token(path: Path) -> str:
    return f"sha256:{hashlib.sha256(Path(path).read_bytes()).hexdigest()}"


def _verify_file(data_dir: Path, relative_path: str, expected: str) -> str:
    path = data_dir / relative_path
    if not path.is_file():
        raise FileNotFoundError(f"R664 evidence file is missing: {path}")
    actual = _sha256_token(path)
    if actual != expected:
        raise RuntimeError(f"R664 evidence hash changed: {relative_path}: {actual} != {expected}")
    return actual


def _materialize_evidence(data_dir: Path, item: Mapping[str, Any]) -> dict[str, Any]:
    actual = _verify_file(data_dir, str(item["path"]), str(item["sha256"]))
    return {**item, "sha256": actual}


def _verify_frozen_versions(data_dir: Path) -> None:
    versions = data_dir / "factor_research" / "sets" / SET_ID / "versions"
    for version, expected in FROZEN_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing frozen R664 factor-set version: {path}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError(
                f"R664 must not modify frozen factor-set v{version}: {actual} != {expected}"
            )


def _load_r661a_rows(data_dir: Path) -> dict[str, dict[str, Any]]:
    path = data_dir / R661A_RESULT_PATH
    _verify_file(data_dir, R661A_RESULT_PATH, R661A_RESULT_SHA256)
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("research_id") != "R661A":
        raise RuntimeError("R664 source result is not R661A")
    return {
        str(row["factor_id"]): row
        for row in (payload.get("metrics") or {}).get("factor_table") or []
    }


def _verify_candidate_lineage(
    rows: Mapping[str, Mapping[str, Any]],
    *,
    candidate: Mapping[str, Any],
) -> None:
    factor_id = str(candidate["factor_id"])
    row = rows.get(factor_id)
    if row is None:
        raise RuntimeError(f"R661A factor table missing R664 candidate: {factor_id}")
    checks = (
        row.get("disposition") == candidate["r661a_disposition"],
        row.get("selected_direction") == candidate["direction"],
        row.get("declared_direction") == candidate["direction"],
        float(row.get("coverage_full") or 0.0) == float(candidate["coverage_full"]),
        float(row.get("train_partial_ic") or 0.0) == float(candidate["train_partial_ic"]),
        float(row.get("train_partial_nw_t") or 0.0) == float(candidate["train_partial_nw_t"]),
    )
    if not all(checks):
        raise RuntimeError(f"R661A candidate lineage changed: {factor_id}: {checks}")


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
        "r664_r661a_kline_daily_enriched_tree_sha256": f"sha256:{R661A_KLINE_TREE}",
        "r664_r661a_ext_v8_cutoff_tree_sha256": f"sha256:{R661A_EXT_TREE}",
        "r664_r661a_baseline_score_full_sha256": f"sha256:{R661A_BASELINE_SCORE}",
    }


def _verify_manifest_definitions(data_dir: Path) -> None:
    _verify_file(data_dir, MANIFEST_PATH, MANIFEST_SHA256)
    payload = json.loads((data_dir / MANIFEST_PATH).read_text(encoding="utf-8"))
    records = {str(row["factor_id"]): row for row in payload.get("records") or []}
    for candidate in CANDIDATES:
        factor_id = str(candidate["factor_id"])
        record = records.get(factor_id)
        if record is None:
            raise RuntimeError(f"R664 manifest missing candidate: {factor_id}")
        if record.get("definition_fingerprint") != candidate["manifest_definition_fingerprint"]:
            raise RuntimeError(f"R664 manifest fingerprint changed: {factor_id}")


def _build_member(
    data_dir: Path,
    *,
    candidate: Mapping[str, Any],
    resolver: Any,
    resolver_fingerprints: Mapping[str, str],
) -> SetMember:
    factor_id = str(candidate["factor_id"])
    resolved = resolver.resolve(factor_id)
    if resolved.reference_kind != "registered_factor" or resolved.factor_version is None:
        raise RuntimeError(f"R664 candidate is not a registered factor: {factor_id}")
    computed = str(resolver_fingerprints[factor_id])
    if computed != resolved.definition_fingerprint:
        raise RuntimeError(
            "R664 resolver binding changed between checks: "
            f"{factor_id}: {computed} != {resolved.definition_fingerprint}"
        )
    if computed != candidate["expected_resolver_fingerprint"]:
        raise RuntimeError(
            "R664 resolver fingerprint differs from the frozen candidate audit: "
            f"{factor_id}: {computed} != {candidate['expected_resolver_fingerprint']}"
        )
    evidence: list[dict[str, Any]] = [
        _materialize_evidence(data_dir, item) for item in _GLOBAL_EVIDENCE
    ]
    evidence.append(
        {
            "kind": "manifest_definition",
            "path": MANIFEST_PATH,
            "sha256": MANIFEST_SHA256,
            "factor_id": factor_id,
            "definition_fingerprint": candidate["manifest_definition_fingerprint"],
        }
    )
    evidence.append(
        {
            "kind": "resolver_taxonomy",
            "path": TAXONOMY_PATH,
            "sha256": TAXONOMY_SHA256,
        }
    )
    evidence.extend(
        _materialize_evidence(data_dir, item) for item in candidate.get("evidence") or ()
    )
    return SetMember(
        factor_id=factor_id,
        factor_version=resolved.factor_version,
        definition_fingerprint=str(resolved.definition_fingerprint),
        reference_kind="registered_factor",
        role="alpha",
        membership_status="watch",
        direction=str(candidate["direction"]),
        weight=float(candidate["weight"]),
        research_only=True,
        rationale=str(candidate["rationale"]),
        evidence_refs=evidence,
    )


def _scope() -> dict[str, str]:
    return {
        "active_version": "null",
        "asset_type": "stock",
        "base_set_id": "core_v1",
        "base_set_version": "2",
        "historical_pit_claim": "false",
        "research_only": "true",
        "strategy_layer_rule": (
            "R659A p10/c3 execution; R657A K7 cash-quality 0.25 prepared base; "
            "R664 fixed 0.05 raw/residual and 0.10 raw blend; watch only"
        ),
        "survivorship_bias": "acknowledged",
        "universe": "hs300_current",
        "weight_semantics": "research_overlay_weight_1p5_not_normalized_active_portfolio",
        "r664_candidate_directions": (
            "price_delay=low_reverse_of_R209_high; "
            "core_earnings=high_same_axis_as_uf_core_earnings_quality; payables=low"
        ),
        "r664_candidate_weight_single": "0.05",
        "r664_candidate_weight_blend_total": "0.10",
        "r664_missing_policy": "no_zero_fill",
        "r664_source_zero_policy": "preserve_source_zero_no_extra_fill",
        "r664_variant_families": (
            "three raw 0.05; three core-residual 0.05; one available raw blend total 0.10"
        ),
        "r664_novelty_disclosure": (
            "price_delay=reverse_reuse_of_R209_high_not_new_alpha; "
            "core_earnings=same_axis_as_uf_core_earnings_quality_not_independent_new_axis; "
            "payables=prior_R393_R429_R431_statistical_negatives_disclosed"
        ),
        "r664_source_panel_sha256": R661A_RESULT_SHA256,
        "r664_resolver_taxonomy_sha256": TAXONOMY_SHA256,
        "r664_resolver_manifest_sha256": MANIFEST_SHA256,
        "r664_price_delay_ext_config_sha256": EXT_CONFIG_SHA256,
    }


def _version_with_content_hash(payload: Mapping[str, Any]) -> FactorSetVersion:
    draft = FactorSetVersion.model_validate({**payload, "content_sha256": "sha256:" + "0" * 64})
    digest = content_hash(_version_hash_payload(draft.model_dump(mode="json")), "content_sha256")
    version = draft.model_copy(update={"content_sha256": digest})
    if (
        content_hash(_version_hash_payload(version.model_dump(mode="json")), "content_sha256")
        != digest
    ):
        raise RuntimeError("R664 factor-set content hash did not stabilize")
    return version


def _audit_evidence_path(path: Path, *, data_dir: Path) -> str:
    root = _project_root()
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(data_dir.resolve()))
    except ValueError:
        pass
    try:
        return f"../{resolved.relative_to(root)}"
    except ValueError as exc:
        raise ValueError("candidate audit must live inside the project directory") from exc


def build_version(
    data_dir: Path | None = None,
    *,
    created_at: str | None = None,
    candidate_audit: Path | None = None,
) -> FactorSetVersion:
    """Build v7 in memory without touching the set head or ResearchLedger."""
    data_dir = _normalize_data_dir(Path(data_dir or (_project_root() / "data")))
    _verify_frozen_versions(data_dir)
    resolver_fingerprints = _independent_resolver_fingerprints(data_dir)
    resolver = _build_resolver(data_dir)
    store = FactorSetStore(data_dir, resolver=resolver)
    parent = store.load_version(SET_ID, PARENT_VERSION)
    if parent.content_sha256 != V4_CONTENT_SHA256:
        raise RuntimeError(f"R664 parent v4 content hash changed: {parent.content_sha256}")
    if parent.version != PARENT_VERSION:
        raise RuntimeError("R664 parent version mismatch")

    catalog = load_latest_catalog(data_dir)
    if catalog is None or catalog.snapshot_id != CATALOG_SNAPSHOT_ID:
        raise RuntimeError("R664 catalog snapshot changed")
    _verify_manifest_definitions(data_dir)

    rows = _load_r661a_rows(data_dir)
    members: list[SetMember] = list(parent.members)
    for candidate in CANDIDATES:
        _verify_candidate_lineage(rows, candidate=candidate)
        members.append(
            _build_member(
                data_dir,
                candidate=candidate,
                resolver=resolver,
                resolver_fingerprints=resolver_fingerprints,
            )
        )

    scope = _scope()
    scope.update(_verify_r661a_input_binding(data_dir))
    if candidate_audit is not None:
        audit_path = Path(candidate_audit)
        if not audit_path.is_file():
            raise FileNotFoundError(f"R664 candidate audit is missing: {audit_path}")
        audit_sha = _sha256_token(audit_path)
        sidecar = audit_path.with_name(audit_path.name + ".sha256")
        if sidecar.is_file():
            parts = sidecar.read_text(encoding="ascii").split()
            if len(parts) < 2 or parts[0] != audit_sha.removeprefix("sha256:"):
                raise RuntimeError("R664 candidate audit sidecar does not match its file")
        scope["r664_candidate_audit_sha256"] = audit_sha
        audit_ref = {
            "kind": "candidate_binding_audit",
            "path": _audit_evidence_path(audit_path, data_dir=data_dir),
            "sha256": audit_sha,
        }
        members = [
            member.model_copy(update={"evidence_refs": [*member.evidence_refs, audit_ref]})
            if member.factor_id in {candidate["factor_id"] for candidate in CANDIDATES}
            else member
            for member in members
        ]

    payload = {
        "schema_version": 1,
        "set_id": SET_ID,
        "version": VERSION,
        "parent_version": PARENT_VERSION,
        "created_at": created_at or utc_now(),
        "created_by": "research",
        "change_reason": (
            "R664 登记 R661A 三个统计候选的 research-only watch v7；parent v4，"
            "固定单轴 0.05、blend 0.10，null/NaN 不填零；core_earnings 显式标注 "
            "same_axis_as=uf_core_earnings_quality，不修改 v1-v6、head 与 ledger。"
        ),
        "catalog_snapshot_id": catalog.snapshot_id,
        "scope": scope,
        "members": [member.model_dump(mode="json") for member in members],
        "preflight": {
            "reference_status": "pass",
            "role_asset_scale_status": "pass",
            "weight_status": "pass",
            "catalog_snapshot_id": catalog.snapshot_id,
        },
    }
    version = _version_with_content_hash(payload)
    store._validate_members(version.members, active_head=False)
    if store.stale_reasons(version):
        raise RuntimeError(f"R664 factor-set members are stale: {store.stale_reasons(version)}")
    return version


def write_version(
    version: FactorSetVersion,
    data_dir: Path | None = None,
) -> tuple[Path, str]:
    data_dir = _normalize_data_dir(Path(data_dir or (_project_root() / "data")))
    path = data_dir / "factor_research" / "sets" / SET_ID / "versions" / f"v{VERSION:04d}.json"
    if path.exists():
        raise FileExistsError(f"refusing to overwrite existing R664 factor-set version: {path}")
    atomic_write_json(path, version)
    digest = atomic_write_sidecar(path)
    return path, digest


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--created-at", default=None)
    parser.add_argument(
        "--candidate-audit",
        type=Path,
        default=None,
        help="optional delivered R664 candidate-binding audit markdown to bind by content hash",
    )
    args = parser.parse_args(argv)
    data_dir = _normalize_data_dir(Path(args.data_dir or (_project_root() / "data")))
    version = build_version(
        data_dir,
        created_at=args.created_at,
        candidate_audit=args.candidate_audit,
    )
    path, digest = write_version(version, data_dir)
    print(
        json.dumps(
            {
                "path": str(path),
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
