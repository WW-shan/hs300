#!/usr/bin/env python3
"""Register the R683 accrual watch candidate as research-only v10.

The version is created through :meth:`FactorSetStore.create_version`, which
requires the v5-v9 ledger gap to be repaired first.  This script never moves
the shared watch head, creates an active version, or publishes portfolio
evidence/orders/paper targets/scheduled tasks.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
for directory in (ROOT / "scripts", ROOT / "backend"):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

import register_r668_research_factor_set as shared  # noqa: E402

from app.factor_research.catalog import load_latest_catalog  # noqa: E402
from app.factor_research.ledger import ResearchLedger  # noqa: E402
from app.factor_research.locking import atomic_write_sidecar  # noqa: E402
from app.factor_research.models import SetMember  # noqa: E402
from app.factor_research.sets import FactorSetStore  # noqa: E402

SET_ID = "research_ep_gated_v1"
VERSION = 10
PARENT_VERSION = 4
EXPECTED_HEAD_SHA256 = "sha256:19b4ae3f1becf7666a5e17c62f607d52752c64b6a7b84c4d80030390d4762168"
V4_CONTENT_SHA256 = "sha256:217d942e8f646bc527451fa541a5aea1b8ca0b18c0a5d8cf0477b1642e6707f1"
CATALOG_SNAPSHOT_ID = "sha256:dbd6402def42df5d1ba6dba509e72493e54db401ea7acad6a13cc6edee418f83"
CATALOG_DEFINITION_FINGERPRINT = (
    "sha256:22388ae5e82667f6b4e7c7747a0692209a779e85023a74cb066326830ea78623"
)
EXPECTED_RESOLVER_FINGERPRINT = (
    "sha256:abdf936cafa87d85f0d7c11af33839ac89e0dd9275bab06848f70bc406ecf2a7"
)
FACTOR_ID = "accrual"
DIRECTION = "low"
WEIGHT = 0.05

MANIFEST_PATH = "factor_research/catalog/library_manifest_2026-12-03_v2.json"
MANIFEST_SHA256 = "sha256:3b6a63368dbf21db3a5e85a18e5f1fbd09f5c22ebb8bc55df04af83732e19ddc"
TAXONOMY_PATH = "factor_research/catalog/field_taxonomy.json"
TAXONOMY_SHA256 = "sha256:cef875a73d6303dfd78748d6cfe14acef79c33734c7fe70b497965ef021d6afb"

R683_RESULT_PATH = "factor_research/research/r683_accrual_result.json"
R683_RESULT_SHA256 = "sha256:40f84164dc0d4b708d4b830688cb65cac98122c79111ad794e017a07bff3c133"
R683_PREREG_PATH = "factor_research/research/r683_accrual_preregistration.json"
R683_PREREG_SHA256 = "sha256:e08523ee28bcdae0bb3bd27addbea066da30493bd0566448f7785a1eeea5b757"
R683_MARKDOWN_PATH = "factor_research/research/r683_accrual_result.md"
R683_MARKDOWN_SHA256 = "sha256:7691b041156f35a13d8f4f37ce9eee6ac07c894f47dcf6ab8c510df03ace1aed"
R683_RUNNER_PATH = "scripts/research_r683_accrual_residual.py"
R683_RUNNER_SHA256 = "6c5fc90968d6fd63e1d26f69db85f9932671af63485d634a4f2a53d52e5cccff"

FROZEN_VERSION_FILE_SHA256 = {
    1: "7403fc541694c25a0d86d7125438608a4ffabab95a891e6f6522297a31f8322d",
    2: "64492af059ecc31a2ad80756e888d41d937303286256d70d2ec19b3752e01501",
    3: "2df54b700153662fc624df0bb30b07aac651c2ea1b1afe703660b02cda5b3c82",
    4: "99c9039b522ebf247102b9fa6359741032e424e0c78224423fc03aa60ed5bdd7",
    5: "896cd710e9272127b0c988cea9891a558dad82fc014cd0da60882855921685b8",
    6: "c782fb6ebf7c96d0c4ed6c820699e7e20fab625ad2de0d49b53511dfd17876de",
    7: "e9a219988878aadfc5bc3428cb2d10d2f76b64e861a1ac2e1ee1bf9c036045c1",
    8: "6ef51e3fb49c0e2531c5a3d67ea293c5a1e0e7e155a786c92f318930f8e1403b",
    9: "b35f4d885cacc1da49da54f8bbddb227e9824222335640129826d13cfbce3f40",
}

EXPECTED_MEMBER_IDS = ("uf_ep_roe_pb", "uf_cash_quality")


def _normalize_data_dir(data_dir: Path) -> Path:
    candidate = Path(data_dir).expanduser().resolve()
    if (candidate / "factor_research").is_dir():
        return candidate
    if candidate.name == "factor_research" and (candidate.parent / "ext_data").is_dir():
        return candidate.parent
    return candidate


def _sha256_token(path: Path) -> str:
    return f"sha256:{hashlib.sha256(Path(path).read_bytes()).hexdigest()}"


def _verify_file(data_dir: Path, relative_path: str, expected: str) -> str:
    path = data_dir / relative_path
    if not path.is_file():
        raise FileNotFoundError(f"R683 evidence file is missing: {path}")
    actual = _sha256_token(path)
    if actual != expected:
        raise RuntimeError(f"R683 evidence hash changed: {relative_path}: {actual} != {expected}")
    return actual


def _verify_project_file(relative_path: str, expected: str) -> str:
    path = (ROOT / relative_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"R683 project evidence file is missing: {path}")
    actual = _sha256_token(path)
    if actual != expected:
        raise RuntimeError(
            f"R683 project evidence hash changed: {relative_path}: {actual} != {expected}"
        )
    return actual


def _data_evidence(data_dir: Path, relative_path: str, expected: str, kind: str) -> dict[str, Any]:
    actual = _verify_file(data_dir, relative_path, expected)
    return {"kind": kind, "path": relative_path, "sha256": actual}


def _project_evidence(
    data_dir: Path,
    relative_path: str,
    expected: str,
    kind: str,
) -> dict[str, Any]:
    actual = _verify_project_file(relative_path, expected)
    return {
        "kind": kind,
        "path": shared._evidence_path((ROOT / relative_path).resolve(), data_dir=data_dir),
        "sha256": actual,
    }


def _check_equal(actual: Any, expected: Any, label: str) -> None:
    if actual != expected:
        raise RuntimeError(f"R683 source contract changed: {label}: {actual!r} != {expected!r}")


def _load_r683_sources(data_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    _verify_file(data_dir, MANIFEST_PATH, MANIFEST_SHA256)
    _verify_file(data_dir, TAXONOMY_PATH, TAXONOMY_SHA256)
    _verify_file(data_dir, R683_RESULT_PATH, R683_RESULT_SHA256)
    _verify_file(data_dir, R683_PREREG_PATH, R683_PREREG_SHA256)
    _verify_file(data_dir, R683_MARKDOWN_PATH, R683_MARKDOWN_SHA256)
    _verify_project_file(R683_RUNNER_PATH, f"sha256:{R683_RUNNER_SHA256}")

    result = json.loads((data_dir / R683_RESULT_PATH).read_text(encoding="utf-8"))
    prereg = json.loads((data_dir / R683_PREREG_PATH).read_text(encoding="utf-8"))
    _check_equal(result.get("research_id"), "R683", "result.research_id")
    _check_equal(result.get("research_type"), "diagnostic_simulation", "result.research_type")
    _check_equal(result.get("conclusion"), "diagnostic_only", "result.conclusion")
    _check_equal(result.get("runner"), R683_RUNNER_PATH, "result.runner")
    _check_equal(result.get("runner_sha256"), R683_RUNNER_SHA256, "result.runner_sha256")
    _check_equal(
        result.get("output_policy"),
        {
            "active_version": None,
            "orders_generated": False,
            "paper_target_generated": False,
            "production_enabled": False,
        },
        "result.output_policy",
    )

    gates = result.get("gate_results") or {}
    _check_equal(gates.get("active_version"), None, "gate_results.active_version")
    _check_equal(
        gates.get("selected_variant"),
        "accrual_low_rank_core_residual_w0p05",
        "gate_results.selected_variant",
    )
    _check_equal(gates.get("selection_eligible"), True, "gate_results.selection_eligible")
    _check_equal(gates.get("validation_confirmed"), False, "gate_results.validation_confirmed")
    _check_equal(gates.get("validation_status"), "not_confirmed", "gate_results.validation_status")

    metrics = result.get("metrics") or {}
    candidate = metrics.get("candidate_binding") or {}
    _check_equal(candidate.get("factor_id"), FACTOR_ID, "candidate_binding.factor_id")
    _check_equal(candidate.get("direction"), DIRECTION, "candidate_binding.direction")
    _check_equal(
        candidate.get("definition_fingerprint"),
        CATALOG_DEFINITION_FINGERPRINT,
        "candidate_binding.definition_fingerprint",
    )
    _check_equal(candidate.get("pit_status"), "verified", "candidate_binding.pit_status")
    _check_equal(
        candidate.get("future_data_status"), "clear", "candidate_binding.future_data_status"
    )
    _check_equal(candidate.get("coverage_full"), 1.0, "candidate_binding.coverage_full")
    coverage = candidate.get("coverage_windows") or {}
    for window in ("full", "train", "validation", "recent"):
        _check_equal(coverage.get(window), 1.0, f"candidate_binding.coverage_windows.{window}")

    selection = metrics.get("selection") or {}
    point = selection.get("selected_point") or {}
    _check_equal(
        selection.get("selected_variant"),
        "accrual_low_rank_core_residual_w0p05",
        "selection.selected_variant",
    )
    _check_equal(selection.get("selection_eligible"), True, "selection.selection_eligible")
    _check_equal(point.get("factor_id"), FACTOR_ID, "selection.selected_point.factor_id")
    _check_equal(point.get("direction"), DIRECTION, "selection.selected_point.direction")
    _check_equal(point.get("mode"), "rank-core-residual", "selection.selected_point.mode")
    _check_equal(point.get("candidate_weight"), WEIGHT, "selection.selected_point.candidate_weight")
    if float(point.get("mean_incremental_excess_annual", 0.0)) <= 0.0:
        raise RuntimeError("R683 source is not a positive train winner")
    if float(point.get("compounded_incremental_return", 0.0)) <= 0.0:
        raise RuntimeError("R683 source is not a positive train winner")

    validation = selection.get("validation_confirmation") or {}
    _check_equal(
        validation.get("status"), "not_confirmed", "selection.validation_confirmation.status"
    )
    _check_equal(
        validation.get("validation_confirmed"),
        False,
        "selection.validation_confirmation.validation_confirmed",
    )
    if float(validation.get("selected_validation_excess", 0.0)) >= 0.0:
        raise RuntimeError("R683 validation is unexpectedly confirmed")

    raw_residual = metrics.get("raw_residual_daily_rank_correlation") or {}
    raw_mean = float(raw_residual.get("mean", 0.0))
    if not math.isclose(raw_mean, 0.9968654401820599, rel_tol=0.0, abs_tol=1e-12):
        raise RuntimeError(f"R683 raw/residual rank correlation changed: {raw_mean!r}")

    _check_equal(prereg.get("research_id"), "R683", "prereg.research_id")
    _check_equal(prereg.get("research_type"), "diagnostic_simulation", "prereg.research_type")
    _check_equal(prereg.get("runner"), R683_RUNNER_PATH, "prereg.runner")
    _check_equal(prereg.get("runner_sha256"), R683_RUNNER_SHA256, "prereg.runner_sha256")
    parameters = prereg.get("parameters") or {}
    _check_equal(
        parameters.get("candidate_variant"),
        "accrual_low_rank_core_residual_w0p05",
        "prereg.candidate_variant",
    )
    candidate_policy = parameters.get("candidate_policy") or {}
    _check_equal(candidate_policy.get("factor_id"), FACTOR_ID, "prereg.candidate_policy.factor_id")
    _check_equal(candidate_policy.get("direction"), DIRECTION, "prereg.candidate_policy.direction")
    _check_equal(candidate_policy.get("mode"), "rank-core-residual", "prereg.candidate_policy.mode")
    _check_equal(
        candidate_policy.get("candidate_weight"), WEIGHT, "prereg.candidate_policy.candidate_weight"
    )
    _check_equal(candidate_policy.get("raw_variant"), False, "prereg.candidate_policy.raw_variant")
    _check_equal(candidate_policy.get("blend"), False, "prereg.candidate_policy.blend")
    _check_equal(candidate_policy.get("state_gate"), False, "prereg.candidate_policy.state_gate")
    _check_equal(prereg.get("output_policy"), result.get("output_policy"), "prereg.output_policy")
    return result, prereg


def _accrual_member(data_dir: Path) -> SetMember:
    return SetMember(
        factor_id=FACTOR_ID,
        factor_version=1,
        definition_fingerprint=EXPECTED_RESOLVER_FINGERPRINT,
        reference_kind="registered_factor",
        role="alpha",
        membership_status="watch",
        direction=DIRECTION,
        weight=WEIGHT,
        research_only=True,
        rationale=(
            "R683 accrual low rank-core-residual w0.05: train winner "
            "(mean incremental excess annual +1.183373pp; compounded incremental return "
            "+4.311562%), validation not_confirmed (selected absolute excess -4.278622% "
            "vs control -4.897440%; selected-minus-control +0.618818pp), full 2x "
            "candidate improves annualized return/excess and MDD. Same cash_quality "
            "axis as uf_cash_quality and R657A K7 cash-quality 0.25; raw/residual "
            "daily rank correlation 0.996865, not an independent confirmation sample. "
            "Research-only watch; no active, orders, paper target or production claim."
        ),
        evidence_refs=[
            _data_evidence(
                data_dir,
                R683_RESULT_PATH,
                R683_RESULT_SHA256,
                "diagnostic_simulation_result",
            ),
            _data_evidence(
                data_dir,
                R683_PREREG_PATH,
                R683_PREREG_SHA256,
                "diagnostic_simulation_preregistration",
            ),
            _data_evidence(
                data_dir,
                R683_MARKDOWN_PATH,
                R683_MARKDOWN_SHA256,
                "diagnostic_simulation_markdown",
            ),
            _project_evidence(
                data_dir,
                R683_RUNNER_PATH,
                f"sha256:{R683_RUNNER_SHA256}",
                "upstream_runner_source",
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
        ],
    )


def build_members(data_dir: Path | None = None) -> list[SetMember]:
    data_dir = _normalize_data_dir(Path(data_dir or ROOT / "data"))
    _load_r683_sources(data_dir)
    resolver = shared._build_resolver(data_dir)
    direct = shared._direct_resolver(data_dir)
    primary = shared._resolver_fingerprint(resolver, FACTOR_ID)
    independent = shared._resolver_fingerprint(direct, FACTOR_ID)
    if primary != independent:
        raise RuntimeError(
            f"R683 independent resolver fingerprints disagree: {primary} != {independent}"
        )
    if primary != EXPECTED_RESOLVER_FINGERPRINT:
        raise RuntimeError(
            f"R683 resolver fingerprint changed: {primary} != {EXPECTED_RESOLVER_FINGERPRINT}"
        )
    store = FactorSetStore(data_dir, resolver=resolver)
    parent = store.load_version(SET_ID, PARENT_VERSION)
    if parent.content_sha256 != V4_CONTENT_SHA256:
        raise RuntimeError("R683 parent v4 content hash changed")
    member_ids = tuple(member.factor_id for member in parent.members)
    if member_ids != EXPECTED_MEMBER_IDS:
        raise RuntimeError(f"R683 parent v4 members changed: {member_ids}")
    for member in parent.members:
        resolved = resolver.resolve(member.factor_id)
        if (
            resolved.reference_kind != "registered_factor"
            or resolved.factor_version != member.factor_version
            or resolved.definition_fingerprint != member.definition_fingerprint
        ):
            raise RuntimeError(f"R683 parent member resolver binding changed: {member.factor_id}")
    members = [*parent.members, _accrual_member(data_dir)]
    store._validate_members(members, active_head=False)
    return members


def build_scope(data_dir: Path | None = None) -> dict[str, str]:
    data_dir = _normalize_data_dir(Path(data_dir or ROOT / "data"))
    result, _ = _load_r683_sources(data_dir)
    selection = result["metrics"]["selection"]
    point = selection["selected_point"]
    validation = selection["validation_confirmation"]
    raw_mean = result["metrics"]["raw_residual_daily_rank_correlation"]["mean"]
    folds = point["fold_incremental_excess_annual"]
    return {
        "active_version": "null",
        "asset_type": "stock",
        "base_set_id": "core_v1",
        "base_set_version": "2",
        "historical_pit_claim": "false",
        "research_only": "true",
        "survivorship_bias": "acknowledged",
        "universe": "fixed_r661a_283",
        "weight_semantics": "research_overlay_weight_1p5_not_normalized_active_portfolio",
        "strategy_layer_rule": (
            "R659A p10/c3; R657A K7 cash-quality 0.25; "
            "R683 accrual low rank-core-residual 0.05 watch; research-only"
        ),
        "r683_candidate_factor_id": FACTOR_ID,
        "r683_candidate_direction": DIRECTION,
        "r683_candidate_weight": "0.05",
        "r683_candidate_catalog_definition_fingerprint": CATALOG_DEFINITION_FINGERPRINT,
        "r683_candidate_resolver_fingerprint": EXPECTED_RESOLVER_FINGERPRINT,
        "r683_variant_family": "rank_core_residual_w0p05",
        "r683_missing_policy": "no_zero_fill",
        "r683_execution_budget": (
            "12 new formal runs + 12 R673 equal control manifest replays = 24; "
            "top_rank=20 hold=60 stop=-0.12 equal open_t+1 p10/c3; no leverage"
        ),
        "r683_selected_variant": "accrual_low_rank_core_residual_w0p05",
        "r683_selection_eligible": "true",
        "r683_validation_status": "not_confirmed",
        "r683_validation_selected_excess": f"{validation['selected_validation_excess'] * 100:.6f}%",
        "r683_validation_control_excess": f"{validation['control_validation_excess'] * 100:.6f}%",
        "r683_validation_selected_minus_control": f"{validation['selected_minus_control'] * 100:.6f}pp",
        "r683_validation_disclosure": (
            "selected absolute annual excess remains negative; validation not_confirmed, "
            "watch only; recent is disclosure only"
        ),
        "r683_train_mean_incremental_excess_annual": (
            f"{point['mean_incremental_excess_annual'] * 100:.6f}pp"
        ),
        "r683_train_compounded_incremental_return": (
            f"{point['compounded_incremental_return'] * 100:.6f}%"
        ),
        "r683_train_fold_incremental_excess_annual": (
            "F1={:.6f}pp;F2={:.6f}pp;F3={:.6f}pp".format(
                folds["f1"] * 100,
                folds["f2"] * 100,
                folds["f3"] * 100,
            )
        ),
        "r683_train_worst_fold_mdd": f"{point['worst_fold_max_drawdown'] * 100:.4f}%",
        "r683_raw_residual_daily_rank_correlation": f"{raw_mean:.6f}",
        "r683_same_axis_disclosure": (
            "same cash_quality axis as uf_cash_quality and R657A K7 cash-quality 0.25; "
            "not an independent confirmation sample"
        ),
        "r683_prior_negative_knowledge": (
            "R682,R681,R680,R679,R678,R677A,R676V5,R661A,R673A,R657A"
        ),
        "r683_source_result_path": R683_RESULT_PATH,
        "r683_source_result_sha256": R683_RESULT_SHA256,
        "r683_source_prereg_path": R683_PREREG_PATH,
        "r683_source_prereg_sha256": R683_PREREG_SHA256,
        "r683_source_markdown_path": R683_MARKDOWN_PATH,
        "r683_source_markdown_sha256": R683_MARKDOWN_SHA256,
        "r683_runner_path": R683_RUNNER_PATH,
        "r683_runner_sha256": f"sha256:{R683_RUNNER_SHA256}",
        "r683_resolver_taxonomy_sha256": TAXONOMY_SHA256,
        "r683_resolver_manifest_sha256": MANIFEST_SHA256,
    }


def _verify_frozen_versions(data_dir: Path) -> None:
    versions = data_dir / "factor_research" / "sets" / SET_ID / "versions"
    for version, expected in FROZEN_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        if not path.is_file():
            raise FileNotFoundError(f"missing frozen factor-set version: {path}")
        actual = hashlib.sha256(path.read_bytes()).hexdigest()
        if actual != expected:
            raise RuntimeError(
                f"R683 must not modify frozen factor-set v{version}: {actual} != {expected}"
            )


def preflight(data_dir: Path | None = None) -> dict[str, Any]:
    data_dir = _normalize_data_dir(Path(data_dir or ROOT / "data"))
    _verify_frozen_versions(data_dir)
    catalog = load_latest_catalog(data_dir)
    if catalog is None or catalog.snapshot_id != CATALOG_SNAPSHOT_ID:
        raise RuntimeError("R683 catalog snapshot changed")

    version_path = (
        data_dir / "factor_research" / "sets" / SET_ID / "versions" / f"v{VERSION:04d}.json"
    )
    if version_path.exists():
        raise RuntimeError(f"R683 target version already exists: {version_path}")

    records = ResearchLedger(data_dir).records()
    existing_versions = [
        int(record.set_version)
        for record in records
        if record.set_id == SET_ID
        and record.operation == "set_version_created"
        and record.set_version is not None
    ]
    missing = sorted(set(range(1, VERSION)) - set(existing_versions))
    if missing:
        raise RuntimeError(
            f"R683 requires the v5-v9 ledger repair first; missing version records: {missing}"
        )
    if VERSION in existing_versions:
        raise RuntimeError("R683 target version already exists in the ledger")

    store = FactorSetStore(data_dir, resolver=shared._build_resolver(data_dir))
    head = store.head(SET_ID)
    if head is None:
        raise RuntimeError("R683 set head is missing")
    token = store._head_token(head)
    if token != EXPECTED_HEAD_SHA256:
        raise RuntimeError(
            f"R683 head changed since the request was prepared: {token} != {EXPECTED_HEAD_SHA256}"
        )
    if head.state != "watch" or head.watch_version != 4 or head.active_version is not None:
        raise RuntimeError("R683 requires the unchanged watch v4 head with active_version=null")
    return {
        "head_token": token,
        "watch_version": head.watch_version,
        "active_version": head.active_version,
        "existing_versions": sorted(existing_versions),
    }


def register(data_dir: Path | None = None) -> dict[str, Any]:
    data_dir = _normalize_data_dir(Path(data_dir or ROOT / "data"))
    preflight_state = preflight(data_dir)
    members = build_members(data_dir)
    scope = build_scope(data_dir)
    resolver = shared._build_resolver(data_dir)
    store = FactorSetStore(data_dir, resolver=resolver)
    head_path = data_dir / "factor_research" / "sets" / SET_ID / "head.json"
    head_bytes_before = head_path.read_bytes()
    head_before = store.head(SET_ID)
    if head_before is None:
        raise RuntimeError("R683 set head disappeared")
    head_token_before = store._head_token(head_before)
    if head_token_before != EXPECTED_HEAD_SHA256:
        raise RuntimeError("R683 head token changed before create_version")

    change_reason = (
        "R683 登记 accrual（应计项）low rank-core-residual 0.05 的 research-only "
        "watch v10；parent v4；R683 result=40f84164dc0d4b708d4b830688cb65cac98122c79111ad794e017a07bff3c133，"
        "prereg=e08523ee28bcdae0bb3bd27addbea066da30493bd0566448f7785a1eeea5b757，"
        "runner=6c5fc90968d6fd63e1d26f69db85f9932671af63485d634a4f2a53d52e5cccff；"
        "R683 是 train winner 但 validation=not_confirmed，仅 watch；与 uf_cash_quality/"
        "R657A K7 cash-quality 0.25 同轴、raw/residual 日均 rank 相关 0.996865，"
        "不是独立确认样本；不修改 head/active。"
    )
    version = store.create_version(
        SET_ID,
        members,
        PARENT_VERSION,
        EXPECTED_HEAD_SHA256,
        change_reason,
        scope=scope,
    )
    if version.version != VERSION:
        raise RuntimeError(f"R683 created unexpected version: {version.version} != {VERSION}")
    version_path = (
        data_dir / "factor_research" / "sets" / SET_ID / "versions" / f"v{VERSION:04d}.json"
    )
    file_sha256 = atomic_write_sidecar(version_path)

    head_bytes_after = head_path.read_bytes()
    if head_bytes_after != head_bytes_before:
        raise RuntimeError("R683 set head.json changed during registration")
    head_after = store.head(SET_ID)
    if head_after is None:
        raise RuntimeError("R683 set head disappeared during registration")
    head_token_after = store._head_token(head_after)
    if head_token_after != head_token_before:
        raise RuntimeError(
            f"R683 set head token changed during registration: "
            f"{head_token_before} != {head_token_after}"
        )

    records_after = store.ledger.records()
    created_records = [
        record
        for record in records_after
        if record.set_id == SET_ID
        and record.operation == "set_version_created"
        and record.set_version == VERSION
    ]
    if len(created_records) != 1:
        raise RuntimeError(
            f"R683 expected one set_version_created record for v{VERSION}, "
            f"found {len(created_records)}"
        )
    if created_records[0].input_fingerprints.get("content_sha256") != version.content_sha256:
        raise RuntimeError("R683 ledger record content hash mismatch")
    head_records = [
        record
        for record in records_after
        if record.set_id == SET_ID
        and record.operation == "set_head_changed"
        and record.set_version == VERSION
    ]
    if head_records:
        raise RuntimeError("R683 must not append a set_head_changed record")

    return {
        "path": str(version_path),
        "file_sha256": file_sha256,
        "content_sha256": version.content_sha256,
        "version": version.version,
        "parent_version": version.parent_version,
        "catalog_snapshot_id": version.catalog_snapshot_id,
        "head_token_before": head_token_before,
        "head_token_after": head_token_after,
        "head_unchanged": True,
        "members": [member.factor_id for member in version.members],
        "ledger_record_id": created_records[0].record_id,
        "ledger_sequence": created_records[0].sequence,
        "preflight": preflight_state,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--check", action="store_true", help="validate without writing v10")
    args = parser.parse_args(argv)
    data_dir = _normalize_data_dir(Path(args.data_dir or ROOT / "data"))
    if args.check:
        state = preflight(data_dir)
        members = build_members(data_dir)
        scope = build_scope(data_dir)
        print(
            json.dumps(
                {
                    "check": "pass",
                    "version": VERSION,
                    "parent_version": PARENT_VERSION,
                    "members": [member.factor_id for member in members],
                    "scope_keys": sorted(scope),
                    **state,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0
    result = register(data_dir)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
