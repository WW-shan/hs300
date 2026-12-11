#!/usr/bin/env python3
"""Register R672's low-skew watch branch in the existing research factor set.

Only v9 is written.  The shared watch head, active version and v1-v8 remain
unchanged; this script never creates portfolio evidence or a scheduled task.
"""
from __future__ import annotations

import argparse
import hashlib
import json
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
from app.factor_research.fingerprints import utc_now  # noqa: E402
from app.factor_research.locking import atomic_write_json, atomic_write_sidecar  # noqa: E402
from app.factor_research.models import SetMember  # noqa: E402
from app.factor_research.sets import FactorSetStore  # noqa: E402

SET_ID = "research_ep_gated_v1"
VERSION = 9
PARENT_VERSION = 4
FACTOR_ID = "ret_skew_20d"
DIRECTION = "low"
WEIGHT = 0.05
CATALOG_FINGERPRINT = "sha256:8af4dea72315e40dee73b52fbd58b111b9bc87b8ff391702f4c9e6555bb7fda6"
EXPECTED_RESOLVER_FINGERPRINT = "sha256:e6683ab1403751c7596791eaec53397a91826f44de4eb1d21c027917fa434534"
EXPECTED_OLD_VERSION_FILE_SHA256 = {
    **shared.FROZEN_VERSION_FILE_SHA256,
    8: "6ef51e3fb49c0e2531c5a3d67ea293c5a1e0e7e155a786c92f318930f8e1403b",
}
R671A2_RESULT = "factor_research/research/r671a2_skew_reserve_lineage_result.json"
R671A2_PREREG = "factor_research/research/r671a2_skew_reserve_lineage_preregistration.json"
R671A2_MARKDOWN = "factor_research/research/r671a2_skew_reserve_lineage_result.md"
R671A2_RESULT_SHA = "sha256:3cb0b01173258af3f6fbe22b77e2391238aba956f1b3a5a3a3af66d9555ca345"
R671A2_PREREG_SHA = "sha256:4fc361462fd91616b76d05fe2cd2cb77636dd81d75a9e6b76d6e86158f0d88ab"
R671A2_MARKDOWN_SHA = "sha256:f5aa7d85241ef3b0870802dae94b9618df10266aa6c18f38597b13d3102ecc67"
R671A2_RUNNER = "scripts/research_r671a2_skew_reserve_lineage.py"
R671A2_RUNNER_SHA = "a16744e7c4b541417f3195bc4ecdfe19cbe5f61401448b40abf2359cf7696818"


def _source(data_dir: Path) -> dict[str, Any]:
    for relative, expected in ((R671A2_RESULT, R671A2_RESULT_SHA), (R671A2_PREREG, R671A2_PREREG_SHA), (R671A2_MARKDOWN, R671A2_MARKDOWN_SHA)):
        shared._verify_file(data_dir, relative, expected)
    shared._verify_project_file(R671A2_RUNNER, f"sha256:{R671A2_RUNNER_SHA}")
    payload = json.loads((data_dir / R671A2_RESULT).read_text(encoding="utf-8"))
    candidate = payload["metrics"]["candidate"]
    if (payload["conclusion"], payload["gate_results"]["watch_candidate"], candidate["factor_id"], candidate["direction"], candidate["definition_fingerprint"]) != ("watch_only", True, FACTOR_ID, DIRECTION, CATALOG_FINGERPRINT):
        raise RuntimeError("R672 source is not the frozen R671A2 low-skew watch")
    if candidate["source_disposition"] != "weak_diagnostic":
        raise RuntimeError("R672 must retain weak reserve, not relabel it as state alpha")
    return candidate


def _verify_old_versions(data_dir: Path) -> None:
    versions = data_dir / "factor_research/sets" / SET_ID / "versions"
    for version, expected in EXPECTED_OLD_VERSION_FILE_SHA256.items():
        path = versions / f"v{version:04d}.json"
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        if digest != expected:
            raise RuntimeError(f"R672 old factor-set bytes changed: v{version}: {digest} != {expected}")
    head = json.loads((path.parents[1] / "head.json").read_text(encoding="utf-8"))
    if head["watch_version"] != 4 or head["active_version"] is not None:
        raise RuntimeError("R672 must not move shared head or activate")


def build_version(data_dir: Path | None = None, *, created_at: str | None = None) -> Any:
    data_dir = shared._normalize_data_dir(Path(data_dir or ROOT / "data"))
    _verify_old_versions(data_dir)
    resolver_fingerprint = shared._resolver_fingerprint(shared._build_resolver(data_dir), FACTOR_ID)
    independent_fingerprint = shared._resolver_fingerprint(shared._direct_resolver(data_dir), FACTOR_ID)
    if resolver_fingerprint != independent_fingerprint:
        raise RuntimeError("R672 independent resolver fingerprints disagree")
    if resolver_fingerprint != EXPECTED_RESOLVER_FINGERPRINT:
        raise RuntimeError(f"R672 resolver fingerprint changed: {resolver_fingerprint}")
    resolver = shared._build_resolver(data_dir)
    resolved = resolver.resolve(FACTOR_ID)
    if resolved.reference_kind != "registered_factor" or resolved.factor_version is None:
        raise RuntimeError("R672 factor is not registered")
    store = FactorSetStore(data_dir, resolver=resolver)
    parent = store.load_version(SET_ID, PARENT_VERSION)
    if parent.content_sha256 != shared.V4_CONTENT_SHA256:
        raise RuntimeError("R672 parent v4 changed")
    catalog = load_latest_catalog(data_dir)
    if catalog is None or catalog.snapshot_id != shared.CATALOG_SNAPSHOT_ID:
        raise RuntimeError("R672 catalog snapshot changed")
    shared._verify_manifest_definition(data_dir)
    shared._verify_file(data_dir, shared.TAXONOMY_PATH, shared.TAXONOMY_SHA256)
    candidate = _source(data_dir)
    evidence = [
        {"kind": "statistical_screen_result", "path": R671A2_RESULT, "sha256": R671A2_RESULT_SHA},
        {"kind": "statistical_screen_preregistration", "path": R671A2_PREREG, "sha256": R671A2_PREREG_SHA},
        {"kind": "statistical_screen_markdown", "path": R671A2_MARKDOWN, "sha256": R671A2_MARKDOWN_SHA},
        {"kind": "upstream_runner_source", "path": f"../{R671A2_RUNNER}", "sha256": f"sha256:{R671A2_RUNNER_SHA}"},
        {"kind": "manifest_definition", "path": shared.MANIFEST_PATH, "sha256": shared.MANIFEST_SHA256, "factor_id": FACTOR_ID, "definition_fingerprint": CATALOG_FINGERPRINT},
        {"kind": "resolver_taxonomy", "path": shared.TAXONOMY_PATH, "sha256": shared.TAXONOMY_SHA256},
        {"kind": "prior_negative_knowledge", "path": "../docs/research-audits/2026-12-11-r663-candidate-review.md", "sha256": "sha256:80d8635aa5d01b0ad8c019d2687156a2765c3167b5d1275e08f9f778694eb5b7"},
        {"kind": "research_direction_audit", "path": "../docs/research-audits/2026-12-12-r656-r671a2-research-direction-audit.md", "sha256": "sha256:" + hashlib.sha256((ROOT / "docs/research-audits/2026-12-12-r656-r671a2-research-direction-audit.md").read_bytes()).hexdigest()},
    ]
    for path in (Path("data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r249_low_stock_skew.json"), Path("data/strategies/ai/.iterations/ai_hs300_multi_factor_rank/evidence/r261_quality_low_lottery.json")):
        path = ROOT / path
        if not path.is_file():
            raise FileNotFoundError(f"R672 prior negative evidence missing: {path}")
        evidence.append({
            "kind": "prior_negative_knowledge",
            "path": path.relative_to(data_dir).as_posix(),
            "sha256": f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}",
        })
    member = SetMember(factor_id=FACTOR_ID, factor_version=resolved.factor_version,
                       definition_fingerprint=resolver_fingerprint, reference_kind="registered_factor", role="alpha",
                       membership_status="watch", direction=DIRECTION, weight=WEIGHT, research_only=True,
                       rationale=("R672 ret_skew_20d low: R661A weak reserve and R671A2 watch only; "
                                  "train partial NW t=1.802051, validation t=0.378553, max-ret rank corr=0.569223. "
                                  "Raw/rank-core-residual fixed 0.05, no zero fill, no active or production claim."),
                       evidence_refs=evidence)
    scope = {
        "active_version": "null", "asset_type": "stock", "base_set_id": "core_v1", "base_set_version": "2",
        "historical_pit_claim": "false", "research_only": "true", "survivorship_bias": "acknowledged",
        "universe": "fixed_r661a_283", "weight_semantics": "research_overlay_weight_1p5_not_normalized_active_portfolio",
        "strategy_layer_rule": "R659A p10/c3; R657A K7 cash-quality 0.25; R672 fixed 0.05 raw/rank-core-residual watch",
        "r672_candidate_factor_id": FACTOR_ID, "r672_candidate_direction": DIRECTION, "r672_candidate_weight": "0.05",
        "r672_candidate_catalog_definition_fingerprint": CATALOG_FINGERPRINT,
        "r672_candidate_resolver_fingerprint": resolver_fingerprint,
        "r672_variant_families": "raw_w0p05;rank_core_residual_w0p05", "r672_missing_policy": "no_zero_fill",
        "r672_execution_budget": "2 variants x 12 formal runs = 24; 12 base replay; top_rank=20 hold=60 stop=-0.12 equal open_t+1 p10/c3",
        "r672_selection_protocol": "mean_and_compounded_train_increment_positive_then_return_risk_pareto_no_single_fold_veto",
        "r672_validation_disclosure": "absolute_excess_and_candidate_minus_base_both_positive_required_for_confirmed_positive",
        "r672_max_ret_train_rank_corr": "0.569223", "r672_prior_negative_knowledge": "R249,R261,R663",
        "r672_source_result_sha256": R671A2_RESULT_SHA, "r672_source_train_partial_nw_t": "1.802051",
        "r672_source_validation_partial_nw_t": "0.378553",
        "r672_resolver_taxonomy_sha256": shared.TAXONOMY_SHA256, "r672_resolver_manifest_sha256": shared.MANIFEST_SHA256,
    }
    scope.update({key.replace("r668_", "r672_"): value for key, value in shared._verify_r661a_input_binding(data_dir).items()})
    version = shared._version_with_content_hash({
        "schema_version": 1, "set_id": SET_ID, "version": VERSION, "parent_version": PARENT_VERSION,
        "created_at": created_at or utc_now(), "created_by": "research",
        "change_reason": "R672 low-skew reserve fixed 0.05 raw/rank-core-residual research watch v9; parent v4; fixed 283; no head/active change.",
        "catalog_snapshot_id": catalog.snapshot_id, "scope": scope,
        "members": [*parent.members, member],
        "preflight": {"reference_status": "pass", "role_asset_scale_status": "pass", "weight_status": "pass", "catalog_snapshot_id": catalog.snapshot_id},
    })
    store._validate_members(version.members, active_head=False)
    stale = store.stale_reasons(version)
    if stale:
        raise RuntimeError(f"R672 factor-set members are stale: {stale}")
    if candidate["source_train_partial_nw_t"] != 1.802051:
        raise RuntimeError("R672 source train statistic changed")
    return version


def write_version(version: Any, data_dir: Path | None = None) -> tuple[Path, str]:
    data_dir = shared._normalize_data_dir(Path(data_dir or ROOT / "data"))
    path = data_dir / "factor_research/sets" / SET_ID / "versions" / "v0009.json"
    if path.exists():
        raise FileExistsError("refusing to overwrite R672 factor-set v9")
    atomic_write_json(path, version)
    return path, atomic_write_sidecar(path)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--created-at", default=None)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    version = build_version(args.data_dir, created_at=args.created_at)
    path = None if args.check else write_version(version, args.data_dir)[0]
    print(json.dumps({"path": str(path) if path else None, "content_sha256": version.content_sha256, "version": version.version, "parent_version": version.parent_version, "resolver_fingerprint": EXPECTED_RESOLVER_FINGERPRINT}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
